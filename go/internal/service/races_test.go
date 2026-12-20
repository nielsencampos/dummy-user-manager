package service

import (
	"context"
	"errors"
	"fmt"
	"strings"
	"sync"
	"testing"
	"time"
	"uuid"

	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"

	"dummy-user-manager/internal/dbtest"
	"dummy-user-manager/internal/repository"
)

// What happens when two requests touch the same user at once. The races are staged, not left to luck: one
// side runs inside the other, or holds its locks until the other is seen waiting. Each test fails when the
// lock, or the isolation level, that it is about is taken away, on both databases.

func assertInvalidToken(t *testing.T, err error) {
	t.Helper()

	var invalid *InvalidTokenError

	assert.ErrorAs(t, err, &invalid)
}

// Many requests with the same refresh token: one gets a new pair. The others are a reuse, which revokes every
// token of the user, the winner's new one included.
func TestSameRefreshTokenAtOnce(t *testing.T) {
	const racers, rounds = 6, 10

	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		w := newWorld(t, server)
		w.create(t, userEmail, RoleUser)

		for range rounds {
			token := w.login(t, userEmail).RefreshToken

			var (
				group    sync.WaitGroup
				start    = make(chan struct{})
				pairs    [racers]TokenPair
				outcomes [racers]error
			)

			for i := range racers {
				group.Go(func() {
					<-start

					pairs[i], outcomes[i] = w.Refresh(t.Context(), token)
				})
			}

			close(start)
			group.Wait()

			winners := 0

			for i, err := range outcomes {
				if err == nil {
					winners++

					_, err = w.Refresh(t.Context(), pairs[i].RefreshToken)
				}

				assertInvalidToken(t, err)
			}

			require.Equal(t, 1, winners)
			require.Zero(t, w.liveTokens(t))
		}
	})
}

// A reuse that lands in the middle of a rotation (the token consumed, the next one not stored yet) waits for
// it, and then revokes the new token too. Otherwise a copied token would leave a live one behind.
func TestReuseDuringRotation(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		// The token of an earlier rotation waits for nothing but the user's row: its own row is free.
		for _, isOlder := range []bool{false, true} {
			t.Run(fmt.Sprintf("older=%t", isOlder), func(t *testing.T) {
				w := newWorld(t, server)
				w.create(t, userEmail, RoleUser)

				reused := w.login(t, userEmail).RefreshToken
				current := reused

				if isOlder {
					pair, err := w.Refresh(t.Context(), reused)
					require.NoError(t, err)

					current = pair.RefreshToken
				}

				var reuse *attempt

				next, err := w.tokens.RotateRefreshToken(t.Context(), current, func(
					ctx context.Context, tx *repository.Database, userID uuid.UUID,
				) (User, error) {
					reuse = start(func() error {
						_, err := w.Refresh(t.Context(), reused)

						return err
					})

					assert.True(t, reuse.isWaiting())

					return w.allowedUser(ctx, tx, userID)
				})
				require.NoError(t, err)

				assertInvalidToken(t, reuse.end())

				_, err = w.Refresh(t.Context(), next.RefreshToken)
				assertInvalidToken(t, err)
				assert.Zero(t, w.liveTokens(t))
			})
		}
	})
}

// Consuming a token, a logout and deleting them all wait for whoever holds the user's row, even with no token
// locked.
func TestTokensWaitForTheUsersRow(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		w := newWorld(t, server)
		user := w.create(t, userEmail, RoleUser)
		tokens := w.database.RefreshTokens()

		for name, call := range map[string]func(token string) error{
			"consume": func(token string) error {
				_, err := tokens.Consume(t.Context(), hashToken(token), w.clock.now())

				return err
			},
			"logout":     func(token string) error { return w.Logout(t.Context(), token) },
			"delete all": func(string) error { return tokens.DeleteAllForUser(t.Context(), user.ID) },
		} {
			var waiting *attempt

			token := w.login(t, userEmail).RefreshToken

			w.inTransaction(t, func(ctx context.Context, tx *repository.Database) {
				_, err := tx.Users().Lock(ctx, user.ID)
				require.NoError(t, err)

				waiting = start(func() error { return call(token) })
				assert.True(t, waiting.isWaiting(), name)
			})

			assert.NoError(t, waiting.end(), name)
		}
	})
}

