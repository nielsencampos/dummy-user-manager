package api

import "net/http"

// access is who may call a route. The zero value is the safe one: somebody who logged in, with a personal
// token refused. So a new route that says nothing never takes a personal token.
type access struct {
	public bool // anybody: no token is read
	// orToken also takes a personal token whose scope allows the method. Never on a route that shows or sets
	// a credential: a leaked token could then get a login and outlive its revocation.
	orToken bool
	admin   bool // only an admin
}

// route is one line of the table of routes.
type route struct {
	method string
	path   string // as in the contract, such as /users/{user_id}
	access access
	// body has the fields of the JSON body, when the route takes one, and query those of the query.
	body  []field
	query []field
	// alsoHead takes HEAD too. Only the pages of the documentation do.
	alsoHead bool
	handle   handler
}

// handler answers a call whose token and body were already checked.
type handler func(call call) (reply, error)

// routes is every route of the API, in the order of the Python one: the order decides the Allow of a 405.
// What phase 2b still has to add is in pending_test.go.
func (a *api) routes() []route {
	public := access{public: true}

	return []route{
		{method: http.MethodGet, path: "/openapi.json", access: public, alsoHead: true, handle: a.openAPI},
		{method: http.MethodGet, path: "/docs", access: public, alsoHead: true, handle: page(docsPage)},
		{
			method: http.MethodGet, path: "/docs/oauth2-redirect", access: public, alsoHead: true,
			handle: page(oauth2RedirectPage),
		},
		{method: http.MethodGet, path: "/redoc", access: public, alsoHead: true, handle: page(redocPage)},

		{method: http.MethodPost, path: "/auth/token", access: public, handle: a.login},
		{method: http.MethodPost, path: "/auth/refresh", access: public, body: refreshTokenRequest, handle: a.refresh},
		{method: http.MethodPost, path: "/auth/logout", access: public, body: refreshTokenRequest, handle: a.logout},

		{method: http.MethodGet, path: "/health", access: public, handle: a.health},
		{method: http.MethodGet, path: "/health/ready", access: public, handle: a.ready},
	}
}
