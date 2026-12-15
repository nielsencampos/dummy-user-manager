package api

import (
	"bufio"
	"context"
	"crypto/sha512"
	"encoding/base64"
	"errors"
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"regexp"
	"strconv"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
	"time"
	"uuid"

	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"
	"golang.org/x/crypto/bcrypt"

	"dummy-user-manager/internal/config"
	"dummy-user-manager/internal/dbtest"
	"dummy-user-manager/internal/repository"
	"dummy-user-manager/internal/service"
)

// testAPI is the API with no database: each test replaces what it needs.
func testAPI(log *dbtest.Log) *api {
	return &api{
		log:       log.Logger,
		readiness: newReadiness(func(context.Context) error { return nil }),
		authenticate: func(context.Context, string) (service.Identity, error) {
			return service.Identity{}, &service.InvalidTokenError{Reason: "test"}
		},
	}
}

func get(handler http.Handler, method, path, token string) *httptest.ResponseRecorder {
	request := httptest.NewRequestWithContext(context.Background(), method, path, nil)
	request.Header.Set("Authorization", "Bearer "+token)

	recorder := httptest.NewRecorder()
	handler.ServeHTTP(recorder, request)

	return recorder
}

// Who gets in, by what a route says. A route that says nothing refuses a personal token, so phase 2b cannot
// open one by forgetting something.
func TestAccess(t *testing.T) {
	reached := func(call) (reply, error) { return jsonReply(http.StatusOK, nil) }
	a := testAPI(dbtest.NewLog())
	a.authenticate = func(_ context.Context, token string) (service.Identity, error) {
		role, scope, _ := strings.Cut(token, "/")

		return service.Identity{User: service.User{Role: role}, Scope: service.Scope(scope)}, nil
	}

	accesses := map[string]access{
		"/nothing":        {},
		"/token":          {orToken: true},
		"/admin":          {admin: true},
		"/admin-or-token": {admin: true, orToken: true},
	}

	var routes []route

	for path, access := range accesses {
		for _, method := range []string{http.MethodGet, http.MethodPost} {
			routes = append(routes, route{method: method, path: path, access: access, handle: reached})
		}
	}

	handler := a.handler(routes)

	// The routes that each caller reaches, with GET and with POST.
	for token, expected := range map[string]string{
		"user":             "GET /nothing, GET /token, POST /nothing, POST /token",
		"admin":            "GET /admin, GET /admin-or-token, GET /nothing, GET /token, POST /admin, POST /admin-or-token, POST /nothing, POST /token",
		"user/read":        "GET /token",
		"user/read:write":  "GET /token, POST /token",
		"admin/read":       "GET /admin-or-token, GET /token",
		"admin/read:write": "GET /admin-or-token, GET /token, POST /admin-or-token, POST /token",
		"user/something":   "GET /token, POST /token",
	} {
		var allowed []string

		for _, method := range []string{http.MethodGet, http.MethodPost} {
			for _, path := range []string{"/admin", "/admin-or-token", "/nothing", "/token"} {
				switch status := get(handler, method, path, token).Code; status {
				case http.StatusOK:
					allowed = append(allowed, method+" "+path)
				default:
					assert.Equal(t, http.StatusForbidden, status)
				}
			}
		}

		assert.Equal(t, expected, strings.Join(allowed, ", "), token)
	}
}

// The only routes with no token are the ones that have to be public.
func TestPublicRoutes(t *testing.T) {
	var public []string

	for _, route := range append((&api{}).routes(), pendingRoutes()...) {
		if route.access.public {
			public = append(public, route.pattern())
		}
	}

	assert.ElementsMatch(t, []string{
		"GET /openapi.json", "GET /docs", "GET /docs/oauth2-redirect", "GET /redoc", "GET /health",
		"GET /health/ready", "POST /auth/token", "POST /auth/refresh", "POST /auth/logout", "POST /auth/accept-invite",
	}, public)
}

