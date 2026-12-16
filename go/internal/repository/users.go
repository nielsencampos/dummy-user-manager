package repository

import (
	"context"
	"database/sql"
	"errors"
	"strings"
	"time"
	"unicode"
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

// UserChanges is what Update writes. An empty field stays as it is: no value of a user is ever empty.
type UserChanges struct {
	Name         string
	Email        string
	Role         string
	PasswordHash string // a new password also ends the pending state
}

// Columns gives the columns that change, each with its new value.
func (c UserChanges) Columns() (names []string, values []any) {
	for _, column := range []struct{ name, value string }{
		{"name", c.Name}, {"email", c.Email}, {"role", c.Role}, {"password", c.PasswordHash},
	} {
		if column.value != "" {
			names, values = append(names, column.name), append(values, column.value)
		}
	}

	return names, values
}

// UserFilter chooses the users of a list. An empty text matches everybody.
type UserFilter struct {
	Name     string // part of the name, in any case
	Email    string // part of the email, in any case
	IsActive *bool
	Limit    int
	Offset   int
}

// UserRepository has the queries of the users table.
type UserRepository struct{ database *Database }

// destinations is where a row of userColumns goes.
func (u *User) destinations() []any {
	return []any{
		id{&u.ID}, &u.Name, &u.Email, &u.PasswordHash, &u.Role, &u.IsActive, &u.IsBlocked, &u.IsPending,
		&u.FailedLoginAttempts, &u.CreatedAt, &u.UpdatedAt,
	}
}

// fetch runs a query for one user.
func (r UserRepository) fetch(ctx context.Context, where string, args ...any) (User, error) {
	var user User

	err := r.database.QueryRow(ctx, user.destinations(), "SELECT "+userColumns+" FROM users WHERE "+where, args...)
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

// List returns a page of the users that pass the filter, oldest first, and how many pass it in all.
func (r UserRepository) List(ctx context.Context, filter UserFilter) (users []User, total int, err error) {
	// No name or email holds a NUL character, and PostgreSQL refuses one as an argument.
	if strings.ContainsRune(filter.Name+filter.Email, 0) {
		return nil, 0, nil
	}

	var (
		conditions = []string{"TRUE"}
		values     []any
	)

	for _, column := range []struct{ name, text string }{{"name", filter.Name}, {"email", filter.Email}} {
		if column.text != "" {
			condition, patterns := r.database.engine.contains(column.name, pattern(column.text), pattern(lowerFilter(column.text)))
			conditions, values = append(conditions, condition), append(values, patterns...)
		}
	}

	if filter.IsActive != nil {
		conditions, values = append(conditions, "is_active = ?"), append(values, *filter.IsActive)
	}

	from := " FROM users WHERE " + strings.Join(conditions, " AND ")

	if err := r.database.QueryRow(ctx, []any{&total}, "SELECT COUNT(1)"+from, values...); err != nil {
		return nil, 0, err
	}

	err = r.database.Query(ctx, func(rows *sql.Rows) error {
		var user User

		err := rows.Scan(user.destinations()...)
		user.CreatedAt, user.UpdatedAt = user.CreatedAt.UTC(), user.UpdatedAt.UTC()
		users = append(users, user)

		return err
	}, "SELECT "+userColumns+from+" ORDER BY created_at ASC, id ASC LIMIT ? OFFSET ?",
		append(values, filter.Limit, filter.Offset)...)

	return users, total, err
}

// lowerFilter puts a filter in lowercase, one letter at a time. The database does not do it, because each one
// knows its own letters and the same filter would find different users. Nor does lowerEmail, whose letters
// depend on their place in the word.
func lowerFilter(text string) string { return strings.Map(unicode.ToLower, text) }

// pattern is the LIKE pattern of "contains this text", where `%`, `_` and `\` are themselves.
func pattern(text string) string {
	return "%" + strings.NewReplacer(`\`, `\\`, `%`, `\%`, `_`, `\_`).Replace(text) + "%"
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

// Update writes what changes, and returns the user as they are now. With nothing to change nothing is written,
// and updated_at stays. It returns ErrUserNotFound, or ErrEmailAlreadyExists when the unique index refuses the
// email.
func (r UserRepository) Update(ctx context.Context, userID uuid.UUID, changes UserChanges) (User, error) {
	names, values := changes.Columns()
	if len(names) == 0 {
		return r.GetByID(ctx, userID)
	}

	assignments := strings.Join(names, " = ?, ") + " = ?, " + touch

	if changes.PasswordHash != "" {
		assignments += ", is_pending = FALSE"
	}

	user, err := r.change(ctx, userID, assignments, values...)
	if r.database.engine.violates(err, emailIndex) {
		return User{}, ErrEmailAlreadyExists
	}

	return user, err
}

// Inactivate makes a user inactive.
func (r UserRepository) Inactivate(ctx context.Context, userID uuid.UUID) (User, error) {
	return r.change(ctx, userID, "is_active = FALSE, "+touch)
}

// Reactivate makes a user active and not blocked, and forgets the wrong passwords.
func (r UserRepository) Reactivate(ctx context.Context, userID uuid.UUID) (User, error) {
	return r.change(ctx, userID, "is_active = TRUE, is_blocked = FALSE, failed_login_attempts = 0, "+touch)
}

// IncrementFailedAttempts counts one more wrong password and returns the new count. It leaves updated_at
// alone: see touch.
func (r UserRepository) IncrementFailedAttempts(ctx context.Context, userID uuid.UUID) (int, error) {
	user, err := r.change(ctx, userID, "failed_login_attempts = failed_login_attempts + 1")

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

// Delete deletes a user. The foreign keys delete their tokens and their invite.
func (r UserRepository) Delete(ctx context.Context, userID uuid.UUID) error {
	matched, err := r.database.Execute(ctx, "DELETE FROM users WHERE id = ?", userID)

	if err == nil && matched == 0 {
		return ErrUserNotFound
	}

	return err
}

// change changes one user and reads them back, in one transaction. The UPDATE locks the row until then, so of two
// at the same moment each one reads what it wrote.
func (r UserRepository) change(
	ctx context.Context, userID uuid.UUID, assignments string, values ...any,
) (User, error) {
	var user User

	err := r.database.Run(ctx, func(tx *Database) error {
		if err := tx.Users().set(ctx, userID, assignments, values...); err != nil {
			return err
		}

		var err error
		user, err = tx.Users().GetByID(ctx, userID)

		return err
	})

	return user, err
}

// set changes one user, and only the columns that it is told to. The assignments are fixed SQL from this
// file, with `?` for each value.
func (r UserRepository) set(ctx context.Context, userID uuid.UUID, assignments string, values ...any) error {
	matched, err := r.database.Execute(
		ctx, "UPDATE users SET "+assignments+" WHERE id = ?", append(values, userID)...,
	)

	if err == nil && matched == 0 {
		return ErrUserNotFound
	}

	return err
}
