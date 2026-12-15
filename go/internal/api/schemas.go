package api

import (
	"math"
	"slices"

	"dummy-user-manager/internal/service"
)

// What each route takes, with the names of the Python models (schemas/). The order of the fields is the order
// of the errors. Phase 2b adds the routes of the ones that only the tests use so far.
var (
	newPassword = textField(8, 32, passwordRule)
	role        = oneOf(service.RoleAdmin, service.RoleUser)

	loginForm = []field{
		{name: "grant_type", check: textField(0, 0, grantTypeRule)},
		{name: "username", required: true, check: textField(0, 0, nil)},
		{name: "password", required: true, check: textField(0, 0, nil)},
	}

	refreshTokenRequest = []field{{name: "refresh_token", required: true, check: textField(0, 64, nil)}}

	inviteAccept = []field{
		{name: "invite", required: true, check: textField(0, 51, nil)},
		{name: "password", required: true, check: newPassword},
	}

	userCreate = []field{
		{name: "name", required: true, check: textField(1, 255, nameRule)},
		{name: "email", required: true, check: textField(0, 0, emailRule)},
		{name: "password", nullable: true, check: newPassword},
		{name: "role", check: role},
	}

	profileUpdate = []field{
		{name: "name", nullable: true, check: textField(1, 255, nameRule)},
		{name: "email", nullable: true, check: textField(0, 0, emailRule)},
	}

	userUpdate = append(
		slices.Clone(profileUpdate),
		field{name: "password", nullable: true, check: newPassword},
		field{name: "role", nullable: true, check: role},
	)

	passwordChange = []field{
		{name: "current_password", required: true, check: textField(0, 0, nil)},
		{name: "new_password", required: true, check: newPassword},
	}

	personalTokenCreate = []field{
		{name: "name", required: true, check: tokenName},
		{name: "scope", check: oneOf(string(service.ScopeRead), string(service.ScopeReadWrite))},
		{name: "expires_in_days", check: integerField(1, 365)},
	}

	userListQuery = []field{
		{name: "limit", check: integerField(1, 100)},
		{name: "offset", check: integerField(0, math.MaxInt32)},
		{name: "name", check: textField(0, 0, nil)},
		{name: "email", check: textField(0, 0, nil)},
		{name: "is_active", check: booleanField},
	}
)