// A bug and an unexpected error give the same 500, with the security headers and nothing about what happened.
func TestUnexpectedErrors(t *testing.T) {
	log := dbtest.NewLog()
	a := testAPI(log)

	handler := a.handler([]route{
		{method: http.MethodGet, path: "/users/panic", access: access{public: true}, handle: func(call) (reply, error) {
			panic("hidden value")
		}},
		{method: http.MethodGet, path: "/users/error", access: access{public: true}, handle: func(call) (reply, error) {
			return reply{}, &repository.Error{Reason: "SQLSTATE 08006"}
		}},
		{method: http.MethodGet, path: "/users/json", access: access{public: true}, handle: func(call) (reply, error) {
			return jsonReply(http.StatusOK, func() {})
		}},
	})

	for _, path := range []string{"/users/panic", "/users/error", "/users/json"} {
		answer := get(handler, http.MethodGet, path, "")

		assert.Equal(t, http.StatusInternalServerError, answer.Code)
		assert.Equal(t, "Internal Server Error", answer.Body.String())
		assert.Equal(t, http.Header{
			"Cache-Control":           {"no-store"},
			"Content-Length":          {"21"},
			"Content-Security-Policy": {"default-src 'none'; frame-ancestors 'none'"},
			"Content-Type":            {"text/plain; charset=utf-8"},
			"Referrer-Policy":         {"no-referrer"},
			"X-Content-Type-Options":  {"nosniff"},
			"X-Frame-Options":         {"DENY"},
		}, answer.Header())
	}

	assert.Equal(t, 1, log.Count(`msg=Panic method=GET path=/users/panic type=string`))
	assert.Equal(t, 1, log.Count(`SQLSTATE 08006`))
	assert.NotContains(t, log.String(), "hidden value")

	assert.PanicsWithError(t, http.ErrAbortHandler.Error(), func() {
		get(a.recoverPanics(http.HandlerFunc(func(http.ResponseWriter, *http.Request) {
			panic(http.ErrAbortHandler)
		})), http.MethodGet, "/", "")
	})
}

func TestReadiness(t *testing.T) {
	log := dbtest.NewLog()
	a := testAPI(log)
	handler := a.handler(a.routes())

	assert.Equal(t, http.StatusOK, get(handler, http.MethodGet, "/health/ready", "").Code)

	for _, test := range []struct {
		err    error
		reason string
	}{
		{&repository.Error{Reason: "connection refused"}, `reason="connection refused"`},
		{errors.New("hidden"), "reason=unknown"},
	} {
		a.readiness = newReadiness(func(context.Context) error { return test.err })

		answer := get(handler, http.MethodGet, "/health/ready", "")
		assert.Equal(t, http.StatusServiceUnavailable, answer.Code)
		assert.JSONEq(t, `{"detail": "Database unavailable."}`, answer.Body.String())
		assert.Equal(t, 1, log.Count(test.reason))
	}

	assert.NotContains(t, log.String(), "hidden")
}

// While the database hangs, the checks give up after 2 seconds and only one query stays behind. Once it
// answers, the next check is fine.
func TestReadinessOfADatabaseThatHangs(t *testing.T) {
	var queries atomic.Int32

	hanging := make(chan struct{})
	a := testAPI(dbtest.NewLog())
	a.readiness = newReadiness(func(context.Context) error {
		queries.Add(1)
		<-hanging

		return nil
	})
	handler := a.handler(a.routes())
	started := time.Now()

	var group sync.WaitGroup

	for range 20 {
		group.Go(func() {
			assert.Equal(t, http.StatusServiceUnavailable, get(handler, http.MethodGet, "/health/ready", "").Code)
		})
	}

	group.Wait()

	assert.GreaterOrEqual(t, time.Since(started), 2*time.Second)
	assert.Less(t, time.Since(started), 10*time.Second, "they do not wait for one another")
	assert.EqualValues(t, 1, queries.Load())

	assert.Equal(t, http.StatusOK, get(handler, http.MethodGet, "/health", "").Code, "the process is fine")
	close(hanging)
	assert.Equal(t, http.StatusOK, get(handler, http.MethodGet, "/health/ready", "").Code)
}

