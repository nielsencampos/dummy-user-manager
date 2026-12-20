package service

import (
	"context"
	"errors"
	"fmt"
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

// The races of what is done with a user: the last admin, the passwords, the invites and the personal tokens. As in
// races_test.go, each is staged, and fails when the lock that it is about is taken away, on both databases.

// within is the same services inside a transaction that the test keeps open.
func (w *world) within(tx *repository.Database) *world {
	users := *w.users
	users.database = tx

	personalTokens := NewPersonalTokenService(tx, w.clock.now, w.log.Logger)

	return &world{
		AuthService: NewAuthService(tx, &users, NewTokenService(tx, testAuth(), w.clock.now, w.log.Logger), personalTokens, w.log.Logger),
		invites:     NewInviteService(tx, &users, w.clock.now, w.log.Logger),
		clock:       w.clock,
		log:         w.log,
	}
}

// onCall gives the time of the clock, and runs something right before the call of that number. The services read the
// clock inside their transactions, once the user's row is locked.
func (w *world) onCall(number int, work func()) func() time.Time {
	calls := 0

	return func() time.Time {
		if calls++; calls == number {
			work()
		}

		return w.clock.now()
	}
}

// noDeadlock tells that two requests waited for each other in order. Without one of the locks they may still end
// well, but only because the database undid one of them.
func (w *world) noDeadlock(t *testing.T) {
	t.Helper()

	assert.Zero(t, w.log.Count("Deadlock; running the transaction again"))
}

// While one request removes an admin, or blocks them after wrong passwords (the admins locked, nothing committed),
// the removal of the other admin waits, and then finds that this is the last one.
func TestTwoAdminsRemovedAtOnce(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		for first, second := range map[string]string{
			"inactivate": "delete", "delete": "demote", "demote": "inactivate", "block": "inactivate",
		} {
			t.Run(first+" and "+second, func(t *testing.T) {
				w := newWorld(t, server)
				one, other := w.create(t, adminEmail, RoleAdmin), w.create(t, otherEmail, RoleAdmin)

				var removal *attempt

				w.inTransaction(t, func(ctx context.Context, tx *repository.Database) {
					if first == "block" {
						_, err := tx.Users().LockActiveAdmins(ctx)
						require.NoError(t, err)
						require.NoError(t, tx.Users().Block(ctx, one.ID))
					} else {
						require.NoError(t, w.within(tx).removals(ctx)[first](one.ID))
					}

					removal = start(func() error { return w.removals(t.Context())[second](other.ID) })
					assert.True(t, removal.isWaiting())
				})

				assert.ErrorIs(t, removal.end(), ErrLastAdmin)
				assert.Equal(t, RoleAdmin, w.read(t, other.ID).Role)
				assert.True(t, w.read(t, other.ID).IsActive)
				w.noDeadlock(t)
			})
		}
	})
}

// A plain user who becomes the only admin while their removal waits for the locks is protected: what counts is who
// they are under the lock, not who they were when the request came.
func TestTheUserIsReadAfterTheLock(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		for _, action := range []string{"inactivate", "delete", "demote"} {
			t.Run(action, func(t *testing.T) {
				w := newWorld(t, server)
				admin, user := w.create(t, adminEmail, RoleAdmin), w.create(t, userEmail, RoleUser)

				var removal *attempt

				w.inTransaction(t, func(ctx context.Context, tx *repository.Database) {
					_, err := tx.Users().LockActiveAdmins(ctx)
					require.NoError(t, err)

					removal = start(func() error { return w.removals(t.Context())[action](user.ID) })
					assert.True(t, removal.isWaiting())

					_, err = tx.Users().Update(ctx, user.ID, repository.UserChanges{Role: RoleAdmin})
					require.NoError(t, err)
					_, err = tx.Users().Inactivate(ctx, admin.ID)
					require.NoError(t, err)
				})

				assert.ErrorIs(t, removal.end(), ErrLastAdmin)
				assert.True(t, w.read(t, user.ID).IsActive)
			})
		}
	})
}

