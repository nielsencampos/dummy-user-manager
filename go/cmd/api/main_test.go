package main

import (
	"context"
	"errors"
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strconv"
	"strings"
	"testing"
	"time"

	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"

	"dummy-user-manager/internal/config"
	"dummy-user-manager/internal/dbtest"
	"dummy-user-manager/internal/service"
)

func TestMain(m *testing.M) { dbtest.Main(m) }

// setEnv sets what the API needs to start on a database, and returns its address.
func setEnv(t *testing.T, databaseURL string) string {
	t.Helper()

	free, err := (&net.ListenConfig{}).Listen(t.Context(), "tcp", "127.0.0.1:0")
	require.NoError(t, err)
	require.NoError(t, free.Close())

	address := free.Addr().String()
	_, port, err := net.SplitHostPort(address)
	require.NoError(t, err)

	for name, value := range map[string]string{
		"DATABASE_URL":            databaseURL,
		"JWT_SECRET_KEY":          strings.Repeat("k", 32),
		"PORT":                    port,
		"HOST":                    "",
		"LOG_LEVEL":               "DEBUG",
		"BREACHED_PASSWORD_CHECK": "off",
		"ADMIN_NAME":              "Ana Admin",
		"ADMIN_EMAIL":             "ana@example.com",
		"ADMIN_PASSWORD":          "Admin@1234",
	} {
		t.Setenv(name, value)
	}

	return "http://" + address
}

func get(t *testing.T, address string) (int, error) {
	t.Helper()

	request, err := http.NewRequestWithContext(t.Context(), http.MethodGet, address, nil)
	require.NoError(t, err)

	response, err := http.DefaultClient.Do(request)
	if err != nil {
		return 0, err
	}

	return response.StatusCode, response.Body.Close()
}

// The whole program: it starts on a migrated database, creates the first admin, logs them in, and stops.
func TestRun(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		server.Open(t) // empties the tables at the end
		base := setEnv(t, server.URL)
		log := dbtest.NewLog()

		ctx, stop := context.WithCancel(t.Context())
		ended := make(chan error, 1)

		go func() { ended <- run(ctx, log) }()

		require.Eventually(t, func() bool {
			status, err := get(t, base+"/health/ready")

			return err == nil && status == http.StatusOK
		}, time.Minute, 50*time.Millisecond)

		form := url.Values{"username": {"ana@example.com"}, "password": {"Admin@1234"}}.Encode()
		request, err := http.NewRequestWithContext(
			t.Context(), http.MethodPost, base+"/auth/token", strings.NewReader(form),
		)
		require.NoError(t, err)
		request.Header.Set("Content-Type", "application/x-www-form-urlencoded")

		response, err := http.DefaultClient.Do(request)
		require.NoError(t, err)
		require.NoError(t, response.Body.Close())
		assert.Equal(t, http.StatusOK, response.StatusCode)

		stop()
		require.NoError(t, <-ended)

		_, err = get(t, base+"/health")
		require.Error(t, err)

		for _, event := range []string{
			"Starting up", "Database pool open", "First admin created", "Listening", "User logged in", "Shutting down",
		} {
			assert.Equal(t, 1, log.Count(event), event)
		}
	})
}

// "::" is every address, IPv4 and IPv6: how a pod answers in any cluster.
func TestRunListensOnBothFamilies(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		server.Open(t)
		base := setEnv(t, server.URL)
		t.Setenv("HOST", "::")

		ctx, stop := context.WithCancel(t.Context())
		ended := make(chan error, 1)

		go func() { ended <- run(ctx, io.Discard) }()

		for _, address := range []string{base, strings.Replace(base, "127.0.0.1", "[::1]", 1)} {
			assert.Eventually(t, func() bool {
				status, err := get(t, address+"/health")

				return err == nil && status == http.StatusOK
			}, time.Minute, 50*time.Millisecond, address)
		}

		stop()
		require.NoError(t, <-ended)
	})
}

func TestRunRefusesToStart(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		setEnv(t, server.Empty(t))

		err := run(t.Context(), io.Discard)

		var wrong *config.Error

		require.ErrorAs(t, err, &wrong)
		assert.Contains(t, wrong.Message, "The database has no schema")

		busy, err := (&net.ListenConfig{}).Listen(t.Context(), "tcp", "127.0.0.1:0")
		require.NoError(t, err)

		defer func() { _ = busy.Close() }()

		server.Open(t)
		setEnv(t, server.URL)

		tcp, isTCP := busy.Addr().(*net.TCPAddr)
		require.True(t, isTCP)
		t.Setenv("PORT", strconv.Itoa(tcp.Port))
		assert.ErrorContains(t, run(t.Context(), io.Discard), "cannot listen on 127.0.0.1")

		t.Setenv("PORT", "zero")
		assert.EqualError(t, run(t.Context(), io.Discard), "PORT must be a positive integer, got 'zero'.")
	})
}

