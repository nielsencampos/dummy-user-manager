// Package dbtest gives the tests a real PostgreSQL and a real MySQL, as tests/conftest.py does for Python.
//
// The servers are those of TEST_DATABASE_URL and TEST_MYSQL_DATABASE_URL when they are set (the service
// containers of CI), or else throwaway containers from the pinned images. Each package of tests makes its own
// database on them, so that packages run at the same time, and the schema comes from the Python migrations:
// the tests need uv, and nothing in Go knows how to create a table.
package dbtest

import (
	"bytes"
	"context"
	"crypto/rand"
	"fmt"
	"log/slog"
	"net/url"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/stretchr/testify/require"
	"github.com/testcontainers/testcontainers-go"
	"github.com/testcontainers/testcontainers-go/modules/mysql"
	"github.com/testcontainers/testcontainers-go/modules/postgres"

	"dummy-user-manager/internal/config"
	"dummy-user-manager/internal/repository"
)

// The images of CI and of the Python tests: tests/test_pins.py compares them.
const (
	postgresImage = "postgres:19.0-alpine3.25@sha256:5ff02674c0b20dbb699e58729e56619dec69c9f3f691f303b629c0326f552c89"
	mysqlImage    = "mysql:9.7.4@sha256:2649e23cc0ddb47550b1d4159662390e43a2326a190ae40365479ef94bded9c0"
)

// The names of the two engines.
const (
	PostgreSQL = "postgresql"
	MySQL      = "mysql"
)

// Quiet is a log that goes nowhere.
var Quiet = slog.New(slog.DiscardHandler)

// server is a database server that the tests may use. Its URL names a database that always exists.
type server struct {
	name   string
	envURL string
	start  starter

	once     sync.Once
	adminURL string
	testURL  string // the database of this package, migrated
	err      error
}

var servers = []*server{
	{name: PostgreSQL, envURL: "TEST_DATABASE_URL", start: startPostgreSQL},
	{name: MySQL, envURL: "TEST_MYSQL_DATABASE_URL", start: startMySQL},
}

func startPostgreSQL(ctx context.Context, options ...testcontainers.ContainerCustomizer) (string, error) {
	options = append(options, postgres.BasicWaitStrategies(), postgres.WithUsername("test"),
		postgres.WithPassword("test"), postgres.WithDatabase("test"))

	container, err := postgres.Run(ctx, postgresImage, options...)
	if err != nil {
		return "", err
	}

	address, err := container.PortEndpoint(ctx, "5432/tcp", "")

	return "postgresql://test:test@" + address + "/test", err
}

func startMySQL(ctx context.Context, options ...testcontainers.ContainerCustomizer) (string, error) {
	// root, since the tests create databases.
	options = append(options, mysql.WithUsername("root"), mysql.WithPassword("test"), mysql.WithDatabase("test"))

	container, err := mysql.Run(ctx, mysqlImage, options...)
	if err != nil {
		return "", err
	}

	address, err := container.PortEndpoint(ctx, "3306/tcp", "")

	return "mysql://root:test@" + address + "/test", err
}

// starter starts a server and returns the URL of a database that it has.
type starter func(ctx context.Context, options ...testcontainers.ContainerCustomizer) (string, error)

// port starts a server of its own for a test, and returns its port on this machine.
func (s starter) port(t *testing.T, options []testcontainers.ContainerCustomizer) string {
	t.Helper()

	address, err := s(t.Context(), options...)
	require.NoError(t, err)

	target, err := url.Parse(address)
	require.NoError(t, err)

	return target.Port()
}

// StartPostgreSQL starts a server set up in a certain way. The user, the password and the database are `test`.
// It stops when the tests end.
func StartPostgreSQL(t *testing.T, options ...testcontainers.ContainerCustomizer) (port string) {
	t.Helper()

	return starter(startPostgreSQL).port(t, options)
}

// StartMySQL is the same for MySQL, whose user is root.
func StartMySQL(t *testing.T, options ...testcontainers.ContainerCustomizer) (port string) {
	t.Helper()

	return starter(startMySQL).port(t, options)
}

// prepare starts the server, if it must, and makes the database of this package.
func (s *server) prepare() {
	ctx := context.Background()

	if s.adminURL = os.Getenv(s.envURL); s.adminURL == "" {
		if s.adminURL, s.err = s.start(ctx); s.err != nil {
			return
		}
	}

	if s.testURL, s.err = s.create(ctx); s.err == nil {
		s.err = Migrate(s.testURL, "head")
	}
}

// create makes an empty database and returns its URL.
func (s *server) create(ctx context.Context) (string, error) {
	name := "go_" + strings.ToLower(rand.Text())

	if err := s.admin(ctx, "CREATE DATABASE "+name); err != nil {
		return "", err
	}

	target, err := url.Parse(s.adminURL)
	if err != nil {
		return "", err
	}

	target.Path = "/" + name

	return target.String(), nil
}