// A reuse that waits for a new password finds the copied token gone after it, and leaves the session that came with
// that password alone. With what it read before the wait, it would end that one too.
func TestReuseDuringAPasswordChange(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		w := newWorld(t, server)
		user := w.create(t, userEmail, RoleUser)
		stolen := w.login(t, userEmail).RefreshToken

		_, err := w.Refresh(t.Context(), stolen)
		require.NoError(t, err)

		var (
			reuse *attempt
			later TokenPair
		)

		w.inTransaction(t, func(ctx context.Context, tx *repository.Database) {
			require.NoError(t, tx.RefreshTokens().DeleteAllForUser(ctx, user.ID))

			// The second half of a refresh: the first one, which consumes, already found the token spent.
			reuse = start(func() error {
				return w.tokens.rejectUnusable(t.Context(), hashToken(stolen), w.clock.now())
			})
			assert.True(t, reuse.isWaiting())

			later, err = w.tokens.StartSession(ctx, tx, user)
			require.NoError(t, err)
		})

		assertInvalidToken(t, reuse.end())

		_, err = w.Refresh(t.Context(), later.RefreshToken)
		assert.NoError(t, err)
	})
}

// A reuse, at a refresh or a logout, is decided and its tokens deleted under one lock: a login that comes after the
// decision waits, and its session stays. With the lock let go in between, the reuse would end a session that came
// after it.
//
// The lock's own queue stages it. The user's row is held while the reuse, and then the login, line up for it: the
// reuse decides first, and the login is next. With the lock let go after the decision, the login gets in before the
// deletion, a new request that comes after it in the queue, and that deletion ends the login's session.
func TestLoginWaitsForTheEndOfAReuse(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		for name, reuse := range map[string]func(w *world, stolen string) error{
			// The second half of a refresh, on its own: the first one, which consumes, lets the lock go when it finds
			// the token spent, and a login that waited would get in there, before the decision.
			"refresh": func(w *world, stolen string) error {
				return w.tokens.rejectUnusable(t.Context(), hashToken(stolen), w.clock.now())
			},
			"logout": func(w *world, stolen string) error { return w.Logout(t.Context(), stolen) },
		} {
			t.Run(name, func(t *testing.T) {
				w := newWorld(t, server)
				user := w.create(t, userEmail, RoleUser)
				stolen := w.login(t, userEmail).RefreshToken

				_, err := w.Refresh(t.Context(), stolen)
				require.NoError(t, err)

				var (
					reusing, login *attempt
					later          TokenPair
				)

				w.inTransaction(t, func(ctx context.Context, tx *repository.Database) {
					_, err := tx.Users().Lock(ctx, user.ID)
					require.NoError(t, err)

					reusing = start(func() error { return reuse(w, stolen) })
					assert.True(t, reusing.isWaiting())

					login = start(func() error {
						var err error

						later, err = w.Login(t.Context(), userEmail, goodPassword)

						return err
					})
					assert.True(t, login.isWaiting())
				})

				if err := reusing.end(); name == "refresh" {
					assertInvalidToken(t, err)
				} else {
					require.NoError(t, err)
				}

				require.NoError(t, login.end())
				assert.Equal(t, 1, w.log.Count("Revoked refresh token reused"))

				_, err = w.Refresh(t.Context(), later.RefreshToken)
				require.NoError(t, err)
				w.noDeadlock(t)
			})
		}
	})
}

