package api

import (
	"errors"
	"net/http"
	"uuid"

	"dummy-user-manager/internal/config"
	"dummy-user-manager/internal/repository"
	"dummy-user-manager/internal/service"
)

const defaultPageSize = 20

// userResponse is a user as the client sees one.
type userResponse struct {
	ID        uuid.UUID `json:"id"`
	Name      string    `json:"name"`
	Email     string    `json:"email"`
	Role      string    `json:"role"`
	IsActive  bool      `json:"is_active"`
	IsBlocked bool      `json:"is_blocked"`
	IsPending bool      `json:"is_pending"`
	CreatedAt string    `json:"created_at"`
	UpdatedAt string    `json:"updated_at"`
}

func showUser(user service.User) userResponse {
	return userResponse{
		ID:        user.ID,
		Name:      user.Name,
		Email:     user.Email,
		Role:      user.Role,
		IsActive:  user.IsActive,
		IsBlocked: user.IsBlocked,
		IsPending: user.IsPending,
		CreatedAt: showTime(user.CreatedAt),
		UpdatedAt: showTime(user.UpdatedAt),
	}
}

type profileResponse struct {
	userResponse

	TokenScope *service.Scope `json:"token_scope"` // null after a login
}

type userListResponse struct {
	Total  int            `json:"total"`
	Limit  int            `json:"limit"`
	Offset int            `json:"offset"`
	Users  []userResponse `json:"users"`
}

// getMe shows the current user, with the scope of the personal token in the request.
func (*api) getMe(call call) (reply, error) {
	profile := profileResponse{userResponse: showUser(call.identity.User)}

	if call.identity.Scope != service.ScopeNone {
		profile.TokenScope = &call.identity.Scope
	}

	return jsonReply(http.StatusOK, profile)
}

// updateMe changes the name and the email of the current user, and nothing else.
func (a *api) updateMe(call call) (reply, error) {
	const action = "profile update"

	userID, email := call.identity.User.ID, call.body.text("email")

	user, err := a.users.UpdateUser(
		call.request.Context(), userID, service.UserUpdate{Name: call.body.text("name"), Email: email},
	)

	switch {
	case errors.Is(err, repository.ErrUserNotFound):
		return reply{}, a.accountGone(userID)
	case errors.Is(err, repository.ErrEmailAlreadyExists):
		return reply{}, a.emailTaken(action, email)
	case err != nil:
		return reply{}, err
	}

	return jsonReply(http.StatusOK, showUser(user))
}

func (a *api) changeMyPassword(call call) (reply, error) {
	userID := call.identity.User.ID

	err := a.users.ChangePassword(
		call.request.Context(), userID,
		config.Secret(call.body.text("current_password")), config.Secret(call.body.text("new_password")),
	)

	var (
		blocked  *service.UserBlockedError
		inactive *service.UserInactiveError
	)

	switch {
	case errors.Is(err, service.ErrIncorrectPassword):
		a.log.Warn("Wrong current password on a password change", "id", userID)

		return reply{}, badRequest(err.Error())
	case errors.Is(err, repository.ErrUserNotFound):
		return reply{}, a.accountGone(userID)
	case errors.As(err, &blocked), errors.As(err, &inactive):
		return reply{}, a.deny("Password change denied", userID, err.Error())
	case errors.Is(err, service.ErrBreachedPassword):
		return reply{}, a.breached("password change")
	}

	return noContent(), err
}

func (a *api) listUsers(call call) (reply, error) {
	filter := repository.UserFilter{
		Name:   call.query.text("name"),
		Email:  call.query.text("email"),
		Limit:  call.query.integer("limit", defaultPageSize),
		Offset: call.query.integer("offset", 0),
	}

	if isActive, isSent := call.query["is_active"].(bool); isSent {
		filter.IsActive = &isActive
	}

	users, total, err := a.users.ListUsers(call.request.Context(), filter)
	if err != nil {
		return reply{}, err
	}

	answer := userListResponse{Total: total, Limit: filter.Limit, Offset: filter.Offset, Users: []userResponse{}}

	for _, user := range users {
		answer.Users = append(answer.Users, showUser(user))
	}

	return jsonReply(http.StatusOK, answer)
}

