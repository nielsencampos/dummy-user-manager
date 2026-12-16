package api

import (
	"bytes"
	"encoding/json"
	"errors"
	"net/http"
	"strconv"
	"time"

	"dummy-user-manager/internal/service"
)

const (
	contentJSON = "application/json"
	contentHTML = "text/html; charset=utf-8"
	contentText = "text/plain; charset=utf-8"
)

// reply is an answer that is ready to send.
type reply struct {
	status      int
	contentType string
	content     []byte
}

// jsonReply writes a value as JSON, with nothing escaped that JSON does not ask for.
func jsonReply(status int, value any) (reply, error) {
	var content bytes.Buffer

	encoder := json.NewEncoder(&content)
	encoder.SetEscapeHTML(false)

	if err := encoder.Encode(value); err != nil {
		return reply{}, err
	}

	return reply{status, contentJSON, bytes.TrimSuffix(content.Bytes(), []byte("\n"))}, nil
}

// noContent is the answer of what went well and has nothing to show.
func noContent() reply { return reply{status: http.StatusNoContent, contentType: contentJSON} }

// showTime writes a time as the contract has it: in UTC, with six decimals or, at a whole second, none.
func showTime(moment time.Time) string {
	moment = moment.UTC().Truncate(time.Microsecond)

	if moment.Nanosecond() == 0 {
		return moment.Format("2006-01-02T15:04:05Z")
	}

	return moment.Format("2006-01-02T15:04:05.000000Z")
}

func (a *api) send(w http.ResponseWriter, answer reply) {
	w.Header().Set("Content-Type", answer.contentType) // a 204 has one too, as in the Python API

	if answer.contentType == contentHTML {
		// The pages load their scripts from a CDN, which this policy would block.
		w.Header().Del("Content-Security-Policy")
	}

	if len(answer.content) == 0 {
		w.WriteHeader(answer.status)

		return
	}

	w.Header().Set("Content-Length", strconv.Itoa(len(answer.content)))
	w.WriteHeader(answer.status)

	if _, err := w.Write(answer.content); err != nil {
		a.log.Debug("The client left before the answer")
	}
}

// sendError answers with an error. One that is not an httpError is ours: the client gets a 500 that says
// nothing about it.
func (a *api) sendError(w http.ResponseWriter, r *http.Request, err error) {
	var expected *httpError

	if !errors.As(err, &expected) {
		a.log.Error("Unexpected error", "method", r.Method, "path", cut(r.URL.Path, maxLogged), "error", err)
		a.sendUnexpected(w)

		return
	}

	if expected.status == http.StatusUnauthorized {
		w.Header().Set("WWW-Authenticate", "Bearer")
	}

	answer, err := jsonReply(expected.status, map[string]any{"detail": expected.detail})
	if err != nil {
		a.sendUnexpected(w)

		return
	}

	a.send(w, answer)
}

func (a *api) sendUnexpected(w http.ResponseWriter) {
	a.send(w, reply{http.StatusInternalServerError, contentText, []byte("Internal Server Error")})
}

// tokenResponse is the answer of a login and of a refresh.
type tokenResponse struct {
	AccessToken  string `json:"access_token"`
	RefreshToken string `json:"refresh_token"`
	TokenType    string `json:"token_type"`
	ExpiresIn    int    `json:"expires_in"`
}

func tokenReply(pair service.TokenPair) (reply, error) {
	return jsonReply(http.StatusOK, tokenResponse{
		AccessToken:  pair.AccessToken,
		RefreshToken: pair.RefreshToken,
		TokenType:    "bearer",
		ExpiresIn:    pair.ExpiresIn,
	})
}