// The contract is served with the version of the program. The pages ask for an exact version of each script,
// with its hash, and the one of Swagger UI is the same in both.
func TestDocumentation(t *testing.T) {
	contract, err := contractOf(`4.0.0"x`)
	require.NoError(t, err)
	assert.Contains(t, string(contract), `"version":"4.0.0\"x"`)

	scripts := regexp.MustCompile(`(?:src|href)="(https://[^"]+)"\s+integrity="(sha384-[^"]+)"`)

	for _, page := range [][]byte{docsPage, redocPage, oauth2RedirectPage} {
		found := scripts.FindAllSubmatch(page, -1)

		assert.NotEmpty(t, found)
		assert.Len(t, found, strings.Count(string(page), "https://"), "every script has a hash")

		for _, script := range found {
			assert.Regexp(t, `@\d+\.\d+\.\d+/`, string(script[1]))

			hash, err := base64.StdEncoding.DecodeString(strings.TrimPrefix(string(script[2]), "sha384-"))
			require.NoError(t, err)
			assert.Len(t, hash, sha512.Size384)
		}
	}
}

// login makes the API on a real database, with one user, and returns what a test needs of it.
func loginServer(t *testing.T, server dbtest.Server, log *dbtest.Log) (*repository.Database, uuid.UUID, *api) {
	t.Helper()

	database := server.Open(t)

	users, err := service.NewUserService(database, nil, service.UserRules{
		MaxLoginAttempts: 5, BreachCheck: config.BreachCheckOff, BcryptCost: bcrypt.MinCost,
	}, log.Logger)
	require.NoError(t, err)

	user, err := users.CreateUser(t.Context(), service.UserCreate{
		Name: "Bia Souza", Email: "bia@example.com", Password: "Secret@123", Role: service.RoleUser,
	})
	require.NoError(t, err)

	tokens := service.NewTokenService(database, config.Auth{
		SecretKey: config.Secret(strings.Repeat("k", 32)), AccessTokenMinutes: 15, RefreshTokenDays: 7,
	}, time.Now, log.Logger)

	a, err := newAPI(Dependencies{
		Auth: service.NewAuthService(database, users, tokens, log.Logger), Ping: database.Ping, Version: "test",
		Log: log.Logger,
	})
	require.NoError(t, err)

	return database, user.ID, a
}

// A client that sends a wrong password and leaves does not escape the count. net/http cancels the request of a
// client that closes its side of the connection, which can still read the answer.
func TestWrongPasswordOfAClientThatLeaves(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		log := dbtest.NewLog()
		database, userID, a := loginServer(t, server, log)

		// The answer waits until the client has left for sure.
		left := make(chan struct{})
		inner := a.handler(a.routes())
		gone := http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			content, err := io.ReadAll(r.Body)
			assert.NoError(t, err)

			r.Body = io.NopCloser(strings.NewReader(string(content)))

			<-r.Context().Done()
			close(left)
			inner.ServeHTTP(w, r)
		})

		listening := httptest.NewServer(gone)
		defer listening.Close()

		connection, err := (&net.Dialer{}).DialContext(t.Context(), "tcp", listening.Listener.Addr().String())
		require.NoError(t, err)

		defer func() { _ = connection.Close() }()

		const form = "username=bia%40example.com&password=Wrong%401234"

		_, err = io.WriteString(connection, "POST /auth/token HTTP/1.1\r\nHost: x\r\nContent-Type: "+
			"application/x-www-form-urlencoded\r\nContent-Length: "+strconv.Itoa(len(form))+"\r\n\r\n"+form)
		require.NoError(t, err)

		tcp, isTCP := connection.(*net.TCPConn)
		require.True(t, isTCP)
		require.NoError(t, tcp.CloseWrite())

		<-left

		answer, err := http.ReadResponse(bufio.NewReader(connection), nil)
		require.NoError(t, err)
		require.NoError(t, answer.Body.Close())
		assert.Equal(t, http.StatusUnauthorized, answer.StatusCode)

		stored, err := database.Users().GetByID(t.Context(), userID)
		require.NoError(t, err)
		assert.Equal(t, 1, stored.FailedLoginAttempts)
	})
}

