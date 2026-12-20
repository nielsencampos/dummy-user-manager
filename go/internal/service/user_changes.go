package service

import (
	"context"
	"uuid"

	"dummy-user-manager/internal/config"
	"dummy-user-manager/internal/repository"
)

// What is done with a user who already exists, by an admin or by the user themselves. A user who is not there is
// repository.ErrUserNotFound.

// ListUsers returns a page of the users that pass the filter, and how many pass it in all.
func (s *UserService) ListUsers(ctx context.Context, filter repository.UserFilter) ([]User, int, error) {
	rows, total, err := s.database.Users().List(ctx, filter)
	if err != nil {
		return nil, 0, err
	}

	users := make([]User, len(rows))

	for i, row := range rows {
		users[i] = toUser(row)
	}

	s.log.Debug("Users listed", "total", total, "limit", filter.Limit, "offset", filter.Offset)

	return users, total, nil
}

// GetUser returns a user.
func (s *UserService) GetUser(ctx context.Context, userID uuid.UUID) (User, error) {
	row, err := s.database.Users().GetByID(ctx, userID)
	if err != nil {
		return User{}, err
	}

	s.log.Debug("User read", "id", userID)

	return toUser(row), nil
}

// UserUpdate is what changes of a user. An empty field stays as it is.
type UserUpdate struct {
	Name     string
	Email    string
	Password config.Secret
	Role     string
}

// UpdateUser changes a user. A new password ends the pending state, cancels the invite and revokes the refresh
// tokens. It returns repository.ErrEmailAlreadyExists, ErrBreachedPassword, or ErrLastAdmin for a new role that
// would leave no admin who can log in.
func (s *UserService) UpdateUser(ctx context.Context, userID uuid.UUID, update UserUpdate) (User, error) {
	// An unknown user gets the answer before any slow work.
	if _, err := s.database.Users().GetByID(ctx, userID); err != nil {
		return User{}, err
	}

	var hash string

	if update.Password != "" {
		var err error

		if hash, err = s.hashNewPassword(ctx, update.Password); err != nil {
			return User{}, err
		}
	}

	var (
		row     repository.User
		changes repository.UserChanges
	)

	err := s.database.Run(ctx, func(tx *repository.Database) error {
		changes = repository.UserChanges{Name: update.Name, Email: update.Email, PasswordHash: hash}

		if update.Role != "" {
			current, isLastAdmin, err := lockUser(ctx, tx, userID)

			switch {
			case err != nil:
				return err
			case update.Role == current.Role: // not a change, so updated_at stays
			case isLastAdmin:
				return ErrLastAdmin
			default:
				changes.Role = update.Role
			}
		}

		var err error
		row, err = writeUser(ctx, tx, userID, changes)

		return err
	})
	if err != nil {
		return User{}, err
	}

	fields, _ := changes.Columns()
	s.log.Info("User updated", "id", userID, "fields", fields)

	return toUser(row), nil
}

// writeUser writes what changes of a user. When there is a new password, whatever the old one gave ends with it:
// the invite is canceled and the refresh tokens are revoked. Call it inside Run.
func writeUser(
	ctx context.Context, tx *repository.Database, userID uuid.UUID, changes repository.UserChanges,
) (repository.User, error) {
	row, err := tx.Users().Update(ctx, userID, changes)

	if err == nil && changes.PasswordHash != "" {
		err = endAccess(ctx, tx, userID)
	}

	return row, err
}

// endAccess cancels a user's invite and revokes their refresh tokens. Call it inside Run, after the write of the
// user that calls for it: that write locked their row, and both happen or neither does. The tokens are deleted, so
// that an old one cannot pass for a reuse and end the sessions that come later.
func endAccess(ctx context.Context, tx *repository.Database, userID uuid.UUID) error {
	if err := tx.Invites().Delete(ctx, userID); err != nil {
		return err
	}

	return tx.RefreshTokens().DeleteAllForUser(ctx, userID)
}