// A logout that lands in the middle of a rotation of the same token waits for it, and then finds the token exchanged:
// a reuse, which deletes the token that the rotation stored. Without the lock it would delete the old token alone,
// and leave the new one live. A logout that comes first deletes the token, and the rotation that waited for it finds
// nothing to exchange, with no reuse.
func TestLogoutDuringRotation(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		t.Run("rotation first", func(t *testing.T) {
			w := newWorld(t, server)
			w.create(t, userEmail, RoleUser)
			token := w.login(t, userEmail).RefreshToken

			var logout *attempt

			next, err := w.tokens.RotateRefreshToken(t.Context(), token, func(
				ctx context.Context, tx *repository.Database, userID uuid.UUID,
			) (User, error) {
				logout = start(func() error { return w.Logout(t.Context(), token) })
				assert.True(t, logout.isWaiting())

				return w.allowedUser(ctx, tx, userID)
			})
			require.NoError(t, err)
			require.NoError(t, logout.end())

			_, err = w.Refresh(t.Context(), next.RefreshToken)
			assertInvalidToken(t, err)
			assert.Zero(t, w.count(t, "refresh_tokens"))
			assert.Equal(t, 1, w.log.Count("Revoked refresh token reused"))
			w.noDeadlock(t)
		})

		t.Run("logout first", func(t *testing.T) {
			w := newWorld(t, server)
			w.create(t, userEmail, RoleUser)
			token := w.login(t, userEmail).RefreshToken

			var rotation *attempt

			w.inTransaction(t, func(ctx context.Context, tx *repository.Database) {
				require.NoError(t, w.within(tx).Logout(ctx, token))

				rotation = start(func() error {
					_, err := w.Refresh(t.Context(), token)

					return err
				})
				assert.True(t, rotation.isWaiting())
			})

			assertInvalidToken(t, rotation.end())
			assert.Zero(t, w.count(t, "refresh_tokens"))
			assert.Zero(t, w.log.Count("Revoked refresh token reused"))
			w.noDeadlock(t)
		})
	})
}

// A rotation that starts while its user is being blocked waits, and then reads the user as they are now. With
// a snapshot from before the wait, which is MySQL's default, it would see them free to go on.
func TestRotationThatWaitedSeesTheBlock(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		w := newWorld(t, server)
		user := w.create(t, userEmail, RoleUser)
		token := w.login(t, userEmail).RefreshToken

		var rotation *attempt

		w.inTransaction(t, func(ctx context.Context, tx *repository.Database) {
			require.NoError(t, tx.Users().Block(ctx, user.ID))

			rotation = start(func() error {
				_, err := w.Refresh(t.Context(), token)

				return err
			})
			assert.True(t, rotation.isWaiting())
		})

		var blocked *UserBlockedError

		assert.ErrorAs(t, rotation.end(), &blocked)
		assert.Zero(t, w.liveTokens(t), "the old token is gone, and there is no new one")
	})
}

// A login whose user changes between the comparison of the password and the new session gets the answer that a
// new login would get, and leaves no session.
func TestUserChangedDuringTheLogin(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		for name, change := range map[string]struct {
			statement string
			expected  error
		}{
			"password": {"UPDATE users SET password = 'another' WHERE id = ?", ErrInvalidCredentials},
			"deleted":  {"DELETE FROM users WHERE id = ?", ErrInvalidCredentials},
			"blocked":  {"UPDATE users SET is_blocked = TRUE WHERE id = ?", &UserBlockedError{}},
			"inactive": {"UPDATE users SET is_active = FALSE WHERE id = ?", &UserInactiveError{}},
		} {
			t.Run(name, func(t *testing.T) {
				w := newWorld(t, server)
				user := w.create(t, userEmail, RoleUser)

				w.afterCheck(func() {
					_, err := w.database.Execute(t.Context(), change.statement, user.ID)
					assert.NoError(t, err)
				})

				_, err := w.Login(t.Context(), userEmail, goodPassword)

				require.Error(t, err)
				assert.Equal(t, change.expected.Error(), err.Error())
				assert.Zero(t, w.liveTokens(t))
			})
		}
	})
}

