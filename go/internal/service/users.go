package service

import (
	"context"
	"crypto/rand"
	"crypto/subtle"
	"errors"
	"log/slog"
	"time"
	"uuid"

	"dummy-user-manager/internal/client"
	"dummy-user-manager/internal/config"
	"dummy-user-manager/internal/repository"
)

// The roles.
const (
	RoleAdmin = "admin"
	RoleUser  = "user"
)

// User is a user as the rest of the API sees one, without the password's hash.
type User struct {
	ID        uuid.UUID
	Name      string
	Email     string
	Role      string
	IsActive  bool
	IsBlocked bool
	IsPending bool
	CreatedAt time.Time
	UpdatedAt time.Time
}

func toUser(row repository.User) User {
	return User{
		ID:        row.ID,
		Name:      row.Name,
		Email:     row.Email,
		Role:      row.Role,
		IsActive:  row.IsActive,
		IsBlocked: row.IsBlocked,
		IsPending: row.IsPending,
		CreatedAt: row.CreatedAt,
		UpdatedAt: row.UpdatedAt,
	}
}

// ensureCanLogIn refuses a blocked or inactive user. Blocked comes first, so a user who is both gets that
// answer.
func ensureCanLogIn(user repository.User) error {
	switch {
	case user.IsBlocked:
		return &UserBlockedError{user.ID}
	case !user.IsActive:
		return &UserInactiveError{user.ID}
	default:
		return nil
	}
}

// BreachChecker tells whether a password appears in a known data breach. Its error is a
// *client.UnavailableError.
type BreachChecker interface {
	IsBreached(ctx context.Context, password string) (bool, error)
}

// UserRules has the settings of the UserService.
type UserRules struct {
	MaxLoginAttempts int
	BreachCheck      config.BreachCheckMode
	BcryptCost       int // BcryptCost, except in tests
}

// UserService has the rules about users: passwords, the login and its lockout, and the last admin.
type UserService struct {
	database *repository.Database
	breaches BreachChecker
	rules    UserRules
	hasher   *hasher
	log      *slog.Logger
}

// NewUserService makes the service. It hashes one password, so it takes as long as a login.
func NewUserService(
	database *repository.Database, breaches BreachChecker, rules UserRules, log *slog.Logger,
) (*UserService, error) {
	hasher, err := newHasher(rules.BcryptCost)
	if err != nil {
		return nil, err
	}

	return &UserService{database: database, breaches: breaches, rules: rules, hasher: hasher, log: log}, nil
}

// HasAdmin tells whether any admin with a password exists, active or not.
func (s *UserService) HasAdmin(ctx context.Context) (bool, error) {
	count, err := s.database.Users().CountAdmins(ctx)

	return count > 0, err
}

// UserCreate is a new user whose values already follow the rules.
type UserCreate struct {
	Name     string
	Email    string
	Password config.Secret // empty for a pending user, who sets one with an invite
	Role     string
}

// CreateUser creates a user. Without a password the user is pending: they cannot log in until they accept an
// invite or an admin sets a password. It returns ErrBreachedPassword or repository.ErrEmailAlreadyExists when it
// must not.
func (s *UserService) CreateUser(ctx context.Context, payload UserCreate) (User, error) {
	var (
		isPending = payload.Password == ""
		hash      string
		err       error
	)

	if isPending {
		// Nobody keeps this secret, so every login is a wrong password.
		hash, err = s.hasher.hash(rand.Text())
	} else {
		hash, err = s.hashNewPassword(ctx, payload.Password)
	}

	if err != nil {
		return User{}, err
	}

	row, err := s.database.Users().Create(ctx, repository.NewUser{
		Name: payload.Name, Email: payload.Email, PasswordHash: hash, Role: payload.Role, IsPending: isPending,
	})
	if err != nil {
		return User{}, err
	}

	s.log.Info("User created", "id", row.ID, "email", row.Email, "role", row.Role, "is_pending", row.IsPending)

	return toUser(row), nil
}

// hashNewPassword checks a new password against the known breaches and hashes it. Both are slow: never call
// it inside a transaction.
func (s *UserService) hashNewPassword(ctx context.Context, password config.Secret) (string, error) {
	if err := s.ensureNotBreached(ctx, password); err != nil {
		return "", err
	}

	return s.hasher.hash(password.Reveal())
}

// ensureNotBreached does what BREACHED_PASSWORD_CHECK says. With no answer the password is accepted, with a
// warning, so that an outage somewhere else does not stop the admins.
func (s *UserService) ensureNotBreached(ctx context.Context, password config.Secret) error {
	if s.rules.BreachCheck == config.BreachCheckOff {
		return nil
	}

	isBreached, err := s.breaches.IsBreached(ctx, password.Reveal())
	if err != nil {
		reason := "unknown"

		var unavailable *client.UnavailableError
		if errors.As(err, &unavailable) {
			reason = unavailable.Reason
		}

		s.log.Warn("Breached password check skipped, password allowed", "reason", reason)

		return nil
	}

	switch {
	case !isBreached:
		return nil
	case s.rules.BreachCheck == config.BreachCheckWarn:
		s.log.Warn("Breached password allowed (BREACHED_PASSWORD_CHECK=warn)")

		return nil
	default:
		return ErrBreachedPassword
	}
}

// findByEmail finds whom an email typed at login belongs to: as it was typed, and then in the form that a
// creation would store, so that a user logs in with the email they were registered with (an `xn--` domain,
// an accent typed as two characters).
//
// As typed comes first, because storing a stored email again can change it: a few Greek letters compose only
// once they are in lowercase.
func (s *UserService) findByEmail(ctx context.Context, email string) (repository.User, error) {
	typed := typedEmail(email)

	user, err := s.database.Users().GetByEmail(ctx, typed)
	if !errors.Is(err, repository.ErrUserNotFound) {
		return user, err
	}

	stored, ok := NormalizeEmail(email)
	if !ok || stored == typed {
		return repository.User{}, err
	}

	return s.database.Users().GetByEmail(ctx, stored)
}

