package repository_test

import (
	"context"
	"errors"
	"fmt"
	"net"
	"net/url"
	"path/filepath"
	"reflect"
	"slices"
	"strings"
	"testing"
	"time"
	"uuid"

	"github.com/go-sql-driver/mysql"
	"github.com/jackc/pgx/v5/pgconn"
	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"

	"dummy-user-manager/internal/config"
	"dummy-user-manager/internal/dbtest"
	"dummy-user-manager/internal/repository"
)

func TestMain(m *testing.M) { dbtest.Main(m) }

func newUser(email string) repository.NewUser {
	return repository.NewUser{Name: "Bia Souza", Email: email, PasswordHash: "hash", Role: "user"}
}

// setting reads one value of the session.
func setting(t *testing.T, database *repository.Database, query string) string {
	t.Helper()

	var value string

	require.NoError(t, database.QueryRow(t.Context(), []any{&value}, query))

	return value
}

// Each connection sets what the API counts on, so the configuration of the server does not matter. Here the
// server says the opposite of everything.
func TestSessionDoesNotTrustTheServer(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		operator := server.Open(t)

		if server.Name == dbtest.PostgreSQL {
			name := setting(t, operator, "SELECT current_database()")

			for _, hostile := range []string{"timezone = 'Asia/Tokyo'", "default_transaction_isolation = 'serializable'"} {
				_, err := operator.Execute(t.Context(), "ALTER DATABASE "+name+" SET "+hostile)
				require.NoError(t, err)
			}

			t.Cleanup(func() {
				_, err := operator.Execute(context.Background(), "ALTER DATABASE "+name+" RESET ALL")
				require.NoError(t, err)
			})

			database := server.Open(t)

			assert.Equal(t, "UTC", setting(t, database, "SHOW timezone"))
			assert.Equal(t, "read committed", setting(t, database, "SHOW transaction_isolation"))

			return
		}

		for name, hostile := range map[string]string{
			"sql_mode":              "'ANSI_QUOTES,NO_BACKSLASH_ESCAPES'",
			"time_zone":             "'+09:00'",
			"transaction_isolation": "'REPEATABLE-READ'",
			"collation_connection":  "'utf8mb4_general_ci'",
		} {
			before := setting(t, operator, "SELECT @@GLOBAL."+name)
			_, err := operator.Execute(t.Context(), "SET GLOBAL "+name+" = "+hostile)
			require.NoError(t, err)

			t.Cleanup(func() {
				_, err := operator.Execute(context.Background(), "SET GLOBAL "+name+" = '"+before+"'")
				require.NoError(t, err)
			})
		}

		database := server.Open(t)

		assert.Equal(t, "+00:00", setting(t, database, "SELECT @@time_zone"))
		assert.Equal(t, "READ-COMMITTED", setting(t, database, "SELECT @@transaction_isolation"))
		assert.Equal(t, "utf8mb4_0900_bin", setting(t, database, "SELECT @@collation_connection"))

		mode := setting(t, database, "SELECT @@sql_mode")
		assert.Contains(t, mode, "STRICT_ALL_TABLES")
		assert.NotContains(t, mode, "ANSI_QUOTES")
		assert.NotContains(t, mode, "NO_BACKSLASH_ESCAPES")
	})
}

func TestCreateAndRead(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		database := server.Open(t)
		before := time.Now().Add(-time.Minute)

		created, err := database.Users().Create(t.Context(), newUser("josé@example.com"))
		require.NoError(t, err)
		assert.True(t, created.IsActive)
		assert.False(t, created.IsBlocked || created.IsPending)
		assert.Equal(t, time.UTC, created.CreatedAt.Location())
		assert.WithinRange(t, created.CreatedAt, before, time.Now().Add(time.Minute))

		found, err := database.Users().GetByEmail(t.Context(), "JOSÉ@example.com")
		require.NoError(t, err)
		assert.Equal(t, created, found)

		for _, other := range []string{"jose@example.com", "josé@example.com\x00", ""} {
			_, err = database.Users().GetByEmail(t.Context(), other)
			assert.ErrorIs(t, err, repository.ErrUserNotFound, other)
		}

		_, err = database.Users().Create(t.Context(), newUser("José@example.com"))
		assert.ErrorIs(t, err, repository.ErrEmailAlreadyExists)
	})
}

