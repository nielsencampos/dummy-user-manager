package service

import (
	"context"
	"errors"
	"strings"
	"testing"
	"uuid"

	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"
	"golang.org/x/crypto/bcrypt"

	"dummy-user-manager/internal/client"
	"dummy-user-manager/internal/config"
	"dummy-user-manager/internal/dbtest"
	"dummy-user-manager/internal/repository"
)

const (
	otherEmail  = "otto@example.com"
	newPassword = "Novo@12345"
)

// removals are the ways in which an admin stops being one who can log in.
func (w *world) removals(ctx context.Context) map[string]func(userID uuid.UUID) error {
	return map[string]func(userID uuid.UUID) error{
		"inactivate": func(userID uuid.UUID) error {
			_, err := w.users.InactivateUser(ctx, userID)

			return err
		},
		"delete": func(userID uuid.UUID) error { return w.users.DeleteUser(ctx, userID) },
		"demote": func(userID uuid.UUID) error {
			_, err := w.users.UpdateUser(ctx, userID, UserUpdate{Role: RoleUser})

			return err
		},
	}
}

// count counts the rows of a table.
func (w *world) count(t *testing.T, table string) int {
	t.Helper()

	var count int

	require.NoError(t, w.database.QueryRow(t.Context(), []any{&count}, "SELECT COUNT(1) FROM "+table))

	return count
}

// The last admin who can log in cannot be removed in any way. One who cannot log in does not count, and can.
func TestLastUsableAdminIsNotRemoved(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		for _, state := range []string{"", "is_blocked = TRUE", "is_active = FALSE", "is_pending = TRUE"} {
			for _, action := range []string{"inactivate", "delete", "demote"} {
				t.Run(action+" "+state, func(t *testing.T) {
					w := newWorld(t, server)
					admin, remove := w.create(t, adminEmail, RoleAdmin), w.removals(t.Context())[action]

					if state != "" {
						other := w.create(t, otherEmail, RoleAdmin)
						w.change(t, other.ID, state)
						require.ErrorIs(t, remove(admin.ID), ErrLastAdmin)
						require.NoError(t, remove(other.ID))
					}

					before := w.read(t, admin.ID)

					require.ErrorIs(t, remove(admin.ID), ErrLastAdmin)
					assert.Equal(t, before, w.read(t, admin.ID), "nothing changed")

					w.create(t, "third@example.com", RoleAdmin)
					assert.NoError(t, remove(admin.ID))
				})
			}
		}
	})
}

func TestUpdateUser(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		w := newWorld(t, server)
		user, admin := w.create(t, userEmail, RoleUser), w.create(t, adminEmail, RoleAdmin)
		before := w.read(t, user.ID)

		// Nothing to change: nothing is written, the date included.
		for _, update := range []UserUpdate{{}, {Role: RoleUser}} {
			_, err := w.users.UpdateUser(t.Context(), user.ID, update)
			require.NoError(t, err)
			assert.Equal(t, before, w.read(t, user.ID))
		}

		_, err := w.users.UpdateUser(t.Context(), admin.ID, UserUpdate{Role: RoleAdmin})
		require.NoError(t, err, "the role they have is no demotion")

		updated, err := w.users.UpdateUser(
			t.Context(), user.ID, UserUpdate{Name: "Bia Lima", Email: "lima@example.com", Role: RoleAdmin, Password: newPassword},
		)
		require.NoError(t, err)
		assert.Equal(t, toUser(w.read(t, user.ID)), updated)
		assert.Equal(t, []string{"Bia Lima", "lima@example.com", RoleAdmin}, []string{updated.Name, updated.Email, updated.Role})
		assert.Equal(t, 1, w.log.Count(`msg="User updated" id=`+user.ID.String()+` fields="[name email role password]"`))

		_, err = w.Login(t.Context(), "lima@example.com", newPassword)
		require.NoError(t, err)

		// A taken email undoes the rest of the update.
		_, err = w.users.UpdateUser(t.Context(), user.ID, UserUpdate{Name: "Bia Reis", Email: adminEmail, Role: RoleUser})
		require.ErrorIs(t, err, repository.ErrEmailAlreadyExists)
		assert.Equal(t, updated.Name, w.read(t, user.ID).Name)
		assert.Equal(t, updated.Role, w.read(t, user.ID).Role)
	})
}