// The same when the promotion is not committed yet, and happens after the admins were looked for: the removal found
// no other admin, so the role of this user decides, and it waits to know it. Without the lock on their row it would
// read the old one, and take away the only admin.
func TestRemovalWaitsForAPromotion(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		for _, action := range []string{"inactivate", "delete", "demote"} {
			t.Run(action, func(t *testing.T) {
				w := newWorld(t, server)
				user, admin := w.create(t, userEmail, RoleUser), w.create(t, otherEmail, RoleUser)

				// MySQL reads the admins by ID, so it already went past this user while it waits for the admin.
				if user.ID.Compare(admin.ID) > 0 {
					user, admin = admin, user
				}

				w.change(t, admin.ID, "role = 'admin'")

				var removal *attempt

				w.inTransaction(t, func(_ context.Context, promotion *repository.Database) {
					w.inTransaction(t, func(ctx context.Context, tx *repository.Database) {
						_, err := tx.Users().Inactivate(ctx, admin.ID)
						require.NoError(t, err)

						removal = start(func() error { return w.removals(t.Context())[action](user.ID) })
						assert.True(t, removal.isWaiting())

						_, err = promotion.Users().Update(ctx, user.ID, repository.UserChanges{Role: RoleAdmin})
						require.NoError(t, err)
					})

					assert.True(t, removal.isWaiting())
				})

				assert.ErrorIs(t, removal.end(), ErrLastAdmin)
				assert.True(t, w.read(t, user.ID).IsActive)
			})
		}
	})
}

// Until a pending admin's password is committed, the other admin is the last one who can log in: that password may
// be undone. PostgreSQL does not see it yet, and refuses the removal at once. MySQL waits to know how it ends.
func TestAdminRemovedWhileTheOtherAccepts(t *testing.T) {
	errUndo := errors.New("undo")

	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		for _, action := range []string{"inactivate", "delete", "demote"} {
			for _, isUndone := range []bool{false, true} {
				t.Run(fmt.Sprintf("%s undone=%t", action, isUndone), func(t *testing.T) {
					w := newWorld(t, server)
					admin, pending := w.create(t, adminEmail, RoleAdmin), w.createPending(t, otherEmail, RoleAdmin)
					invite := w.invite(t, pending.ID)

					var removal *attempt

					err := w.database.Run(t.Context(), func(tx *repository.Database) error {
						assert.NoError(t, w.within(tx).invites.Accept(t.Context(), invite, goodPassword))

						removal = start(func() error { return w.removals(t.Context())[action](admin.ID) })
						assert.Equal(t, server.Name == dbtest.MySQL, removal.isWaiting())

						if isUndone {
							return errUndo
						}

						return nil
					})

					if isUndone {
						require.ErrorIs(t, err, errUndo)
						assert.ErrorIs(t, removal.end(), ErrLastAdmin)

						return
					}

					require.NoError(t, err)

					if server.Name == dbtest.MySQL {
						require.NoError(t, removal.end())
					} else {
						require.ErrorIs(t, removal.end(), ErrLastAdmin)
						require.NoError(t, w.removals(t.Context())[action](admin.ID))
					}

					assert.ErrorIs(t, w.removals(t.Context())[action](pending.ID), ErrLastAdmin)
				})
			}
		}
	})
}

// An admin who is removed while they accept their invite was not among the usable ones when those were locked, and is
// usable when their own row is. The other one is still there, so the removal goes through.
func TestTheOneAcceptingIsRemoved(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		for _, action := range []string{"inactivate", "delete", "demote"} {
			t.Run(action, func(t *testing.T) {
				w := newWorld(t, server)
				w.create(t, adminEmail, RoleAdmin)
				pending := w.createPending(t, otherEmail, RoleAdmin)
				invite := w.invite(t, pending.ID)

				var removal *attempt

				w.inTransaction(t, func(_ context.Context, tx *repository.Database) {
					require.NoError(t, w.within(tx).invites.Accept(t.Context(), invite, goodPassword))

					removal = start(func() error { return w.removals(t.Context())[action](pending.ID) })
					assert.True(t, removal.isWaiting())
				})

				assert.NoError(t, removal.end())
			})
		}
	})
}