// A write of a user who is gone says so, and one that changes nothing still found its row.
func TestMatchedRows(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		database := server.Open(t)
		users := database.Users()

		_, err := users.IncrementFailedAttempts(t.Context(), uuid.NewV4())
		require.ErrorIs(t, err, repository.ErrUserNotFound)
		require.ErrorIs(t, users.Block(t.Context(), uuid.NewV4()), repository.ErrUserNotFound)

		user, err := users.Create(t.Context(), newUser("bia@example.com"))
		require.NoError(t, err)

		for range 2 {
			matched, err := database.Execute(t.Context(), "UPDATE users SET is_blocked = TRUE WHERE id = ?", user.ID)
			require.NoError(t, err)
			assert.EqualValues(t, 1, matched)
		}
	})
}

// Both databases keep the same microseconds of a time, whatever its time zone.
func TestTimesKeepTheirMicroseconds(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		database := server.Open(t)

		user, err := database.Users().Create(t.Context(), newUser("bia@example.com"))
		require.NoError(t, err)

		// 999 nanoseconds more, in another time zone: one database would round them and the other cut them.
		expires := time.Date(2026, 1, 1, 9, 0, 0, 123456999, time.FixedZone("", -3*60*60))
		require.NoError(t, database.RefreshTokens().Create(t.Context(), "hash", user.ID, expires))

		stored, err := database.RefreshTokens().Get(t.Context(), "hash")
		require.NoError(t, err)
		assert.True(t, stored.ExpiresAt.Equal(time.Date(2026, 1, 1, 12, 0, 0, 123456000, time.UTC)), stored.ExpiresAt)
		assert.Nil(t, stored.RevokedAt)
	})
}

func deadlock(engine string) error {
	if engine == dbtest.MySQL {
		return &mysql.MySQLError{Number: 1213}
	}

	return &pgconn.PgError{Code: "40P01"}
}

// A deadlock runs the whole transaction again, 3 times at most, with nothing of the earlier attempts left.
func TestRunRepeatsADeadlock(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		for deadlocks, isSuccess := range map[int]bool{0: true, 1: true, 2: true, 3: false} {
			database := server.Open(t)
			attempts := 0

			err := database.Run(t.Context(), func(tx *repository.Database) error {
				attempts++

				_, err := tx.Users().Create(t.Context(), newUser("bia@example.com"))
				require.NoError(t, err)

				if attempts <= deadlocks {
					return deadlock(server.Name)
				}

				return nil
			})

			assert.Equal(t, isSuccess, err == nil)
			assert.Equal(t, min(deadlocks+1, 3), attempts)

			_, err = database.Users().GetByEmail(t.Context(), "bia@example.com")
			assert.Equal(t, isSuccess, err == nil)

			_, err = database.Execute(t.Context(), "DELETE FROM users")
			require.NoError(t, err)
		}
	})
}

var errOops = errors.New("oops")

// A transaction inside another is a savepoint: its failure undoes only itself, and only the outermost one
// repeats a deadlock.
func TestRunInsideRun(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		database := server.Open(t)
		attempts := 0

		err := database.Run(t.Context(), func(tx *repository.Database) error {
			_, err := tx.Users().Create(t.Context(), newUser("kept@example.com"))
			require.NoError(t, err)

			// On PostgreSQL the error of the unique index would end the transaction, but for the savepoint.
			_, err = tx.Users().Create(t.Context(), newUser("kept@example.com"))
			require.ErrorIs(t, err, repository.ErrEmailAlreadyExists)

			err = tx.Run(t.Context(), func(nested *repository.Database) error {
				attempts++

				_, err := nested.Users().Create(t.Context(), newUser("undone@example.com"))
				require.NoError(t, err)

				return deadlock(server.Name)
			})
			require.Error(t, err)

			return nil
		})
		require.NoError(t, err)
		assert.Equal(t, 1, attempts)

		_, err = database.Users().GetByEmail(t.Context(), "kept@example.com")
		require.NoError(t, err)

		_, err = database.Users().GetByEmail(t.Context(), "undone@example.com")
		assert.ErrorIs(t, err, repository.ErrUserNotFound)
	})
}

