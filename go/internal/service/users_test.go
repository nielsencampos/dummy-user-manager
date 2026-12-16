package service

import (
	"context"
	"errors"
	"strings"
	"testing"

	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"
	"golang.org/x/crypto/bcrypt"

	"dummy-user-manager/internal/client"
	"dummy-user-manager/internal/config"
	"dummy-user-manager/internal/dbtest"
	"dummy-user-manager/internal/repository"
)

func TestLoginGivesTokensThatWork(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		w := newWorld(t, server)
		user := w.create(t, userEmail, RoleUser)
		w.change(t, user.ID, "failed_login_attempts = 2")

		pair := w.login(t, "  BIA@Example.com ")

		identity, err := w.Authenticate(t.Context(), pair.AccessToken)
		require.NoError(t, err)
		assert.Equal(t, user.ID, identity.User.ID)
		assert.Equal(t, ScopeNone, identity.Scope)
		assert.Equal(t, 900, pair.ExpiresIn)
		assert.Len(t, pair.RefreshToken, 64)
		assert.Zero(t, w.read(t, user.ID).FailedLoginAttempts, "a login forgets the wrong passwords")
	})
}

func TestWrongPasswordsBlock(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		w := newWorld(t, server)
		w.create(t, adminEmail, RoleAdmin)
		user := w.create(t, userEmail, RoleUser)

		for attempt := 1; attempt <= 5; attempt++ {
			_, err := w.Login(t.Context(), userEmail, badPassword)
			require.ErrorIs(t, err, ErrInvalidCredentials)

			stored := w.read(t, user.ID)
			assert.Equal(t, attempt >= 3, stored.IsBlocked)
			assert.Equal(t, min(attempt, 3), stored.FailedLoginAttempts, "a blocked user is not counted")
		}

		var blocked *UserBlockedError

		_, err := w.Login(t.Context(), userEmail, goodPassword)
		require.ErrorAs(t, err, &blocked)
		assert.Equal(t, user.ID, blocked.UserID)
	})
}

// A blocked, inactive or pending user is left as they are by a wrong password.
func TestWrongPasswordOfWhoCannotLogIn(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		w := newWorld(t, server)
		user := w.create(t, userEmail, RoleUser)

		for _, state := range []string{"is_blocked = TRUE", "is_active = FALSE", "is_pending = TRUE"} {
			w.change(t, user.ID, "is_blocked = FALSE, is_active = TRUE, is_pending = FALSE")
			w.change(t, user.ID, state)

			_, err := w.Login(t.Context(), userEmail, badPassword)
			require.ErrorIs(t, err, ErrInvalidCredentials)
			assert.Zero(t, w.read(t, user.ID).FailedLoginAttempts, state)
		}
	})
}

// The last admin who can log in is never blocked, and an admin who cannot log in does not count.
func TestLastUsableAdminIsNotBlocked(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		w := newWorld(t, server)
		admin, other := w.create(t, adminEmail, RoleAdmin), w.create(t, "otto@example.com", RoleAdmin)

		for _, state := range []string{"is_blocked = TRUE", "is_active = FALSE", "is_pending = TRUE"} {
			w.change(t, other.ID, "is_blocked = FALSE, is_active = TRUE, is_pending = FALSE")
			w.change(t, other.ID, state)

			for range 4 {
				_, err := w.Login(t.Context(), adminEmail, badPassword)
				require.ErrorIs(t, err, ErrInvalidCredentials)
			}

			assert.False(t, w.read(t, admin.ID).IsBlocked, state)
			w.login(t, adminEmail)
		}

		assert.Equal(t, 6, w.log.Count("level=WARN msg=\"Last usable admin not blocked"))
	})
}

// An unknown email costs one comparison of the same cost, so the time taken does not tell which exist. So does
// any other login, whatever the state of the user, and one with a password that is too long for bcrypt.
func TestEveryLoginComparesOnce(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		w := newWorld(t, server)
		w.create(t, userEmail, RoleUser)

		for _, email := range []string{userEmail, "nobody@example.com", "not an email", "a@xn--bcher-kva.com", "a\x00b"} {
			costs, longest := []int{}, 0

			w.users.hasher.compare = func(hash, password []byte) error {
				cost, err := bcrypt.Cost(hash)
				costs, longest = append(costs, cost), max(longest, len(password))

				return errors.Join(err, errors.New("wrong"))
			}

			for _, password := range []string{badPassword, strings.Repeat("x", 100)} {
				_, err := w.Login(t.Context(), email, password)
				require.ErrorIs(t, err, ErrInvalidCredentials)
			}

			assert.Equal(t, []int{bcrypt.MinCost, bcrypt.MinCost}, costs, email)
			assert.Equal(t, 72, longest)
		}
	})
}

// bcrypt reads 72 bytes, and Go's compares the start of a longer password without a word. It must be wrong.
func TestPasswordOverTheLimitOfBcrypt(t *testing.T) {
	hasher, err := newHasher(bcrypt.MinCost)
	require.NoError(t, err)

	longest := strings.Repeat("x", 72)
	hash, err := hasher.hash(longest)
	require.NoError(t, err)

	assert.True(t, hasher.matches(longest, hash))
	assert.False(t, hasher.matches(longest+"y", hash))
	require.NoError(t, bcrypt.CompareHashAndPassword([]byte(hash), []byte(longest+"y")), "why the check exists")
}

func TestRealCost(t *testing.T) {
	hasher, err := newHasher(BcryptCost)
	require.NoError(t, err)

	cost, err := bcrypt.Cost([]byte(hasher.dummy))
	require.NoError(t, err)
	assert.Equal(t, 12, cost)
}

