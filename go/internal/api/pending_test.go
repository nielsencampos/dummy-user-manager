package api

import (
	"context"
	"maps"
	"net/http"
	"testing"
	"time"
	"uuid"

	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"

	"dummy-user-manager/internal/dbtest"
	"dummy-user-manager/internal/repository"
	"dummy-user-manager/internal/service"
)

// pendingCases is what phase 2b still owes: each route of the contract that does not exist yet, with how many
// cases wait for it. A case that needs several routes, such as a 405, counts for the first one missing. A
// route leaves this list when it enters the table in routes.go, and the list ends empty.
var pendingCases = map[string]int{
	"DELETE /users/me/tokens/{token_id}": 20,
	"DELETE /users/{user_id}":            18,
	"GET /users":                         114,
	"GET /users/me":                      57,
	"GET /users/me/tokens":               14,
	"GET /users/{user_id}":               41,
	"PATCH /users/{user_id}/inactivate":  18,
	"PATCH /users/{user_id}/reactivate":  19,
	"PATCH /users/{user_id}/unblock":     19,
	"POST /auth/accept-invite":           47,
	"POST /users":                        137,
	"POST /users/me/tokens":              147,
	"POST /users/{user_id}/invite":       18,
	"PUT /users/me":                      303,
	"PUT /users/me/password":             57,
	"PUT /users/{user_id}":               76,
}

func firstPending(operations []string) string {
	for _, operation := range operations {
		if _, isPending := pendingCases[operation]; isPending {
			return operation
		}
	}

	return ""
}

// TestPendingRoutes compares the list with the table of routes and with the cases, so a route that exists
// never leaves a case out.
func TestPendingRoutes(t *testing.T) {
	a := &api{}
	existing := map[string]bool{}

	for _, route := range a.routes() {
		existing[route.pattern()] = true
	}

	operations := contractOperations(t)
	missing := map[string]int{}

	for _, operation := range operations {
		if !existing[operation.name] {
			missing[operation.name] = 0
		}
	}

	for _, current := range loadCases(t) {
		for _, name := range operationsOf(t, current.Request, operations) {
			if _, isMissing := missing[name]; isMissing {
				missing[name]++

				break
			}
		}
	}

	assert.Equal(t, missing, pendingCases)
}

// statusReached is what the stand-in of a pending route answers: the request passed every check.
const statusReached = http.StatusTeapot

// pendingRoutes is the rest of the table as phase 2b will write it, with a stand-in for each handler. It
// proves today that the router, the access rules and the validation are right for the whole contract.
func pendingRoutes() []route {
	var (
		user         = access{}
		userOrToken  = access{orToken: true}
		admin        = access{admin: true}
		adminOrToken = access{admin: true, orToken: true}
	)

	routes := []route{
		{method: "POST", path: "/auth/accept-invite", access: access{public: true}, body: inviteAccept},
		{method: "GET", path: "/users/me/tokens", access: user},
		{method: "POST", path: "/users/me/tokens", access: user, body: personalTokenCreate},
		{method: "DELETE", path: "/users/me/tokens/{token_id}", access: user},
		{method: "GET", path: "/users/me", access: userOrToken},
		{method: "PUT", path: "/users/me", access: userOrToken, body: profileUpdate},
		{method: "PUT", path: "/users/me/password", access: user, body: passwordChange},
		{method: "GET", path: "/users", access: adminOrToken, query: userListQuery},
		{method: "GET", path: "/users/{user_id}", access: adminOrToken},
		{method: "POST", path: "/users", access: adminOrToken, body: userCreate},
		{method: "PUT", path: "/users/{user_id}", access: adminOrToken, body: userUpdate},
		{method: "POST", path: "/users/{user_id}/invite", access: admin},
		{method: "PATCH", path: "/users/{user_id}/inactivate", access: adminOrToken},
		{method: "PATCH", path: "/users/{user_id}/reactivate", access: adminOrToken},
		{method: "PATCH", path: "/users/{user_id}/unblock", access: adminOrToken},
		{method: "DELETE", path: "/users/{user_id}", access: adminOrToken},
	}

	for i := range routes {
		routes[i].handle = func(call call) (reply, error) {
			accepted := values{}
			maps.Copy(accepted, call.body)
			maps.Copy(accepted, call.query)

			return jsonReply(statusReached, accepted)
		}
	}

	return routes
}

