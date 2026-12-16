package api

import (
	"errors"
	"net/http"
	"uuid"

	"dummy-user-manager/internal/repository"
	"dummy-user-manager/internal/service"
)

// personalTokenResponse is a personal token as its owner sees it.
type personalTokenResponse struct {
	ID         uuid.UUID `json:"id"`
	Name       string    `json:"name"`
	Scope      string    `json:"scope"`
	CreatedAt  string    `json:"created_at"`
	ExpiresAt  string    `json:"expires_at"`
	LastUsedAt *string   `json:"last_used_at"`
}

func showPersonalToken(token repository.PersonalToken) personalTokenResponse {
	shown := personalTokenResponse{
		ID:        token.ID,
		Name:      token.Name,
		Scope:     token.Scope,
		CreatedAt: showTime(token.CreatedAt),
		ExpiresAt: showTime(token.ExpiresAt),
	}

	if token.LastUsedAt != nil {
		lastUsedAt := showTime(*token.LastUsedAt)
		shown.LastUsedAt = &lastUsedAt
	}

	return shown
}

// personalTokenCreated has the token itself: the only time it is shown.
type personalTokenCreated struct {
	personalTokenResponse

	Token string `json:"token"`
}

type personalTokenListResponse struct {
	Tokens []personalTokenResponse `json:"tokens"`
}

func (a *api) listMyTokens(call call) (reply, error) {
	tokens, err := a.personalTokens.List(call.request.Context(), call.identity.User.ID)
	if err != nil {
		return reply{}, err
	}

	answer := personalTokenListResponse{Tokens: []personalTokenResponse{}}

	for _, token := range tokens {
		answer.Tokens = append(answer.Tokens, showPersonalToken(token))
	}

	return jsonReply(http.StatusOK, answer)
}

func (a *api) createMyToken(call call) (reply, error) {
	userID := call.identity.User.ID
	payload := service.PersonalTokenCreate{
		Name:  call.body.text("name"),
		Scope: service.Scope(call.body.text("scope")),
		Days:  call.body.integer("expires_in_days", service.DefaultPersonalTokenDays),
	}

	if payload.Scope == service.ScopeNone {
		payload.Scope = service.ScopeRead
	}

	created, token, err := a.personalTokens.Create(call.request.Context(), userID, payload)

	switch {
	case errors.Is(err, repository.ErrUserNotFound):
		return reply{}, a.accountGone(userID)
	case errors.Is(err, service.ErrPersonalTokenLimit):
		return reply{}, a.conflict("personal token", err.Error(), "id", userID.String())
	case err != nil:
		return reply{}, err
	}

	return jsonReply(http.StatusCreated, personalTokenCreated{showPersonalToken(created), token.Reveal()})
}

// revokeMyToken gives the same 404 for an unknown token, one that was revoked and one of somebody else.
func (a *api) revokeMyToken(call call) (reply, error) {
	var (
		userID      = call.identity.User.ID
		sent        = pathText(call.request, "token_id")
		err         = repository.ErrPersonalTokenNotFound
		tokenID, ok = service.ParseID(sent)
	)

	if ok {
		err = a.personalTokens.Revoke(call.request.Context(), userID, tokenID)
	}

	if errors.Is(err, repository.ErrPersonalTokenNotFound) {
		a.log.Warn("Personal token not found", "id", userID)

		return reply{}, &httpError{http.StatusNotFound, "Personal token with id " + sent + " not found."}
	}

	return noContent(), err
}
