// Package service has the business rules. It knows neither HTTP nor SQL.
package service

import (
	"errors"
	"fmt"
	"uuid"
)

// What a service refuses. The HTTP layer gives each one its status. The texts are part of the contract: the
// client reads them.
var (
	//nolint:staticcheck,revive // a whole sentence, as the contract has it
	ErrInvalidCredentials = errors.New("Invalid credentials.")
	//nolint:staticcheck,revive // the same
	ErrBreachedPassword = errors.New("This password has appeared in a data breach and cannot be used; choose another one.")
	//nolint:staticcheck,revive // the same
	ErrIncorrectPassword = errors.New("Current password is incorrect.")
	//nolint:staticcheck,revive // the same
	ErrPersonalTokenLimit = fmt.Errorf("You already have %d personal tokens. Revoke one first.", maxPersonalTokens)

	// The client reads these two with the ID as it was sent, which only the HTTP layer has.

	// ErrLastAdmin refuses what would leave the system with no admin who can log in.
	ErrLastAdmin = errors.New("the last admin who can log in")
	// ErrUserNotPending refuses an invite for a user who already has a password.
	ErrUserNotPending = errors.New("the user already has a password")
)

// UserBlockedError refuses a blocked user. The message leaves the ID out, since the client gets it.
type UserBlockedError struct{ UserID uuid.UUID }

func (*UserBlockedError) Error() string { return "User is blocked." }

// UserInactiveError refuses an inactive user.
type UserInactiveError struct{ UserID uuid.UUID }

func (*UserInactiveError) Error() string { return "User is inactive." }

// InvalidTokenError refuses an access, a refresh or a personal token. The message is always the same: the reason is
// only for the log.
type InvalidTokenError struct{ Reason string }

func (*InvalidTokenError) Error() string { return "Invalid or expired token." }

// InvalidInviteError refuses an invite. The message is the same for an unknown one, one that expired, was used or
// was replaced, and one whose user lost access: the reason is only for the log.
type InvalidInviteError struct{ Reason string }

func (*InvalidInviteError) Error() string { return "Invalid or expired invite." }
