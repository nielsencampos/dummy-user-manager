package api

import (
	"bytes"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"errors"
	"maps"
	"net/http"
	"net/http/httptest"
	"net/url"
	"os"
	"path/filepath"
	"regexp"
	"slices"
	"strings"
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

// The frozen behavior of the API: each case in api/cases is a request with the exact answer that the Python
// API gives, and this one must give the same. See docs/contract.md.

func TestMain(m *testing.M) { dbtest.Main(m) }

// contractSetup is api/cases/setup.json: what every case starts from.
type contractSetup struct {
	Users []struct {
		ID           uuid.UUID `json:"id"`
		Name         string    `json:"name"`
		Email        string    `json:"email"`
		Password     string    `json:"password"`
		PasswordHash string    `json:"password_hash"`
		Role         string    `json:"role"`
		IsActive     bool      `json:"is_active"`
		IsBlocked    bool      `json:"is_blocked"`
		IsPending    bool      `json:"is_pending"`
		CreatedAt    time.Time `json:"created_at"`
		UpdatedAt    time.Time `json:"updated_at"`
	} `json:"users"`
	PersonalTokens []struct {
		ID         uuid.UUID  `json:"id"`
		UserID     uuid.UUID  `json:"user_id"`
		Name       string     `json:"name"`
		Token      string     `json:"token"`
		Scope      string     `json:"scope"`
		CreatedAt  time.Time  `json:"created_at"`
		ExpiresAt  time.Time  `json:"expires_at"`
		LastUsedAt *time.Time `json:"last_used_at"`
		RevokedAt  *time.Time `json:"revoked_at"`
	} `json:"personal_tokens"`
	RefreshTokens []struct {
		Token     string     `json:"token"`
		UserID    uuid.UUID  `json:"user_id"`
		ExpiresAt time.Time  `json:"expires_at"`
		RevokedAt *time.Time `json:"revoked_at"`
	} `json:"refresh_tokens"`
	Invites []struct {
		Invite    string    `json:"invite"`
		UserID    uuid.UUID `json:"user_id"`
		ExpiresAt time.Time `json:"expires_at"`
	} `json:"invites"`
	Settings      map[string]string `json:"settings"`
	Authorization map[string]string `json:"authorization"`
	Headers       map[string]string `json:"headers"`
	Placeholders  map[string]string `json:"placeholders"`
}

type contractRequest struct {
	Method  string            `json:"method"`
	Path    string            `json:"path"`
	As      string            `json:"as"`
	JSON    json.RawMessage   `json:"json"`
	Body    *string           `json:"body"`
	Base64  *string           `json:"base64"`
	Headers map[string]string `json:"headers"`
	Status  int               `json:"status"` // of a request in `before`, when it must not succeed
}

type contractAnswer struct {
	Status  int                `json:"status"`
	Headers map[string]*string `json:"headers"`
	Body    any                `json:"body"`
}

type contractCase struct {
	Name     string            `json:"name"`
	Before   []contractRequest `json:"before"`
	Request  contractRequest   `json:"request"`
	Response contractAnswer    `json:"response"`
}

func readJSONFile(t *testing.T, path string, target any) {
	t.Helper()

	content, err := os.ReadFile(path) //nolint:gosec // a file of this repository
	require.NoError(t, err)

	decoder := json.NewDecoder(bytes.NewReader(content))
	decoder.UseNumber() // so that 1 and 1.0 stay different
	require.NoError(t, decoder.Decode(target), path)
}

func loadSetup(t *testing.T) contractSetup {
	t.Helper()

	var setup contractSetup

	readJSONFile(t, filepath.Join(dbtest.Root(), "api", "cases", "setup.json"), &setup)

	return setup
}

func loadCases(t *testing.T) []contractCase {
	t.Helper()

	files, err := filepath.Glob(filepath.Join(dbtest.Root(), "api", "cases", "*.json"))
	require.NoError(t, err)

	var all []contractCase

	for _, file := range files {
		if filepath.Base(file) == "setup.json" {
			continue
		}

		var cases []contractCase

		readJSONFile(t, file, &cases)
		all = append(all, cases...)
	}

	require.Greater(t, len(all), 1400)

	return all
}

func sha256Hex(text string) string {
	sum := sha256.Sum256([]byte(text))

	return hex.EncodeToString(sum[:])
}

// insert stores the rows of the setup. The passwords are hashed again at bcrypt's lowest cost: the real
// hashes would take most of the time of the suite, and TestHashesOfTheSetup reads those.
func (s contractSetup) insert(t *testing.T, database *repository.Database) {
	t.Helper()

	execute := func(query string, args ...any) {
		_, err := database.Execute(t.Context(), query, args...)
		require.NoError(t, err)
	}
	optional := func(moment *time.Time) any {
		if moment == nil {
			return nil
		}

		return *moment
	}

	for _, user := range s.Users {
		hash, err := bcrypt.GenerateFromPassword([]byte(user.Password), bcrypt.MinCost)
		require.NoError(t, err)

		execute(
			"INSERT INTO users (id, name, email, password, role, is_active, is_blocked, is_pending, created_at, "+
				"updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
			user.ID, user.Name, user.Email, string(hash), user.Role, user.IsActive, user.IsBlocked, user.IsPending,
			user.CreatedAt, user.UpdatedAt,
		)
	}

	for _, token := range s.PersonalTokens {
		execute(
			"INSERT INTO personal_access_tokens (id, user_id, name, token_hash, scope, created_at, expires_at, "+
				"last_used_at, revoked_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
			token.ID, token.UserID, token.Name, sha256Hex(token.Token), token.Scope, token.CreatedAt, token.ExpiresAt,
			optional(token.LastUsedAt), optional(token.RevokedAt),
		)
	}

	for _, token := range s.RefreshTokens {
		execute(
			"INSERT INTO refresh_tokens (token_hash, user_id, expires_at, revoked_at) VALUES (?, ?, ?, ?)",
			sha256Hex(token.Token), token.UserID, token.ExpiresAt, optional(token.RevokedAt),
		)
	}

	for _, invite := range s.Invites {
		execute(
			"INSERT INTO user_invites (user_id, invite_hash, expires_at) VALUES (?, ?, ?)",
			invite.UserID, sha256Hex(invite.Invite), invite.ExpiresAt,
		)
	}
}

// contractRunner sends the cases to a real server, over a socket, as any client would.
type contractRunner struct {
	setup   contractSetup
	known   map[string]bool // the texts of the setup, which are the same on every run
	server  *httptest.Server
	client  *http.Client
	handler http.Handler // of the case that is running
}

func newContractRunner(t *testing.T) *contractRunner {
	t.Helper()

	runner := &contractRunner{setup: loadSetup(t), known: map[string]bool{}}

	var everything any

	readJSONFile(t, filepath.Join(dbtest.Root(), "api", "cases", "setup.json"), &everything)
	runner.collect(everything)

	runner.server = httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		runner.handler.ServeHTTP(w, r)
	}))
	t.Cleanup(runner.server.Close)

	runner.client = runner.server.Client()
	runner.client.CheckRedirect = func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }

	return runner
}

