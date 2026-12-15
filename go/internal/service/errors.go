// Package service has the business rules. It knows neither HTTP nor SQL.
package service

import (
	"errors"
	"uuid"
)

// What a service refuses. The HTTP layer gives each one its status. The texts are part of the contract: the
// client reads them.
var (
	//nolint:staticcheck,revive // a whole sentence, as the contract has it
	ErrInvalidCredentials = errors.New("Invalid credentials.")
	//nolint:staticcheck,revive // the same
	ErrBreachedPassword = errors.New("This password has appeared in a data breach and cannot be used; choose another one.")
)

// UserBlockedError refuses a blocked user. The message leaves the ID out, since the client gets it.
type UserBlockedError struct{ UserID uuid.UUID }

func (*UserBlockedError) Error() string { return "User is blocked." }

// UserInactiveError refuses an inactive user.
type UserInactiveError struct{ UserID uuid.UUID }

func (*UserInactiveError) Error() string { return "User is inactive." }

// InvalidTokenError refuses an access or a refresh token. The message is always the same: the reason is
// only for the log.
type InvalidTokenError struct{ Reason string }

func (*InvalidTokenError) Error() string { return "Invalid or expired token." }