// Whatever stops a transaction halfway, nothing of it stays, and the pool goes on working.
func TestNothingIsLeftHalfway(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		database := server.Open(t)

		for name, stop := range map[string]func(cancel func()) error{
			"error":    func(func()) error { return errOops },
			"panic":    func(func()) error { panic(errOops) },
			"canceled": func(cancel func()) error { cancel(); return nil },
		} {
			ctx, cancel := context.WithCancel(t.Context())

			func() {
				defer func() { _ = recover() }()

				err := database.Run(ctx, func(tx *repository.Database) error {
					_, err := tx.Users().Create(ctx, newUser("bia@example.com"))
					require.NoError(t, err)

					return stop(cancel)
				})
				assert.Error(t, err, name)
			}()
			cancel()

			_, err := database.Users().GetByEmail(t.Context(), "bia@example.com")
			assert.ErrorIs(t, err, repository.ErrUserNotFound, name)
		}
	})
}

// A connection that the server closed is replaced, and the request does not notice.
func TestDeadConnectionIsReplaced(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		database, operator := server.Open(t), server.Open(t)

		own, kill := "SELECT pg_backend_pid()", "SELECT pg_terminate_backend(%d)"
		if server.Name == dbtest.MySQL {
			own, kill = "SELECT CONNECTION_ID()", "KILL %d"
		}

		var session int

		require.NoError(t, database.QueryRow(t.Context(), []any{&session}, own))

		_, err := operator.Execute(t.Context(), fmt.Sprintf(kill, session))
		require.NoError(t, err)

		// pgx looks at a connection that was idle for a second, and MySQL's driver at any.
		time.Sleep(1100 * time.Millisecond)

		assert.NoError(t, database.Ping(t.Context()))
	})
}

// The `options` of a URL do nothing but a warning, as in the Python API: a search_path there would hide the tables,
// which the migrations make in the default schema.
func TestOptionsOfPostgreSQLAreIgnored(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		if server.Name != dbtest.PostgreSQL {
			t.Skip("MySQL takes no options")
		}

		server.Open(t)
		log := dbtest.NewLog()

		t.Setenv("PGOPTIONS", "-c search_path=elsewhere")

		address, err := config.ParseDatabase(server.URL, "")
		require.NoError(t, err)

		database, err := repository.Open(t.Context(), address, log.Logger)
		require.NoError(t, err)

		defer func() { require.NoError(t, database.Close()) }()

		require.NoError(t, database.CheckSchema(t.Context()))
		assert.Equal(t, 1, log.Count("are ignored"))
		assert.NotContains(t, log.String(), "elsewhere")
	})
}

// A pod never opens more than 10 connections, which is how people size the database: the eleventh request waits.
func TestPoolHasALimit(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		database := server.Open(t)

		hold(t, database, 10, func() {
			ctx, cancel := context.WithTimeout(t.Context(), 300*time.Millisecond)
			defer cancel()

			require.Error(t, database.Ping(ctx))
		})

		require.NoError(t, database.Ping(t.Context()))
	})
}

// hold keeps so many connections busy while it calls work.
func hold(t *testing.T, database *repository.Database, connections int, work func()) {
	t.Helper()

	if connections == 0 {
		work()

		return
	}

	require.NoError(t, database.Run(t.Context(), func(*repository.Database) error {
		hold(t, database, connections-1, work)

		return nil
	}))
}