// collect keeps every text inside a JSON value.
func (c *contractRunner) collect(value any) {
	switch value := value.(type) {
	case string:
		c.known[value] = true
	case []any:
		for _, item := range value {
			c.collect(item)
		}
	case map[string]any:
		for _, item := range value {
			c.collect(item)
		}
	}
}

// services puts the real services on a database, with the settings of the setup.
func (c *contractRunner) services(
	t *testing.T, database *repository.Database,
) (*service.UserService, *service.AuthService) {
	t.Helper()

	users, err := service.NewUserService(database, nil, service.UserRules{
		MaxLoginAttempts: 5, BreachCheck: config.BreachCheckOff, BcryptCost: bcrypt.MinCost,
	}, dbtest.Quiet)
	require.NoError(t, err)

	tokens := service.NewTokenService(database, config.Auth{
		SecretKey:          config.Secret(c.setup.Settings["JWT_SECRET_KEY"]),
		AccessTokenMinutes: 15,
		RefreshTokenDays:   7,
	}, time.Now, dbtest.Quiet)

	return users, service.NewAuthService(database, users, tokens, dbtest.Quiet)
}

func (c *contractRunner) api(t *testing.T, database *repository.Database) *api {
	t.Helper()

	_, auth := c.services(t, database)

	a, err := newAPI(Dependencies{Auth: auth, Ping: database.Ping, Version: "test", Log: dbtest.Quiet})
	require.NoError(t, err)

	return a
}