// Nothing secret goes to the log, with every level on: neither what a client sends nor what it gets.
func TestNothingSecretIsLogged(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		log := dbtest.NewLog()
		database, userID, a := loginServer(t, server, log)
		handler := a.handler(a.routes())

		post := func(path, contentType, content string) string {
			request := httptest.NewRequestWithContext(t.Context(), http.MethodPost, path, strings.NewReader(content))
			request.Header.Set("Content-Type", contentType)

			recorder := httptest.NewRecorder()
			handler.ServeHTTP(recorder, request)

			return recorder.Body.String()
		}
		login := func(email, password string) string {
			return post("/auth/token", "application/x-www-form-urlencoded", "username="+email+"&password="+password)
		}
		token := func(answer, name string) string {
			found := regexp.MustCompile(`"` + name + `":"([^"]+)"`).FindStringSubmatch(answer)
			require.Len(t, found, 2, answer)

			return found[1]
		}

		answer := login("bia@example.com", "Secret@123")
		refresh, access := token(answer, "refresh_token"), token(answer, "access_token")
		next := token(post("/auth/refresh", contentJSON, `{"refresh_token":"`+refresh+`"}`), "refresh_token")

		post("/auth/refresh", contentJSON, `{"refresh_token":"`+refresh+`"}`) // a reuse
		post("/auth/logout", contentJSON, `{"refresh_token":"`+next+`"}`)
		post("/auth/refresh", contentJSON, `{"refresh_token":"hidden-unknown"}`)
		post("/auth/refresh", contentJSON, `{"refresh_token":hidden-malformed`)
		login("bia@example.com%0Alevel%3DINFO+msg%3Dforged", "Hidden@123")
		login("bia@example.com", "Hidden@123")
		login(strings.Repeat("%C3%A9", 300), "Hidden@123")

		stored, err := database.Users().GetByID(t.Context(), userID)
		require.NoError(t, err)

		for _, secret := range []string{
			"Secret@123", "Hidden@123", "hidden", refresh, next, access, sha256Hex(refresh), stored.PasswordHash,
		} {
			assert.NotContains(t, log.String(), secret)
		}

		assert.Zero(t, log.Count("msg=forged\n"))
		assert.Equal(t, 1, log.Count(`level=WARN msg="Failed login attempt" email="bia@example.com\nlevel=INFO msg=forged"`))
		assert.Equal(t, 1, log.Count("email="+strings.Repeat("é", 254)+"\n"))
		assert.Equal(t, 1, log.Count(`level=WARN msg="Revoked refresh token reused; all tokens revoked" id=`+userID.String()))
		assert.Equal(t, 1, log.Count(`level=WARN msg="Rejected refresh token" reason="reused refresh token"`))
		assert.Equal(t, 1, log.Count(`level=INFO msg="User logged in" id=`+userID.String()))
		assert.Equal(t, 1, log.Count(`level=INFO msg="Tokens refreshed" id=`+userID.String()))
	})
}