func TestSchemaCheck(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		empty := server.Empty(t)
		log := dbtest.NewLog()

		address, err := config.ParseDatabase(empty, "")
		require.NoError(t, err)

		database, err := repository.Open(t.Context(), address, log.Logger)
		require.NoError(t, err)
		t.Cleanup(func() { _ = database.Close() })

		check := func() string {
			err := database.CheckSchema(t.Context())
			if err == nil {
				return ""
			}

			var wrong *config.Error

			require.ErrorAs(t, err, &wrong)

			return err.Error()
		}
		pretend := func(revision string) {
			_, err := database.Execute(t.Context(), "UPDATE alembic_version SET version_num = ?", revision)
			require.NoError(t, err)
		}

		assert.Contains(t, check(), "The database has no schema. Run the migrations first")

		require.NoError(t, dbtest.Migrate(empty, "0002"))
		assert.Contains(t, check(), "older schema: revision 0002, and this version needs "+repository.SchemaRevision)

		require.NoError(t, dbtest.Migrate(empty, "head"))
		assert.Empty(t, check())
		assert.Zero(t, log.Count("level=WARN"))

		pretend("9999") // the next version migrates before this one is gone
		assert.Empty(t, check())
		assert.Equal(t, 1, log.Count("newer schema"))

		pretend("a1b2c3d4e5f6")
		assert.Contains(t, check(), "another application")

		_, err = database.Execute(t.Context(), "DELETE FROM alembic_version")
		require.NoError(t, err)
		assert.Contains(t, check(), "no schema")
	})
}

// The revision in the code is the newest one in the Python package.
func TestSchemaRevision(t *testing.T) {
	files, err := filepath.Glob(
		filepath.Join(dbtest.Root(), "src", "dummy_user_manager", "db", "migrations", "versions", "*.py"),
	)
	require.NoError(t, err)
	require.NotEmpty(t, files)

	newest, _, _ := strings.Cut(filepath.Base(slices.Max(files)), "_")
	assert.Equal(t, newest, repository.SchemaRevision)
}

// No error of a connection shows where it goes or with which password.
func TestConnectionErrorsShowNothing(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		target, err := url.Parse(server.URL)
		require.NoError(t, err)

		closed, err := (&net.ListenConfig{}).Listen(t.Context(), "tcp", "127.0.0.1:0")
		require.NoError(t, err)
		require.NoError(t, closed.Close())

		for name, test := range map[string]struct{ user, host, reason string }{
			"wrong password": {"hidden-user", target.Host, "SQLSTATE 28P01|MySQL error 1045"},
			"closed port":    {"hidden-user", closed.Addr().String(), "connection refused"},
			"unknown host":   {"hidden-user", "hidden-host.invalid:1", "unknown host"},
		} {
			target.Host = test.host
			target.User = url.UserPassword(test.user, "hidden-password")

			address, err := config.ParseDatabase(target.String(), "")
			require.NoError(t, err)

			ctx, cancel := context.WithTimeout(t.Context(), 5*time.Second)
			_, err = repository.Open(ctx, address, dbtest.Quiet)

			cancel()
			require.Error(t, err)

			var failure *repository.Error

			require.ErrorAs(t, err, &failure, name)
			assert.Contains(t, strings.Split(test.reason, "|"), failure.Reason, name)
			assert.NotContains(t, err.Error(), "hidden")
			assert.NotContains(t, err.Error(), "127.0.0.1")
		}
	})
}

// An error of a query does not show the values that the query wrote.
func TestQueryErrorsShowNothing(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		database := server.Open(t)

		user, err := database.Users().Create(t.Context(), newUser("bia@example.com"))
		require.NoError(t, err)

		for range 2 {
			err = database.RefreshTokens().Create(t.Context(), "hidden-hash", user.ID, time.Now())
		}

		var failure *repository.Error

		require.ErrorAs(t, err, &failure)
		assert.Contains(t, []string{"database: SQLSTATE 23505", "database: MySQL error 1062"}, err.Error())
	})
}