// Whatever ends the access of a user revokes their refresh tokens and cancels their invite, and nothing else does.
// The personal tokens stay: what stops them is the state of the owner.
func TestWhatEndsTheAccess(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		update := func(update UserUpdate) func(w *world, userID uuid.UUID) error {
			return func(w *world, userID uuid.UUID) error {
				_, err := w.users.UpdateUser(t.Context(), userID, update)

				return err
			}
		}

		for name, test := range map[string]struct {
			change func(w *world, userID uuid.UUID) error
			ends   bool
		}{
			"own password": {func(w *world, userID uuid.UUID) error {
				return w.users.ChangePassword(t.Context(), userID, goodPassword, newPassword)
			}, true},
			"password by an admin": {update(UserUpdate{Password: newPassword}), true},
			"inactivation": {func(w *world, userID uuid.UUID) error {
				_, err := w.users.InactivateUser(t.Context(), userID)

				return err
			}, true},
			"name, email and role": {update(UserUpdate{Name: "A B", Email: "c@example.com", Role: RoleAdmin}), false},
			"unblock": {func(w *world, userID uuid.UUID) error {
				_, err := w.users.UnblockUser(t.Context(), userID)

				return err
			}, false},
		} {
			t.Run(name, func(t *testing.T) {
				w := newWorld(t, server)
				user := w.create(t, userEmail, RoleUser)
				w.login(t, userEmail)
				w.personalToken(t, user.ID, ScopeRead)
				w.change(t, user.ID, "is_pending = TRUE") // so that they may have an invite too
				w.invite(t, user.ID)
				w.change(t, user.ID, "updated_at = '2026-01-01 12:00:00'")

				require.NoError(t, test.change(w, user.ID))

				left := 1
				if test.ends {
					left = 0
				}

				assert.Equal(t, left, w.liveTokens(t))
				assert.Equal(t, left, w.count(t, "user_invites"))
				assert.Equal(t, 1, w.count(t, "personal_access_tokens WHERE revoked_at IS NULL"))
				assert.NotEqual(t, 1, w.read(t, user.ID).UpdatedAt.YearDay(), "the date moved")
			})
		}
	})
}

func TestDeleteTakesEverythingAlong(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		w := newWorld(t, server)
		user := w.create(t, userEmail, RoleUser)
		w.login(t, userEmail)
		w.personalToken(t, user.ID, ScopeRead)
		w.change(t, user.ID, "is_pending = TRUE")
		w.invite(t, user.ID)

		require.NoError(t, w.users.DeleteUser(t.Context(), user.ID))

		for _, table := range []string{"users", "refresh_tokens", "personal_access_tokens", "user_invites"} {
			assert.Zero(t, w.count(t, table), table)
		}

		assert.ErrorIs(t, w.users.DeleteUser(t.Context(), user.ID), repository.ErrUserNotFound)
	})
}

