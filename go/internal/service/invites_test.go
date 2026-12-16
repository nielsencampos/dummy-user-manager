package service

import (
	"strings"
	"testing"
	"time"
	"uuid"

	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"

	"dummy-user-manager/internal/config"
	"dummy-user-manager/internal/dbtest"
	"dummy-user-manager/internal/repository"
)

func assertInvalidInvite(t *testing.T, err error) {
	t.Helper()

	var invalid *InvalidInviteError

	assert.ErrorAs(t, err, &invalid)
}

// An invite sets the password once, until 24 hours later. Only its hash is stored.
func TestInvite(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		w := newWorld(t, server)
		user := w.createPending(t, userEmail, RoleUser)

		invite, expiresAt, err := w.invites.Create(t.Context(), user.ID)
		require.NoError(t, err)
		assert.Regexp(t, `^dum_inv_[A-Za-z0-9_-]{43}$`, invite.Reveal())
		assert.Equal(t, w.clock.now().Add(24*time.Hour), expiresAt)

		_, err = w.database.Invites().Get(t.Context(), invite.Reveal())
		require.ErrorIs(t, err, repository.ErrInviteNotFound)

		w.clock.current = expiresAt.Add(-time.Second)

		require.NoError(t, w.invites.Accept(t.Context(), invite, goodPassword))
		assert.False(t, w.read(t, user.ID).IsPending)
		assertInvalidInvite(t, w.invites.Accept(t.Context(), invite, newPassword))
		w.login(t, userEmail)
	})
}

// Every invite that does not work gets the same answer, and leaves the user as they were.
func TestUnusableInvite(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		for reason, breakIt := range map[string]func(t *testing.T, w *world, userID uuid.UUID) config.Secret{
			"unknown invite": func(*testing.T, *world, uuid.UUID) config.Secret {
				return config.Secret(invitePrefix + strings.Repeat("x", 43))
			},
			"expired invite": func(t *testing.T, w *world, userID uuid.UUID) config.Secret {
				invite := w.invite(t, userID)
				w.clock.advance(1)

				return invite
			},
			"blocked user": func(t *testing.T, w *world, userID uuid.UUID) config.Secret {
				invite := w.invite(t, userID)
				w.change(t, userID, "is_blocked = TRUE")

				return invite
			},
			"inactive user": func(t *testing.T, w *world, userID uuid.UUID) config.Secret {
				invite := w.invite(t, userID)
				w.change(t, userID, "is_active = FALSE")

				return invite
			},
		} {
			t.Run(reason, func(t *testing.T) {
				w := newWorld(t, server)
				user := w.createPending(t, userEmail, RoleUser)
				invite := breakIt(t, w, user.ID)
				before := w.read(t, user.ID)

				err := w.invites.Accept(t.Context(), invite, newPassword)

				var invalid *InvalidInviteError

				require.ErrorAs(t, err, &invalid)
				assert.Equal(t, reason, invalid.Reason)
				assert.Equal(t, "Invalid or expired invite.", err.Error())
				assert.Equal(t, before, w.read(t, user.ID))

				// A state that an admin lifts did not spend the invite.
				if strings.HasSuffix(reason, "user") {
					_, err = w.users.UnblockUser(t.Context(), user.ID)
					require.NoError(t, err)
					assert.NoError(t, w.invites.Accept(t.Context(), invite, newPassword))
				}
			})
		}
	})
}

// A new invite replaces the one before it. Only a pending user who could accept one gets it.
func TestWhoGetsAnInvite(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		w := newWorld(t, server)
		user := w.createPending(t, userEmail, RoleUser)
		first, second := w.invite(t, user.ID), w.invite(t, user.ID)

		assertInvalidInvite(t, w.invites.Accept(t.Context(), first, newPassword))

		var (
			blocked  *UserBlockedError
			inactive *UserInactiveError
		)

		w.change(t, user.ID, "is_blocked = TRUE")
		_, _, err := w.invites.Create(t.Context(), user.ID)
		require.ErrorAs(t, err, &blocked)

		w.change(t, user.ID, "is_blocked = FALSE, is_active = FALSE")
		_, _, err = w.invites.Create(t.Context(), user.ID)
		require.ErrorAs(t, err, &inactive)

		w.change(t, user.ID, "is_active = TRUE")
		require.NoError(t, w.invites.Accept(t.Context(), second, newPassword), "none of those took the invite")

		_, _, err = w.invites.Create(t.Context(), user.ID)
		require.ErrorIs(t, err, ErrUserNotPending)

		_, _, err = w.invites.Create(t.Context(), uuid.NewV4())
		assert.ErrorIs(t, err, repository.ErrUserNotFound)
	})
}

// An inactivation cancels the invite, which does not come back with the user.
func TestInviteAfterAnInactivation(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		w := newWorld(t, server)
		user := w.createPending(t, userEmail, RoleUser)
		invite := w.invite(t, user.ID)

		_, err := w.users.InactivateUser(t.Context(), user.ID)
		require.NoError(t, err)

		restored, err := w.users.ReactivateUser(t.Context(), user.ID)
		require.NoError(t, err)
		assert.True(t, restored.IsPending)

		assertInvalidInvite(t, w.invites.Accept(t.Context(), invite, newPassword))
		assert.NoError(t, w.invites.Accept(t.Context(), w.invite(t, user.ID), newPassword))
	})
}
