package repository

import (
	"context"
	"database/sql"
	"errors"
	"time"
	"uuid"
)

// ErrInviteNotFound means that no invite has that hash, or that the one that has it cannot be used.
var ErrInviteNotFound = errors.New("invite not found")

// Invite is a row of the user_invites table. The invite itself is stored nowhere.
type Invite struct {
	UserID    uuid.UUID
	ExpiresAt time.Time
}

// InviteRepository has the queries of the user_invites table: at most one invite per user, as a SHA-256 hash.
// One that was used, replaced or canceled is deleted, so it is the same as an unknown one.
//
// Every write happens under the lock of the user's row, taken first.
type InviteRepository struct{ database *Database }

// Get returns an invite by its hash, expired or not, or ErrInviteNotFound.
func (r InviteRepository) Get(ctx context.Context, hash string) (Invite, error) {
	var invite Invite

	err := r.database.QueryRow(
		ctx, []any{id{&invite.UserID}, &invite.ExpiresAt},
		"SELECT user_id, expires_at FROM user_invites WHERE invite_hash = ?", hash,
	)
	if errors.Is(err, sql.ErrNoRows) {
		return Invite{}, ErrInviteNotFound
	}

	return invite, err
}

// Replace stores a user's new invite in place of the one they had, if any.
func (r InviteRepository) Replace(ctx context.Context, userID uuid.UUID, hash string, expiresAt time.Time) error {
	if err := r.Delete(ctx, userID); err != nil {
		return err
	}

	_, err := r.database.Execute(
		ctx, "INSERT INTO user_invites (user_id, invite_hash, expires_at) VALUES (?, ?, ?)", userID, hash, expiresAt,
	)

	return err
}

// Consume deletes an invite only if it is still usable. Otherwise it returns ErrInviteNotFound.
func (r InviteRepository) Consume(ctx context.Context, hash string, now time.Time) error {
	deleted, err := r.database.Execute(
		ctx, "DELETE FROM user_invites WHERE invite_hash = ? AND expires_at > ?", hash, now,
	)

	if err == nil && deleted == 0 {
		return ErrInviteNotFound
	}

	return err
}

// Delete deletes a user's invite, if they have one.
func (r InviteRepository) Delete(ctx context.Context, userID uuid.UUID) error {
	_, err := r.database.Execute(ctx, "DELETE FROM user_invites WHERE user_id = ?", userID)

	return err
}
