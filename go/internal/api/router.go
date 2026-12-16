package api

import (
	"fmt"
	"net/http"
	"net/url"
	"path"
	"strings"
)

// router finds the route of a request with http.ServeMux, and gives the answers that ServeMux would give its
// own way: 404, 405 and the 307 of a trailing slash, as Starlette does in the Python API.
type router struct {
	api    *api
	mux    *http.ServeMux
	routes []route
}

func newRouter(a *api, routes []route) *router {
	mux := http.NewServeMux()

	for _, route := range routes {
		mux.Handle(route.pattern(), a.endpoint(route))
	}

	return &router{api: a, mux: mux, routes: routes}
}

// pattern is how ServeMux names the route.
func (r route) pattern() string { return r.method + " " + r.path }

// matches tells whether a route is the one that takes a method and a path, and gives the path to serve it with.
//
// A path whose end is fixed, such as /users/me, may have one line feed after it: Starlette ends its patterns in
// `$`, which allows one. At the end of an ID it is part of the ID.
func (rt *router) matches(route route, method, path string) (served string, isMatch bool) {
	if !strings.HasSuffix(route.path, "}") {
		path = strings.TrimSuffix(path, "\n")
	}

	_, pattern := rt.mux.Handler(&http.Request{Method: method, URL: &url.URL{Path: path}})

	return path, pattern == route.pattern()
}

// find tells whether a route takes a request, and the path to serve it with. When only the method is wrong, it
// gives the methods that the first route with that path takes. They are not every method of the path: GET for
// /users, which also takes POST. The contract keeps that.
func (rt *router) find(method, requestPath string) (served string, found bool, allowed string) {
	// ServeMux would redirect a path such as /users//me to a clean one.
	if !strings.HasPrefix(requestPath, "/") || path.Clean(requestPath) != requestPath {
		return "", false, ""
	}

	for _, route := range rt.routes {
		// For ServeMux a GET route takes HEAD. Here only a few do.
		isHead := method == http.MethodHead

		if served, isMatch := rt.matches(route, method, requestPath); isMatch && (!isHead || route.alsoHead) {
			return served, true, ""
		}
	}

	for _, route := range rt.routes {
		if _, isMatch := rt.matches(route, route.method, requestPath); isMatch {
			if route.alsoHead {
				return "", false, route.method + ", " + http.MethodHead
			}

			return "", false, route.method
		}
	}

	return "", false, ""
}

// ServeHTTP implements http.Handler.
func (rt *router) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	// The path is matched once decoded, as Starlette does: %2F is a slash.
	r.URL.RawPath = ""

	served, found, allowed := rt.find(r.Method, r.URL.Path)

	switch {
	case found:
		r.URL.Path = served
		rt.mux.ServeHTTP(w, r)
	case allowed != "":
		w.Header().Set("Allow", allowed)
		rt.api.sendError(w, r, &httpError{http.StatusMethodNotAllowed, "Method Not Allowed"})
	case rt.redirects(w, r):
	default:
		rt.api.sendError(w, r, &httpError{http.StatusNotFound, "Not Found"})
	}
}

// redirects sends a path with a slash too many to the one without it, when that one exists. The Location has no
// scheme and no host: behind a proxy that ends the TLS this server only knows `http`, and the client would send
// the request again in the clear, a login with its password for one.
func (rt *router) redirects(w http.ResponseWriter, r *http.Request) bool {
	trimmed := strings.TrimRight(r.URL.Path, "/")

	if trimmed == r.URL.Path {
		return false
	}

	if _, found, allowed := rt.find(r.Method, trimmed); !found && allowed == "" {
		return false
	}

	target := strings.NewReplacer("?", "%3F", "#", "%23").Replace(replaceInvalid(trimmed))

	if r.URL.RawQuery != "" {
		target += "?" + r.URL.RawQuery
	}

	w.Header().Set("Location", quoteLocation(target))
	w.WriteHeader(http.StatusTemporaryRedirect)

	return true
}

// quoteLocation escapes an address as Starlette does. It leaves a `%` alone, where url.URL would escape it.
func quoteLocation(address string) string {
	const untouched = ":/%#?=@[]!$&'()*+,;_.-~"

	var out strings.Builder

	for _, char := range []byte(address) {
		isPlain := char >= '0' && char <= '9' || char >= 'a' && char <= 'z' || char >= 'A' && char <= 'Z' ||
			strings.IndexByte(untouched, char) >= 0

		if isPlain {
			out.WriteByte(char)
		} else {
			fmt.Fprintf(&out, "%%%02X", char)
		}
	}

	return out.String()
}
