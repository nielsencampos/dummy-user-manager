package service

import (
	"encoding/json"
	"strings"
	"testing"
	"time"
	"uuid"

	"github.com/golang-jwt/jwt/v5"
	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"

	"dummy-user-manager/internal/dbtest"
	"dummy-user-manager/internal/repository"
)

func TestRefreshGivesANewPairOnce(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		w := newWorld(t, server)
		w.create(t, userEmail, RoleUser)

		first := w.login(t, userEmail)
		other := w.login(t, userEmail)

		second, err := w.Refresh(t.Context(), first.RefreshToken)
		require.NoError(t, err)
		assert.NotEqual(t, first.RefreshToken, second.RefreshToken)

		_, err = w.Refresh(t.Context(), first.RefreshToken)
		assertInvalidToken(t, err)

		for _, token := range []string{second.RefreshToken, other.RefreshToken} {
			_, err = w.Refresh(t.Context(), token)
			assertInvalidToken(t, err) // a reuse revokes every token of the user
		}
	})
}

func TestExpiredRefreshToken(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		w := newWorld(t, server)
		w.create(t, userEmail, RoleUser)

		old := w.login(t, userEmail).RefreshToken
		w.clock.advance(6)
		live := w.login(t, userEmail).RefreshToken
		w.clock.advance(1)

		_, err := w.Refresh(t.Context(), old)
		assertInvalidToken(t, err)
		assert.Equal(t, 2, w.liveTokens(t), "one that had only expired is no reuse")

		w.login(t, userEmail)
		assert.Equal(t, 2, w.liveTokens(t), "a login deletes the expired ones")

		_, err = w.Refresh(t.Context(), live)
		assert.NoError(t, err)
	})
}

// A user who may not log in gets no new pair, and the token that was sent stays revoked.
func TestRefreshOfWhoCannotLogIn(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		w := newWorld(t, server)
		user := w.create(t, userEmail, RoleUser)

		for state, expected := range map[string]error{
			"is_blocked = TRUE, is_active = FALSE": &UserBlockedError{},
			"is_active = FALSE":                    &UserInactiveError{},
		} {
			w.change(t, user.ID, "is_blocked = FALSE, is_active = TRUE")
			token := w.login(t, userEmail).RefreshToken
			w.change(t, user.ID, state)

			_, err := w.Refresh(t.Context(), token)
			require.Error(t, err)
			assert.Equal(t, expected.Error(), err.Error())
			assert.Zero(t, w.liveTokens(t))
		}
	})
}

func TestLogout(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		w := newWorld(t, server)
		w.create(t, userEmail, RoleUser)

		token := w.login(t, userEmail).RefreshToken

		require.NoError(t, w.Logout(t.Context(), token))
		require.NoError(t, w.Logout(t.Context(), token))
		require.NoError(t, w.Logout(t.Context(), "never issued"))

		_, err := w.Refresh(t.Context(), token)
		assertInvalidToken(t, err)
	})
}

// The user is read on every request, so losing access, or the account, ends an access token at once.
func TestAuthenticateReadsTheUser(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		w := newWorld(t, server)
		user := w.create(t, userEmail, RoleUser)
		token := w.login(t, userEmail).AccessToken

		w.change(t, user.ID, "role = 'admin'")

		identity, err := w.Authenticate(t.Context(), token)
		require.NoError(t, err)
		assert.Equal(t, RoleAdmin, identity.User.Role, "not the role in the token")

		w.change(t, user.ID, "is_blocked = TRUE")

		var blocked *UserBlockedError

		_, err = w.Authenticate(t.Context(), token)
		assert.ErrorAs(t, err, &blocked)

		_, err = w.database.Execute(t.Context(), "DELETE FROM users")
		require.NoError(t, err)

		_, err = w.Authenticate(t.Context(), token)
		assertInvalidToken(t, err)

		_, err = w.Authenticate(t.Context(), PersonalTokenPrefix+strings.Repeat("a", 43))
		assertInvalidToken(t, err)
	})
}