// send sends a request exactly as it is written, and describes the answer.
func (c *contractRunner) send(t *testing.T, request contractRequest) contractAnswer {
	t.Helper()

	var content []byte

	headers := http.Header{}

	if request.As != "" {
		require.Contains(t, c.setup.Authorization, request.As)
		headers.Set("Authorization", c.setup.Authorization[request.As])
	}

	switch {
	case request.JSON != nil:
		content = request.JSON

		headers.Set("Content-Type", "application/json")
	case request.Body != nil:
		content = []byte(*request.Body)
	case request.Base64 != nil:
		var err error

		content, err = base64.StdEncoding.DecodeString(*request.Base64)
		require.NoError(t, err)
	}

	for name, value := range request.Headers {
		headers.Set(name, value)
	}

	base, err := url.Parse(c.server.URL)
	require.NoError(t, err)

	message, err := http.NewRequestWithContext(
		t.Context(), request.Method, c.server.URL, bytes.NewReader(content),
	)
	require.NoError(t, err)

	// Opaque goes out untouched, where a parsed path would be written again.
	message.URL = &url.URL{Scheme: base.Scheme, Host: base.Host, Opaque: request.Path}
	message.Header = headers

	response, err := c.client.Do(message)
	require.NoError(t, err)

	defer func() { _ = response.Body.Close() }()

	return c.describe(t, response)
}

// Each server writes these its own way.
var ignoredHeaders = []string{"content-length", "date", "server"}

// describe writes an answer as the cases do: the status, the headers that differ from the setup's (null for
// one that is missing) and the body.
func (c *contractRunner) describe(t *testing.T, response *http.Response) contractAnswer {
	t.Helper()

	headers := map[string]*string{}

	for name := range response.Header {
		value := response.Header.Get(name)
		name = strings.ToLower(name)

		switch name {
		case "allow":
			methods := strings.Split(value, ", ")
			slices.Sort(methods)

			value = strings.Join(methods, ", ")
		case "location":
			value = strings.Replace(value, c.server.URL, "<base>", 1)
		}

		if !slices.Contains(ignoredHeaders, name) && c.setup.Headers[name] != value {
			headers[name] = &value
		}
	}

	for name := range c.setup.Headers {
		if response.Header.Values(name) == nil {
			headers[name] = nil
		}
	}

	answer := contractAnswer{Status: response.StatusCode}

	if len(headers) > 0 {
		answer.Headers = headers
	}

	var content bytes.Buffer

	_, err := content.ReadFrom(response.Body)
	require.NoError(t, err)

	switch {
	case content.Len() == 0:
	case response.Header.Get("Content-Type") == contentJSON:
		decoder := json.NewDecoder(&content)
		decoder.UseNumber()
		require.NoError(t, decoder.Decode(&answer.Body))

		answer.Body = c.generalize(t, answer.Body)
	default:
		answer.Body = content.String()
	}

	return answer
}

// generalize puts the placeholder in place of what differs on every run: a new ID, a time or a token.
func (c *contractRunner) generalize(t *testing.T, value any) any {
	t.Helper()

	switch value := value.(type) {
	case []any:
		for i, item := range value {
			value[i] = c.generalize(t, item)
		}
	case map[string]any:
		for key, item := range value {
			value[key] = c.generalize(t, item)
		}
	case string:
		if c.known[value] {
			return value
		}

		for name, pattern := range c.setup.Placeholders {
			if regexp.MustCompile(pattern).MatchString(value) {
				return name
			}
		}
	}

	return value
}

// assertAnswer compares an answer with the one of the case, as JSON.
func assertAnswer(t *testing.T, expected, actual contractAnswer) {
	t.Helper()

	if expected.Body == "<any>" {
		actual.Body = expected.Body
	}

	text := func(answer contractAnswer) string {
		content, err := json.MarshalIndent(answer, "", " ")
		require.NoError(t, err)

		return string(content)
	}

	assert.Equal(t, text(expected), text(actual))
}

// operation is a route of the contract, such as "GET /users/{user_id}".
type operation struct {
	name   string
	method string
	path   *regexp.Regexp
}

