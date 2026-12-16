package service

import (
	"context"
	"strings"
	"testing"
	"time"

	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"

	"dummy-user-manager/internal/dbtest"
	"dummy-user-manager/internal/repository"
)

func TestPersonalTokenActsAsItsOwner(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		w := newWorld(t, server)
		user := w.create(t, userEmail, RoleUser)
		token := w.personalToken(t, user.ID, ScopeReadWrite)

		assert.Regexp(t, `^dum_pat_[A-Za-z0-9_-]{43}$`, token)

		_, err := w.database.PersonalTokens().GetByHash(t.Context(), token)
		require.ErrorIs(t, err, repository.ErrPersonalTokenNotFound, "only the hash is stored")

		identity, err := w.Authenticate(t.Context(), token)
		require.NoError(t, err)
		assert.Equal(t, user.ID, identity.User.ID)
		assert.Equal(t, ScopeReadWrite, identity.Scope)

		// The owner is read on every use: what they lose, the token loses.
		for state, expected := range map[string]error{
			"is_blocked = TRUE, is_active = FALSE": &UserBlockedError{},
			"is_active = FALSE":                    &UserInactiveError{},
		} {
			w.change(t, user.ID, "is_blocked = FALSE, is_active = TRUE")
			w.change(t, user.ID, state)

			_, err = w.Authenticate(t.Context(), token)
			require.Error(t, err)
			assert.Equal(t, expected.Error(), err.Error())
		}

		_, err = w.users.ReactivateUser(t.Context(), user.ID)
		require.NoError(t, err)
		_, err = w.Authenticate(t.Context(), token)
		assert.NoError(t, err, "it works again")
	})
}

func TestUnusablePersonalToken(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		w := newWorld(t, server)
		user, other := w.create(t, userEmail, RoleUser), w.create(t, otherEmail, RoleUser)
		token := w.personalToken(t, user.ID, ScopeRead)

		stored, err := w.personalTokens.List(t.Context(), user.ID)
		require.NoError(t, err)
		require.Len(t, stored, 1)
		assert.Equal(t, w.clock.now().AddDate(0, 0, 90), stored[0].ExpiresAt.UTC())

		reason := func(token string) string {
			_, err := w.Authenticate(t.Context(), token)

			var invalid *InvalidTokenError

			require.ErrorAs(t, err, &invalid)

			return invalid.Reason
		}

		assert.Equal(t, "unknown personal token", reason(PersonalTokenPrefix+strings.Repeat("a", 43)))
		assert.Equal(t, "unknown personal token", reason(token+"a"))

		w.clock.advance(90) // it lasts until this moment, and not at it
		assert.Equal(t, "expired personal token", reason(token))

		w.clock.advance(-1)

		// Only the owner revokes it, and once.
		require.ErrorIs(t, w.personalTokens.Revoke(t.Context(), other.ID, stored[0].ID), repository.ErrPersonalTokenNotFound)
		require.NoError(t, w.personalTokens.Revoke(t.Context(), user.ID, stored[0].ID))
		require.ErrorIs(t, w.personalTokens.Revoke(t.Context(), user.ID, stored[0].ID), repository.ErrPersonalTokenNotFound)
		assert.Equal(t, "revoked personal token", reason(token))

		stored, err = w.personalTokens.List(t.Context(), user.ID)
		require.NoError(t, err)
		assert.Empty(t, stored)
	})
}

// Expired and revoked tokens do not count for the limit, and the next creation deletes them. Those of another user
// are neither counted nor deleted.
func TestLimitOfPersonalTokens(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		w := newWorld(t, server)
		user, other := w.create(t, userEmail, RoleUser), w.create(t, otherEmail, RoleUser)
		w.personalToken(t, other.ID, ScopeRead)

		for range maxPersonalTokens {
			w.personalToken(t, user.ID, ScopeRead)
		}

		refused := func() {
			_, _, err := w.personalTokens.Create(t.Context(), user.ID, PersonalTokenCreate{Name: "CI", Scope: ScopeRead, Days: 1})
			require.ErrorIs(t, err, ErrPersonalTokenLimit)
			assert.Equal(t, "You already have 20 personal tokens. Revoke one first.", err.Error())
		}

		refused()

		stored, err := w.personalTokens.List(t.Context(), user.ID)
		require.NoError(t, err)
		require.NoError(t, w.personalTokens.Revoke(t.Context(), user.ID, stored[0].ID))
		w.personalToken(t, user.ID, ScopeRead)
		refused()

		w.clock.advance(90)
		w.personalToken(t, user.ID, ScopeRead)
		assert.Equal(t, 2, w.count(t, "personal_access_tokens"))
	})
}

// The first use is stored, the ones within 5 minutes of it are not, and the next one is. A refused use is no use.
func TestLastUseIsWrittenNowAndThen(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		w := newWorld(t, server)
		user := w.create(t, userEmail, RoleUser)
		token := w.personalToken(t, user.ID, ScopeRead)

		lastUse := func() *time.Time {
			stored, err := w.personalTokens.List(t.Context(), user.ID)
			require.NoError(t, err)

			return stored[0].LastUsedAt
		}

		w.change(t, user.ID, "is_blocked = TRUE")
		_, err := w.Authenticate(t.Context(), token)
		require.Error(t, err)
		assert.Nil(t, lastUse())

		w.change(t, user.ID, "is_blocked = FALSE")

		first := w.clock.now()

		for _, step := range []struct {
			wait   time.Duration
			stored time.Time
		}{
			{0, first},
			{4*time.Minute + 59*time.Second, first},
			{time.Second, first.Add(5 * time.Minute)},
		} {
			w.clock.current = w.clock.current.Add(step.wait)

			_, err := w.Authenticate(t.Context(), token)
			require.NoError(t, err)
			assert.Equal(t, step.stored, lastUse().UTC())
		}

		// One that read the token before another request stored its use writes nothing over it.
		stored, err := w.personalTokens.List(t.Context(), user.ID)
		require.NoError(t, err)

		before := *stored[0].LastUsedAt
		stored[0].LastUsedAt = nil
		w.clock.current = w.clock.current.Add(time.Second)

		require.NoError(t, w.personalTokens.recordUse(t.Context(), stored[0]))
		assert.Equal(t, before, *lastUse())
	})
}

// A request with a personal token needs no lock on its owner's row, the write of the last use included: it goes
// through while another transaction holds that row.
func TestUseDoesNotWaitForTheOwner(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		w := newWorld(t, server)
		user := w.create(t, userEmail, RoleUser)
		token := w.personalToken(t, user.ID, ScopeRead)

		var use *attempt

		w.inTransaction(t, func(ctx context.Context, tx *repository.Database) {
			_, err := tx.Execute(ctx, "UPDATE users SET name = 'A B' WHERE id = ?", user.ID)
			require.NoError(t, err)

			use = start(func() error {
				_, err := w.Authenticate(t.Context(), token)

				return err
			})

			assert.True(t, use.endsByItself())
		})

		require.NoError(t, use.end())
		assert.Equal(t, 1, w.count(t, "personal_access_tokens WHERE last_used_at IS NOT NULL"))
	})
}

func TestPersonalTokenOfADeletedUser(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		w := newWorld(t, server)
		user := w.create(t, userEmail, RoleUser)
		require.NoError(t, w.users.DeleteUser(t.Context(), user.ID))

		_, _, err := w.personalTokens.Create(t.Context(), user.ID, PersonalTokenCreate{Name: "CI", Scope: ScopeRead, Days: 1})
		assert.ErrorIs(t, err, repository.ErrUserNotFound)
	})
}