// drop deletes a database that create made.
func (s *server) drop(ctx context.Context, databaseURL string) error {
	target, err := url.Parse(databaseURL)
	if err != nil {
		return err
	}

	force := ""
	if s.name == PostgreSQL {
		force = " WITH (FORCE)"
	}

	return s.admin(ctx, "DROP DATABASE "+strings.TrimPrefix(target.Path, "/")+force)
}

func (s *server) admin(ctx context.Context, statement string) error {
	database, err := open(ctx, s.adminURL, Quiet)
	if err != nil {
		return err
	}

	defer func() { _ = database.Close() }()

	_, err = database.Execute(ctx, statement)

	return err
}

func open(ctx context.Context, databaseURL string, log *slog.Logger) (*repository.Database, error) {
	address, err := config.ParseDatabase(databaseURL, "")
	if err != nil {
		return nil, err
	}

	return repository.Open(ctx, address, log)
}

// Main runs the tests of a package and deletes the database it used.
func Main(m *testing.M) {
	code := m.Run()

	for _, server := range servers {
		if server.testURL != "" {
			if err := server.drop(context.Background(), server.testURL); err != nil {
				fmt.Fprintln(os.Stderr, err)
			}
		}
	}

	os.Exit(code)
}

// Root is the top directory of the repository.
func Root() string {
	_, file, _, _ := runtime.Caller(0)

	return filepath.Join(filepath.Dir(file), "..", "..", "..")
}

// Python runs a command of the Python project on a database, and returns what it printed.
func Python(databaseURL string, input []byte, arguments ...string) ([]byte, error) {
	ctx, cancel := context.WithTimeout(context.Background(), 2*time.Minute)
	defer cancel()

	var output, problems bytes.Buffer

	//nolint:gosec // the arguments are the tests' own
	command := exec.CommandContext(ctx, "uv", append([]string{"run", "--frozen"}, arguments...)...)
	command.Dir = Root()
	command.Env = append(os.Environ(), "DATABASE_URL="+databaseURL)
	command.Stdin = bytes.NewReader(input)
	command.Stdout, command.Stderr = &output, &problems

	if err := command.Run(); err != nil {
		return nil, fmt.Errorf("uv run %s: %w\n%s", strings.Join(arguments, " "), err, problems.String())
	}

	return output.Bytes(), nil
}

// Migrate takes a database to a revision of the Python migrations.
func Migrate(databaseURL, revision string) error {
	_, err := Python(databaseURL, nil, "python", "-c",
		"import sys; from dummy_user_manager.db import upgrade; upgrade(revision=sys.argv[1])", revision)

	return err
}

// Server is one of the two, as a test sees it.
type Server struct {
	Name string // PostgreSQL or MySQL
	URL  string // the migrated database
	*server
}

// Each runs a test once for each engine, or for the one in TEST_ENGINE.
func Each(t *testing.T, test func(t *testing.T, server Server)) {
	t.Helper()

	for _, server := range servers {
		t.Run(server.name, func(t *testing.T) {
			if only := os.Getenv("TEST_ENGINE"); only != "" && only != server.name {
				t.Skip("TEST_ENGINE is " + only)
			}

			server.once.Do(server.prepare)
			require.NoError(t, server.err)

			test(t, Server{server.name, server.testURL, server})
		})
	}
}

// Open opens a pool on the migrated database. The tables are empty at the end of the test.
func (s Server) Open(t *testing.T) *repository.Database {
	t.Helper()

	return s.OpenWithLog(t, Quiet)
}

// OpenWithLog is Open with a log that the test reads.
func (s Server) OpenWithLog(t *testing.T, log *slog.Logger) *repository.Database {
	t.Helper()

	database, err := open(t.Context(), s.URL, log)
	require.NoError(t, err)

	t.Cleanup(func() {
		_, err := database.Execute(context.Background(), "DELETE FROM users") // the rest goes with them
		require.NoError(t, err)
		require.NoError(t, database.Close())
	})

	return database
}

// Empty makes another database on the same server, with no schema, and deletes it after the test.
func (s Server) Empty(t *testing.T) string {
	t.Helper()

	databaseURL, err := s.create(t.Context())
	require.NoError(t, err)

	t.Cleanup(func() { require.NoError(t, s.drop(context.Background(), databaseURL)) })

	return databaseURL
}

// Log is a log that a test reads.
type Log struct {
	*slog.Logger

	lock  sync.Mutex
	lines bytes.Buffer
}

// NewLog makes an empty log that keeps every level.
func NewLog() *Log {
	log := &Log{}
	log.Logger = slog.New(slog.NewTextHandler(log, &slog.HandlerOptions{Level: slog.LevelDebug}))

	return log
}

// Write implements io.Writer.
func (l *Log) Write(line []byte) (int, error) {
	l.lock.Lock()
	defer l.lock.Unlock()

	return l.lines.Write(line)
}

// String returns everything logged so far.
func (l *Log) String() string {
	l.lock.Lock()
	defer l.lock.Unlock()

	return l.lines.String()
}

// Count tells how many lines have a text.
func (l *Log) Count(text string) int {
	count := 0

	for line := range strings.Lines(l.String()) {
		if strings.Contains(line, text) {
			count++
		}
	}

	return count
}
