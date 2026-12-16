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
	// PersonalTokenPrefix tells a personal token from an access token, and lets a secret scanner find a leaked one.
	PersonalTokenPrefix = "dum_pat_"
	// DefaultPersonalTokenDays is how long a personal token lasts when nobody says it.
	DefaultPersonalTokenDays = 90

	personalTokenBytes = 32 // 43 characters once encoded
	maxPersonalTokens  = 20
	// lastUseInterval is how often the last use is written at most, so a busy token does not cost a write per
	// request.
	lastUseInterval = 5 * time.Minute
)

// PersonalTokenService creates, lists, revokes and checks personal tokens, which a user makes for a program. They
// are random texts, stored as SHA-256 hashes.
type PersonalTokenService struct {
	database *repository.Database
	now      func() time.Time
	log      *slog.Logger
}

// NewPersonalTokenService makes the service. The clock is time.Now, except in tests.
func NewPersonalTokenService(
	database *repository.Database, now func() time.Time, log *slog.Logger,
) *PersonalTokenService {
	return &PersonalTokenService{database: database, now: now, log: log}
}

// PersonalTokenCreate is a new token whose values already follow the rules.
type PersonalTokenCreate struct {
	Name  string
	Scope Scope
	Days  int // until it expires
}

// Create makes a token for a user and returns it, this one time. It also deletes the user's expired and revoked
// ones, so that the table does not grow forever. It returns ErrPersonalTokenLimit when the user has too many, or
// repository.ErrUserNotFound.
//
// The user's row is locked meanwhile, so requests at the same moment cannot pass the limit together.
func (s *PersonalTokenService) Create(
	ctx context.Context, userID uuid.UUID, payload PersonalTokenCreate,
) (repository.PersonalToken, config.Secret, error) {
	var (
		token   = PersonalTokenPrefix + randomToken(personalTokenBytes)
		created repository.PersonalToken
	)

	err := s.database.Run(ctx, func(tx *repository.Database) error {
		if _, err := tx.Users().Lock(ctx, userID); err != nil {
			return err
		}

		// In UTC every day has 24 hours: see TokenService.issuePair.
		now := s.now().UTC()

		if err := tx.PersonalTokens().DeleteUnusable(ctx, userID, now); err != nil {
			return err
		}

		count, err := tx.PersonalTokens().Count(ctx, userID)
		if err != nil {
			return err
		}

		if count >= maxPersonalTokens {
			return ErrPersonalTokenLimit
		}

		created, err = tx.PersonalTokens().Create(ctx, repository.PersonalToken{
			UserID: userID, Name: payload.Name, Scope: string(payload.Scope), ExpiresAt: now.AddDate(0, 0, payload.Days),
		}, hashToken(token))

		return err
	})
	if err != nil {
		return repository.PersonalToken{}, "", err
	}

	s.log.Info("Personal token created", "id", userID, "token_id", created.ID, "scope", created.Scope)

	return created, config.Secret(token), nil
}

// List returns a user's tokens that were not revoked. An expired one stays until the next creation, so that its
// owner sees why a program stopped working.
func (s *PersonalTokenService) List(ctx context.Context, userID uuid.UUID) ([]repository.PersonalToken, error) {
	return s.database.PersonalTokens().List(ctx, userID)
}

// Revoke revokes one of a user's tokens, or returns repository.ErrPersonalTokenNotFound.
func (s *PersonalTokenService) Revoke(ctx context.Context, userID, tokenID uuid.UUID) error {
	if err := s.database.PersonalTokens().Revoke(ctx, userID, tokenID, s.now()); err != nil {
		return err
	}

	s.log.Info("Personal token revoked", "id", userID, "token_id", tokenID)

	return nil
}

// check finds a token by its hash. One that cannot be used is an *InvalidTokenError.
func (s *PersonalTokenService) check(ctx context.Context, token string) (repository.PersonalToken, error) {
	stored, err := s.database.PersonalTokens().GetByHash(ctx, hashToken(token))

	switch {
	case errors.Is(err, repository.ErrPersonalTokenNotFound):
		err = &InvalidTokenError{"unknown personal token"}
	case err != nil:
	case stored.RevokedAt != nil:
		err = &InvalidTokenError{"revoked personal token"}
	case !stored.ExpiresAt.After(s.now()):
		err = &InvalidTokenError{"expired personal token"}
	}

	return stored, err
}

// recordUse stores that a token was just used, at most once every lastUseInterval. It takes no lock on the
// user's row: a request never waits for another one of the same user.
func (s *PersonalTokenService) recordUse(ctx context.Context, stored repository.PersonalToken) error {
	now := s.now()
	stale := now.Add(-lastUseInterval)

	if stored.LastUsedAt != nil && stored.LastUsedAt.After(stale) {
		return nil
	}

	return s.database.PersonalTokens().RecordUse(ctx, stored.ID, now, stale)
}