// A password change whose user changes after the current password was checked gets the answer that a new request
// would get. Above all, it does not undo the new password that an admin just set.
func TestUserChangedDuringThePasswordChange(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		for name, test := range map[string]struct {
			change   func(w *world, userID uuid.UUID) error
			expected string
		}{
			"password": {func(w *world, userID uuid.UUID) error {
				_, err := w.users.UpdateUser(t.Context(), userID, UserUpdate{Password: goodPassword})

				return err
			}, ErrIncorrectPassword.Error()},
			"blocked": {func(w *world, userID uuid.UUID) error {
				return w.database.Users().Block(t.Context(), userID)
			}, "User is blocked."},
			"inactive": {func(w *world, userID uuid.UUID) error {
				_, err := w.users.InactivateUser(t.Context(), userID)

				return err
			}, "User is inactive."},
			"deleted": {func(w *world, userID uuid.UUID) error {
				return w.users.DeleteUser(t.Context(), userID)
			}, repository.ErrUserNotFound.Error()},
		} {
			t.Run(name, func(t *testing.T) {
				w := newWorld(t, server)
				user := w.create(t, userEmail, RoleUser)

				var changed repository.User

				w.beforeHash(func() {
					assert.NoError(t, test.change(w, user.ID))

					if name != "deleted" {
						changed = w.read(t, user.ID)
					}
				})

				err := w.users.ChangePassword(t.Context(), user.ID, goodPassword, newPassword)
				require.EqualError(t, err, test.expected)

				if name != "deleted" {
					assert.Equal(t, changed, w.read(t, user.ID))
				}
			})
		}
	})
}

// A password change that lands while another one is open (written, not committed) waits for it and is refused.
// Without the lock it would read the old hash, and write over the new password.
func TestTwoPasswordChangesAtOnce(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		w := newWorld(t, server)
		user := w.create(t, userEmail, RoleUser)

		var change *attempt

		w.inTransaction(t, func(ctx context.Context, tx *repository.Database) {
			_, err := tx.Users().Update(ctx, user.ID, repository.UserChanges{PasswordHash: "another"})
			require.NoError(t, err)

			change = start(func() error {
				return w.users.ChangePassword(t.Context(), user.ID, goodPassword, newPassword)
			})
			assert.True(t, change.isWaiting())
		})

		assert.ErrorIs(t, change.end(), ErrIncorrectPassword)
		assert.Equal(t, "another", w.read(t, user.ID).PasswordHash)
	})
}

// What ends the access of a user and lands while a login is storing its session waits for it, and then revokes that
// session too.
func TestAccessEndsDuringALogin(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		for name, end := range map[string]func(w *world, userID uuid.UUID) error{
			"own password": func(w *world, userID uuid.UUID) error {
				return w.users.ChangePassword(t.Context(), userID, goodPassword, newPassword)
			},
			"password by an admin": func(w *world, userID uuid.UUID) error {
				_, err := w.users.UpdateUser(t.Context(), userID, UserUpdate{Password: newPassword})

				return err
			},
			"inactivation": func(w *world, userID uuid.UUID) error {
				_, err := w.users.InactivateUser(t.Context(), userID)

				return err
			},
		} {
			t.Run(name, func(t *testing.T) {
				w := newWorld(t, server)
				user := w.create(t, userEmail, RoleUser)

				var change *attempt

				_, err := w.users.Login(t.Context(), userEmail, goodPassword, func(
					ctx context.Context, tx *repository.Database, user User,
				) (TokenPair, error) {
					change = start(func() error { return end(w, user.ID) })
					assert.True(t, change.isWaiting())

					return w.tokens.StartSession(ctx, tx, user)
				})
				require.NoError(t, err)
				require.NoError(t, change.end())
				assert.Zero(t, w.liveTokens(t))
				assert.NotEqual(t, user.UpdatedAt, w.read(t, user.ID).UpdatedAt)
			})
		}
	})
}