// What the operator chose reaches the service: with the check off by mistake, every breached password would pass
// and nothing would say so.
func TestUserRules(t *testing.T) {
	for _, mode := range []config.BreachCheckMode{config.BreachCheckEnforce, config.BreachCheckWarn, config.BreachCheckOff} {
		assert.Equal(
			t, service.UserRules{MaxLoginAttempts: 7, BreachCheck: mode, BcryptCost: 12},
			userRules(config.Settings{MaxLoginAttempts: 7, BreachCheck: mode}),
		)
	}
}

// A client that never ends its request is given up: docs/architecture.md says after how long.
func TestSlowClientsHaveALimit(t *testing.T) {
	server := newServer(http.NotFoundHandler(), dbtest.Quiet)

	assert.Equal(t, 10*time.Second, server.ReadHeaderTimeout)
	assert.Equal(t, time.Minute, server.ReadTimeout)
}

// A request in progress when the program is told to stop gets its answer.
func TestRequestInProgressEndsWell(t *testing.T) {
	listener, err := (&net.ListenConfig{}).Listen(t.Context(), "tcp", "127.0.0.1:0")
	require.NoError(t, err)

	var (
		arrived, release = make(chan struct{}), make(chan struct{})
		served, answered = make(chan error, 1), make(chan int, 1)
	)

	handler := http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		close(arrived)
		<-release

		if r.Context().Err() == nil {
			w.WriteHeader(http.StatusTeapot)
		}
	})
	ctx, stop := context.WithCancel(t.Context())

	go func() { served <- serve(ctx, listener, handler, dbtest.Quiet) }()
	go func() {
		status, err := get(t, "http://"+listener.Addr().String())
		answered <- status

		assert.NoError(t, err)
	}()

	<-arrived
	stop()

	select {
	case err := <-served:
		t.Fatalf("it stopped with a request in progress: %v", err)
	case <-time.After(200 * time.Millisecond):
	}

	close(release)
	assert.Equal(t, http.StatusTeapot, <-answered)
	assert.NoError(t, <-served)
}

// Headers of a normal size pass, and 1 MB of them is a 431 before the API sees the request.
func TestLargeHeadersAreRefused(t *testing.T) {
	listener, err := (&net.ListenConfig{}).Listen(t.Context(), "tcp", "127.0.0.1:0")
	require.NoError(t, err)

	served := make(chan error, 1)
	ctx, stop := context.WithCancel(t.Context())
	handler := http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) { w.WriteHeader(http.StatusTeapot) })

	go func() { served <- serve(ctx, listener, handler, dbtest.Quiet) }()

	for size, expected := range map[int]string{8 * 1024: "418", 1024 * 1024: "431"} {
		connection, err := (&net.Dialer{}).DialContext(t.Context(), "tcp", listener.Addr().String())
		require.NoError(t, err)

		// The server may answer and close before it got everything, so an error here says nothing.
		_, _ = io.WriteString(connection, "GET / HTTP/1.1\r\nHost: x\r\nX-Large: "+strings.Repeat("a", size)+"\r\n\r\n")

		status := make([]byte, len("HTTP/1.1 418"))
		_, err = io.ReadFull(connection, status)
		require.NoError(t, err)
		assert.Equal(t, "HTTP/1.1 "+expected, string(status))
		require.NoError(t, connection.Close())
	}

	stop()
	assert.NoError(t, <-served)
}

// A listener that breaks ends the program with its error.
func TestServeStopsWhenTheListenerBreaks(t *testing.T) {
	err := serve(t.Context(), brokenListener{}, http.NotFoundHandler(), dbtest.Quiet)

	assert.ErrorIs(t, err, errBroken)
}

var errBroken = errors.New("broken")

type brokenListener struct{}

func (brokenListener) Accept() (net.Conn, error) { return nil, errBroken }
func (brokenListener) Close() error              { return nil }
func (brokenListener) Addr() net.Addr            { return &net.TCPAddr{} }

// What Docker runs in the image: it is fine only when the API of the same container answers 200.
func TestHealthcheck(t *testing.T) {
	status := http.StatusOK
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path == "/health" {
			w.WriteHeader(status)
		} else {
			w.WriteHeader(http.StatusNotFound)
		}
	}))
	_, port, err := net.SplitHostPort(server.Listener.Addr().String())
	require.NoError(t, err)
	t.Setenv("PORT", port)

	require.NoError(t, healthcheck(t.Context(), io.Discard))

	status = http.StatusServiceUnavailable
	require.EqualError(t, healthcheck(t.Context(), io.Discard), "/health answered 503")

	server.Close()
	require.Error(t, healthcheck(t.Context(), io.Discard))
}
