package api

import (
	"context"
	"errors"
	"fmt"
	"log/slog"
	"strings"

	"dummy-user-manager/internal/config"
	"dummy-user-manager/internal/repository"
	"dummy-user-manager/internal/service"
)

// CreateFirstAdmin creates the admin of the ADMIN_* variables when no admin with a password exists. The
// values follow the rules of POST /users, the breached password check included.
//
// Two replicas that start together may both try: the unique email lets one win, and the other goes on. An
// ADMIN_EMAIL that belongs to a plain user, or to a pending admin, changes nobody.
func CreateFirstAdmin(ctx context.Context, users *service.UserService, admin *config.Admin, log *slog.Logger) error {
	if admin == nil {
		return nil
	}

	hasAdmin, err := users.HasAdmin(ctx)
	if err != nil {
		return err
	}

	if hasAdmin {
		log.Debug("An admin already exists; ADMIN_* variables ignored")

		return nil
	}

	payload, err := checkFirstAdmin(admin)
	if err != nil {
		return err
	}

	created, err := users.CreateUser(ctx, payload)

	switch {
	case errors.Is(err, repository.ErrEmailAlreadyExists):
		return explainTakenEmail(ctx, users, log)
	case errors.Is(err, service.ErrBreachedPassword):
		return &config.Error{Message: "ADMIN_PASSWORD: " + err.Error()}
	case err != nil:
		return err
	}

	log.Info("First admin created from the environment", "id", created.ID)

	return nil
}

// checkFirstAdmin applies the rules of a new user. The error names each variable and never quotes a value.
func checkFirstAdmin(admin *config.Admin) (service.UserCreate, error) {
	accepted, problems := validate(map[string]any{
		"name":     jsonText(admin.Name),
		"email":    jsonText(admin.Email),
		"password": jsonText(admin.Password.Reveal()),
	}, "body", userCreate)

	if len(problems) > 0 {
		lines := make([]string, len(problems))

		for i, problem := range problems {
			lines[i] = fmt.Sprintf("ADMIN_%s: %s", strings.ToUpper(fmt.Sprint(problem.Location[1])), problem.Message)
		}

		return service.UserCreate{}, &config.Error{Message: strings.Join(lines, "\n")}
	}

	return service.UserCreate{
		Name:     accepted.text("name"),
		Email:    accepted.text("email"),
		Password: config.Secret(accepted.text("password")),
		Role:     service.RoleAdmin,
	}, nil
}

func explainTakenEmail(ctx context.Context, users *service.UserService, log *slog.Logger) error {
	hasAdmin, err := users.HasAdmin(ctx)

	switch {
	case err != nil:
		return err
	case hasAdmin:
		log.Info("First admin already created by another replica; nothing to do")
	default:
		log.Warn("No admin exists, and ADMIN_EMAIL belongs to a user without the admin role or without a " +
			"password: set another ADMIN_EMAIL, or run create-admin")
	}

	return nil
}