// isDecidedBeforeTheHandler tells the answers that need no business rule.
func isDecidedBeforeTheHandler(answer contractAnswer) bool {
	body, _ := answer.Body.(map[string]any)
	detail, isText := body["detail"].(string)

	switch answer.Status {
	case http.StatusMethodNotAllowed, http.StatusTemporaryRedirect, http.StatusUnauthorized:
		return true
	case http.StatusNotFound:
		return body == nil || detail == "Not Found"
	case http.StatusUnprocessableEntity:
		return !isText
	case http.StatusBadRequest:
		return detail == "There was an error parsing the body"
	case http.StatusForbidden:
		return detail != "A personal token cannot set a password."
	default:
		return false
	}
}

// TestPendingCases runs the cases of the routes that do not exist yet against stand-ins. What is decided
// before a handler must be the whole answer already. Everything else must reach the handler, with the values
// that the answer shows.
func TestPendingCases(t *testing.T) {
	operations := contractOperations(t)
	cases := loadCases(t)

	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		runner := newContractRunner(t)
		database := server.Open(t)
		runner.setup.insert(t, database)

		a := runner.api(t, database)
		a.authenticate = runner.personalTokens(a.authenticate, database)
		runner.handler = a.handler(append(a.routes(), pendingRoutes()...))

		for _, current := range cases {
			if firstPending(operationsOf(t, current.Request, operations)) == "" {
				continue
			}

			t.Run(current.Name, func(t *testing.T) {
				actual := runner.send(t, current.Request)

				if isDecidedBeforeTheHandler(current.Response) {
					assertAnswer(t, current.Response, actual)

					return
				}

				require.Equal(t, statusReached, actual.Status, "%v", actual.Body)
				assertSameValues(t, current.Response.Body, actual.Body)
			})
		}
	})
}

// assertSameValues compares what the validation accepted with what the recorded answer shows of it.
func assertSameValues(t *testing.T, expected, actual any) {
	t.Helper()

	shown, _ := expected.(map[string]any)
	accepted, _ := actual.(map[string]any)

	for _, name := range []string{"name", "email", "role", "scope", "limit", "offset"} {
		value, isShown := shown[name]

		if accepted[name] != nil && isShown {
			assert.Equal(t, value, accepted[name], name)
		}
	}
}

// personalTokens knows the personal tokens of the setup, which phase 2b will find in the database.
func (c *contractRunner) personalTokens(
	accessTokens authenticator, database *repository.Database,
) authenticator {
	return func(ctx context.Context, token string) (service.Identity, error) {
		for _, known := range c.setup.PersonalTokens {
			isUsable := known.RevokedAt == nil && known.ExpiresAt.After(time.Now())

			if known.Token != token || !isUsable {
				continue
			}

			user, err := c.allowedUser(ctx, database, known.UserID)

			return service.Identity{User: user, Scope: service.Scope(known.Scope)}, err
		}

		return accessTokens(ctx, token)
	}
}

func (*contractRunner) allowedUser(
	ctx context.Context, database *repository.Database, userID uuid.UUID,
) (service.User, error) {
	row, err := database.Users().GetByID(ctx, userID)

	switch {
	case err != nil:
		return service.User{}, err
	case row.IsBlocked:
		return service.User{}, &service.UserBlockedError{UserID: userID}
	case !row.IsActive:
		return service.User{}, &service.UserInactiveError{UserID: userID}
	}

	return service.User{ID: row.ID, Role: row.Role}, nil
}