// An invite that was good before the slow work is checked again after it: whoever accepted it, set the password,
// replaced it or ended the user's access meanwhile wins.
func TestInviteChangedDuringTheHash(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		for name, change := range map[string]func(w *world, userID uuid.UUID, invite config.Secret) error{
			"accept": func(w *world, _ uuid.UUID, invite config.Secret) error {
				return w.invites.Accept(t.Context(), invite, goodPassword)
			},
			"password by an admin": func(w *world, userID uuid.UUID, _ config.Secret) error {
				_, err := w.users.UpdateUser(t.Context(), userID, UserUpdate{Password: goodPassword})

				return err
			},
			"replace": func(w *world, userID uuid.UUID, _ config.Secret) error {
				_, _, err := w.invites.Create(t.Context(), userID)

				return err
			},
			"inactivate": func(w *world, userID uuid.UUID, _ config.Secret) error {
				_, err := w.users.InactivateUser(t.Context(), userID)

				return err
			},
			"delete": func(w *world, userID uuid.UUID, _ config.Secret) error {
				return w.users.DeleteUser(t.Context(), userID)
			},
			"expire": func(w *world, _ uuid.UUID, _ config.Secret) error {
				w.clock.advance(1)

				return nil
			},
		} {
			t.Run(name, func(t *testing.T) {
				w := newWorld(t, server)
				user := w.createPending(t, userEmail, RoleUser)
				invite := w.invite(t, user.ID)

				w.beforeHash(func() { assert.NoError(t, change(w, user.ID, invite)) })
				assertInvalidInvite(t, w.invites.Accept(t.Context(), invite, newPassword))

				if name == "accept" || strings.HasPrefix(name, "password") {
					w.login(t, userEmail)
				}
			})
		}
	})
}

// An invite accepted while an admin's password is being stored (the user written, the invite not canceled yet) waits
// for it and is refused. Without the lock it would take the invite first, and each would wait for the other.
func TestAcceptDuringAPasswordChange(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		w := newWorld(t, server)
		user := w.createPending(t, userEmail, RoleUser)
		invite := w.invite(t, user.ID)

		var accept *attempt

		w.inTransaction(t, func(ctx context.Context, tx *repository.Database) {
			_, err := tx.Users().Update(ctx, user.ID, repository.UserChanges{PasswordHash: "another"})
			require.NoError(t, err)

			accept = start(func() error { return w.invites.Accept(t.Context(), invite, newPassword) })
			assert.True(t, accept.isWaiting())
			require.NoError(t, tx.Invites().Delete(ctx, user.ID))
		})

		assertInvalidInvite(t, accept.end())
		assert.Equal(t, "another", w.read(t, user.ID).PasswordHash)
		w.noDeadlock(t)
	})
}

// Of two requests with the same invite one sets a password. The other waits, and finds the invite spent.
func TestSameInviteAtOnce(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		w := newWorld(t, server)
		user := w.createPending(t, userEmail, RoleUser)
		invite := w.invite(t, user.ID)

		var second *attempt

		w.inTransaction(t, func(_ context.Context, tx *repository.Database) {
			require.NoError(t, w.within(tx).invites.Accept(t.Context(), invite, goodPassword))

			second = start(func() error { return w.invites.Accept(t.Context(), invite, newPassword) })
			assert.True(t, second.isWaiting())
		})

		assertInvalidInvite(t, second.end())
		w.login(t, userEmail)
	})
}

// An invite asked for while the one before it is being accepted is refused: by then the user has a password. Without
// the lock it would leave a live invite for them.
func TestInviteCreatedDuringAnAccept(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		w := newWorld(t, server)
		user := w.createPending(t, userEmail, RoleUser)
		invite := w.invite(t, user.ID)

		var create *attempt

		w.inTransaction(t, func(_ context.Context, tx *repository.Database) {
			require.NoError(t, w.within(tx).invites.Accept(t.Context(), invite, goodPassword))

			create = start(func() error {
				_, _, err := w.invites.Create(t.Context(), user.ID)

				return err
			})
			assert.True(t, create.isWaiting())
		})

		assert.ErrorIs(t, create.end(), ErrUserNotPending)
		assert.Zero(t, w.count(t, "user_invites"))
	})
}

// An admin's password that lands while an invite is being accepted or created waits for it and then wins: it takes the
// place of the accepted password, or cancels the new invite.
func TestPasswordByAnAdminDuringAnInvite(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		for _, step := range []string{"accept", "create"} {
			t.Run(step, func(t *testing.T) {
				w := newWorld(t, server)
				user := w.createPending(t, userEmail, RoleUser)
				invite := w.invite(t, user.ID)

				var change *attempt

				changePassword := func() {
					change = start(func() error {
						_, err := w.users.UpdateUser(t.Context(), user.ID, UserUpdate{Password: goodPassword})

						return err
					})
					assert.True(t, change.isWaiting())
				}

				if step == "accept" {
					// It reads the clock once before the slow work, and again under the lock.
					w.invites.now = w.onCall(2, changePassword)
					require.NoError(t, w.invites.Accept(t.Context(), invite, newPassword))
				} else {
					w.invites.now = w.onCall(1, changePassword)
					_, _, err := w.invites.Create(t.Context(), user.ID)
					require.NoError(t, err)
				}

				require.NoError(t, change.end())
				assert.Zero(t, w.count(t, "user_invites"))
				assert.False(t, w.read(t, user.ID).IsPending)
				w.login(t, userEmail)
				w.noDeadlock(t)
			})
		}
	})
}

