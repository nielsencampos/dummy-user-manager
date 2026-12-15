package client

import (
	"context"
	"errors"
	"io"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"
	"time"

	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"
)

// The SHA-1 of "Password1!" is 32CA9 and this.
const (
	breached     = "Password1!"
	breachedHash = "FC1A0F5B6330E3F4C8C1BBECDE9BEDB9573"
)

type transport func(request *http.Request) (*http.Response, error)

func (t transport) RoundTrip(request *http.Request) (*http.Response, error) { return t(request) }

func answer(status int, text string) *http.Response {
	return &http.Response{StatusCode: status, Header: http.Header{}, Body: io.NopCloser(strings.NewReader(text))}
}

func TestIsBreached(t *testing.T) {
	padding := strings.Repeat("0", 35) + ":0\r\n"

	for text, expected := range map[string]bool{
		padding + breachedHash + ":3861493\r\n":           true,
		strings.ToLower(breachedHash) + ":1":              true,
		breachedHash + ":0\r\n" + padding:                 false, // padding, not a breach
		breachedHash + ":many":                            false,
		breachedHash:                                      false,
		strings.Replace(breachedHash, "F", "E", 1) + ":5": false,
		"": false,
	} {
		var sent *http.Request

		pwned := NewPwnedPasswords(transport(func(request *http.Request) (*http.Response, error) {
			sent = request

			return answer(http.StatusOK, text), nil
		}), "4.0.0")

		found, err := pwned.IsBreached(t.Context(), breached)
		require.NoError(t, err)
		assert.Equal(t, expected, found, text)

		// Nothing else about the password leaves.
		assert.Equal(t, "https://api.pwnedpasswords.com/range/32CA9", sent.URL.String())
		assert.Equal(t, http.Header{
			"Add-Padding": {"true"},
			"User-Agent":  {"dummy-user-manager/4.0.0 (breached password check)"},
		}, sent.Header)
	}
}

// The reason goes to the log, so it never has the URL: the first characters of the digest are in it.
func TestNoAnswer(t *testing.T) {
	for name, test := range map[string]struct {
		transport transport
		reason    string
	}{
		"error": {func(*http.Request) (*http.Response, error) { return nil, errors.New("range/32CA9") }, "connection failed"},
		"timeout": {func(*http.Request) (*http.Response, error) {
			return nil, &url.Error{Op: "Get", URL: "range/32CA9", Err: context.DeadlineExceeded}
		}, "timeout"},
		"status": {func(*http.Request) (*http.Response, error) { return answer(http.StatusServiceUnavailable, ""), nil }, "HTTP 503"},
		"redirect": {func(*http.Request) (*http.Response, error) {
			redirect := answer(http.StatusFound, "")
			redirect.Header.Set("Location", "https://example.com/")

			return redirect, nil
		}, "HTTP 302"},
	} {
		_, err := NewPwnedPasswords(test.transport, "dev").IsBreached(t.Context(), breached)

		var unavailable *UnavailableError

		require.ErrorAs(t, err, &unavailable, name)
		assert.Equal(t, test.reason, unavailable.Reason, name)
		assert.NotContains(t, err.Error(), "32CA9")
	}
}

// A server that starts the answer and stops is given up after 3 seconds, and one that is only slow is not.
func TestBodyThatStops(t *testing.T) {
	stopped := make(chan struct{})
	defer close(stopped)

	for _, isStopped := range []bool{false, true} {
		server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
			for range 3 {
				_, _ = io.WriteString(w, strings.Repeat("0", 35)+":0\r\n")
				_ = http.NewResponseController(w).Flush()

				if isStopped {
					<-stopped
				}

				time.Sleep(1200 * time.Millisecond)
			}

			_, _ = io.WriteString(w, breachedHash+":1\r\n")
		}))
		t.Cleanup(server.Close)

		target, err := url.Parse(server.URL)
		require.NoError(t, err)

		pwned := NewPwnedPasswords(transport(func(request *http.Request) (*http.Response, error) {
			request.URL.Scheme, request.URL.Host = target.Scheme, target.Host

			return http.DefaultTransport.RoundTrip(request)
		}), "dev")
		started := time.Now()
		found, err := pwned.IsBreached(t.Context(), breached)

		if !isStopped {
			require.NoError(t, err)
			assert.True(t, found)

			continue
		}

		assert.EqualError(t, err, "breached password check unavailable: timeout")
		assert.GreaterOrEqual(t, time.Since(started), 3*time.Second)
		assert.Less(t, time.Since(started), 10*time.Second)
	}
}
