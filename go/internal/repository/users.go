package repository

import (
	"context"
	"database/sql"
	"errors"
	"strings"
	"time"
	"uuid"
)

const (
	userColumns = "id, name, email, password, role, is_active, is_blocked, is_pending, " +
		"failed_login_attempts, created_at, updated_at"
	emailIndex = "users_email_key"
	// touch moves the date that GET /users shows. A wrong password must not: anybody who knows an email could
	// then change it. The time is the start of the transaction in PostgreSQL, and of the statement in MySQL.
	touch = "updated_at = CURRENT_TIMESTAMP(6)"
)

// User is a row of the users table. It carries the password's hash, so it never leaves the services.
type User struct {
	ID                  uuid.UUID
	Name                string
	Email               string
	PasswordHash        string
	Role                string
	IsActive            bool
	IsBlocked           bool
	IsPending           bool
	FailedLoginAttempts int
	CreatedAt           time.Time
	UpdatedAt           time.Time
}

// NewUser is what the application chooses about a new user. The database fills in the rest.
type NewUser struct {
	Name         string
	Email        string
	PasswordHash string
	Role         string
	IsPending    bool // no password yet: the hash is of a secret nobody knows
}

// UserRepository has the queries of the users table.
type UserRepository struct{ database *Database }

// fetch runs a query for one user.
func (r UserRepository) fetch(ctx context.Context, where string, args ...any) (User, error) {
	var user User

	err := r.database.QueryRow(
		ctx,
		[]any{
			id{&user.ID}, &user.Name, &user.Email, &user.PasswordHash, &user.Role, &user.IsActive, &user.IsBlocked,
			&user.IsPending, &user.FailedLoginAttempts, &user.CreatedAt, &user.UpdatedAt,
		},
		"SELECT "+userColumns+" FROM users WHERE "+where, args...,
	)
	if errors.Is(err, sql.ErrNoRows) {
		return User{}, ErrUserNotFound
	}

	user.CreatedAt, user.UpdatedAt = user.CreatedAt.UTC(), user.UpdatedAt.UTC()

	return user, err
}

// GetByID returns a user, or ErrUserNotFound.
func (r UserRepository) GetByID(ctx context.Context, userID uuid.UUID) (User, error) {
	return r.fetch(ctx, "id = ?", userID)
}

// GetByEmail returns the user with this email, in any case, or ErrUserNotFound.
func (r UserRepository) GetByEmail(ctx context.Context, email string) (User, error) {
	// No email holds a NUL character, and PostgreSQL refuses one as an argument.
	if strings.ContainsRune(email, 0) {
		return User{}, ErrUserNotFound
	}

	return r.fetch(ctx, "lower(email) = lower(?)", email)
}

// Lock locks a user's row until the transaction ends, and returns it as it is now: whoever held the lock
// has committed, and nobody changes the row until this transaction does.
//
// Call it inside Run. Whoever also needs LockActiveAdmins takes that one first, so that two requests never
// wait for each other.
func (r UserRepository) Lock(ctx context.Context, userID uuid.UUID) (User, error) {
	return r.fetch(ctx, "id = ? "+r.database.engine.lockRow(), userID)
}

// LockActiveAdmins locks the rows of every usable admin (active, not blocked and with a password) until
// the transaction ends, and returns their IDs.
//
// Two requests that each remove or block a different admin take these locks in the same order. So the
// second waits for the first and then sees what is left, instead of both seeing two admins and leaving
// none. Call it inside Run, before any other lock.
func (r UserRepository) LockActiveAdmins(ctx context.Context) (map[uuid.UUID]bool, error) {
	admins := map[uuid.UUID]bool{}

	// MySQL locks every row it reads, the ones it then leaves out too. The hint makes it read only the
	// admins, so this does not wait for the login of a plain user. PostgreSQL sees a comment.
	err := r.database.Query(ctx, func(rows *sql.Rows) error {
		var admin uuid.UUID

		err := rows.Scan(id{&admin})
		admins[admin] = true

		return err
	}, "SELECT /*+ INDEX(users users_role_idx) */ id FROM users WHERE role = 'admin' "+
		"AND is_active AND NOT is_blocked AND NOT is_pending ORDER BY id FOR UPDATE")

	return admins, err
}

// CountAdmins tells how many admins exist, active or not. One who has yet to set a password does not
// count: nobody can log in as them.
func (r UserRepository) CountAdmins(ctx context.Context) (int, error) {
	var count int

	err := r.database.QueryRow(
		ctx, []any{&count}, "SELECT COUNT(1) FROM users WHERE role = 'admin' AND NOT is_pending",
	)

	return count, err
}

// Create inserts a user and returns the row, or ErrEmailAlreadyExists. The unique index is the check, so
// two requests with the same email cannot both succeed.
func (r UserRepository) Create(ctx context.Context, user NewUser) (User, error) {
	var created User

	err := r.database.Run(ctx, func(tx *Database) error {
		userID := uuid.NewV4()

		_, err := tx.Execute(
			ctx,
			"INSERT INTO users (id, name, email, password, role, is_pending) VALUES (?, ?, ?, ?, ?, ?)",
			userID, user.Name, user.Email, user.PasswordHash, user.Role, user.IsPending,
		)
		if err != nil {
			return err
		}

		created, err = tx.Users().GetByID(ctx, userID)

		return err
	})
	if r.database.engine.violates(err, emailIndex) {
		return User{}, ErrEmailAlreadyExists
	}

	return created, err
}

// IncrementFailedAttempts counts one more wrong password and returns the new count. The UPDATE locks the
// row until the count is read, so two at the same moment both count, and each gets its own number. It leaves
// updated_at alone: see touch.
func (r UserRepository) IncrementFailedAttempts(ctx context.Context, userID uuid.UUID) (int, error) {
	var user User

	err := r.database.Run(ctx, func(tx *Database) error {
		err := tx.Users().set(ctx, userID, "failed_login_attempts = failed_login_attempts + 1")
		if err != nil {
			return err
		}

		user, err = tx.Users().GetByID(ctx, userID)

		return err
	})

	return user.FailedLoginAttempts, err
}

// ResetFailedAttempts forgets the wrong passwords.
func (r UserRepository) ResetFailedAttempts(ctx context.Context, userID uuid.UUID) error {
	return r.set(ctx, userID, "failed_login_attempts = 0, "+touch)
}

// Block blocks a user.
func (r UserRepository) Block(ctx context.Context, userID uuid.UUID) error {
	return r.set(ctx, userID, "is_blocked = TRUE, "+touch)
}

// set changes one user, and only the columns that it is told to. The assignments are fixed SQL from this
// file, never a value.
func (r UserRepository) set(ctx context.Context, userID uuid.UUID, assignments string) error {
	matched, err := r.database.Execute(ctx, "UPDATE users SET "+assignments+" WHERE id = ?", userID)

	if err == nil && matched == 0 {
		return ErrUserNotFound
	}

	return err
}