// What each write of a user changes, column by column, as the Python repository does. Every write of the users
// table needs its line here: a date that moves when it should not, or the opposite, shows in GET /users.
func TestColumnsThatEachWriteChanges(t *testing.T) {
	update := func(changes repository.UserChanges) func(context.Context, repository.UserRepository, uuid.UUID) error {
		return func(ctx context.Context, users repository.UserRepository, userID uuid.UUID) error {
			_, err := users.Update(ctx, userID, changes)

			return err
		}
	}
	writes := map[string]struct {
		run      func(ctx context.Context, users repository.UserRepository, userID uuid.UUID) error
		expected []string
	}{
		"Update nothing":  {update(repository.UserChanges{}), nil},
		"Update the same": {update(repository.UserChanges{Name: "Bia Souza"}), []string{"UpdatedAt"}},
		"Update name":     {update(repository.UserChanges{Name: "Bia Lima"}), []string{"Name", "UpdatedAt"}},
		"Update email":    {update(repository.UserChanges{Email: "b@example.com"}), []string{"Email", "UpdatedAt"}},
		"Update role":     {update(repository.UserChanges{Role: "admin"}), []string{"Role", "UpdatedAt"}},
		"Update password": {
			update(repository.UserChanges{PasswordHash: "new"}), []string{"PasswordHash", "IsPending", "UpdatedAt"},
		},
		"Inactivate": {
			func(ctx context.Context, users repository.UserRepository, userID uuid.UUID) error {
				_, err := users.Inactivate(ctx, userID)

				return err
			}, []string{"IsActive", "UpdatedAt"},
		},
		"Reactivate": {
			func(ctx context.Context, users repository.UserRepository, userID uuid.UUID) error {
				_, err := users.Reactivate(ctx, userID)

				return err
			}, []string{"FailedLoginAttempts", "UpdatedAt"},
		},
		"Reactivate who lost access": {
			func(ctx context.Context, users repository.UserRepository, userID uuid.UUID) error {
				_, err := users.Reactivate(ctx, userID)

				return err
			}, []string{"IsActive", "IsBlocked", "FailedLoginAttempts", "UpdatedAt"},
		},
		"IncrementFailedAttempts": {
			func(ctx context.Context, users repository.UserRepository, userID uuid.UUID) error {
				_, err := users.IncrementFailedAttempts(ctx, userID)

				return err
			}, []string{"FailedLoginAttempts"},
		},
		"ResetFailedAttempts": {
			func(ctx context.Context, users repository.UserRepository, userID uuid.UUID) error {
				return users.ResetFailedAttempts(ctx, userID)
			}, []string{"FailedLoginAttempts", "UpdatedAt"},
		},
		"Block": {
			func(ctx context.Context, users repository.UserRepository, userID uuid.UUID) error {
				return users.Block(ctx, userID)
			}, []string{"IsBlocked", "UpdatedAt"},
		},
	}

	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		database := server.Open(t)

		created, err := database.Users().Create(t.Context(), newUser("bia@example.com"))
		require.NoError(t, err)

		for name, write := range writes {
			isOut := name == "Reactivate who lost access"

			_, err := database.Execute(t.Context(),
				"UPDATE users SET name = ?, email = ?, password = 'hash', role = 'user', updated_at = ?, "+
					"failed_login_attempts = 3, is_pending = TRUE, is_active = ?, is_blocked = ? WHERE id = ?",
				created.Name, created.Email, time.Date(2026, 1, 1, 12, 0, 0, 0, time.UTC), !isOut, isOut, created.ID)
			require.NoError(t, err)

			before, err := database.Users().GetByID(t.Context(), created.ID)
			require.NoError(t, err)
			require.NoError(t, write.run(t.Context(), database.Users(), created.ID))

			after, err := database.Users().GetByID(t.Context(), created.ID)
			require.NoError(t, err)

			assert.Equal(t, write.expected, changedFields(before, after), name)
		}
	})
}

// changedFields names the fields that differ between two rows of the same table.
func changedFields[Row any](before, after Row) []string {
	var changed []string

	for column := range reflect.TypeFor[Row]().Fields() {
		old := reflect.ValueOf(before).FieldByIndex(column.Index).Interface()

		if !reflect.DeepEqual(old, reflect.ValueOf(after).FieldByIndex(column.Index).Interface()) {
			changed = append(changed, column.Name)
		}
	}

	return changed
}

