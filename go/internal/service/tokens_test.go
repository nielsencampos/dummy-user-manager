package service

import (
	"encoding/json"
	"fmt"
	"strings"
	"testing"
	"time"
	"uuid"

	"github.com/golang-jwt/jwt/v5"
	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"

	"dummy-user-manager/internal/config"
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

// After a reuse was noticed, the same copies sent again do nothing to a new login. Otherwise whoever has one would
// end every session until it expires.
func TestACopyEndsTheSessionsOnlyOnce(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		w := newWorld(t, server)
		w.create(t, userEmail, RoleUser)

		stolen := w.login(t, userEmail).RefreshToken

		next, err := w.Refresh(t.Context(), stolen)
		require.NoError(t, err)

		_, err = w.Refresh(t.Context(), stolen)
		assertInvalidToken(t, err)

		later := w.login(t, userEmail).RefreshToken

		for _, token := range []string{stolen, next.RefreshToken} {
			_, err = w.Refresh(t.Context(), token)
			assertInvalidToken(t, err)
		}

		_, err = w.Refresh(t.Context(), later)
		assert.NoError(t, err)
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

// A user who may not log in gets no new pair, and the token that was sent is deleted. Sent again once they may, it
// is no reuse: the session that they opened meanwhile goes on.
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
			assert.Zero(t, w.count(t, "refresh_tokens"))

			w.change(t, user.ID, "is_blocked = FALSE, is_active = TRUE")
			later := w.login(t, userEmail).RefreshToken

			_, err = w.Refresh(t.Context(), token)
			assertInvalidToken(t, err)

			_, err = w.Refresh(t.Context(), later)
			require.NoError(t, err)

			_, err = w.database.Execute(t.Context(), "DELETE FROM refresh_tokens")
			require.NoError(t, err)
		}
	})
}

// A block deletes nothing by itself: a copy of a token that was exchanged before it still ends every session after
// the unblock, the newer ones included.
func TestTokenExchangedBeforeABlock(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		w := newWorld(t, server)
		user := w.create(t, userEmail, RoleUser)
		stolen := w.login(t, userEmail).RefreshToken

		next, err := w.Refresh(t.Context(), stolen)
		require.NoError(t, err)

		w.change(t, user.ID, "is_blocked = TRUE")

		var blocked *UserBlockedError

		_, err = w.Refresh(t.Context(), next.RefreshToken)
		require.ErrorAs(t, err, &blocked)

		_, err = w.users.UnblockUser(t.Context(), user.ID)
		require.NoError(t, err)

		later := w.login(t, userEmail).RefreshToken

		for _, token := range []string{stolen, later} {
			_, err = w.Refresh(t.Context(), token)
			assertInvalidToken(t, err)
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

// A logout with a token that was already exchanged is a reuse: the device that logs out had a copy that somebody else
// exchanged. Every token of the user is deleted, once, with the warning of a reuse, and the logout still succeeds.
// Leaving the token alone would let a thief who exchanged a copy keep the new token, with nobody noticing.
func TestLogoutWithAnExchangedToken(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		w := newWorld(t, server)
		w.create(t, userEmail, RoleUser)

		stolen := w.login(t, userEmail).RefreshToken
		other := w.login(t, userEmail).RefreshToken

		next, err := w.Refresh(t.Context(), stolen)
		require.NoError(t, err)
		require.NoError(t, w.Logout(t.Context(), stolen))
		require.NoError(t, w.Logout(t.Context(), stolen)) // gone now: unknown, and no second warning

		for _, token := range []string{next.RefreshToken, other, stolen} {
			_, err = w.Refresh(t.Context(), token)
			assertInvalidToken(t, err)
		}

		assert.Equal(t, 1, w.log.Count("Revoked refresh token reused"))
		assert.Zero(t, w.count(t, "refresh_tokens"))

		_, err = w.Refresh(t.Context(), w.login(t, userEmail).RefreshToken)
		assert.NoError(t, err)
	})
}

// A logout with an expired token deletes it alone, as it does a live one: it was never exchanged, so it is no reuse.
// One that was exchanged, and expired since, is still a reuse, as at a refresh.
func TestLogoutWithAnExpiredToken(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		for _, isExchanged := range []bool{false, true} {
			t.Run(fmt.Sprintf("exchanged=%t", isExchanged), func(t *testing.T) {
				w := newWorld(t, server)
				w.create(t, userEmail, RoleUser)

				expired := w.login(t, userEmail).RefreshToken

				if isExchanged {
					_, err := w.Refresh(t.Context(), expired)
					require.NoError(t, err)
				}

				w.clock.advance(testAuth().RefreshTokenDays - 3)
				other := w.login(t, userEmail).RefreshToken
				w.clock.advance(4)

				require.NoError(t, w.Logout(t.Context(), expired))

				_, err := w.Refresh(t.Context(), other)
				if isExchanged {
					assertInvalidToken(t, err)
					assert.Equal(t, 1, w.log.Count("Revoked refresh token reused"))
				} else {
					require.NoError(t, err)
					assert.Zero(t, w.log.Count("Revoked refresh token reused"))
				}
			})
		}
	})
}

// A token that was ended, sent again by the device that still has it, is only refused: it is not a reuse, and the
// session that the user opened since then goes on. The same holds for a token that was exchanged before the change.
// A logout gets a live token here, and ends that one only: an exchanged one would be a reuse.
func TestEndedTokenLeavesLaterSessionsAlone(t *testing.T) {
	dbtest.Each(t, func(t *testing.T, server dbtest.Server) {
		for name, test := range map[string]struct {
			end      func(w *world, userID uuid.UUID, token string) error
			password config.Secret
		}{
			"own password": {func(w *world, userID uuid.UUID, _ string) error {
				return w.users.ChangePassword(t.Context(), userID, goodPassword, newPassword)
			}, newPassword},
			"password by an admin": {func(w *world, userID uuid.UUID, _ string) error {
				_, err := w.users.UpdateUser(t.Context(), userID, UserUpdate{Password: newPassword})

				return err
			}, newPassword},
			"invite": {func(w *world, userID uuid.UUID, _ string) error {
				w.change(t, userID, "is_pending = TRUE")

				return w.invites.Accept(t.Context(), w.invite(t, userID), newPassword)
			}, newPassword},
			"inactivation": {func(w *world, userID uuid.UUID, _ string) error {
				if _, err := w.users.InactivateUser(t.Context(), userID); err != nil {
					return err
				}

				_, err := w.users.ReactivateUser(t.Context(), userID)

				return err
			}, goodPassword},
			"logout": {func(w *world, _ uuid.UUID, token string) error {
				return w.Logout(t.Context(), token)
			}, goodPassword},
		} {
			t.Run(name, func(t *testing.T) {
				w := newWorld(t, server)
				user := w.create(t, userEmail, RoleUser)
				ended := []string{w.login(t, userEmail).RefreshToken}

				if name != "logout" {
					ended = append(ended, w.login(t, userEmail).RefreshToken)

					_, err := w.Refresh(t.Context(), ended[1])
					require.NoError(t, err)
				}

				require.NoError(t, test.end(w, user.ID, ended[0]))

				later, err := w.Login(t.Context(), userEmail, test.password.Reveal())
				require.NoError(t, err)

				for _, token := range ended {
					_, err = w.Refresh(t.Context(), token)
					assertInvalidToken(t, err)
				}

				_, err = w.Refresh(t.Context(), later.RefreshToken)
				assert.NoError(t, err)
			})
		}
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
