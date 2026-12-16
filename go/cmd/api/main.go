// Command api is the Go version of the Dummy User Manager API. It reads its settings from the environment,
// never creates the schema (the Python package's `migrate` does) and stops cleanly on SIGTERM.
package main

import (
	"context"
	"errors"
	"fmt"
	"io"
	"log/slog"
	"net"
	"net/http"
	"os"
	"os/signal"
	"strconv"
	"syscall"
	"time"

	"dummy-user-manager/internal/api"
	"dummy-user-manager/internal/client"
	"dummy-user-manager/internal/config"
	"dummy-user-manager/internal/repository"
	"dummy-user-manager/internal/service"
)

// version is set by the build: go build -ldflags "-X main.version=4.0.0" ./cmd/api.
var version = "dev"

const (
	// A client that sends its request too slowly is cut. A slow answer of the database is not: the limit of
	// the answer is far above what any request takes, and only frees a connection whose client stopped
	// reading.
	headerTimeout = 10 * time.Second
	requestTime   = 60 * time.Second
	answerTimeout = 5 * time.Minute
	idleTimeout   = 2 * time.Minute
	// Anybody can send headers, and net/http takes 1 MB of them: a thousand such requests at once were enough to kill
	// a pod of 256 MB. net/http adds 4 KB of its own to this.
	maxHeaderBytes = 16 * 1024
	// Below the 30 seconds that Kubernetes waits before it kills a pod.
	shutdownTimeout = 25 * time.Second
	healthTimeout   = 3 * time.Second
)

func main() {
	command := run

	// The image has no shell and no curl, so Docker's health check is this same program: `/api healthcheck`.
	if len(os.Args) == 2 && os.Args[1] == "healthcheck" {
		command = healthcheck
	}

	ctx, stop := signal.NotifyContext(context.Background(), syscall.SIGINT, syscall.SIGTERM)
	err := command(ctx, os.Stdout)

	stop()

	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}

// run starts the API and serves until the context ends. Every error it returns is safe to print.
func run(ctx context.Context, output io.Writer) (err error) {
	settings, err := config.Load()
	if err != nil {
		return err
	}

	log := slog.New(slog.NewTextHandler(output, &slog.HandlerOptions{Level: settings.LogLevel}))
	log.Info("Starting up Dummy User Manager", "version", version)

	database, err := repository.Open(ctx, settings.Database, log)
	if err != nil {
		return err
	}

	defer func() { err = errors.Join(err, database.Close()) }()

	if err := database.CheckSchema(ctx); err != nil {
		return err
	}

	handler, err := build(ctx, settings, database, log)
	if err != nil {
		return err
	}

	address := net.JoinHostPort(settings.Host, strconv.Itoa(settings.Port))

	// Every address, IPv4 and IPv6. Go does it with "::" too, but only where there is IPv6.
	if settings.Host == "::" {
		address = net.JoinHostPort("", strconv.Itoa(settings.Port))
	}

	listener, err := (&net.ListenConfig{}).Listen(ctx, "tcp", address)
	if err != nil {
		return fmt.Errorf("cannot listen on %s: %w", address, err)
	}

	return serve(ctx, listener, handler, log)
}

// healthcheck asks the API of this same container if it is up. It prints nothing when it is.
func healthcheck(ctx context.Context, _ io.Writer) error {
	port := os.Getenv("PORT")
	if port == "" {
		port = "8000"
	}

	ctx, cancel := context.WithTimeout(ctx, healthTimeout)
	defer cancel()

	address := "http://" + net.JoinHostPort("127.0.0.1", port) + "/health"

	//nolint:gosec // this machine, and the port that the operator chose
	request, err := http.NewRequestWithContext(ctx, http.MethodGet, address, nil)
	if err != nil {
		return err
	}

	response, err := http.DefaultClient.Do(request) //nolint:gosec // the same
	if err != nil {
		return err
	}

	if response.StatusCode != http.StatusOK {
		err = fmt.Errorf("/health answered %d", response.StatusCode)
	}

	return errors.Join(err, response.Body.Close())
}

// userRules gives the service what the operator chose. A check that is off by mistake says nothing, so a test
// compares it.
func userRules(settings config.Settings) service.UserRules {
	return service.UserRules{
		MaxLoginAttempts: settings.MaxLoginAttempts,
		BreachCheck:      settings.BreachCheck,
		BcryptCost:       service.BcryptCost,
	}
}

// build puts the layers together and creates the first admin.
func build(
	ctx context.Context, settings config.Settings, database *repository.Database, log *slog.Logger,
) (http.Handler, error) {
	users, err := service.NewUserService(database, client.NewPwnedPasswords(nil, version), userRules(settings), log)
	if err != nil {
		return nil, err
	}

	if err := api.CreateFirstAdmin(ctx, users, settings.Admin, log); err != nil {
		return nil, err
	}

	tokens := service.NewTokenService(database, settings.Auth, time.Now, log)
	personalTokens := service.NewPersonalTokenService(database, time.Now, log)

	return api.New(api.Dependencies{
		Auth:           service.NewAuthService(database, users, tokens, personalTokens, log),
		Users:          users,
		PersonalTokens: personalTokens,
		Invites:        service.NewInviteService(database, users, time.Now, log),
		Ping:           database.Ping,
		Version:        version,
		Log:            log,
	})
}

// newServer makes the server, with its limits for slow clients and large headers.
func newServer(handler http.Handler, log *slog.Logger) *http.Server {
	return &http.Server{
		Handler:           handler,
		ReadHeaderTimeout: headerTimeout,
		ReadTimeout:       requestTime,
		WriteTimeout:      answerTimeout,
		IdleTimeout:       idleTimeout,
		MaxHeaderBytes:    maxHeaderBytes,
		ErrorLog:          slog.NewLogLogger(log.Handler(), slog.LevelWarn),
	}
}

// serve answers requests until the context ends. Then it takes no new one, and waits for those in progress.
func serve(ctx context.Context, listener net.Listener, handler http.Handler, log *slog.Logger) error {
	server := newServer(handler, log)
	failed := make(chan error, 1)

	go func() { failed <- server.Serve(listener) }()

	log.Info("Listening", "address", listener.Addr().String())

	select {
	case err := <-failed:
		return err
	case <-ctx.Done():
	}

	log.Info("Shutting down Dummy User Manager")

	// The context that ended must not cut the requests in progress.
	waiting, cancel := context.WithTimeout(context.WithoutCancel(ctx), shutdownTimeout)
	defer cancel()

	if err := server.Shutdown(waiting); err != nil {
		return errors.Join(fmt.Errorf("requests still in progress after %s: %w", shutdownTimeout, err), server.Close())
	}

	return nil
}
