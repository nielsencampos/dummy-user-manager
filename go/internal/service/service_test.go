package service

import (
	"context"
	"sync"
	"sync/atomic"
	"testing"
	"time"
	"uuid"

	"github.com/stretchr/testify/require"
	"golang.org/x/crypto/bcrypt"

	"dummy-user-manager/internal/config"
	"dummy-user-manager/internal/dbtest"
	"dummy-user-manager/internal/repository"
)

func TestMain(m *testing.M) { dbtest.Main(m) }

const (
	adminEmail   = "admin@example.com"
	userEmail    = "bia@example.com"
	goodPassword = "Secret@123"
	badPassword  = "Wrong@1234"
	secretKey    = config.Secret("test-secret-key-that-is-long-enough-for-hs256-0123456789")
)

func testAuth() config.Auth {
	return config.Auth{SecretKey: secretKey, AccessTokenMinutes: 15, RefreshTokenDays: 7}
}

// clock is a time that the tests move.
type clock struct {
	lock    sync.Mutex
	current time.Time
}

func (c *clock) now() time.Time {
	c.lock.Lock()
	defer c.lock.Unlock()

	return c.current
}

func (c *clock) advance(days int) {
	c.lock.Lock()
	defer c.lock.Unlock()

	c.current = c.current.AddDate(0, 0, days)
}

// world is the services on a real database, as one replica of the API has them.
type world struct {
	*AuthService

	invites *InviteService
	clock   *clock
	log     *dbtest.Log
}

// newWorld makes the services, with passwords that are cheap to hash.
func newWorld(t *testing.T, server dbtest.Server) *world {
	t.Helper()

	log := dbtest.NewLog()
	database := server.OpenWithLog(t, log.Logger)
	clock := &clock{current: time.Date(2026, 1, 1, 12, 0, 0, 0, time.UTC)}

	users, err := NewUserService(database, nil, UserRules{
		MaxLoginAttempts: 3, BreachCheck: config.BreachCheckOff, BcryptCost: bcrypt.MinCost,
	}, log.Logger)
	require.NoError(t, err)

	tokens := NewTokenService(database, testAuth(), clock.now, log.Logger)

	personalTokens := NewPersonalTokenService(database, clock.now, log.Logger)

	return &world{
		AuthService: NewAuthService(database, users, tokens, personalTokens, log.Logger),
		invites:     NewInviteService(database, users, clock.now, log.Logger),
		clock:       clock,
		log:         log,
	}
}

func (w *world) create(t *testing.T, email, role string) User {
	t.Helper()

	user, err := w.users.CreateUser(t.Context(), UserCreate{
		Name: "Bia Souza", Email: email, Password: goodPassword, Role: role,
	})
	require.NoError(t, err)

	return user
}

// createPending creates a user without a password.
func (w *world) createPending(t *testing.T, email, role string) User {
	t.Helper()

	user, err := w.users.CreateUser(t.Context(), UserCreate{Name: "Pia Nunes", Email: email, Role: role})
	require.NoError(t, err)

	return user
}

// invite makes an invite for a pending user.
func (w *world) invite(t *testing.T, userID uuid.UUID) config.Secret {
	t.Helper()

	invite, _, err := w.invites.Create(t.Context(), userID)
	require.NoError(t, err)

	return invite
}

// personalToken makes a token of 90 days for a user.
func (w *world) personalToken(t *testing.T, userID uuid.UUID, scope Scope) string {
	t.Helper()

	_, token, err := w.personalTokens.Create(
		t.Context(), userID, PersonalTokenCreate{Name: "CI", Scope: scope, Days: DefaultPersonalTokenDays},
	)
	require.NoError(t, err)

	return token.Reveal()
}

// change writes to the user's row, with no rule in between.
func (w *world) change(t *testing.T, userID uuid.UUID, assignment string) {
	t.Helper()

	matched, err := w.database.Execute(t.Context(), "UPDATE users SET "+assignment+" WHERE id = ?", userID)
	require.NoError(t, err)
	require.EqualValues(t, 1, matched)
}

func (w *world) read(t *testing.T, userID uuid.UUID) repository.User {
	t.Helper()

	user, err := w.database.Users().GetByID(t.Context(), userID)
	require.NoError(t, err)

	return user
}

// liveTokens counts the refresh tokens that are not revoked.
func (w *world) liveTokens(t *testing.T) int {
	t.Helper()

	var count int

	require.NoError(t, w.database.QueryRow(
		t.Context(), []any{&count}, "SELECT COUNT(1) FROM refresh_tokens WHERE revoked_at IS NULL",
	))

	return count
}

// login logs in with the right password.
func (w *world) login(t *testing.T, email string) TokenPair {
	t.Helper()

	pair, err := w.Login(t.Context(), email, goodPassword)
	require.NoError(t, err)

	return pair
}

// afterCheck runs something right after the next comparison of a password, before its result is used.
func (w *world) afterCheck(work func()) {
	var once sync.Once

	w.users.hasher.compare = func(hash, password []byte) error {
		err := bcrypt.CompareHashAndPassword(hash, password)

		once.Do(work)

		return err
	}
}

// beforeHash runs something once, right before the next new password is hashed: after everything that was checked
// before the slow work. It takes the place of the breach check, the other slow step.
func (w *world) beforeHash(work func()) {
	var done atomic.Bool // and not a sync.Once: the work may set a password too

	w.users.rules.BreachCheck = config.BreachCheckEnforce
	w.users.breaches = breachCheckerFunc(func(context.Context, string) (bool, error) {
		if !done.Swap(true) {
			work()
		}

		return false, nil
	})
}

// attempt is a call in another goroutine: a second request, whose end the test looks at later.
type attempt struct{ ended chan error }

func start(call func() error) *attempt {
	a := &attempt{ended: make(chan error, 1)}

	go func() { a.ended <- call() }()

	return a
}

// isWaiting gives the call time to end, and tells whether something holds it back.
func (a *attempt) isWaiting() bool {
	select {
	case err := <-a.ended:
		a.ended <- err

		return false
	case <-time.After(time.Second):
		return true
	}
}

// endsByItself tells whether the call ends with nobody letting it go. The limit is only for a call that is
// held back: one that is not ends at once.
func (a *attempt) endsByItself() bool {
	select {
	case err := <-a.ended:
		a.ended <- err

		return true
	case <-time.After(10 * time.Second):
		return false
	}
}

// end waits for the call and returns its error.
func (a *attempt) end() error { return <-a.ended }

// inTransaction runs work in a transaction that stays open until work ends.
func (w *world) inTransaction(t *testing.T, work func(ctx context.Context, tx *repository.Database)) {
	t.Helper()

	require.NoError(t, w.database.Run(t.Context(), func(tx *repository.Database) error {
		work(t.Context(), tx)

		return nil
	}))
}
