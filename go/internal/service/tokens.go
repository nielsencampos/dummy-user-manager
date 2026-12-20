package service

import (
	"context"
	"crypto/rand"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"errors"
	"fmt"
	"log/slog"
	"time"
	"uuid"

	"github.com/golang-jwt/jwt/v5"

	"dummy-user-manager/internal/config"
	"dummy-user-manager/internal/repository"
)

const (
	accessType        = "access"
	refreshTokenBytes = 48 // 64 characters once encoded
)

// TokenPair is what a login or a refresh gives.
type TokenPair struct {
	AccessToken  string
	RefreshToken string
	ExpiresIn    int // the lifetime of the access token, in seconds
}

// accessClaims are the claims of an access token. The role is there for who reads the token: the API reads
// the user again on every request.
type accessClaims struct {
	jwt.RegisteredClaims

	Role string `json:"role"`
	Type string `json:"type"`
}

// TokenService signs and checks access tokens (JWT, HS256), and issues, rotates and revokes refresh tokens
// (random texts, stored as SHA-256 hashes).
type TokenService struct {
	database *repository.Database
	settings config.Auth
	now      func() time.Time
	log      *slog.Logger
}

// NewTokenService makes the service. The clock is time.Now, except in tests.
func NewTokenService(
	database *repository.Database, settings config.Auth, now func() time.Time, log *slog.Logger,
) *TokenService {
	return &TokenService{database: database, settings: settings, now: now, log: log}
}

// randomToken makes a secret of so many random bytes, in URL-safe characters.
func randomToken(size int) string {
	random := make([]byte, size)
	_, _ = rand.Read(random) // never fails: see crypto/rand

	return base64.RawURLEncoding.EncodeToString(random)
}

// hashToken is the only form in which a refresh token, a personal token or an invite is stored.
func hashToken(token string) string {
	sum := sha256.Sum256([]byte(token))

	return hex.EncodeToString(sum[:])
}

func (s *TokenService) accessTokenSeconds() int { return s.settings.AccessTokenMinutes * 60 }

// createAccessToken signs a short-lived token for a user.
func (s *TokenService) createAccessToken(user User) (string, error) {
	issuedAt := s.now().Unix()
	claims := accessClaims{
		RegisteredClaims: jwt.RegisteredClaims{
			Subject:   user.ID.String(),
			ID:        uuid.NewV4().String(),
			IssuedAt:  jwt.NewNumericDate(time.Unix(issuedAt, 0)),
			ExpiresAt: jwt.NewNumericDate(time.Unix(issuedAt+int64(s.accessTokenSeconds()), 0)),
		},
		Role: user.Role,
		Type: accessType,
	}

	return jwt.NewWithClaims(jwt.SigningMethodHS256, claims).SignedString([]byte(s.settings.SecretKey.Reveal()))
}

// DecodeAccessToken checks the signature, the expiration and the type of an access token, and returns its
// user's ID. Any problem is an *InvalidTokenError.
func (s *TokenService) DecodeAccessToken(token string) (uuid.UUID, error) {
	var claims accessClaims

	parser := jwt.NewParser(
		jwt.WithValidMethods([]string{jwt.SigningMethodHS256.Alg()}), // never what the token says
		jwt.WithExpirationRequired(),
		jwt.WithTimeFunc(s.now),
		jwt.WithPaddingAllowed(), // as PyJWT does
	)

	_, err := parser.ParseWithClaims(token, &claims, func(*jwt.Token) (any, error) {
		return []byte(s.settings.SecretKey.Reveal()), nil
	})

	switch {
	case errors.Is(err, jwt.ErrTokenExpired):
		return uuid.UUID{}, &InvalidTokenError{"expired access token"}
	case err != nil:
		return uuid.UUID{}, &InvalidTokenError{"undecodable access token"}
	case claims.IssuedAt == nil:
		return uuid.UUID{}, &InvalidTokenError{"access token without iat"}
	// The library ignores an audience that nobody asked for. A token for someone else is not for this API.
	case len(claims.Audience) > 0:
		return uuid.UUID{}, &InvalidTokenError{"access token for an audience"}
	case claims.Type != accessType:
		return uuid.UUID{}, &InvalidTokenError{"another type of token used as access token"}
	}

	userID, ok := ParseID(claims.Subject)
	if !ok {
		return uuid.UUID{}, &InvalidTokenError{"access token whose user is not an ID"}
	}

	return userID, nil
}

// issuePair makes an access token and a new refresh token. Call it under the lock of the user's row.
func (s *TokenService) issuePair(ctx context.Context, tx *repository.Database, user User) (TokenPair, error) {
	refreshToken := randomToken(refreshTokenBytes)
	// In UTC every day has 24 hours. In a local time zone, one that changes the clock has 23 or 25.
	expiresAt := s.now().UTC().AddDate(0, 0, s.settings.RefreshTokenDays)

	if err := tx.RefreshTokens().Create(ctx, hashToken(refreshToken), user.ID, expiresAt); err != nil {
		return TokenPair{}, err
	}

	accessToken, err := s.createAccessToken(user)

	return TokenPair{AccessToken: accessToken, RefreshToken: refreshToken, ExpiresIn: s.accessTokenSeconds()}, err
}

// StartSession issues the first pair of a login, and deletes the user's expired refresh tokens, so that the
// table does not grow forever.
func (s *TokenService) StartSession(ctx context.Context, tx *repository.Database, user User) (TokenPair, error) {
	if err := tx.RefreshTokens().DeleteExpired(ctx, user.ID, s.now()); err != nil {
		return TokenPair{}, err
	}

	return s.issuePair(ctx, tx, user)
}