// ChangePassword changes a user's own password, and revokes their refresh tokens. It returns
// ErrIncorrectPassword when the current one is wrong, or ErrBreachedPassword.
//
// A wrong current password counts toward the lockout exactly as a wrong password at login does, so a stolen
// access token cannot guess it with no limit; the attempt that blocks still gets ErrIncorrectPassword. A change
// that succeeds resets the count, as a login does.
//
// The checks hold no connection, so the user may change meanwhile. The row is then locked and compared with what
// was checked: a password that changed in between makes the current one wrong, and a user who lost access gets a
// *UserBlockedError or a *UserInactiveError.
func (s *UserService) ChangePassword(ctx context.Context, userID uuid.UUID, current, next config.Secret) error {
	checked, err := s.database.Users().GetByID(ctx, userID)
	if err != nil {
		return err
	}

	if !s.hasher.matches(current.Reveal(), checked.PasswordHash) {
		if err := s.countFailedLogin(ctx, checked); err != nil {
			return err
		}

		return ErrIncorrectPassword
	}

	hash, err := s.hashNewPassword(ctx, next)
	if err != nil {
		return err
	}

	err = s.database.Run(ctx, func(tx *repository.Database) error {
		locked, err := tx.Users().Lock(ctx, userID)
		if err != nil {
			return err
		}

		if !sameHash(locked.PasswordHash, checked.PasswordHash) {
			return ErrIncorrectPassword
		}

		if err := ensureCanLogIn(locked); err != nil {
			return err
		}

		// Read under the lock, so a wrong password counted meanwhile is cleared too; most changes have none.
		if locked.FailedLoginAttempts > 0 {
			if err := tx.Users().ResetFailedAttempts(ctx, userID); err != nil {
				return err
			}
		}

		_, err = writeUser(ctx, tx, userID, repository.UserChanges{PasswordHash: hash})

		return err
	})
	if err != nil {
		return err
	}

	s.log.Info("Password changed", "id", userID)

	return nil
}

// InactivateUser makes a user inactive, cancels their invite and revokes their refresh tokens. It returns
// ErrLastAdmin for the last admin who can log in.
func (s *UserService) InactivateUser(ctx context.Context, userID uuid.UUID) (User, error) {
	var row repository.User

	err := s.database.Run(ctx, func(tx *repository.Database) error {
		err := ensureNotLastAdmin(ctx, tx, userID)
		if err != nil {
			return err
		}

		if row, err = tx.Users().Inactivate(ctx, userID); err != nil {
			return err
		}

		return endAccess(ctx, tx, userID)
	})
	if err != nil {
		return User{}, err
	}

	s.log.Info("User inactivated", "id", userID)

	return toUser(row), nil
}

// ReactivateUser makes a user active and not blocked, and forgets their wrong passwords.
func (s *UserService) ReactivateUser(ctx context.Context, userID uuid.UUID) (User, error) {
	return s.restore(ctx, userID, "User reactivated")
}

// UnblockUser does the same as ReactivateUser, on purpose. Only the log tells one from the other.
func (s *UserService) UnblockUser(ctx context.Context, userID uuid.UUID) (User, error) {
	return s.restore(ctx, userID, "User unblocked")
}

func (s *UserService) restore(ctx context.Context, userID uuid.UUID, event string) (User, error) {
	row, err := s.database.Users().Reactivate(ctx, userID)
	if err != nil {
		return User{}, err
	}

	s.log.Info(event, "id", userID)

	return toUser(row), nil
}

// DeleteUser deletes a user, with their tokens and their invite. It returns ErrLastAdmin for the last admin who
// can log in.
func (s *UserService) DeleteUser(ctx context.Context, userID uuid.UUID) error {
	err := s.database.Run(ctx, func(tx *repository.Database) error {
		if err := ensureNotLastAdmin(ctx, tx, userID); err != nil {
			return err
		}

		return tx.Users().Delete(ctx, userID)
	})
	if err != nil {
		return err
	}

	s.log.Info("User deleted", "id", userID)

	return nil
}

// ensureNotLastAdmin takes the locks of lockUser and refuses the last admin who can log in.
func ensureNotLastAdmin(ctx context.Context, tx *repository.Database, userID uuid.UUID) error {
	_, isLastAdmin, err := lockUser(ctx, tx, userID)

	if err == nil && isLastAdmin {
		return ErrLastAdmin
	}

	return err
}