// The same for a personal token. None of its writes touches the owner.
func TestColumnsThatEachWriteOfATokenChanges(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		database := server.Open(t)
		now := time.Date(2026, 1, 1, 12, 0, 0, 0, time.UTC)

		user, err := database.Users().Create(t.Context(), newUser("bia@example.com"))
		require.NoError(t, err)

		tokens := database.PersonalTokens()
		created, err := tokens.Create(t.Context(), repository.PersonalToken{
			UserID: user.ID, Name: "CI", Scope: "read", ExpiresAt: now,
		}, "hash")
		require.NoError(t, err)
		assert.Equal(t, []any{user.ID, "CI", "read", now}, []any{created.UserID, created.Name, created.Scope, created.ExpiresAt.UTC()})
		assert.Nil(t, created.LastUsedAt)
		assert.Nil(t, created.RevokedAt)

		read := func() repository.PersonalToken {
			token, err := tokens.GetByHash(t.Context(), "hash")
			require.NoError(t, err)

			return token
		}

		before := read()
		require.NoError(t, tokens.RecordUse(t.Context(), created.ID, now, now))
		used := read()
		assert.Equal(t, []string{"LastUsedAt"}, changedFields(before, used))
		assert.True(t, now.Equal(*used.LastUsedAt))

		require.NoError(t, tokens.Revoke(t.Context(), user.ID, created.ID, now))
		assert.Equal(t, []string{"RevokedAt"}, changedFields(used, read()))

		after, err := database.Users().GetByID(t.Context(), user.ID)
		require.NoError(t, err)
		assert.Equal(t, user, after)
	})
}

// The filters find the same users on both databases: in any case, accents being letters, and with `%`, `_` and `\`
// as themselves. The cases of query.json are about the answers; these are about the letters.
func TestFilters(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		database := server.Open(t)
		isTrue, isFalse := true, false

		for i, email := range []string{
			"josé@0.com", "jose@1.com", "a%b@2.com", "a_b@3.com", `a\b@4.com`, "a'b@5.com", `a\%b@6.com`, "xⱥy@7.com",
			"xοδοσy@8.com", "xꮿy@9.com",
		} {
			user, err := database.Users().Create(t.Context(), newUser(email))
			require.NoError(t, err)

			if i == 0 {
				_, err = database.Users().Inactivate(t.Context(), user.ID)
				require.NoError(t, err)
			}
		}

		for _, test := range []struct {
			filter   repository.UserFilter
			expected int
		}{
			{repository.UserFilter{}, 10},
			{repository.UserFilter{Email: "JOSÉ"}, 1},
			{repository.UserFilter{Email: "jose"}, 1},
			{repository.UserFilter{Email: "%"}, 2},
			{repository.UserFilter{Email: "_"}, 1},
			{repository.UserFilter{Email: `\`}, 2},
			{repository.UserFilter{Email: `\%`}, 1},
			{repository.UserFilter{Email: "'"}, 1},
			{repository.UserFilter{Email: "a%b"}, 1},
			{repository.UserFilter{Email: "XȺY"}, 1},
			{repository.UserFilter{Email: "ΟΔΟΣ"}, 1},
			{repository.UserFilter{Email: "\x00"}, 0},
			{repository.UserFilter{Name: "\x00"}, 0},
			{repository.UserFilter{Name: "SOUZA", Email: "jos", IsActive: &isTrue}, 1},
			{repository.UserFilter{Name: "a S", IsActive: &isFalse}, 1},
			{repository.UserFilter{Name: "nobody"}, 0},
		} {
			test.filter.Limit = 100

			users, total, err := database.Users().List(t.Context(), test.filter)
			require.NoError(t, err)
			assert.Equal(t, test.expected, total, "%+v", test.filter)
			assert.Len(t, users, test.expected)
		}

		page, total, err := database.Users().List(t.Context(), repository.UserFilter{Limit: 2, Offset: 1})
		require.NoError(t, err)
		assert.Equal(t, 10, total)
		assert.Equal(t, []string{"jose@1.com", "a%b@2.com"}, []string{page[0].Email, page[1].Email}, "oldest first")
	})
}