// LoadUser finds the user of a token and checks that they may still use the API. It returns an
// *InvalidTokenError, a *UserBlockedError or a *UserInactiveError when they may not.
type LoadUser func(ctx context.Context, database *repository.Database, userID uuid.UUID) (User, error)

// RotateRefreshToken consumes a refresh token and issues the next pair, in one transaction.
//
// Consuming locks the user's row until the next token is stored. So a reuse of the old one, which ends
// every session of the user, waits and then ends the new one too: a copied token never leaves a live one
// behind.
//
// When loadUser refuses the user, the token is deleted: it was exchanged for nothing, so using it again is no reuse,
// and must not end the sessions from after an unblock. The transaction still commits, and the error comes after that.
func (s *TokenService) RotateRefreshToken(ctx context.Context, token string, loadUser LoadUser) (TokenPair, error) {
	var (
		hash    = hashToken(token)
		now     = s.now()
		owner   uuid.UUID
		pair    TokenPair
		refusal error
	)

	err := s.database.Run(ctx, func(tx *repository.Database) error {
		var (
			user User
			err  error
		)

		if owner, err = tx.RefreshTokens().Consume(ctx, hash, now); err != nil {
			return err
		}

		user, refusal = loadUser(ctx, tx, owner)

		switch {
		case refusal == nil:
			pair, err = s.issuePair(ctx, tx, user)

			return err
		case isRefusal(refusal):
			return tx.RefreshTokens().Delete(ctx, hash)
		default:
			return refusal
		}
	})

	switch {
	case errors.Is(err, repository.ErrRefreshTokenNotFound):
		return TokenPair{}, s.rejectUnusable(ctx, hash, now)
	case err != nil:
		return TokenPair{}, err
	case refusal != nil:
		return TokenPair{}, refusal
	}

	s.log.Info("Tokens refreshed", "id", owner)

	return pair, nil
}

// isRefusal tells the answers about a user from the failures of the database.
func isRefusal(err error) bool {
	var (
		invalid  *InvalidTokenError
		blocked  *UserBlockedError
		inactive *UserInactiveError
	)

	return errors.As(err, &invalid) || errors.As(err, &blocked) || errors.As(err, &inactive)
}

// rejectUnusable says why a token could not be consumed, and ends every session of its user on a reuse.
//
// Only a refresh leaves a revoked token behind, so any use of one, here or at a logout, means that the token was
// copied. Every token of that user is deleted, so whoever has a copy must log in again. Deleted and not revoked, or
// the same copy would also end the sessions that come after that login.
//
// The token is read again under the lock of the user's row, in the transaction that deletes. So a rotation in
// progress ends first, and the token it stores is deleted too; and a new password that came first took this token
// with it, so the sessions after it are left alone.
func (s *TokenService) rejectUnusable(ctx context.Context, hash string, now time.Time) error {
	var (
		owner   uuid.UUID
		refusal *InvalidTokenError
		isReuse bool
	)

	err := s.database.Run(ctx, func(tx *repository.Database) error {
		isReuse = false // a deadlock runs this again

		stored, err := tx.RefreshTokens().GetLocked(ctx, hash)

		switch {
		case errors.Is(err, repository.ErrRefreshTokenNotFound):
			refusal = &InvalidTokenError{"unknown refresh token"}

			return nil
		case err != nil:
			return err
		case stored.RevokedAt == nil && !stored.ExpiresAt.After(now):
			refusal = &InvalidTokenError{"expired refresh token"}

			return nil
		}

		owner, refusal, isReuse = stored.UserID, &InvalidTokenError{"reused refresh token"}, true

		return tx.RefreshTokens().DeleteAllForUser(ctx, owner)
	})
	if err != nil {
		return fmt.Errorf("refuse a refresh token: %w", err)
	}

	if isReuse {
		s.logReuse(owner)
	}

	return refusal
}

// RevokeRefreshToken ends one token, for a logout. One that is unknown is left alone. One that a refresh already
// exchanged is a reuse, as at a refresh: the device that logs out had a copy that somebody else exchanged, so every
// token of the user is deleted.
//
// The token is read under the lock of the user's row, in the transaction that deletes, so a rotation of the same
// token in progress ends first: then the token is an exchanged one, and the one that the rotation stored is deleted
// too.
func (s *TokenService) RevokeRefreshToken(ctx context.Context, token string) error {
	var (
		hash    = hashToken(token)
		owner   uuid.UUID
		isReuse bool
	)

	err := s.database.Run(ctx, func(tx *repository.Database) error {
		isReuse = false // a deadlock runs this again

		stored, err := tx.RefreshTokens().GetLocked(ctx, hash)

		switch {
		case errors.Is(err, repository.ErrRefreshTokenNotFound):
			return nil
		case err != nil:
			return err
		case stored.RevokedAt == nil:
			return tx.RefreshTokens().Delete(ctx, hash)
		}

		owner, isReuse = stored.UserID, true

		return tx.RefreshTokens().DeleteAllForUser(ctx, owner)
	})
	if err != nil {
		return fmt.Errorf("end a refresh token: %w", err)
	}

	if isReuse {
		s.logReuse(owner)
	}

	return nil
}

// logReuse is the warning of a reuse, at a refresh or a logout.
func (s *TokenService) logReuse(owner uuid.UUID) {
	s.log.Warn("Revoked refresh token reused; all tokens revoked", "id", owner)
}
