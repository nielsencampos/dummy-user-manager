package service

import (
	"encoding/json"
	"path/filepath"
	"strings"
	"testing"
	"time"
	"uuid"

	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"

	"dummy-user-manager/internal/config"
	"dummy-user-manager/internal/dbtest"
)

// made is what one API gives the other to use.
type made struct {
	ID       uuid.UUID `json:"id"`
	Email    string    `json:"email"`
	Password string    `json:"password"`
	Access   string    `json:"access"`
	Refresh  string    `json:"refresh"`
}

// python runs testdata/python_api.py, the same steps with the Python services.
func python(t *testing.T, server dbtest.Server, command string, given made) []byte {
	t.Helper()
	t.Setenv("JWT_SECRET_KEY", secretKey.Reveal())

	input, err := json.Marshal(given)
	require.NoError(t, err)

	script := filepath.Join(dbtest.Root(), "go", "internal", "service", "testdata", "python_api.py")
	output, err := dbtest.Python(server.URL, input, "python", script, command)
	require.NoError(t, err)

	return output
}

// A password hashed, an access token signed and a refresh token stored by one API work in the other, in both
// directions, on the same database. The hashes have the real cost.
func TestWhatOneAPIMakesWorksInTheOther(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		database := server.Open(t)

		users, err := NewUserService(database, nil, UserRules{
			MaxLoginAttempts: 3, BreachCheck: config.BreachCheckOff, BcryptCost: BcryptCost,
		}, dbtest.Quiet)
		require.NoError(t, err)

		auth := NewAuthService(database, users, NewTokenService(database, testAuth(), time.Now, dbtest.Quiet), dbtest.Quiet)

		t.Run("from Python to Go", func(t *testing.T) {
			given := made{Email: "from.python@example.com", Password: "Sécret@123"}

			require.NoError(t, json.Unmarshal(python(t, server, "make", given), &given))

			identity, err := auth.Authenticate(t.Context(), given.Access)
			require.NoError(t, err)
			assert.Equal(t, given.ID, identity.User.ID)

			_, err = auth.Refresh(t.Context(), given.Refresh)
			require.NoError(t, err)

			_, err = auth.Login(t.Context(), given.Email, given.Password)
			require.NoError(t, err)
		})

		t.Run("from Go to Python", func(t *testing.T) {
			given := made{Email: "from.go@example.com", Password: "Sécret@123"}

			user, err := users.CreateUser(t.Context(), UserCreate{
				Name: "Go Pher", Email: given.Email, Password: config.Secret(given.Password), Role: RoleUser,
			})
			require.NoError(t, err)

			pair, err := auth.Login(t.Context(), given.Email, given.Password)
			require.NoError(t, err)

			given.ID, given.Access, given.Refresh = user.ID, pair.AccessToken, pair.RefreshToken
			assert.Equal(t, "ok", strings.TrimSpace(string(python(t, server, "check", given))))
		})
	})
}