// StartSession stores the session of a user who just logged in, in the transaction it gets.
type StartSession func(ctx context.Context, tx *repository.Database, user User) (TokenPair, error)

// Login checks an email and a password and starts a session.
//
// The password comes first, so every wrong one gets the same ErrInvalidCredentials, whether the email is
// unknown or the user is blocked or inactive: only who knows the password learns the state. Every path runs
// one bcrypt comparison, so the time it takes says nothing either.
//
// The comparison holds no connection, so the user may change meanwhile. The row is then locked and compared
// with what was checked, and startSession runs under that lock, in the same transaction. A password change
// comes either before it, and the login is refused, or after it, and revokes the new session too.
func (s *UserService) Login(
	ctx context.Context, email, password string, startSession StartSession,
) (TokenPair, error) {
	checked, err := s.findByEmail(ctx, email)
	if errors.Is(err, repository.ErrUserNotFound) {
		s.hasher.matches(password, s.hasher.dummy)

		return TokenPair{}, ErrInvalidCredentials
	}

	if err != nil {
		return TokenPair{}, err
	}

	if !s.hasher.matches(password, checked.PasswordHash) {
		if err := s.countFailedLogin(ctx, checked); err != nil {
			return TokenPair{}, err
		}

		return TokenPair{}, ErrInvalidCredentials
	}

	var session TokenPair

	err = s.database.Run(ctx, func(tx *repository.Database) error {
		current, err := tx.Users().Lock(ctx, checked.ID)
		if err != nil {
			return err
		}

		if !sameHash(current.PasswordHash, checked.PasswordHash) {
			return ErrInvalidCredentials
		}

		if err := ensureCanLogIn(current); err != nil {
			return err
		}

		if err := tx.Users().ResetFailedAttempts(ctx, current.ID); err != nil {
			return err
		}

		session, err = startSession(ctx, tx, toUser(current))

		return err
	})
	if errors.Is(err, repository.ErrUserNotFound) {
		// Deleted since the first read: the same answer as an email that never existed.
		return TokenPair{}, ErrInvalidCredentials
	}

	if err != nil {
		return TokenPair{}, err
	}

	s.log.Info("User logged in", "id", checked.ID)

	return session, nil
}

func sameHash(one, other string) bool {
	return subtle.ConstantTimeCompare([]byte(one), []byte(other)) == 1
}

// countFailedLogin counts a wrong password, at login or as the current one of a password change, and blocks
// the user at MAX_LOGIN_ATTEMPTS, unless that would leave the system without a usable admin: then it only logs
// a warning.
//
// Someone already blocked or inactive is left as they are. So is a pending user: there is no password to
// guess, and whoever knows the email could block them before they accept the invite.
//
// The count commits first, on its own: the admins must be locked before the user's row, and most failures
// never need them. So the state is read again under the locks, and a user who was unblocked or logged in
// meanwhile is not blocked.
func (s *UserService) countFailedLogin(ctx context.Context, user repository.User) error {
	if !user.IsActive || user.IsBlocked || user.IsPending {
		return nil
	}

	attempts, err := s.database.Users().IncrementFailedAttempts(ctx, user.ID)
	if err != nil {
		return ignoreDeleted(err)
	}

	if attempts < s.rules.MaxLoginAttempts {
		return nil
	}

	var isLeftAlone, isLastAdmin bool

	err = s.database.Run(ctx, func(tx *repository.Database) error {
		var (
			current repository.User
			err     error
		)

		if current, isLastAdmin, err = lockUser(ctx, tx, user.ID); err != nil {
			return err
		}

		attempts = current.FailedLoginAttempts
		isLeftAlone = current.IsBlocked || !current.IsActive || attempts < s.rules.MaxLoginAttempts

		if isLeftAlone || isLastAdmin {
			return nil
		}

		return tx.Users().Block(ctx, user.ID)
	})

	switch {
	case err != nil:
		return ignoreDeleted(err)
	case isLeftAlone:
	case isLastAdmin:
		s.log.Warn("Last usable admin not blocked after failed login attempts", "attempts", attempts, "id", user.ID)
	default:
		s.log.Warn("User blocked after failed login attempts", "attempts", attempts, "id", user.ID)
	}

	return nil
}

// ignoreDeleted forgets that a user is gone: a wrong password of theirs has nothing to count.
func ignoreDeleted(err error) error {
	if errors.Is(err, repository.ErrUserNotFound) {
		return nil
	}

	return err
}

// lockUser locks every usable admin and then the user, and tells whether the user is the last usable admin.
// An admin is usable when active, not blocked and with a password: one who can log in.
//
// Call it inside Run, before the write that it guards. The user is read after both locks, so a role or a
// state that changed while waiting for them counts.
func lockUser(
	ctx context.Context, tx *repository.Database, userID uuid.UUID,
) (user repository.User, isLastAdmin bool, err error) {
	usableAdmins, err := tx.Users().LockActiveAdmins(ctx)
	if err != nil {
		return repository.User{}, false, err
	}

	if user, err = tx.Users().Lock(ctx, userID); err != nil {
		return repository.User{}, false, err
	}

	isUsableAdmin := user.Role == RoleAdmin && user.IsActive && !user.IsBlocked && !user.IsPending

	// The others, not a count: a user who became usable while this waited for their row is not among the
	// admins that were locked.
	delete(usableAdmins, user.ID)

	return user, isUsableAdmin && len(usableAdmins) == 0, nil
}
