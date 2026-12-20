package service

import (
	"context"
	"errors"
	"log/slog"
	"strings"
	"uuid"

	"dummy-user-manager/internal/repository"
)

// Scope is what a personal token may do.
type Scope string

// The scopes. A request after a login has none.
const (
	ScopeNone      Scope = ""
	ScopeRead      Scope = "read"
	ScopeReadWrite Scope = "read:write"
)

// Identity is who sent a request, and with what.
type Identity struct {
	User  User
	Scope Scope // of the personal token, or ScopeNone after a login
}

// AuthService has the login, the refresh, the logout and the check of who sent a request.
type AuthService struct {
	database       *repository.Database
	users          *UserService
	tokens         *TokenService
	personalTokens *PersonalTokenService
	log            *slog.Logger
}

// NewAuthService makes the service.
func NewAuthService(
	database *repository.Database, users *UserService, tokens *TokenService, personalTokens *PersonalTokenService,
	log *slog.Logger,
) *AuthService {
	return &AuthService{database: database, users: users, tokens: tokens, personalTokens: personalTokens, log: log}
}

// Login checks the credentials, with the rules of the lockout, and issues a pair of tokens.
func (s *AuthService) Login(ctx context.Context, email, password string) (TokenPair, error) {
	return s.users.Login(ctx, email, password, s.tokens.StartSession)
}

// Refresh exchanges a refresh token for a new pair. The old one stops working.
func (s *AuthService) Refresh(ctx context.Context, refreshToken string) (TokenPair, error) {
	return s.tokens.RotateRefreshToken(ctx, refreshToken, s.allowedUser)
}

// Logout ends a refresh token, if there is one to end, or every one of the user's on a reuse.
func (s *AuthService) Logout(ctx context.Context, refreshToken string) error {
	return s.tokens.RevokeRefreshToken(ctx, refreshToken)
}

// Authenticate tells who is behind a bearer token, an access or a personal one, with the user read now from the
// database.
func (s *AuthService) Authenticate(ctx context.Context, token string) (Identity, error) {
	if strings.HasPrefix(token, PersonalTokenPrefix) {
		return s.authenticatePersonal(ctx, token)
	}

	userID, err := s.tokens.DecodeAccessToken(token)
	if err != nil {
		return Identity{}, err
	}

	user, err := s.allowedUser(ctx, s.database, userID)

	return Identity{User: user, Scope: ScopeNone}, err
}

// authenticatePersonal records the use only once the owner is known to have access. Whether the scope allows the
// request comes after that, and changes nothing.
func (s *AuthService) authenticatePersonal(ctx context.Context, token string) (Identity, error) {
	stored, err := s.personalTokens.check(ctx, token)
	if err != nil {
		return Identity{}, err
	}

	user, err := s.allowedUser(ctx, s.database, stored.UserID)
	if err != nil {
		return Identity{}, err
	}

	if err := s.personalTokens.recordUse(ctx, stored); err != nil {
		return Identity{}, err
	}

	return Identity{User: user, Scope: Scope(stored.Scope)}, nil
}

// allowedUser is the LoadUser of this API.
func (s *AuthService) allowedUser(
	ctx context.Context, database *repository.Database, userID uuid.UUID,
) (User, error) {
	row, err := database.Users().GetByID(ctx, userID)
	if errors.Is(err, repository.ErrUserNotFound) {
		return User{}, &InvalidTokenError{"user '" + userID.String() + "' no longer exists"}
	}

	if err != nil {
		return User{}, err
	}

	if err := ensureCanLogIn(row); err != nil {
		return User{}, err
	}

	s.log.Debug("User read", "id", userID)

	return toUser(row), nil
}
