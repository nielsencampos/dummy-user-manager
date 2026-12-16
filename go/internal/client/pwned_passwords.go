// Package client calls other services. There is one: Pwned Passwords.
package client

import (
	"bufio"
	"context"
	"crypto/sha1" //nolint:gosec // the format of the API, not a way to store a password
	"encoding/hex"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"strconv"
	"strings"
	"time"
)

const (
	rangeURL     = "https://api.pwnedpasswords.com/range/"
	prefixLength = 5
	// For each step: to connect, to agree on TLS, to get the headers, and each read of the body.
	stepTimeout = 3 * time.Second
)

// UnavailableError means that Pwned Passwords gave no answer. Its reason is the kind of failure or the
// status, never the text of the original error, which carries the URL and so the first characters of the
// password's SHA-1.
type UnavailableError struct{ Reason string }

func (e *UnavailableError) Error() string { return "breached password check unavailable: " + e.Reason }

// PwnedPasswords tells whether a password appears in a known data breach, through the range API of Have I
// Been Pwned. Only the first 5 characters of the password's SHA-1 leave: the API answers with the end of
// every digest it knows with that start, and the match happens here.
type PwnedPasswords struct {
	http      *http.Client
	userAgent string
}

// NewPwnedPasswords makes the client. A nil transport is the network, through the proxy in HTTPS_PROXY if
// there is one.
func NewPwnedPasswords(transport http.RoundTripper, version string) *PwnedPasswords {
	if transport == nil {
		transport = &http.Transport{
			Proxy:                 http.ProxyFromEnvironment,
			DialContext:           (&net.Dialer{Timeout: stepTimeout}).DialContext,
			TLSHandshakeTimeout:   stepTimeout,
			ResponseHeaderTimeout: stepTimeout,
			IdleConnTimeout:       time.Minute,
			ForceAttemptHTTP2:     true,
		}
	}

	return &PwnedPasswords{
		http: &http.Client{
			Transport: transport,
			// A redirect is not an answer: see the status below.
			CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse },
		},
		userAgent: fmt.Sprintf("dummy-user-manager/%s (breached password check)", version),
	}
}

// IsBreached checks a password, which is never logged. The error is always an *UnavailableError.
func (p *PwnedPasswords) IsBreached(ctx context.Context, password string) (bool, error) {
	//nolint:gosec // see the import
	sum := sha1.Sum([]byte(password))
	digest := strings.ToUpper(hex.EncodeToString(sum[:]))

	ctx, cancel := context.WithCancel(ctx)
	defer cancel()

	request, err := http.NewRequestWithContext(ctx, http.MethodGet, rangeURL+digest[:prefixLength], nil)
	if err != nil {
		return false, unavailable(err)
	}

	// The answers are then about the same size, so their length says nothing about the prefix.
	request.Header.Set("Add-Padding", "true")
	request.Header.Set("User-Agent", p.userAgent)

	response, err := p.http.Do(request)
	if err != nil {
		return false, unavailable(err)
	}

	defer func() { _ = response.Body.Close() }()

	if response.StatusCode != http.StatusOK {
		return false, &UnavailableError{Reason: fmt.Sprintf("HTTP %d", response.StatusCode)}
	}

	// A body that stops coming cancels the request.
	timer := time.AfterFunc(stepTimeout, cancel)
	defer timer.Stop()

	return contains(&timedReader{response.Body, timer}, digest[prefixLength:])
}

// contains looks for the end of a digest among the lines, each as `SUFFIX:COUNT`. A count of 0 is
// padding, not a breach.
func contains(body io.Reader, suffix string) (bool, error) {
	lines := bufio.NewScanner(body)

	for lines.Scan() {
		candidate, count, _ := strings.Cut(strings.TrimSpace(lines.Text()), ":")
		times, err := strconv.Atoi(count)

		if err == nil && times > 0 && strings.EqualFold(candidate, suffix) {
			return true, nil
		}
	}

	if err := lines.Err(); err != nil {
		return false, unavailable(err)
	}

	return false, nil
}

// timedReader starts the timer again on each read.
type timedReader struct {
	body  io.Reader
	timer *time.Timer
}

func (r *timedReader) Read(buffer []byte) (int, error) {
	r.timer.Reset(stepTimeout)

	return r.body.Read(buffer)
}

// unavailable keeps only the kind of an error.
func unavailable(err error) error {
	var timeout net.Error

	if errors.Is(err, context.Canceled) || errors.As(err, &timeout) && timeout.Timeout() {
		return &UnavailableError{Reason: "timeout"}
	}

	return &UnavailableError{Reason: "connection failed"}
}
