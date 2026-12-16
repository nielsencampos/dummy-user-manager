// Package api is the HTTP layer: the routes, who may call them, what they take and what they answer. It calls
// the services and has no business rule and no SQL.
package api

import (
	"context"
	"errors"
	"log/slog"
	"net/http"
	"strings"

	"dummy-user-manager/internal/service"
)

// Dependencies is what the API needs from outside.
type Dependencies struct {
	Auth           *service.AuthService
	Users          *service.UserService
	PersonalTokens *service.PersonalTokenService
	Invites        *service.InviteService
	// Ping runs a query on the database, for the readiness check.
	Ping    func(ctx context.Context) error
	Version string // shown in /openapi.json
	Log     *slog.Logger
}

type api struct {
	auth           *service.AuthService
	users          *service.UserService
	personalTokens *service.PersonalTokenService
	invites        *service.InviteService
	readiness      *readiness
	contract       []byte
	log            *slog.Logger
	// authenticate is auth's. The tests of the access rules replace it.
	authenticate authenticator
}

// authenticator tells who is behind a bearer token.
type authenticator func(ctx context.Context, token string) (service.Identity, error)

// New makes the handler of the whole API.
func New(dependencies Dependencies) (http.Handler, error) {
	a, err := newAPI(dependencies)
	if err != nil {
		return nil, err
	}

	return a.handler(a.routes()), nil
}

func newAPI(dependencies Dependencies) (*api, error) {
	contract, err := contractOf(dependencies.Version)
	if err != nil {
		return nil, err
	}

	return &api{
		auth:           dependencies.Auth,
		users:          dependencies.Users,
		personalTokens: dependencies.PersonalTokens,
		invites:        dependencies.Invites,
		readiness:      newReadiness(dependencies.Ping),
		contract:       contract,
		log:            dependencies.Log,
		authenticate:   dependencies.Auth.Authenticate,
	}, nil
}

// handler puts the middleware around the routes.
func (a *api) handler(routes []route) http.Handler {
	return secureHeaders(a.recoverPanics(a.limitBody(finishWhatStarted(newRouter(a, routes)))))
}

// call is a request that passed every check, as a handler gets it.
type call struct {
	request  *http.Request
	identity service.Identity // who sent it; empty on a public route
	body     values           // the fields of the JSON body
	query    values           // the fields of the query
}

// endpoint runs the checks of a route, in the order of the contract, and then its handler: the body as JSON,
// the token, the owner, the scope, the role, the fields of the body and of the query, and a password sent with a
// personal token.
func (a *api) endpoint(route route) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		answer, err := a.run(route, r)
		if err != nil {
			a.sendError(w, r, err)

			return
		}

		a.send(w, answer)
	}
}

func (a *api) run(route route, r *http.Request) (reply, error) {
	var (
		content body
		call    = call{request: r}
		err     error
	)

	if route.body != nil {
		if content, err = readJSONBody(r); err != nil {
			return reply{}, err
		}
	}

	if !route.access.public {
		if call.identity, err = a.identify(route.access, r); err != nil {
			return reply{}, err
		}
	}

	if route.body != nil {
		if call.body, err = content.validateJSON(route.body); err != nil {
			return reply{}, err
		}
	}

	if call.query, err = validateQuery(r, route.query); err != nil {
		return reply{}, err
	}

	// On every route: a leaked token that sets a password could get a login, and outlive its revocation.
	if call.identity.Scope != service.ScopeNone && call.body.text("password") != "" {
		return reply{}, a.deny("Personal token denied", call.identity.User.ID, "A personal token cannot set a password.")
	}

	return route.handle(call)
}

// identify finds who sent a request and whether they may call the route.
func (a *api) identify(access access, r *http.Request) (service.Identity, error) {
	scheme, token, _ := strings.Cut(r.Header.Get("Authorization"), " ")

	if !strings.EqualFold(scheme, "bearer") {
		return service.Identity{}, &httpError{http.StatusUnauthorized, "Not authenticated"}
	}

	identity, err := a.authenticate(r.Context(), strings.TrimSpace(token))
	if err != nil {
		return service.Identity{}, a.tokenError("Rejected bearer token", "Access denied", err)
	}

	userID := identity.User.ID

	switch {
	case identity.Scope == service.ScopeRead && r.Method != http.MethodGet:
		return service.Identity{}, a.deny("Personal token denied", userID, "This personal token is read-only.")
	case identity.Scope != service.ScopeNone && !access.orToken:
		return service.Identity{}, a.deny(
			"Personal token denied", userID, "A personal token is not accepted here: log in instead.",
		)
	case access.admin && identity.User.Role != service.RoleAdmin:
		return service.Identity{}, a.deny("Admin route denied", userID, "Admin role required.")
	}

	return identity, nil
}

// deny logs a request that the user may not make, and gives its 403.
func (a *api) deny(event string, userID any, detail string) error {
	a.log.Warn(event, "id", userID, "reason", detail)

	return &httpError{http.StatusForbidden, detail}
}

// tokenError turns what the services say about a token, an access or a refresh one, into an answer: 401 for
// the token and 403 for its owner.
func (a *api) tokenError(rejected, denied string, err error) error {
	var (
		invalid  *service.InvalidTokenError
		blocked  *service.UserBlockedError
		inactive *service.UserInactiveError
	)

	switch {
	case errors.As(err, &invalid):
		a.log.Warn(rejected, "reason", invalid.Reason)

		return &httpError{http.StatusUnauthorized, invalid.Error()}
	case errors.As(err, &blocked):
		return a.deny(denied, blocked.UserID, blocked.Error())
	case errors.As(err, &inactive):
		return a.deny(denied, inactive.UserID, inactive.Error())
	default:
		return err
	}
}
