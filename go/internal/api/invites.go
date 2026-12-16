package api

import (
	"errors"
	"uuid"

	"dummy-user-manager/internal/config"
	"dummy-user-manager/internal/service"
)

// inviteResponse is a new invite: the only time it is shown.
type inviteResponse struct {
	Invite    string `json:"invite"`
	ExpiresAt string `json:"expires_at"`
}

func (a *api) createInvite(call call, userID uuid.UUID) (any, error) {
	invite, expiresAt, err := a.invites.Create(call.request.Context(), userID)

	return inviteResponse{invite.Reveal(), showTime(expiresAt)}, err
}

// acceptInvite sets a password with an invite. Every invite that does not work gets the same answer.
func (a *api) acceptInvite(call call) (reply, error) {
	err := a.invites.Accept(
		call.request.Context(), config.Secret(call.body.text("invite")), config.Secret(call.body.text("password")),
	)

	var invalid *service.InvalidInviteError

	switch {
	case errors.As(err, &invalid):
		a.log.Warn("Rejected invite", "reason", invalid.Reason)

		return reply{}, badRequest(invalid.Error())
	case errors.Is(err, service.ErrBreachedPassword):
		return reply{}, a.breached("invite")
	}

	return noContent(), err
}