// A personal token that is created while another one of the same user is (under the limit, and not stored yet) waits
// for it, and then counts it too. Without the lock both would pass the limit.
func TestPersonalTokensAtOnce(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		w := newWorld(t, server)
		user := w.create(t, userEmail, RoleUser)

		for range maxPersonalTokens - 1 {
			w.personalToken(t, user.ID, ScopeRead)
		}

		var second *attempt

		create := func(tokens *PersonalTokenService) error {
			_, _, err := tokens.Create(t.Context(), user.ID, PersonalTokenCreate{Name: "CI", Scope: ScopeRead, Days: 1})

			return err
		}
		first := *w.personalTokens
		first.now = w.onCall(1, func() {
			second = start(func() error { return create(w.personalTokens) })
			assert.True(t, second.isWaiting())
		})

		require.NoError(t, create(&first))
		assert.ErrorIs(t, second.end(), ErrPersonalTokenLimit)
		assert.Equal(t, maxPersonalTokens, w.count(t, "personal_access_tokens"))
	})
}

// onWrite makes the database run some statements after each write of a table, in the language of each one, until the
// test ends.
func onWrite(t *testing.T, w *world, server dbtest.Server, table, event, postgreSQL, mySQL string) {
	t.Helper()

	execute := func(statements ...string) {
		for _, statement := range statements {
			_, err := w.database.Execute(context.Background(), statement)
			require.NoError(t, err)
		}
	}

	if server.Name == dbtest.PostgreSQL {
		execute(
			"CREATE SEQUENCE faults",
			"CREATE FUNCTION staged() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN "+postgreSQL+" RETURN NULL; END $$",
			"CREATE TRIGGER staged AFTER "+event+" ON "+table+" FOR EACH ROW EXECUTE FUNCTION staged()",
		)
		t.Cleanup(func() {
			execute("DROP TRIGGER staged ON "+table, "DROP FUNCTION staged()", "DROP SEQUENCE faults")
		})

		return
	}

	execute(
		"CREATE TABLE faults (number INTEGER AUTO_INCREMENT PRIMARY KEY)",
		"CREATE TRIGGER staged AFTER "+event+" ON "+table+" FOR EACH ROW BEGIN "+mySQL+" END",
	)
	t.Cleanup(func() { execute("DROP TRIGGER staged", "DROP TABLE faults") })
}

// deadlockOnce makes the database end the first write of a table with a deadlock, as it does with a real one: the API
// sees the same code. Each write takes a number, which is not given back with the transaction, so the second attempt
// goes through. It returns how many writes there were.
func deadlockOnce(t *testing.T, w *world, server dbtest.Server, table, event string) func() int {
	t.Helper()

	onWrite(t, w, server, table, event,
		"IF nextval('faults') = 1 THEN RAISE EXCEPTION 'staged' USING ERRCODE = '40P01'; END IF;",
		"INSERT INTO faults VALUES (); "+
			"IF LAST_INSERT_ID() = 1 THEN SIGNAL SQLSTATE '40001' SET MYSQL_ERRNO = 1213; END IF;",
	)

	query := "SELECT last_value FROM faults"

	if server.Name == dbtest.MySQL {
		query = "SELECT MAX(number) FROM faults"
	}

	return func() int {
		var count int

		require.NoError(t, w.database.QueryRow(t.Context(), []any{&count}, query))

		return count
	}
}