// A login that lands while a password change is open (written, not committed) waits for it and is refused.
// Without the lock it would read the old hash, and its session would outlive the change.
func TestLoginDuringAPasswordChange(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		w := newWorld(t, server)
		user := w.create(t, userEmail, RoleUser)

		var login *attempt

		w.inTransaction(t, func(ctx context.Context, tx *repository.Database) {
			_, err := tx.Execute(ctx, "UPDATE users SET password = 'another' WHERE id = ?", user.ID)
			require.NoError(t, err)
			require.NoError(t, tx.RefreshTokens().DeleteAllForUser(ctx, user.ID))

			login = start(func() error {
				_, err := w.Login(t.Context(), userEmail, goodPassword)

				return err
			})
			assert.True(t, login.isWaiting())
		})

		assert.ErrorIs(t, login.end(), ErrInvalidCredentials)
		assert.Zero(t, w.liveTokens(t))
	})
}

// Wrong passwords at the same moment all count, and one request blocks the user.
func TestWrongPasswordsAtOnce(t *testing.T) {
	const guesses = 8

	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		w := newWorld(t, server)
		w.create(t, adminEmail, RoleAdmin)
		user := w.create(t, userEmail, RoleUser)

		// Every guess finds the user still free: the check of the password ends for all of them first.
		var checked sync.WaitGroup

		checked.Add(guesses)

		w.users.hasher.compare = func([]byte, []byte) error {
			checked.Done()
			checked.Wait()

			return errors.New("wrong")
		}

		var group sync.WaitGroup

		for range guesses {
			group.Go(func() {
				_, err := w.Login(t.Context(), userEmail, badPassword)
				assert.ErrorIs(t, err, ErrInvalidCredentials)
			})
		}

		group.Wait()

		stored := w.read(t, user.ID)
		assert.Equal(t, guesses, stored.FailedLoginAttempts)
		assert.True(t, stored.IsBlocked)
		assert.Equal(t, 1, w.log.Count("User blocked after failed login attempts"))
	})
}

// Wrong current passwords at the same moment all count, and one request blocks the user, as at login.
func TestWrongCurrentPasswordsAtOnce(t *testing.T) {
	const guesses = 8

	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		w := newWorld(t, server)
		w.create(t, adminEmail, RoleAdmin)
		user := w.create(t, userEmail, RoleUser)

		// Every guess finds the user still free: the check of the password ends for all of them first.
		var checked sync.WaitGroup

		checked.Add(guesses)

		w.users.hasher.compare = func([]byte, []byte) error {
			checked.Done()
			checked.Wait()

			return errors.New("wrong")
		}

		var group sync.WaitGroup

		for range guesses {
			group.Go(func() {
				err := w.users.ChangePassword(t.Context(), user.ID, badPassword, newPassword)
				assert.ErrorIs(t, err, ErrIncorrectPassword)
			})
		}

		group.Wait()

		stored := w.read(t, user.ID)
		assert.Equal(t, guesses, stored.FailedLoginAttempts)
		assert.True(t, stored.IsBlocked)
		assert.Equal(t, 1, w.log.Count("User blocked after failed login attempts"))
	})
}

// While one request blocks an admin (the admins locked, nothing committed), the one about to block the other
// admin waits, and then finds that this is the last one and leaves them alone.
func TestTwoAdminsAttackedAtOnce(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		w := newWorld(t, server)
		first, second := w.create(t, adminEmail, RoleAdmin), w.create(t, "otto@example.com", RoleAdmin)
		w.change(t, second.ID, "failed_login_attempts = 2") // the next one would block

		var attack *attempt

		w.inTransaction(t, func(ctx context.Context, tx *repository.Database) {
			admins, err := tx.Users().LockActiveAdmins(ctx)
			require.NoError(t, err)
			require.Equal(t, map[uuid.UUID]bool{first.ID: true, second.ID: true}, admins)
			require.NoError(t, tx.Users().Block(ctx, first.ID))

			attack = start(func() error {
				_, err := w.Login(t.Context(), second.Email, badPassword)

				return err
			})
			assert.True(t, attack.isWaiting())
		})

		assert.ErrorIs(t, attack.end(), ErrInvalidCredentials)
		assert.True(t, w.read(t, first.ID).IsBlocked)
		assert.False(t, w.read(t, second.ID).IsBlocked)
		assert.Equal(t, 1, w.log.Count("Last usable admin not blocked"))
	})
}

