package api

import (
	"context"
	"errors"
	"fmt"
	"net/http"
	"runtime/debug"
	"strings"
)

// secureHeaders adds the security headers to every answer, the errors included. HSTS belongs to whoever
// ends the TLS, the ingress.
func secureHeaders(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		headers := w.Header()
		headers.Set("X-Content-Type-Options", "nosniff")
		headers.Set("X-Frame-Options", "DENY")
		headers.Set("Referrer-Policy", "no-referrer")
		headers.Set("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")

		// These answers carry tokens or personal data: no cache may keep them.
		if strings.HasPrefix(r.URL.Path, "/auth/") || strings.HasPrefix(r.URL.Path, "/users") {
			headers.Set("Cache-Control", "no-store")
		}

		next.ServeHTTP(w, r)
	})
}

// recoverPanics turns a bug into a 500. The log has the type of the panic and where it was, never its
// value, which may have come from the request.
func (a *api) recoverPanics(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		defer func() {
			failure := recover()
			if failure == nil {
				return
			}

			// net/http's own way to end a request.
			if err, isError := failure.(error); isError && errors.Is(err, http.ErrAbortHandler) {
				panic(failure)
			}

			a.log.Error("Panic", "method", r.Method, "path", cut(r.URL.Path, maxLogged),
				"type", fmt.Sprintf("%T", failure), "stack", string(debug.Stack()))
			a.sendUnexpected(w)
		}()

		next.ServeHTTP(w, r)
	})
}

// finishWhatStarted keeps a request going when its client leaves. net/http would cancel it, and so could
// the client: one that sends a wrong password and closes its side of the connection would stop the count of
// failed logins and guess for free. What has started ends, as in the Python API, and each write is a
// transaction, so nothing is ever left halfway.
func finishWhatStarted(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		next.ServeHTTP(w, r.WithContext(context.WithoutCancel(r.Context())))
	})
}
