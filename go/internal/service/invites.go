package service

import (
	"context"
	"errors"
	"log/slog"
	"time"
	"uuid"

	"dummy-user-manager/internal/config"
	"dummy-user-manager/internal/repository"
)

const (
	invitePrefix   = "dum_inv_" // a secret scanner can find a leaked one
	inviteBytes    = 32         // 43 characters once encoded
	inviteLifetime = 24 * time.Hour
)

// InviteService creates and accepts invites, with which a user who was created without a password sets one. They
// are random texts that work once, stored as SHA-256 hashes.
type InviteService struct {
	database *repository.Database
	users    *UserService
	now      func() time.Time
	log      *slog.Logger
}

// NewInviteService makes the service. The clock is time.Now, except in tests.
func NewInviteService(
	database *repository.Database, users *UserService, now func() time.Time, log *slog.Logger,
) *InviteService {
	return &InviteService{database: database, users: users, now: now, log: log}
}

// Create makes an invite for a user who has no password yet, and returns it, this one time, with its expiration.
// The one they had stops working.
//
// It returns repository.ErrUserNotFound, ErrUserNotPending, or a *UserBlockedError or *UserInactiveError for a
// user who could not accept it.
func (s *InviteService) Create(ctx context.Context, userID uuid.UUID) (config.Secret, time.Time, error) {
	var (
		invite    = invitePrefix + randomToken(inviteBytes)
		expiresAt time.Time
	)

	err := s.database.Run(ctx, func(tx *repository.Database) error {
		user, err := tx.Users().Lock(ctx, userID)
		if err != nil {
			return err
		}

		if !user.IsPending {
			return ErrUserNotPending
		}

		if err := ensureCanLogIn(user); err != nil {
			return err
		}

		expiresAt = s.now().Add(inviteLifetime)

		return tx.Invites().Replace(ctx, userID, hashToken(invite), expiresAt)
	})
	if err != nil {
		return "", time.Time{}, err
	}

	s.log.Info("Invite created", "id", userID)

	return config.Secret(invite), expiresAt, nil
}

// Accept sets the password of an invite's user and spends the invite. It returns an *InvalidInviteError or
// ErrBreachedPassword.
//
// The invite comes first, so an unknown one costs neither a hash nor a call to Pwned Passwords. Those hold no
// connection, so the invite and the user may change meanwhile: the user's row is then locked, and both are
// checked again. A password that is refused, or a user without access, leaves the invite as it was.
func (s *InviteService) Accept(ctx context.Context, invite, password config.Secret) error {
	inviteHash := hashToken(invite.Reveal())

	stored, err := s.database.Invites().Get(ctx, inviteHash)

	switch {
	case errors.Is(err, repository.ErrInviteNotFound):
		return &InvalidInviteError{"unknown invite"}
	case err != nil:
		return err
	case !stored.ExpiresAt.After(s.now()):
		return &InvalidInviteError{"expired invite"}
	}

	passwordHash, err := s.users.hashNewPassword(ctx, password)
	if err != nil {
		return err
	}

	err = s.database.Run(ctx, func(tx *repository.Database) error {
		user, err := tx.Users().Lock(ctx, stored.UserID)
		if err != nil {
			return err
		}

		if err := ensureCanLogIn(user); err != nil {
			return err
		}

		if err := tx.Invites().Consume(ctx, inviteHash, s.now()); err != nil {
			return err
		}

		_, err = writeUser(ctx, tx, user.ID, repository.UserChanges{PasswordHash: passwordHash})

		return err
	})
	if err != nil {
		return refusedInvite(err)
	}

	s.log.Info("Password set with an invite", "id", stored.UserID)

	return nil
}

// refusedInvite gives the one answer of every invite that does not work, with the reason for the log. A failure
// of the database stays as it is.
func refusedInvite(err error) error {
	var (
		blocked  *UserBlockedError
		inactive *UserInactiveError
	)

	switch {
	case errors.Is(err, repository.ErrInviteNotFound):
		return &InvalidInviteError{"invite spent during the request"}
	case errors.Is(err, repository.ErrUserNotFound):
		return &InvalidInviteError{"user deleted during the request"}
	case errors.As(err, &blocked):
		return &InvalidInviteError{"blocked user"}
	case errors.As(err, &inactive):
		return &InvalidInviteError{"inactive user"}
	default:
		return err
	}
}
