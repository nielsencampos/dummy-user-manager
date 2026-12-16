package api

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"
	"time"
	"uuid"

	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"

	"dummy-user-manager/internal/dbtest"
	"dummy-user-manager/internal/repository"
	"dummy-user-manager/internal/service"
)

// callJSON sends a request with a JSON body, when there is one, and returns the answer and its body.
func callJSON(t *testing.T, handler http.Handler, method, path, token, content string) (int, map[string]any) {
	t.Helper()

	request := httptest.NewRequestWithContext(t.Context(), method, path, strings.NewReader(content))
	request.Header.Set("Authorization", "Bearer "+token)
	request.Header.Set("Content-Type", contentJSON)

	recorder := httptest.NewRecorder()
	handler.ServeHTTP(recorder, request)

	var body map[string]any

	if recorder.Body.Len() > 0 {
		require.NoError(t, json.Unmarshal(recorder.Body.Bytes(), &body), recorder.Body)
	}

	return recorder.Code, body
}

// A user who is deleted during their own request gets the answer of any later request with that token, and no 500.
func TestUserDeletedDuringTheirRequest(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		log := dbtest.NewLog()
		_, userID, a := loginServer(t, server, log)

		pair, err := a.auth.Login(t.Context(), "bia@example.com", "Secret@123")
		require.NoError(t, err)

		identity, err := a.auth.Authenticate(t.Context(), pair.AccessToken)
		require.NoError(t, err)
		require.NoError(t, a.users.DeleteUser(t.Context(), userID))

		a.authenticate = func(context.Context, string) (service.Identity, error) { return identity, nil }
		handler := a.handler(a.routes())

		for _, request := range []struct{ method, path, content string }{
			{http.MethodPut, "/users/me", `{"name": "Bia Lima"}`},
			{http.MethodPut, "/users/me/password", `{"current_password": "Secret@123", "new_password": "Novo@12345"}`},
			{http.MethodPost, "/users/me/tokens", `{"name": "CI"}`},
		} {
			status, body := callJSON(t, handler, request.method, request.path, "", request.content)
			assert.Equal(t, http.StatusUnauthorized, status, request.path)
			assert.Equal(t, map[string]any{"detail": "Invalid or expired token."}, body)
		}

		assert.Equal(t, 3, log.Count(`level=WARN msg="Current user deleted during the request" id=`+userID.String()))
	})
}

// checkerFunc is a breach check that a test makes up.
type checkerFunc func()

func (f checkerFunc) IsBreached(context.Context, string) (bool, error) {
	f()

	return false, nil
}

// A user who loses access during a password change gets the 403 of their next request.
func TestUserBlockedDuringAPasswordChange(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		log := dbtest.NewLog()
		database := server.Open(t)

		var userID uuid.UUID

		a := testServices(t, database, checkerFunc(func() {
			if userID != (uuid.UUID{}) {
				assert.NoError(t, database.Users().Block(t.Context(), userID))
			}
		}), "a key of at least 32 characters..", log.Logger)

		user, err := a.users.CreateUser(t.Context(), service.UserCreate{
			Name: "Bia Souza", Email: "bia@example.com", Password: "Secret@123", Role: service.RoleUser,
		})
		require.NoError(t, err)

		pair, err := a.auth.Login(t.Context(), "bia@example.com", "Secret@123")
		require.NoError(t, err)

		userID = user.ID

		status, body := callJSON(t, a.handler(a.routes()), http.MethodPut, "/users/me/password", pair.AccessToken,
			`{"current_password": "Secret@123", "new_password": "Novo@12345"}`)
		assert.Equal(t, http.StatusForbidden, status)
		assert.Equal(t, map[string]any{"detail": "User is blocked."}, body)
	})
}