// The same with nothing staged: many attacks on both at once always leave one admin who can log in.
func TestTwoAdminsUnderManyAttacks(t *testing.T) {
	const rounds = 10

	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		w := newWorld(t, server)
		admins := []User{w.create(t, adminEmail, RoleAdmin), w.create(t, "otto@example.com", RoleAdmin)}

		for range rounds {
			var group sync.WaitGroup

			for i := range 8 {
				group.Go(func() {
					_, err := w.Login(t.Context(), admins[i%2].Email, badPassword)
					assert.ErrorIs(t, err, ErrInvalidCredentials)
				})
			}

			group.Wait()

			blocked := 0

			for _, admin := range admins {
				if w.read(t, admin.ID).IsBlocked {
					blocked++
				}

				w.change(t, admin.ID, "is_blocked = FALSE, failed_login_attempts = 0")
			}

			require.Equal(t, 1, blocked)
		}
	})
}

// Locking the admins does not wait for the login of somebody who is not one. MySQL locks every row it reads,
// so there it must read only the admins, even in a table where nearly everybody is one and reading it whole
// would be cheaper.
func TestAdminsAreLockedWithoutThePlainUsers(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		w := newWorld(t, server)
		user := w.create(t, userEmail, RoleUser)

		for i := range 30 {
			w.create(t, fmt.Sprintf("admin%d@example.com", i), RoleAdmin)
		}

		w.inTransaction(t, func(ctx context.Context, tx *repository.Database) {
			_, err := tx.Users().Lock(ctx, user.ID)
			require.NoError(t, err)

			other := start(func() error {
				return w.database.Run(t.Context(), func(tx *repository.Database) error {
					_, err := tx.Users().LockActiveAdmins(t.Context())

					return err
				})
			})

			assert.True(t, other.endsByItself())
			assert.NoError(t, other.end())
		})
	})
}

// A user who was unblocked, inactivated or blocked between the count and the locks stays as that other request
// left them.
func TestStateChangedAfterTheCount(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		for name, assignment := range map[string]string{
			"unblocked": "failed_login_attempts = 0",
			"inactive":  "is_active = FALSE",
			"blocked":   "is_blocked = TRUE",
		} {
			t.Run(name, func(t *testing.T) {
				w := newWorld(t, server)
				admin, user := w.create(t, adminEmail, RoleAdmin), w.create(t, userEmail, RoleUser)
				w.change(t, user.ID, "failed_login_attempts = 2")

				var guess *attempt

				// Whoever holds the admins stops the guess after its count, right before the block.
				w.inTransaction(t, func(ctx context.Context, tx *repository.Database) {
					_, err := tx.Users().Lock(ctx, admin.ID)
					require.NoError(t, err)

					guess = start(func() error {
						_, err := w.Login(t.Context(), userEmail, badPassword)

						return err
					})
					require.True(t, guess.isWaiting())
					require.Eventually(t, func() bool {
						return w.read(t, user.ID).FailedLoginAttempts == 3
					}, 10*time.Second, 10*time.Millisecond)

					w.change(t, user.ID, assignment)
				})

				assert.ErrorIs(t, guess.end(), ErrInvalidCredentials)

				stored := w.read(t, user.ID)
				assert.Equal(t, name == "blocked", stored.IsBlocked)
				assert.Equal(t, name != "inactive", stored.IsActive)
				assert.Zero(t, w.log.Count("User blocked after"))
			})
		}
	})
}