func TestStrongPassword(t *testing.T) {
	for password, expected := range map[string]bool{
		"Secret@123":                              true,
		"Secret@12":                               true,
		"Secreté12":                               true,
		"Secret١@!":                               true, // a digit of another alphabet
		"Aa1@" + strings.Repeat("x", 28):          true,
		"Aa1@" + strings.Repeat("é", 28):          true,
		"Aa1@" + strings.Repeat("x", 29):          false,
		"Aa1@" + strings.Repeat("\U0001f986", 18): false, // 76 bytes
		"Aa1@xxx":                                 false,
		"secret@123":                              false,
		"SECRET@123":                              false,
		"Secret@abc":                              false,
		"Secret1234":                              false,
		"Secret@123\n":                            false,
		"Sec\nret@123":                            false,
	} {
		assert.Equal(t, expected, IsStrongPassword(password), "%q", password)
	}
}

func TestBreachCheck(t *testing.T) {
	breached := func(context.Context, string) (bool, error) { return true, nil }
	down := func(context.Context, string) (bool, error) {
		return false, &client.UnavailableError{Reason: "HTTP 503"}
	}

	for name, test := range map[string]struct {
		mode     config.BreachCheckMode
		checker  breachCheckerFunc
		expected error
		logged   string
	}{
		"refused":      {config.BreachCheckEnforce, breached, ErrBreachedPassword, ""},
		"only warned":  {config.BreachCheckWarn, breached, nil, "Breached password allowed"},
		"off":          {config.BreachCheckOff, nil, nil, ""},
		"no answer":    {config.BreachCheckEnforce, down, nil, `reason="HTTP 503"`},
		"not breached": {config.BreachCheckEnforce, func(context.Context, string) (bool, error) { return false, nil }, nil, ""},
	} {
		log := dbtest.NewLog()
		users := &UserService{rules: UserRules{BreachCheck: test.mode}, breaches: test.checker, log: log.Logger}

		require.ErrorIs(t, users.ensureNotBreached(t.Context(), goodPassword), test.expected, name)
		assert.Contains(t, log.String(), test.logged, name)
		assert.NotContains(t, log.String(), goodPassword, name)
	}
}

func TestCreateUserWithATakenEmail(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		w := newWorld(t, server)
		w.create(t, userEmail, RoleUser)

		_, err := w.users.CreateUser(t.Context(), UserCreate{
			Name: "Bia Lima", Email: userEmail, Password: goodPassword, Role: RoleUser,
		})
		assert.ErrorIs(t, err, repository.ErrEmailAlreadyExists)
	})
}

func TestParseID(t *testing.T) {
	const expected = "00c0ffee-0000-4000-8000-00000000be02"

	for _, text := range []string{
		expected,
		strings.ToUpper(expected),
		"urn:uuid:" + expected,
		"{" + expected + "}",
		"0xc0ffee00004000800000000000be02",
		"+0c0ffee00004000800000000000be02",
		"\u0660\u0660c0ffee00004000800000000000be02",
	} {
		id, ok := ParseID(text)
		assert.True(t, ok, text)
		assert.Equal(t, expected, id.String(), text)
	}

	id, ok := ParseID("c0ff_ee00004000800000000000be02_0")
	assert.False(t, ok, "33 characters")
	assert.Zero(t, id)

	id, ok = ParseID("0_c0ffee0000400080000000000be020")
	assert.True(t, ok, "an underscore between digits")
	assert.Equal(t, "00c0ffee-0000-4000-8000-0000000be020", id.String())

	for _, text := range []string{"", "abc", strings.Repeat("g", 32), strings.Repeat("_", 32), "0x"} {
		_, ok := ParseID(text)
		assert.False(t, ok, text)
	}
}

// A wrong password of a user who is deleted meanwhile is the same 401, not an unexpected error.
func TestDeletedDuringAWrongPassword(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		w := newWorld(t, server)
		w.create(t, userEmail, RoleUser)
		w.afterCheck(func() {
			_, err := w.database.Execute(t.Context(), "DELETE FROM users")
			assert.NoError(t, err)
		})

		_, err := w.Login(t.Context(), userEmail, badPassword)
		assert.ErrorIs(t, err, ErrInvalidCredentials)
	})
}

// When the database fails, the answer is never about the user: no "wrong password", no "invalid token".
func TestDatabaseFailureIsNoRefusal(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		w := newWorld(t, server)
		w.create(t, userEmail, RoleUser)
		pair := w.login(t, userEmail)

		ctx, cancel := context.WithCancel(t.Context())
		cancel()

		_, loginErr := w.Login(ctx, userEmail, goodPassword)
		_, refreshErr := w.Refresh(ctx, pair.RefreshToken)
		_, accessErr := w.Authenticate(ctx, pair.AccessToken)
		_, adminErr := w.users.HasAdmin(ctx)
		_, createErr := w.users.CreateUser(ctx, UserCreate{
			Name: "A B", Email: "a@example.com", Password: goodPassword, Role: RoleUser,
		})

		for _, err := range []error{
			loginErr, refreshErr, accessErr, adminErr, createErr, w.Logout(ctx, pair.RefreshToken),
		} {
			var failure *repository.Error

			require.ErrorAs(t, err, &failure)
			assert.Equal(t, "canceled", failure.Reason)
			assert.False(t, isRefusal(err) || errors.Is(err, ErrInvalidCredentials))
		}

		assert.Equal(t, 1, w.liveTokens(t), "nothing changed")

		// The same in the middle: the connection is lost between the check of the password and what follows.
		for _, password := range []string{goodPassword, badPassword} {
			ctx, cancel := context.WithCancel(t.Context())
			w.afterCheck(cancel)

			_, err := w.Login(ctx, userEmail, password)

			var failure *repository.Error

			require.ErrorAs(t, err, &failure)
		}
	})
}