// What an admin does leaves its events in the log, and nothing secret: no password, hash, token nor invite.
func TestNothingSecretIsLoggedByTheAdmin(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		log := dbtest.NewLog()
		database, adminID, a := loginServer(t, server, log)
		handler := a.handler(a.routes())

		_, err := database.Users().Update(t.Context(), adminID, repository.UserChanges{Role: service.RoleAdmin})
		require.NoError(t, err)

		pair, err := a.auth.Login(t.Context(), "bia@example.com", "Secret@123")
		require.NoError(t, err)

		send := func(status int, method, path, token, content string) map[string]any {
			t.Helper()

			answered, body := callJSON(t, handler, method, path, token, content)
			require.Equal(t, status, answered, "%s %s: %v", method, path, body)

			return body
		}
		text := func(body map[string]any, name string) string {
			t.Helper()

			value, isText := body[name].(string)
			require.True(t, isText, name)

			return value
		}
		login := pair.AccessToken

		personal := send(http.StatusCreated, http.MethodPost, "/users/me/tokens", login, `{"name": "hidden name", "scope": "read:write"}`)
		token := text(personal, "token")
		created := send(http.StatusCreated, http.MethodPost, "/users", token, `{"name": "Pia Nunes", "email": "pia@example.com"}`)
		userID := text(created, "id")
		path := "/users/" + userID
		invite := text(send(http.StatusCreated, http.MethodPost, path+"/invite", login, ""), "invite")

		send(http.StatusUnprocessableEntity, http.MethodPost, "/auth/accept-invite", "", `{"invite": "`+invite+`", "password": "Password1!"}`)
		send(http.StatusNoContent, http.MethodPost, "/auth/accept-invite", "", `{"invite": "`+invite+`", "password": "Hidden@123"}`)
		send(http.StatusBadRequest, http.MethodPost, "/auth/accept-invite", "", `{"invite": "`+invite+`", "password": "Hidden@123"}`)

		pia, err := database.Users().GetByEmail(t.Context(), "pia@example.com")
		require.NoError(t, err)

		send(http.StatusForbidden, http.MethodPut, path, token, `{"password": "Hidden@456"}`)
		send(http.StatusOK, http.MethodPut, path, login, `{"name": "Pia Lima", "password": "Hidden@456"}`)
		send(http.StatusUnprocessableEntity, http.MethodPut, path, login, `{"password": "Password1!"}`)
		send(http.StatusConflict, http.MethodPut, path, login, `{"email": "bia@example.com"}`)
		send(http.StatusConflict, http.MethodPost, path+"/invite", login, "")
		send(http.StatusOK, http.MethodPatch, path+"/inactivate", token, "")
		send(http.StatusOK, http.MethodPatch, path+"/reactivate", token, "")
		send(http.StatusOK, http.MethodPatch, path+"/unblock", token, "")
		send(http.StatusOK, http.MethodGet, "/users?limit=1", token, "")
		send(http.StatusNoContent, http.MethodDelete, path, token, "")
		send(http.StatusNotFound, http.MethodDelete, path+"%0Aforged", token, "")
		send(http.StatusConflict, http.MethodDelete, "/users/"+adminID.String(), token, "")
		send(http.StatusBadRequest, http.MethodPut, "/users/me/password", login, `{"current_password": "Hidden@789", "new_password": "Hidden@000"}`)
		send(http.StatusNoContent, http.MethodPut, "/users/me/password", login, `{"current_password": "Secret@123", "new_password": "Hidden@000"}`)
		send(http.StatusNoContent, http.MethodDelete, "/users/me/tokens/"+text(personal, "id"), login, "")
		send(http.StatusNotFound, http.MethodDelete, "/users/me/tokens/"+text(personal, "id"), login, "")
		send(http.StatusUnauthorized, http.MethodGet, "/users/me", token, "")

		for _, secret := range []string{
			"Secret@", "Hidden@", "Password1!", "hidden name", token, invite, sha256Hex(token), sha256Hex(invite), login,
			pia.PasswordHash, "dum_pat_", "dum_inv_", "$2a$",
		} {
			assert.NotContains(t, log.String(), secret)
		}

		admin, tokenID := adminID.String(), text(personal, "id")

		for _, event := range []string{
			`level=INFO msg="Personal token created" id=` + admin + ` token_id=` + tokenID + ` scope=read:write`,
			`level=INFO msg="User created" id=` + userID + ` email=pia@example.com role=user is_pending=true`,
			`level=INFO msg="Invite created" id=` + userID,
			`level=WARN msg="Breached password refused" action=invite`,
			`level=INFO msg="Password set with an invite" id=` + userID,
			`level=WARN msg="Rejected invite" reason="unknown invite"`,
			`level=WARN msg="Personal token denied" id=` + admin + ` reason="A personal token cannot set a password."`,
			`level=INFO msg="User updated" id=` + userID + ` fields="[name password]"`,
			`level=WARN msg="Breached password refused" action=update`,
			`level=WARN msg=Conflict action=update reason="Email 'bia@example.com' is already in use." email=bia@example.com`,
			`level=WARN msg=Conflict action=invite`,
			`level=INFO msg="User inactivated" id=` + userID,
			`level=INFO msg="User reactivated" id=` + userID,
			`level=INFO msg="User unblocked" id=` + userID,
			`level=DEBUG msg="Users listed" total=2 limit=1 offset=0`,
			`level=INFO msg="User deleted" id=` + userID,
			`level=WARN msg="User not found" action=delete id="` + userID + `\nforged"`,
			`level=WARN msg=Conflict action=delete`,
			`level=WARN msg="Wrong current password on a password change" id=` + admin,
			`level=INFO msg="Password changed" id=` + admin,
			`level=INFO msg="Personal token revoked" id=` + admin + ` token_id=` + tokenID,
			`level=WARN msg="Personal token not found" id=` + admin,
			`level=WARN msg="Rejected bearer token" reason="revoked personal token"`,
		} {
			assert.Equal(t, 1, log.Count(event), event)
		}
	})
}