// A wrong current password sends nothing to Pwned Passwords and counts as a wrong login, nothing else: one over
// the limit of bcrypt too. At MAX_LOGIN_ATTEMPTS it blocks the user, and still gets the same answer.
func TestWrongCurrentPassword(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		w := newWorld(t, server)
		w.create(t, adminEmail, RoleAdmin)
		user := w.create(t, userEmail, RoleUser)
		before := w.read(t, user.ID)
		w.beforeHash(func() { assert.Fail(t, "the breach check ran") })

		// The right password and more than 72 bytes is wrong too.
		for _, current := range []string{badPassword, goodPassword + strings.Repeat("x", 72)} {
			err := w.users.ChangePassword(t.Context(), user.ID, config.Secret(current), newPassword)
			require.ErrorIs(t, err, ErrIncorrectPassword)
		}

		stored := w.read(t, user.ID)
		assert.Equal(t, 2, stored.FailedLoginAttempts)
		assert.False(t, stored.IsBlocked)
		assert.Equal(t, before.UpdatedAt, stored.UpdatedAt, "a wrong password only counts")
		assert.Equal(t, before.PasswordHash, stored.PasswordHash)

		err := w.users.ChangePassword(t.Context(), user.ID, badPassword, newPassword)
		require.ErrorIs(t, err, ErrIncorrectPassword, "the attempt that blocks gets the same answer")
		assert.True(t, w.read(t, user.ID).IsBlocked)
		assert.Equal(t, 1, w.log.Count(`level=WARN msg="User blocked after failed login attempts" attempts=3`))

		var blocked *UserBlockedError

		_, err = w.Login(t.Context(), userEmail, goodPassword)
		require.ErrorAs(t, err, &blocked)
	})
}

// Wrong passwords at login and as the current one add up, and a change that succeeds resets the count.
func TestPasswordChangeSharesTheCount(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		w := newWorld(t, server)
		w.create(t, adminEmail, RoleAdmin)
		user := w.create(t, userEmail, RoleUser)

		_, err := w.Login(t.Context(), userEmail, badPassword)
		require.ErrorIs(t, err, ErrInvalidCredentials)
		require.ErrorIs(t, w.users.ChangePassword(t.Context(), user.ID, badPassword, newPassword), ErrIncorrectPassword)
		assert.Equal(t, 2, w.read(t, user.ID).FailedLoginAttempts)

		require.NoError(t, w.users.ChangePassword(t.Context(), user.ID, goodPassword, newPassword))
		assert.Zero(t, w.read(t, user.ID).FailedLoginAttempts)
	})
}

// The last usable admin is counted but never blocked by wrong current passwords, as at login; a user who lost
// access after their token was checked is left as they are.
func TestWrongCurrentPasswordOfWhoIsNotBlocked(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		w := newWorld(t, server)
		admin, user := w.create(t, adminEmail, RoleAdmin), w.create(t, userEmail, RoleUser)

		for range 4 {
			require.ErrorIs(t, w.users.ChangePassword(t.Context(), admin.ID, badPassword, newPassword), ErrIncorrectPassword)
		}

		stored := w.read(t, admin.ID)
		assert.Equal(t, 4, stored.FailedLoginAttempts)
		assert.False(t, stored.IsBlocked)
		assert.Equal(t, 2, w.log.Count(`level=WARN msg="Last usable admin not blocked after failed login attempts"`))

		for _, state := range []string{"is_blocked = TRUE", "is_active = FALSE"} {
			w.change(t, user.ID, "is_blocked = FALSE, is_active = TRUE")
			w.change(t, user.ID, state)

			require.ErrorIs(t, w.users.ChangePassword(t.Context(), user.ID, badPassword, newPassword), ErrIncorrectPassword)
			assert.Zero(t, w.read(t, user.ID).FailedLoginAttempts, state)
		}
	})
}

// A breached password is refused wherever one is set, and nothing is written.
func TestBreachedPasswordIsRefusedEverywhere(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		w := newWorld(t, server)
		user := w.create(t, userEmail, RoleUser)
		pending := w.createPending(t, "pia@example.com", RoleUser)
		invite := w.invite(t, pending.ID)
		before := w.read(t, user.ID)

		w.users.rules.BreachCheck = "enforce"
		w.users.breaches = breachCheckerFunc(func(context.Context, string) (bool, error) { return true, nil })

		_, createErr := w.users.CreateUser(t.Context(), UserCreate{Name: "A B", Email: "a@example.com", Password: newPassword, Role: RoleUser})
		_, updateErr := w.users.UpdateUser(t.Context(), user.ID, UserUpdate{Name: "A B", Password: newPassword})

		for _, err := range []error{
			createErr, updateErr, w.users.ChangePassword(t.Context(), user.ID, goodPassword, newPassword),
			w.invites.Accept(t.Context(), invite, newPassword),
		} {
			require.ErrorIs(t, err, ErrBreachedPassword)
		}

		assert.Equal(t, before, w.read(t, user.ID))
		assert.Equal(t, 2, w.count(t, "users"))

		// A pending user has no password to check, and the invite was not spent.
		w.createPending(t, "eva@example.com", RoleUser)

		w.users.breaches = breachCheckerFunc(func(context.Context, string) (bool, error) {
			return false, &client.UnavailableError{Reason: "timeout"}
		})
		assert.NoError(t, w.invites.Accept(t.Context(), invite, newPassword), "no answer lets it through")
	})
}

