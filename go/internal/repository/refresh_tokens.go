package repository

import (
	"context"
	"database/sql"
	"errors"
	"time"
	"uuid"
)

// ErrRefreshTokenNotFound means that no refresh token has that hash, or that the one that has it cannot
// be used.
var ErrRefreshTokenNotFound = errors.New("refresh token not found")

// RefreshToken is a row of the refresh_tokens table. The token itself is stored nowhere.
type RefreshToken struct {
	UserID    uuid.UUID
	ExpiresAt time.Time
	RevokedAt *time.Time // nil while not revoked
}

// RefreshTokenRepository has the queries of the refresh_tokens table. It only sees SHA-256 hashes.
//
// Whatever must not mix with a rotation of the same user's tokens first locks that user's row. The lock
// lasts until the transaction ends, so a rotation that consumes a token and stores the next one is never
// split by another request that revokes them all.
type RefreshTokenRepository struct{ database *Database }

// lockUser locks a user's row until the transaction ends. A user who is gone has no tokens left.
func (r RefreshTokenRepository) lockUser(ctx context.Context, userID uuid.UUID) error {
	_, err := r.database.Users().Lock(ctx, userID)
	if errors.Is(err, ErrUserNotFound) {
		return nil
	}

	return err
}

// Create stores a new token. Call it under the lock of the user's row.
func (r RefreshTokenRepository) Create(ctx context.Context, hash string, userID uuid.UUID, expiresAt time.Time) error {
	_, err := r.database.Execute(
		ctx,
		"INSERT INTO refresh_tokens (token_hash, user_id, expires_at) VALUES (?, ?, ?)", hash, userID, expiresAt,
	)

	return err
}

// Get returns a token by its hash, usable or not, or ErrRefreshTokenNotFound.
func (r RefreshTokenRepository) Get(ctx context.Context, hash string) (RefreshToken, error) {
	var token RefreshToken

	err := r.database.QueryRow(
		ctx,
		[]any{id{&token.UserID}, &token.ExpiresAt, &token.RevokedAt},
		"SELECT user_id, expires_at, revoked_at FROM refresh_tokens WHERE token_hash = ?", hash,
	)
	if errors.Is(err, sql.ErrNoRows) {
		return RefreshToken{}, ErrRefreshTokenNotFound
	}

	return token, err
}

// Consume revokes a token only if it is still usable, and returns its user. Otherwise it returns
// ErrRefreshTokenNotFound.
//
// The owner's row is locked first, and then the UPDATE has the condition. So of two requests with the same
// token only one gets the user: the other waits for the lock and finds the token revoked. Call it inside
// Run and store the next token in the same transaction, so that the lock covers the whole rotation.
func (r RefreshTokenRepository) Consume(ctx context.Context, hash string, now time.Time) (uuid.UUID, error) {
	var owner uuid.UUID

	err := r.database.Run(ctx, func(tx *Database) error {
		tokens := tx.RefreshTokens()

		token, err := tokens.Get(ctx, hash)
		if err != nil {
			return err
		}

		if err := tokens.lockUser(ctx, token.UserID); err != nil {
			return err
		}

		revoked, err := tx.Execute(
			ctx,
			"UPDATE refresh_tokens SET revoked_at = ? WHERE token_hash = ? AND revoked_at IS NULL AND expires_at > ?",
			now, hash, now,
		)
		if err == nil && revoked == 0 {
			return ErrRefreshTokenNotFound
		}

		owner = token.UserID

		return err
	})

	return owner, err
}

// Revoke revokes one token. One that is unknown or already revoked is left alone.
func (r RefreshTokenRepository) Revoke(ctx context.Context, hash string, now time.Time) error {
	_, err := r.database.Execute(
		ctx,
		"UPDATE refresh_tokens SET revoked_at = ? WHERE token_hash = ? AND revoked_at IS NULL", now, hash,
	)

	return err
}

// RevokeAllForUser revokes every token of a user. It locks the user's row first, so a rotation in progress
// ends, and the token it stored is revoked too.
func (r RefreshTokenRepository) RevokeAllForUser(ctx context.Context, userID uuid.UUID, now time.Time) error {
	return r.database.Run(ctx, func(tx *Database) error {
		if err := tx.RefreshTokens().lockUser(ctx, userID); err != nil {
			return err
		}

		_, err := tx.Execute(
			ctx,
			"UPDATE refresh_tokens SET revoked_at = ? WHERE user_id = ? AND revoked_at IS NULL", now, userID,
		)

		return err
	})
}

// DeleteExpired deletes a user's expired tokens, revoked or not: nobody can use them again.
func (r RefreshTokenRepository) DeleteExpired(ctx context.Context, userID uuid.UUID, now time.Time) error {
	_, err := r.database.Execute(
		ctx, "DELETE FROM refresh_tokens WHERE user_id = ? AND expires_at <= ?", userID, now,
	)

	return err
}
