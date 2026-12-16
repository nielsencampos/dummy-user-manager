package api

import (
	"errors"
	"net/http"

	"dummy-user-manager/internal/service"
)

// maxLogged is the size of the longest valid email. A longer text that did not pass validation, such as a username
// or the ID in a path, is cut before it is logged.
const maxLogged = 254

// login takes the OAuth2 password form, whose username is the email.
func (a *api) login(call call) (reply, error) {
	form, err := readForm(call.request, loginForm)
	if err != nil {
		return reply{}, err
	}

	email := form.text("username")

	pair, err := a.auth.Login(call.request.Context(), email, form.text("password"))
	if errors.Is(err, service.ErrInvalidCredentials) {
		// The log quotes a text with line breaks, so a username cannot forge a line.
		a.log.Warn("Failed login attempt", "email", cut(email, maxLogged))

		return reply{}, &httpError{http.StatusUnauthorized, err.Error()}
	}

	if err != nil {
		return reply{}, a.tokenError("Login rejected", "Login denied", err)
	}

	return tokenReply(pair)
}

// cut keeps the first characters of a text.
func cut(text string, most int) string {
	if characters := []rune(text); len(characters) > most {
		return string(characters[:most])
	}

	return text
}

func (a *api) refresh(call call) (reply, error) {
	pair, err := a.auth.Refresh(call.request.Context(), call.body.text("refresh_token"))
	if err != nil {
		return reply{}, a.tokenError("Rejected refresh token", "Refresh denied", err)
	}

	return tokenReply(pair)
}

// logout answers the same whether or not the token was valid.
func (a *api) logout(call call) (reply, error) {
	err := a.auth.Logout(call.request.Context(), call.body.text("refresh_token"))

	return noContent(), err
}
