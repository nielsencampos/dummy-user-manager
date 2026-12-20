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
	RevokedAt *time.Time // when a refresh exchanged it; nil while that did not happen
}

// RefreshTokenRepository has the queries of the refresh_tokens table. It only sees SHA-256 hashes.
//
// A token that a refresh exchanged is marked as revoked and stays, so that a second use of it is recognized. A
// token that ends in any other way (a logout, a new password, an inactivation, a refresh by a user who may not log
// in) is deleted: presented later, it is unknown.
//
// Whatever must not mix with a rotation of the same user's tokens first locks that user's row. The lock
// lasts until the transaction ends, so a rotation that consumes a token and stores the next one is never
// split by another request that deletes them all.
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

// GetLocked locks the row of a token's owner until the transaction ends, and returns the token as it is after
// that: whoever held the lock may have consumed or deleted it. Call it inside Run.
func (r RefreshTokenRepository) GetLocked(ctx context.Context, hash string) (RefreshToken, error) {
	token, err := r.Get(ctx, hash)
	if err != nil {
		return RefreshToken{}, err
	}

	if err := r.lockUser(ctx, token.UserID); err != nil {
		return RefreshToken{}, err
	}

	return r.Get(ctx, hash)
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

// Delete deletes one token, whatever its state. Call it under the lock of its owner's row, which Consume takes.
func (r RefreshTokenRepository) Delete(ctx context.Context, hash string) error {
	_, err := r.database.Execute(ctx, "DELETE FROM refresh_tokens WHERE token_hash = ?", hash)

	return err
}

// DeleteUnused deletes one token, unless a refresh already exchanged it: that one stays, or its next use would
// go unnoticed. One that is unknown is left alone.
//
// The owner's row is locked first, so a rotation in progress ends before this looks.
func (r RefreshTokenRepository) DeleteUnused(ctx context.Context, hash string) error {
	return r.database.Run(ctx, func(tx *Database) error {
		_, err := tx.RefreshTokens().GetLocked(ctx, hash)
		if errors.Is(err, ErrRefreshTokenNotFound) {
			return nil
		}

		if err != nil {
			return err
		}

		_, err = tx.Execute(ctx, "DELETE FROM refresh_tokens WHERE token_hash = ? AND revoked_at IS NULL", hash)

		return err
	})
}

// DeleteAllForUser deletes every token of a user, the exchanged ones included: none of them can do anything to
// the sessions that come later. It locks the user's row first, so a rotation in progress ends, and the token it
// stored is deleted too.
func (r RefreshTokenRepository) DeleteAllForUser(ctx context.Context, userID uuid.UUID) error {
	return r.database.Run(ctx, func(tx *Database) error {
		if err := tx.RefreshTokens().lockUser(ctx, userID); err != nil {
			return err
		}

		_, err := tx.Execute(ctx, "DELETE FROM refresh_tokens WHERE user_id = ?", userID)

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