// An ID in a path that is too long is cut in the log, as a username is, and the answer still shows all of it.
func TestLongIDIsCutInTheLog(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		log := dbtest.NewLog()
		database, adminID, a := loginServer(t, server, log)

		_, err := database.Users().Update(t.Context(), adminID, repository.UserChanges{Role: service.RoleAdmin})
		require.NoError(t, err)

		pair, err := a.auth.Login(t.Context(), "bia@example.com", "Secret@123")
		require.NoError(t, err)

		unknown, last := strings.Repeat("é", 2000), strings.Repeat("urn:", 500)+adminID.String()
		handler := a.handler(a.routes())

		for _, request := range []struct {
			method, path, shown string
			status              int
		}{
			{http.MethodGet, "/users/" + url.PathEscape(unknown), unknown, http.StatusNotFound},
			{http.MethodDelete, "/users/" + last, last, http.StatusConflict},
			{http.MethodPost, "/users/" + last + "/invite", last, http.StatusConflict},
		} {
			status, body := callJSON(t, handler, request.method, request.path, pair.AccessToken, "")
			assert.Equal(t, request.status, status)
			assert.Contains(t, body["detail"], request.shown)
		}

		assert.Equal(t, 1, log.Count(`msg="User not found" action=get id=`+strings.Repeat("é", 254)+"\n"))
		assert.Equal(t, 2, log.Count("msg=Conflict"))

		for line := range strings.Lines(log.String()) {
			assert.Less(t, len(line), 1000)
		}
	})
}

// A time is in UTC, with six decimals or, at a whole second, none.
func TestShowTime(t *testing.T) {
	zone := time.FixedZone("test", -3*60*60)

	for nanoseconds, expected := range map[int]string{
		0:           "2026-01-01T15:00:00Z",
		999:         "2026-01-01T15:00:00Z", // the databases store microseconds
		120_000_000: "2026-01-01T15:00:00.120000Z",
		1_000:       "2026-01-01T15:00:00.000001Z",
	} {
		assert.Equal(t, expected, showTime(time.Date(2026, 1, 1, 12, 0, 0, nanoseconds, zone)))
	}
}

// What is not UTF-8 is replaced as Python does it: the expected texts are those of
// `bytes.decode("utf-8", "replace")`.
func TestReplaceInvalid(t *testing.T) {
	for text, expected := range map[string]string{
		"bia é \U0001f986": "bia é \U0001f986",
		"\xff\xff":         "��",
		"\xf0\x9f\x98":     "�",
		"\xf0\x9f\x98a":    "�a",
		"\xed\xa0\x80":     "���",
		"\xe2\x82\xe2\x82": "��",
		"\xc3\xc3\xa9":     "�é",
		"\xf4\x90\x80\x80": "����",
		"� stays \xe2!":    "� stays �!",
	} {
		assert.Equal(t, expected, replaceInvalid(text), "%q", text)
	}
}