func TestAccessTokenClaims(t *testing.T) {
	clock := &clock{current: time.Date(2026, 1, 1, 12, 0, 0, 999, time.UTC)}
	tokens := NewTokenService(nil, testAuth(), clock.now, dbtest.Quiet)
	user := User{ID: uuid.NewV4(), Role: RoleAdmin}

	token, err := tokens.createAccessToken(user)
	require.NoError(t, err)

	content, err := jwt.NewParser().DecodeSegment(strings.Split(token, ".")[1])
	require.NoError(t, err)

	var claims map[string]any

	require.NoError(t, json.Unmarshal(content, &claims))
	assert.Len(t, claims, 6)
	assert.Equal(t, user.ID.String(), claims["sub"])
	assert.Equal(t, "admin", claims["role"])
	assert.Equal(t, "access", claims["type"])
	assert.InDelta(t, 1767268800, claims["iat"], 0)
	assert.InDelta(t, 1767268800+900, claims["exp"], 0)
	assert.NotEmpty(t, claims["jti"])

	found, err := tokens.DecodeAccessToken(token)
	require.NoError(t, err)
	assert.Equal(t, user.ID, found)

	clock.advance(1)

	_, err = tokens.DecodeAccessToken(token)
	assertInvalidToken(t, err)
}

func TestRefusedAccessTokens(t *testing.T) {
	now := time.Date(2026, 1, 1, 12, 0, 0, 0, time.UTC)
	tokens := NewTokenService(nil, testAuth(), func() time.Time { return now }, dbtest.Quiet)
	sign := func(method jwt.SigningMethod, key any, change func(claims jwt.MapClaims)) string {
		claims := jwt.MapClaims{
			"sub": uuid.NewV4().String(), "type": "access", "iat": now.Unix(), "exp": now.Unix() + 60,
		}
		change(claims)

		token, err := jwt.NewWithClaims(method, claims).SignedString(key)
		require.NoError(t, err)

		return token
	}
	key := []byte(secretKey.Reveal())
	nothing := func(jwt.MapClaims) {}

	_, err := tokens.DecodeAccessToken(sign(jwt.SigningMethodHS256, key, nothing))
	require.NoError(t, err)

	for name, token := range map[string]string{
		"no signature": sign(jwt.SigningMethodNone, jwt.UnsafeAllowNoneSignatureType, nothing),
		"HS512":        sign(jwt.SigningMethodHS512, key, nothing),
		"another key":  sign(jwt.SigningMethodHS256, []byte("another"), nothing),
		"audience":     sign(jwt.SigningMethodHS256, key, func(c jwt.MapClaims) { c["aud"] = "other" }),
		"not before":   sign(jwt.SigningMethodHS256, key, func(c jwt.MapClaims) { c["nbf"] = now.Unix() + 30 }),
		"no type":      sign(jwt.SigningMethodHS256, key, func(c jwt.MapClaims) { delete(c, "type") }),
		"no iat":       sign(jwt.SigningMethodHS256, key, func(c jwt.MapClaims) { delete(c, "iat") }),
		"no exp":       sign(jwt.SigningMethodHS256, key, func(c jwt.MapClaims) { delete(c, "exp") }),
		"no sub":       sign(jwt.SigningMethodHS256, key, func(c jwt.MapClaims) { delete(c, "sub") }),
		"not a JWT":    "abc",
	} {
		_, err := tokens.DecodeAccessToken(token)
		assertInvalidToken(t, err)
		assert.Equal(t, "Invalid or expired token.", err.Error(), name)
	}
}

// What the repository of the tokens answers with nothing to find.
func TestUnknownRefreshToken(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		w := newWorld(t, server)

		_, err := w.database.RefreshTokens().Consume(t.Context(), "nothing", w.clock.now())
		assert.ErrorIs(t, err, repository.ErrRefreshTokenNotFound)

		_, err = w.Refresh(t.Context(), "nothing")
		assertInvalidToken(t, err)
	})
}

// A refresh token lasts exact days of 24 hours, even when the server's time zone changes its clock meanwhile.
func TestDaysAreExact(t *testing.T) {
	zone, err := time.LoadLocation("America/New_York")
	require.NoError(t, err)

	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		w := newWorld(t, server)
		w.create(t, userEmail, RoleUser)

		for _, start := range []time.Time{
			time.Date(2026, 3, 7, 12, 0, 0, 0, zone),   // the day before the clocks go forward
			time.Date(2026, 10, 31, 12, 0, 0, 0, zone), // and back
		} {
			w.clock.current = start

			stored, err := w.database.RefreshTokens().Get(t.Context(), hashToken(w.login(t, userEmail).RefreshToken))
			require.NoError(t, err)
			assert.Equal(t, 7*24*time.Hour, stored.ExpiresAt.Sub(start))
		}
	})
}