// The change of a user and what it calls for (the invite canceled, the refresh tokens revoked) happen together or not
// at all: here the last step always fails.
func TestNoChangeIsLeftHalfway(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		w := newWorld(t, server)
		user := w.create(t, userEmail, RoleUser)
		w.login(t, userEmail)
		w.change(t, user.ID, "is_pending = TRUE")
		invite, before := w.invite(t, user.ID), w.read(t, user.ID)

		onWrite(t, w, server, "refresh_tokens", "DELETE",
			"RAISE EXCEPTION 'staged';", "SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'staged';")

		_, inactivateErr := w.users.InactivateUser(t.Context(), user.ID)
		_, updateErr := w.users.UpdateUser(t.Context(), user.ID, UserUpdate{Name: "A B", Password: newPassword})

		for _, err := range []error{
			inactivateErr, updateErr, w.users.ChangePassword(t.Context(), user.ID, goodPassword, newPassword),
			w.invites.Accept(t.Context(), invite, newPassword),
		} {
			var failure *repository.Error

			require.ErrorAs(t, err, &failure)
			assert.Equal(t, before, w.read(t, user.ID))
			assert.Equal(t, 1, w.count(t, "user_invites"))
			assert.Equal(t, 1, w.liveTokens(t))
		}
	})
}

// Every write of the API starts again when a deadlock ends it, and nobody notices: one result, one line in the log,
// and no password hashed twice. The login has its own test, with a real deadlock.
func TestEveryWriteStartsAgain(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		for name, test := range map[string]struct {
			table, event string
			work         func(w *world, pending, user User, invite config.Secret) error
			logged       string
			hashes       int
		}{
			"create": {"users", "INSERT", func(w *world, _, _ User, _ config.Secret) error {
				_, err := w.users.CreateUser(t.Context(), UserCreate{
					Name: "A B", Email: "a@example.com", Password: newPassword, Role: RoleUser,
				})

				return err
			}, "User created", 1},
			"update": {"users", "UPDATE", func(w *world, _, user User, _ config.Secret) error {
				_, err := w.users.UpdateUser(
					t.Context(), user.ID, UserUpdate{Name: "A B", Role: RoleAdmin, Password: newPassword},
				)

				return err
			}, `fields="[name role password]"`, 1},
			"password": {"users", "UPDATE", func(w *world, _, user User, _ config.Secret) error {
				return w.users.ChangePassword(t.Context(), user.ID, goodPassword, newPassword)
			}, "Password changed", 1},
			"inactivate": {"users", "UPDATE", func(w *world, _, user User, _ config.Secret) error {
				_, err := w.users.InactivateUser(t.Context(), user.ID)

				return err
			}, "User inactivated", 0},
			"reactivate": {"users", "UPDATE", func(w *world, _, user User, _ config.Secret) error {
				_, err := w.users.ReactivateUser(t.Context(), user.ID)

				return err
			}, "User reactivated", 0},
			"delete": {"users", "DELETE", func(w *world, _, user User, _ config.Secret) error {
				return w.users.DeleteUser(t.Context(), user.ID)
			}, "User deleted", 0},
			"invite": {"user_invites", "INSERT", func(w *world, pending, _ User, _ config.Secret) error {
				_, _, err := w.invites.Create(t.Context(), pending.ID)

				return err
			}, "Invite created", 0},
			"accept": {"users", "UPDATE", func(w *world, _, _ User, invite config.Secret) error {
				return w.invites.Accept(t.Context(), invite, newPassword)
			}, "Password set with an invite", 1},
			"personal token": {"personal_access_tokens", "INSERT", func(w *world, _, user User, _ config.Secret) error {
				_, _, err := w.personalTokens.Create(
					t.Context(), user.ID, PersonalTokenCreate{Name: "CI", Scope: ScopeRead, Days: 1},
				)

				return err
			}, "Personal token created", 0},
		} {
			t.Run(name, func(t *testing.T) {
				w := newWorld(t, server)
				pending, user := w.createPending(t, otherEmail, RoleUser), w.create(t, userEmail, RoleUser)
				invite := w.invite(t, pending.ID)

				hashes := 0
				w.users.rules.BreachCheck = config.BreachCheckEnforce
				w.users.breaches = breachCheckerFunc(func(context.Context, string) (bool, error) {
					hashes++

					return false, nil
				})

				writes := deadlockOnce(t, w, server, test.table, test.event)
				before := w.log.Count(test.logged)

				require.NoError(t, test.work(w, pending, user, invite))
				assert.Equal(t, 2, writes())
				assert.Equal(t, 1, w.log.Count("Deadlock; running the transaction again"))
				assert.Equal(t, 1, w.log.Count(test.logged)-before)
				assert.Equal(t, test.hashes, hashes)
			})
		}
	})
}