// contractOperations lists the routes of the contract, in its order.
func contractOperations(t *testing.T) []operation {
	t.Helper()

	// A map has no order, so the paths are read one by one.
	var contract struct {
		Paths json.RawMessage `json:"paths"`
	}

	require.NoError(t, json.Unmarshal(contractFile, &contract))

	decoder := json.NewDecoder(bytes.NewReader(contract.Paths))
	_, err := decoder.Token() // the opening brace
	require.NoError(t, err)

	var operations []operation

	for decoder.More() {
		path, err := decoder.Token()
		require.NoError(t, err)

		var methods map[string]json.RawMessage

		require.NoError(t, decoder.Decode(&methods))

		template, isText := path.(string)
		require.True(t, isText)

		pattern := regexp.MustCompile(`\\\{\w+\\\}`).ReplaceAllString(regexp.QuoteMeta(template), "[^/]+")

		for _, method := range slices.Sorted(maps.Keys(methods)) {
			method = strings.ToUpper(method)

			operations = append(operations, operation{
				method + " " + template, method, regexp.MustCompile("^" + pattern + "$"),
			})
		}
	}

	require.Len(t, operations, 21)

	return operations
}

// operationsOf finds the routes that decide the answer of a request: the one that takes it or, for a 405 or a
// 307, every one with that path. None is a 404 of any router.
func operationsOf(t *testing.T, request contractRequest, operations []operation) []string {
	t.Helper()

	raw, _, _ := strings.Cut(request.Path, "?")
	path, err := url.PathUnescape(raw)
	require.NoError(t, err)

	var sharing []string

	for _, operation := range operations {
		if operation.path.MatchString(path) && operation.method == request.Method {
			return []string{operation.name}
		}

		if operation.path.MatchString(path) || operation.path.MatchString(strings.TrimRight(path, "/")) {
			sharing = append(sharing, operation.name)
		}
	}

	return sharing
}

// errUndo makes Run undo what a case wrote.
var errUndo = errors.New("undo the case")

// TestContract runs every case whose route exists. The other ones are counted by route in pending_test.go,
// which fails when a route that exists leaves a case out.
func TestContract(t *testing.T) {
	operations := contractOperations(t)
	cases := loadCases(t)

	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		runner := newContractRunner(t)
		database := server.Open(t)
		runner.setup.insert(t, database)

		ran := 0

		for _, current := range cases {
			if firstPending(operationsOf(t, current.Request, operations)) != "" {
				continue
			}

			ran++

			t.Run(current.Name, func(t *testing.T) {
				err := database.Run(t.Context(), func(tx *repository.Database) error {
					a := runner.api(t, tx)
					runner.handler = a.handler(a.routes())

					for _, request := range current.Before {
						runner.before(t, tx, request, operations)
					}

					assertAnswer(t, current.Response, runner.send(t, current.Request))

					return errUndo
				})
				require.ErrorIs(t, err, errUndo)
			})
		}

		t.Logf("%d of %d cases ran", ran, len(cases))
	})
}

// before sends a request that a case needs first. The ones of a route that does not exist yet are all
// `POST /users`, and the service does what that route will do.
func (c *contractRunner) before(
	t *testing.T, tx *repository.Database, request contractRequest, operations []operation,
) {
	t.Helper()

	if pending := firstPending(operationsOf(t, request, operations)); pending != "" {
		require.Equal(t, "POST /users", pending)
		c.createUser(t, tx, request)

		return
	}

	status := c.send(t, request).Status

	if request.Status != 0 {
		require.Equal(t, request.Status, status)
	} else {
		require.Less(t, status, http.StatusMultipleChoices)
	}
}

func (c *contractRunner) createUser(t *testing.T, tx *repository.Database, request contractRequest) {
	t.Helper()

	sent, err := parseJSON(request.JSON)
	require.NoError(t, err)

	accepted, err := body{value: sent}.validateJSON(userCreate)
	require.NoError(t, err)

	users, _ := c.services(t, tx)
	_, err = users.CreateUser(t.Context(), service.UserCreate{
		Name:     accepted.text("name"),
		Email:    accepted.text("email"),
		Password: config.Secret(accepted.text("password")),
		Role:     service.RoleUser,
	})
	require.NoError(t, err)
}

// TestHashesOfTheSetup reads the hashes that Python made, at the real cost.
func TestHashesOfTheSetup(t *testing.T) {
	for _, user := range loadSetup(t).Users {
		if !user.IsPending {
			assert.NoError(t, bcrypt.CompareHashAndPassword([]byte(user.PasswordHash), []byte(user.Password)), user.Name)
		}

		cost, err := bcrypt.Cost([]byte(user.PasswordHash))
		require.NoError(t, err)
		assert.Equal(t, service.BcryptCost, cost)
	}
}