// createUser creates a user, who is pending when the request has no password.
func (a *api) createUser(call call) (reply, error) {
	const action = "create"

	payload := service.UserCreate{
		Name:     call.body.text("name"),
		Email:    call.body.text("email"),
		Password: config.Secret(call.body.text("password")),
		Role:     call.body.text("role"),
	}

	if payload.Role == "" {
		payload.Role = service.RoleUser
	}

	user, err := a.users.CreateUser(call.request.Context(), payload)

	switch {
	case errors.Is(err, repository.ErrEmailAlreadyExists):
		return reply{}, a.emailTaken(action, payload.Email)
	case errors.Is(err, service.ErrBreachedPassword):
		return reply{}, a.breached(action)
	case err != nil:
		return reply{}, err
	}

	return jsonReply(http.StatusCreated, showUser(user))
}

func (a *api) updateUser(call call, userID uuid.UUID) (any, error) {
	user, err := a.users.UpdateUser(call.request.Context(), userID, service.UserUpdate{
		Name:     call.body.text("name"),
		Email:    call.body.text("email"),
		Password: config.Secret(call.body.text("password")),
		Role:     call.body.text("role"),
	})

	return showUser(user), err
}

func (a *api) getUser(call call, userID uuid.UUID) (any, error) {
	user, err := a.users.GetUser(call.request.Context(), userID)

	return showUser(user), err
}

func (a *api) inactivateUser(call call, userID uuid.UUID) (any, error) {
	user, err := a.users.InactivateUser(call.request.Context(), userID)

	return showUser(user), err
}

func (a *api) reactivateUser(call call, userID uuid.UUID) (any, error) {
	user, err := a.users.ReactivateUser(call.request.Context(), userID)

	return showUser(user), err
}

func (a *api) unblockUser(call call, userID uuid.UUID) (any, error) {
	user, err := a.users.UnblockUser(call.request.Context(), userID)

	return showUser(user), err
}

func (a *api) deleteUser(call call, userID uuid.UUID) (any, error) {
	return nil, a.users.DeleteUser(call.request.Context(), userID)
}

// onUser makes the handler of a route about the user in its path. work returns the body of the answer, if the
// status has one. The action is for the log.
func (a *api) onUser(action string, status int, work func(call call, userID uuid.UUID) (any, error)) handler {
	return func(call call) (reply, error) {
		var (
			// The errors show the ID as it was sent.
			sent       = pathText(call.request, "user_id")
			content    any
			err        = repository.ErrUserNotFound
			userID, ok = service.ParseID(sent)
		)

		if ok {
			content, err = work(call, userID)
		}

		switch {
		case err != nil:
			return reply{}, a.userError(action, sent, call.body.text("email"), err)
		case status == http.StatusNoContent:
			return noContent(), nil
		default:
			return jsonReply(status, content)
		}
	}
}

// userError turns what the services say about the user of a path into an answer.
func (a *api) userError(action, sentID, email string, err error) error {
	var (
		blocked  *service.UserBlockedError
		inactive *service.UserInactiveError
	)

	switch {
	case errors.Is(err, repository.ErrUserNotFound):
		a.log.Warn("User not found", "action", action, "id", cut(sentID, maxLogged))

		return &httpError{http.StatusNotFound, "User with id " + sentID + " not found."}
	case errors.Is(err, repository.ErrEmailAlreadyExists):
		return a.emailTaken(action, email)
	case errors.Is(err, service.ErrBreachedPassword):
		return a.breached(action)
	case errors.Is(err, service.ErrLastAdmin):
		return a.conflict(action, "User with id "+sentID+" is the last admin who can log in.", "id", sentID)
	case errors.Is(err, service.ErrUserNotPending):
		return a.conflict(action, "User with id "+sentID+" already has a password.", "id", sentID)
	case errors.As(err, &blocked), errors.As(err, &inactive): // of the user who would get an invite
		return a.conflict(action, err.Error(), "id", sentID)
	default:
		return err
	}
}

// conflict logs a request that clashes with what is stored, and gives its 409.
func (a *api) conflict(action, detail, subject, value string) error {
	a.log.Warn("Conflict", "action", action, "reason", cut(detail, maxLogged), subject, cut(value, maxLogged))

	return &httpError{http.StatusConflict, detail}
}

func (a *api) emailTaken(action, email string) error {
	return a.conflict(action, "Email '"+email+"' is already in use.", "email", email)
}

func (a *api) breached(action string) error {
	a.log.Warn("Breached password refused", "action", action)

	return &httpError{http.StatusUnprocessableEntity, service.ErrBreachedPassword.Error()}
}

// accountGone is the answer when the current user is deleted during their own request: the one that any later
// request with that token gets.
func (a *api) accountGone(userID uuid.UUID) error {
	a.log.Warn("Current user deleted during the request", "id", userID)

	return &httpError{http.StatusUnauthorized, (&service.InvalidTokenError{}).Error()}
}
