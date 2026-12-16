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
	Personal string    `json:"personal"`
	// The invite is for the user with this other email, who has no password yet.
	InvitedEmail string `json:"invited_email"`
	Invite       string `json:"invite"`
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

// A password hashed, an access token signed, and a refresh token, a personal token and an invite stored by one API
// work in the other, in both directions, on the same database. The hashes have the real cost.
func TestWhatOneAPIMakesWorksInTheOther(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		database := server.Open(t)

		users, err := NewUserService(database, nil, UserRules{
			MaxLoginAttempts: 3, BreachCheck: config.BreachCheckOff, BcryptCost: BcryptCost,
		}, dbtest.Quiet)
		require.NoError(t, err)

		personalTokens := NewPersonalTokenService(database, time.Now, dbtest.Quiet)
		invites := NewInviteService(database, users, time.Now, dbtest.Quiet)
		auth := NewAuthService(
			database, users, NewTokenService(database, testAuth(), time.Now, dbtest.Quiet), personalTokens, dbtest.Quiet,
		)

		t.Run("from Python to Go", func(t *testing.T) {
			given := made{
				Email: "from.python@example.com", Password: "Sécret@123", InvitedEmail: "invited.by.python@example.com",
			}

			require.NoError(t, json.Unmarshal(python(t, server, "make", given), &given))

			identity, err := auth.Authenticate(t.Context(), given.Access)
			require.NoError(t, err)
			assert.Equal(t, given.ID, identity.User.ID)

			_, err = auth.Refresh(t.Context(), given.Refresh)
			require.NoError(t, err)

			_, err = auth.Login(t.Context(), given.Email, given.Password)
			require.NoError(t, err)

			identity, err = auth.Authenticate(t.Context(), given.Personal)
			require.NoError(t, err)
			assert.Equal(t, given.ID, identity.User.ID)
			assert.Equal(t, ScopeReadWrite, identity.Scope)

			require.NoError(t, invites.Accept(t.Context(), config.Secret(given.Invite), newPassword))

			_, err = auth.Login(t.Context(), given.InvitedEmail, newPassword)
			require.NoError(t, err)
		})

		t.Run("from Go to Python", func(t *testing.T) {
			given := made{
				Email: "from.go@example.com", Password: "Sécret@123", InvitedEmail: "invited.by.go@example.com",
			}

			user, err := users.CreateUser(t.Context(), UserCreate{
				Name: "Go Pher", Email: given.Email, Password: config.Secret(given.Password), Role: RoleUser,
			})
			require.NoError(t, err)

			pair, err := auth.Login(t.Context(), given.Email, given.Password)
			require.NoError(t, err)

			_, personal, err := personalTokens.Create(
				t.Context(), user.ID, PersonalTokenCreate{Name: "CI", Scope: ScopeReadWrite, Days: 1},
			)
			require.NoError(t, err)

			invited, err := users.CreateUser(t.Context(), UserCreate{
				Name: "Go Pher", Email: given.InvitedEmail, Role: RoleUser,
			})
			require.NoError(t, err)

			invite, _, err := invites.Create(t.Context(), invited.ID)
			require.NoError(t, err)

			given.ID, given.Access, given.Refresh = user.ID, pair.AccessToken, pair.RefreshToken
			given.Personal, given.Invite = personal.Reveal(), invite.Reveal()

			assert.Equal(t, "ok", strings.TrimSpace(string(python(t, server, "check", given))))
		})
	})
}