// A real deadlock in the middle of a login: the database ends the login's transaction, and the whole of it runs
// again. There is one session, one line in the log, and the password is compared once.
func TestLoginSurvivesADeadlock(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		w := newWorld(t, server)
		user, other := w.create(t, userEmail, RoleUser), w.create(t, "caio@example.com", RoleUser)

		compared, sessions := 0, 0
		w.afterCheck(func() { compared++ })

		var (
			rivalHasOther = make(chan struct{})
			loginHasUser  = make(chan struct{})
		)

		rival := start(func() error {
			return w.database.Run(t.Context(), func(tx *repository.Database) error {
				// PostgreSQL gives up whoever looks for a deadlock first, one second after it started to wait. This
				// one waits longer before it looks, so it is the login.
				if server.Name == dbtest.PostgreSQL {
					if _, err := tx.Execute(t.Context(), "SET LOCAL deadlock_timeout = '1min'"); err != nil {
						return err
					}
				}

				// MySQL gives up the transaction that wrote less. This one writes more than the login.
				for i := range 20 {
					if _, err := tx.Users().Create(t.Context(), repository.NewUser{
						Name: "A B", Email: fmt.Sprintf("rival%d@example.com", i), PasswordHash: "x", Role: RoleUser,
					}); err != nil {
						return err
					}
				}

				if _, err := tx.Users().Lock(t.Context(), other.ID); err != nil {
					return err
				}

				close(rivalHasOther)
				<-loginHasUser

				_, err := tx.Users().Lock(t.Context(), user.ID)

				return err
			})
		})

		<-rivalHasOther

		_, err := w.users.Login(t.Context(), userEmail, goodPassword, func(
			ctx context.Context, tx *repository.Database, user User,
		) (TokenPair, error) {
			if sessions++; sessions == 1 {
				close(loginHasUser)
				assert.True(t, rival.isWaiting())

				if _, err := tx.Users().Lock(ctx, other.ID); err != nil {
					return TokenPair{}, err
				}
			}

			return w.tokens.StartSession(ctx, tx, user)
		})

		require.NoError(t, err)
		require.NoError(t, rival.end())
		assert.Equal(t, 2, sessions)
		assert.Equal(t, 1, compared)
		assert.Equal(t, 1, w.liveTokens(t))
		assert.Equal(t, 1, w.log.Count("User logged in"))
		assert.Equal(t, 1, w.log.Count("Deadlock; running the transaction again"))
	})
}

// No connection is held while a password is hashed or compared, or while Pwned Passwords is asked: with nine of
// the ten connections taken, each slow step still finds one free.
func TestSlowStepsHoldNoConnection(t *testing.T) {
	const others = 9

	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		w := newWorld(t, server)
		release := make(chan struct{})

		var taken, ended sync.WaitGroup

		taken.Add(others)

		for range others {
			ended.Go(func() {
				assert.NoError(t, w.database.Run(t.Context(), func(*repository.Database) error {
					taken.Done()
					<-release

					return nil
				}))
			})
		}

		taken.Wait()

		defer ended.Wait()
		defer close(release)

		var steps []string

		ping := func(step string) {
			steps = append(steps, step)
			answered := start(func() error { return w.database.Ping(t.Context()) })

			assert.True(t, answered.endsByItself(), step)
		}

		w.users.rules.BreachCheck = "enforce"
		w.users.breaches = breachCheckerFunc(func(context.Context, string) (bool, error) {
			ping("breach")

			return false, nil
		})

		w.create(t, userEmail, RoleUser)
		w.afterCheck(func() { ping("compare") })
		w.login(t, userEmail)
		w.afterCheck(func() { ping("compare") })

		_, err := w.Login(t.Context(), "nobody@example.com", badPassword)
		require.ErrorIs(t, err, ErrInvalidCredentials)

		user, pending := w.read(t, w.create(t, "caio@example.com", RoleUser).ID), w.createPending(t, "pia@example.com", RoleUser)
		invite := w.invite(t, pending.ID)

		_, err = w.users.UpdateUser(t.Context(), user.ID, UserUpdate{Password: newPassword})
		require.NoError(t, err)
		w.afterCheck(func() { ping("compare") })
		require.NoError(t, w.users.ChangePassword(t.Context(), user.ID, newPassword, goodPassword))
		require.NoError(t, w.invites.Accept(t.Context(), invite, goodPassword))

		assert.Equal(t, "breach compare compare breach breach compare breach breach", strings.Join(steps, " "))
	})
}

type breachCheckerFunc func(ctx context.Context, password string) (bool, error)

func (f breachCheckerFunc) IsBreached(ctx context.Context, password string) (bool, error) {
	return f(ctx, password)
}
