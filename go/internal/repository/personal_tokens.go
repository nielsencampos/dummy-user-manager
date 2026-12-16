package repository

import (
	"context"
	"database/sql"
	"errors"
	"time"
	"uuid"
)

//nolint:gosec // the names of the columns, and no credential
const personalTokenColumns = "id, user_id, name, scope, created_at, expires_at, last_used_at, revoked_at"

// ErrPersonalTokenNotFound means that the user has no such token, or that it was already revoked.
var ErrPersonalTokenNotFound = errors.New("personal token not found")

// PersonalToken is a row of the personal_access_tokens table, without the hash. The token itself is stored
// nowhere.
type PersonalToken struct {
	ID         uuid.UUID
	UserID     uuid.UUID
	Name       string
	Scope      string
	CreatedAt  time.Time
	ExpiresAt  time.Time
	LastUsedAt *time.Time // nil while never used
	RevokedAt  *time.Time // nil while not revoked
}

func (t *PersonalToken) destinations() []any {
	return []any{
		id{&t.ID}, id{&t.UserID}, &t.Name, &t.Scope, &t.CreatedAt, &t.ExpiresAt, &t.LastUsedAt, &t.RevokedAt,
	}
}

// PersonalTokenRepository has the queries of the personal_access_tokens table. It only sees SHA-256 hashes, and
// only GetByHash finds a token without its owner.
type PersonalTokenRepository struct{ database *Database }

// Create stores a new token: its owner, name, scope and expiration. The rest is filled in here. Call it under the
// lock of the owner's row.
func (r PersonalTokenRepository) Create(ctx context.Context, token PersonalToken, hash string) (PersonalToken, error) {
	var created PersonalToken

	err := r.database.Run(ctx, func(tx *Database) error {
		tokenID := uuid.NewV4()

		_, err := tx.Execute(
			ctx,
			"INSERT INTO personal_access_tokens (id, user_id, name, token_hash, scope, expires_at) "+
				"VALUES (?, ?, ?, ?, ?, ?)",
			tokenID, token.UserID, token.Name, hash, token.Scope, token.ExpiresAt,
		)
		if err != nil {
			return err
		}

		return tx.QueryRow(
			ctx, created.destinations(),
			"SELECT "+personalTokenColumns+" FROM personal_access_tokens WHERE id = ?", tokenID,
		)
	})

	return created, err
}

// GetByHash returns a token by its hash, usable or not, or ErrPersonalTokenNotFound.
func (r PersonalTokenRepository) GetByHash(ctx context.Context, hash string) (PersonalToken, error) {
	var token PersonalToken

	err := r.database.QueryRow(
		ctx, token.destinations(),
		"SELECT "+personalTokenColumns+" FROM personal_access_tokens WHERE token_hash = ?", hash,
	)
	if errors.Is(err, sql.ErrNoRows) {
		return PersonalToken{}, ErrPersonalTokenNotFound
	}

	return token, err
}

// List returns a user's tokens that were not revoked, oldest first, the expired ones too.
func (r PersonalTokenRepository) List(ctx context.Context, userID uuid.UUID) ([]PersonalToken, error) {
	var tokens []PersonalToken

	err := r.database.Query(ctx, func(rows *sql.Rows) error {
		var token PersonalToken

		err := rows.Scan(token.destinations()...)
		tokens = append(tokens, token)

		return err
	}, "SELECT "+personalTokenColumns+" FROM personal_access_tokens WHERE user_id = ? AND revoked_at IS NULL "+
		"ORDER BY created_at ASC, id ASC", userID)

	return tokens, err
}

// Count counts every stored token of a user. Right after DeleteUnusable, all of them are usable.
func (r PersonalTokenRepository) Count(ctx context.Context, userID uuid.UUID) (int, error) {
	var count int

	err := r.database.QueryRow(
		ctx, []any{&count}, "SELECT COUNT(1) FROM personal_access_tokens WHERE user_id = ?", userID,
	)

	return count, err
}

// DeleteUnusable deletes a user's expired and revoked tokens: nobody can use them again.
func (r PersonalTokenRepository) DeleteUnusable(ctx context.Context, userID uuid.UUID, now time.Time) error {
	_, err := r.database.Execute(
		ctx,
		"DELETE FROM personal_access_tokens WHERE user_id = ? AND (expires_at <= ? OR revoked_at IS NOT NULL)",
		userID, now,
	)

	return err
}

// Revoke revokes one of a user's tokens, or returns ErrPersonalTokenNotFound. A token of somebody else is not
// found either.
func (r PersonalTokenRepository) Revoke(ctx context.Context, userID, tokenID uuid.UUID, now time.Time) error {
	revoked, err := r.database.Execute(
		ctx,
		"UPDATE personal_access_tokens SET revoked_at = ? WHERE id = ? AND user_id = ? AND revoked_at IS NULL",
		now, tokenID, userID,
	)

	if err == nil && revoked == 0 {
		return ErrPersonalTokenNotFound
	}

	return err
}

// RecordUse stores the time of a token's last use, unless one after `stale` is stored already. It writes only the
// token's row: the owner's is neither changed nor locked.
func (r PersonalTokenRepository) RecordUse(ctx context.Context, tokenID uuid.UUID, now, stale time.Time) error {
	_, err := r.database.Execute(
		ctx,
		"UPDATE personal_access_tokens SET last_used_at = ? "+
			"WHERE id = ? AND (last_used_at IS NULL OR last_used_at <= ?)",
		now, tokenID, stale,
	)

	return err
}