// The limits of a multipart form, which no case has.
func TestMultipartLimits(t *testing.T) {
	part := func(name, content string) string {
		return "--XX\r\nContent-Disposition: form-data; " + name + "\r\n\r\n" + content + "\r\n"
	}

	for content, detail := range map[string]string{
		strings.Repeat(part(`name="a"`, ""), 1001):               "Too many fields. Maximum number of fields is 1000.",
		strings.Repeat(part(`name="a"; filename="b"`, ""), 1001): "Too many files. Maximum number of files is 1000.",
		part(`name="a"`, strings.Repeat("x", 1024*1024+1)):       "Part exceeded maximum size of 1024KB.",
		part(`name="a"`, "never ends")[:60]:                      "Invalid multipart data.",
	} {
		_, err := readMultipart(strings.NewReader(content+"--XX--\r\n"), "XX")

		var refused *httpError

		if assert.ErrorAs(t, err, &refused, detail) {
			assert.Equal(t, detail, refused.detail)
		}
	}

	_, err := readURLEncoded(strings.NewReader("a=" + strings.Repeat("x", 1024*1024)))
	assert.Error(t, err)

	_, err = readURLEncoded(errorReader{})
	assert.Error(t, err)
}

type errorReader struct{}

func (errorReader) Read([]byte) (int, error) { return 0, io.ErrUnexpectedEOF }

func TestFirstAdmin(t *testing.T) {
	admin := &config.Admin{Name: "Ana Admin", Email: "ANA@example.com", Password: "Admin@1234"}

	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		database := server.Open(t)

		// create runs the step of the startup, as a new replica would, and returns its error and its log.
		create := func(admin *config.Admin) (string, error) {
			log := dbtest.NewLog()

			users, err := service.NewUserService(database, breached{}, service.UserRules{
				MaxLoginAttempts: 5, BreachCheck: config.BreachCheckEnforce, BcryptCost: bcrypt.MinCost,
			}, log.Logger)
			require.NoError(t, err)

			err = CreateFirstAdmin(t.Context(), users, admin, log.Logger)

			return log.String(), err
		}
		set := func(assignment string) {
			_, err := database.Execute(t.Context(), "UPDATE users SET "+assignment)
			require.NoError(t, err)
		}

		log, err := create(nil)
		require.NoError(t, err)
		assert.Empty(t, log)

		_, err = create(&config.Admin{Name: "hidden", Email: "hidden", Password: "hidden"})
		require.EqualError(t, err, "ADMIN_NAME: Value error, Name must contain at least a first and last name, using "+
			"letters only.\nADMIN_EMAIL: Value error, Email must be a valid email address.\n"+
			"ADMIN_PASSWORD: String should have at least 8 characters")

		_, err = create(&config.Admin{Name: "Ana Admin", Email: "ana@example.com", Password: "Password1!"})
		require.EqualError(t, err, "ADMIN_PASSWORD: "+service.ErrBreachedPassword.Error())

		log, err = create(admin)
		require.NoError(t, err)
		assert.Contains(t, log, "First admin created from the environment")
		assert.Contains(t, log, "role=admin")

		user, err := database.Users().GetByEmail(t.Context(), "ana@example.com")
		require.NoError(t, err)
		assert.Equal(t, "admin", user.Role)

		for assignment, expected := range map[string]string{
			"is_blocked = TRUE": "ADMIN_* variables ignored", // blocked is still an admin
			"role = 'user'":     "No admin exists, and ADMIN_EMAIL belongs to a user",
			"is_pending = TRUE": "No admin exists, and ADMIN_EMAIL belongs to a user",
		} {
			set("role = 'admin', is_blocked = FALSE, is_pending = FALSE")
			set(assignment)

			log, err = create(admin)
			require.NoError(t, err)
			assert.Contains(t, log, expected, assignment)
		}

		// Two replicas that start together: one creates the admin, and the other goes on.
		_, err = database.Execute(t.Context(), "DELETE FROM users")
		require.NoError(t, err)

		var (
			group sync.WaitGroup
			logs  [4]string
		)

		for i := range logs {
			group.Go(func() {
				log, err := create(admin)
				assert.NoError(t, err)

				logs[i] = log
			})
		}

		group.Wait()

		assert.Equal(t, 1, strings.Count(strings.Join(logs[:], ""), "First admin created from the environment"))
	})
}

// breached knows one breached password.
type breached struct{}

func (breached) IsBreached(_ context.Context, password string) (bool, error) {
	return password == "Password1!", nil
}