// A pending user has a real hash, at the cost of any other, of a secret of their own.
func TestPendingUser(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		w := newWorld(t, server)
		one, other := w.createPending(t, "pia@example.com", RoleUser), w.createPending(t, otherEmail, RoleUser)

		assert.True(t, one.IsPending)

		hashes := []string{w.read(t, one.ID).PasswordHash, w.read(t, other.ID).PasswordHash}
		assert.NotEqual(t, hashes[0], hashes[1])

		for _, hash := range hashes {
			cost, err := bcrypt.Cost([]byte(hash))
			require.NoError(t, err)
			assert.Equal(t, bcrypt.MinCost, cost)
		}

		// A new password by an admin ends the state. Anything else does not.
		updated, err := w.users.UpdateUser(t.Context(), one.ID, UserUpdate{Name: "Pia Lima"})
		require.NoError(t, err)
		assert.True(t, updated.IsPending)

		updated, err = w.users.UpdateUser(t.Context(), one.ID, UserUpdate{Password: goodPassword})
		require.NoError(t, err)
		assert.False(t, updated.IsPending)
		w.login(t, one.Email)
	})
}

// When the database fails, no change answers as if it were about the user, and nothing is left halfway.
func TestDatabaseFailureInAChange(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		w := newWorld(t, server)
		w.create(t, adminEmail, RoleAdmin)
		user := w.create(t, userEmail, RoleUser)
		pending := w.createPending(t, "pia@example.com", RoleUser)
		invite, token := w.invite(t, pending.ID), w.personalToken(t, user.ID, ScopeRead)

		ctx, cancel := context.WithCancel(t.Context())
		cancel()

		_, _, listErr := w.users.ListUsers(ctx, repository.UserFilter{Limit: 1})
		_, getErr := w.users.GetUser(ctx, user.ID)
		_, updateErr := w.users.UpdateUser(ctx, user.ID, UserUpdate{Name: "A B"})
		_, inactivateErr := w.users.InactivateUser(ctx, user.ID)
		_, reactivateErr := w.users.ReactivateUser(ctx, user.ID)
		_, _, inviteErr := w.invites.Create(ctx, pending.ID)
		_, _, tokenErr := w.personalTokens.Create(ctx, user.ID, PersonalTokenCreate{Name: "CI", Scope: ScopeRead, Days: 1})
		_, tokensErr := w.personalTokens.List(ctx, user.ID)
		_, authErr := w.Authenticate(ctx, token)

		failures := []error{
			listErr, getErr, updateErr, inactivateErr, reactivateErr, inviteErr, tokenErr, tokensErr, authErr,
			w.users.DeleteUser(ctx, user.ID), w.users.ChangePassword(ctx, user.ID, goodPassword, newPassword),
			w.invites.Accept(ctx, invite, newPassword), w.personalTokens.Revoke(ctx, user.ID, user.ID),
		}

		// The same once the slow work is done.
		lateCtx, late := context.WithCancel(t.Context())
		w.beforeHash(late)

		failures = append(failures, w.invites.Accept(lateCtx, invite, newPassword))

		for i, err := range failures {
			var failure *repository.Error

			require.ErrorAs(t, err, &failure, i)
			assert.False(t, isRefusal(err) || errors.Is(err, ErrIncorrectPassword) || errors.Is(err, ErrLastAdmin))
		}

		assert.NoError(t, w.invites.Accept(t.Context(), invite, newPassword), "the invite was not spent")
	})
}
