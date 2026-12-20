# API Reference

**English** · [Português (Brasil)](api-reference.pt-BR.md) · [Español (Latinoamérica)](api-reference.es-419.md)

Every route, with what it takes and what it answers. Both APIs, Python and Go, give the same answers. A running API also has this in an interactive page, at `/docs`.

In the examples, put a password of your own in place of `<password>`: the usual ones, such as `Secret@123`, are in known leaks, and the API answers `422`.

| Method | Endpoint | Access | Description |
|--------|----------|--------|-------------|
| `GET` | `/health` | public | Liveness: the process is up (no database) |
| `GET` | `/health/ready` | public | Readiness: the database answers a query within 2 seconds, otherwise `503` |
| `POST` | `/auth/token` | public | Log in (OAuth2 password form), get a token pair |
| `POST` | `/auth/refresh` | refresh token | Exchange a refresh token for a new pair |
| `POST` | `/auth/logout` | refresh token | Revoke a refresh token |
| `POST` | `/auth/accept-invite` | invite | Set a password with an invite |
| `GET` | `/users/me` | any user | Get my profile |
| `PUT` | `/users/me` | any user | Update my name and email |
| `PUT` | `/users/me/password` | any user, logged in | Change my password |
| `GET` | `/users/me/tokens` | any user, logged in | List my personal tokens |
| `POST` | `/users/me/tokens` | any user, logged in | Create a personal token, shown this one time |
| `DELETE` | `/users/me/tokens/{token_id}` | any user, logged in | Revoke a personal token |
| `GET` | `/users` | admin | List users (pagination + filters) |
| `GET` | `/users/{user_id}` | admin | Get user by ID |
| `POST` | `/users` | admin | Create user (with a role, with or without a password) |
| `POST` | `/users/{user_id}/invite` | admin, logged in | Create an invite for a user without a password, shown this one time |
| `PUT` | `/users/{user_id}` | admin | Update user, role and password included |
| `PATCH` | `/users/{user_id}/inactivate` | admin | Inactivate user |
| `PATCH` | `/users/{user_id}/reactivate` | admin | Reactivate user |
| `PATCH` | `/users/{user_id}/unblock` | admin | Unblock user |
| `DELETE` | `/users/{user_id}` | admin | Delete user |

There is no public sign-up: only an admin creates users. "Logged in" means that the route refuses a
[personal token](#personal-tokens).

## Authentication

Log in with the OAuth2 password flow: a form with the email in `username`.

```bash
curl -X POST http://localhost:8000/auth/token \
  -d "username=admin@example.com" -d "password=<password>"
```

```json
{
  "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
  "refresh_token": "kq3L...",
  "token_type": "bearer",
  "expires_in": 900
}
```

Send the access token on every protected route:

```bash
curl http://localhost:8000/users/me -H "Authorization: Bearer $ACCESS_TOKEN"
```

When it expires (`ACCESS_TOKEN_EXPIRE_MINUTES`), exchange the refresh token for a new pair. Each
refresh token works once: the pair you get back replaces it.

```bash
curl -X POST http://localhost:8000/auth/refresh \
  -H "Content-Type: application/json" -d "{\"refresh_token\": \"$REFRESH_TOKEN\"}"
```

Logout ends the refresh token (`POST /auth/logout` with the same body, answers `204`). The
access token stays valid until it expires, so keep its lifetime short.

- Refresh tokens are random strings stored only as SHA-256 hashes, and expire after
  `REFRESH_TOKEN_EXPIRE_DAYS`.
- Sending a refresh token that was already exchanged again, to a refresh or to a logout, deletes
  every refresh token of that user: it means the token leaked. So log out with the newest one.
- Changing a password, inactivating and deleting a user revoke their refresh tokens.
- A refresh token that ended without being exchanged (a logout, a new password, an inactivation,
  or a refresh by a blocked or inactive user) is only refused when it shows up again: the sessions
  opened since then go on.
- Logging in deletes the user's expired refresh tokens from the database.
- Every request reads the user again, so a blocked, inactive or deleted user loses access at once,
  even with a valid access token.
- A wrong password gets the same `401` whether the email is unknown or the user is blocked or
  inactive; the `403` for a blocked or inactive user only comes with the right password. So the
  API does not reveal which accounts exist, nor their state.
- A wrong current password on `PUT /users/me/password` counts as a wrong password at login, toward
  the same `MAX_LOGIN_ATTEMPTS`. The one that blocks still gets `400`, and every later request,
  with the same token too, gets `403`. A change that works clears the count. A block does not end
  the refresh tokens, but a blocked user cannot refresh.

## Personal tokens

A program, such as the [MCP server](mcp-server.md), should not hold your password. Log in and create a
personal token for it instead:

```bash
curl -X POST http://localhost:8000/users/me/tokens \
  -H "Authorization: Bearer $ACCESS_TOKEN" -H "Content-Type: application/json" \
  -d '{"name": "MCP server", "scope": "read", "expires_in_days": 90}'
```

The answer has the token, which starts with `dum_pat_`. It is shown only this time: the database
keeps its SHA-256 hash. Send it like an access token, in `Authorization: Bearer`.

- `scope` is `read` (the default), which allows only `GET`, or `read:write`. What the scope does not
  allow gets `403`.
- It expires after `expires_in_days`, from 1 to 365 (default 90), and cannot be renewed. Each user has
  at most 20 that still work; one more gets `409`.
- It acts as its owner, read again on every request. A blocked or inactive owner gets `403`, and the
  token works again once they are reactivated. Changing the password does not revoke it.
- It never manages tokens, sets a password or reads an invite, whatever its scope. Otherwise, whoever
  stole one could get a login and outlive its revocation. So an admin's `read:write` token can create
  a user only [without a password](#users-without-a-password).
- `GET /users/me` shows the scope of the token it was called with, in `token_scope` (`null` after a
  login), so a program can tell what it may do.
- `GET /users/me/tokens` lists yours, with the last use (up to 5 minutes behind). Expired ones stay
  in the list until you create another. `DELETE /users/me/tokens/{token_id}` revokes one at once.
- Nobody else sees or revokes your tokens, not even an admin. To cut them all, an admin inactivates
  the user.

## Create User

```http
POST /users
Authorization: Bearer <admin access token>
Content-Type: application/json

{
  "name": "Alice Silva",
  "email": "alice@example.com",
  "password": "<password>",
  "role": "user"
}
```

`role` is `admin` or `user` (default `user`).

**Response** `201 Created`

```json
{
  "id": "550e8400-e29b-41d4-a716-446655440000",
  "name": "Alice Silva",
  "email": "alice@example.com",
  "role": "user",
  "is_active": true,
  "is_blocked": false,
  "is_pending": false,
  "created_at": "2026-03-20T21:00:00Z",
  "updated_at": "2026-03-20T21:00:00Z"
}
```

## Users without a password

Leave `password` out (or send `null`) and the user is created with `is_pending: true`: nobody knows a
password for them, so they cannot log in. They set it with an invite, which an admin asks for:

```bash
curl -X POST http://localhost:8000/users/$USER_ID/invite -H "Authorization: Bearer $ACCESS_TOKEN"
```

```json
{
  "invite": "dum_inv_...",
  "expires_at": "2026-03-21T21:00:00Z"
}
```

Hand the invite to the person, who chooses the password and then logs in as usual:

```bash
curl -X POST http://localhost:8000/auth/accept-invite \
  -H "Content-Type: application/json" -d '{"invite": "dum_inv_...", "password": "<password>"}'
```

- An invite works once, for 24 hours. It is shown only this time: the database keeps its SHA-256 hash.
  Asking for another one replaces it.
- It is as good as a password, so a personal token cannot ask for one: the admin logs in. The API sends
  no email. Pass it on through a channel you trust.
- An invite that is unknown, expired, used, replaced or cancelled always gets the same `400`. A password
  that is refused does not spend the invite.
- Setting the password as an admin (`PUT /users/{user_id}`) ends the pending state and cancels the
  invite. Inactivating the user cancels it too: after a reactivation, ask for a new one.
- Wrong passwords do not block a pending user: there is nothing to guess, and whoever knows the email
  could otherwise lock them out before they start.
- A pending admin does not count as an admin who can log in, so the last one able to log in stays protected.

## List Users

```http
GET /users?limit=20&offset=0&name=alice&is_active=true
```

```json
{
  "total": 1,
  "limit": 20,
  "offset": 0,
  "users": [...]
}
```

## Query Parameters

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `limit` | int | 20 | Records to return (max: 100) |
| `offset` | int | 0 | Records to skip |
| `name` | string | — | Filter by name (partial match) |
| `email` | string | — | Filter by email (partial match) |
| `is_active` | bool | — | Filter by active status |

## Validation Rules

| Field | Rules |
|-------|-------|
| `name` | Letters and spaces only (accents supported), minimum 2 words |
| `email` | Valid format, normalized to lowercase, must be unique |
| `password` | 8-32 characters and at most 72 bytes (an accented letter takes 2 bytes, an emoji 4), must contain at least one uppercase letter, one lowercase letter, one digit, and one special character; stored as bcrypt hash |
| `role` | `admin` or `user` |

**Breached passwords.** When a password is set (`POST /users`, `PUT /users/{user_id}` with a
password, `PUT /users/me/password`, an accepted invite, and the first admin), the API checks it against
[Have I Been Pwned's Pwned Passwords](https://haveibeenpwned.com/Passwords) and refuses it with
`422` when it appears in a known breach. Only the first 5 hex characters of the password's SHA-1
are sent (k-anonymity, with padding); the match happens in the API. Login never checks, so a user
whose password was breached later can still log in and change it. If the check cannot get an
answer (network error, timeout, a status other than 200), the password is allowed, with a warning
in the log. `BREACHED_PASSWORD_CHECK` turns it `off`, or to `warn` (log only). `uv run seed` writes
straight to the database, so it never runs the check.

## Error Responses

| Status | Scenario |
|--------|----------|
| `400 Bad Request` | Wrong current password on a password change; the invite does not work; a body that cannot be read, such as one with broken characters |
| `401 Unauthorized` | Invalid email or password; missing, invalid, expired or revoked token |
| `403 Forbidden` | User is blocked or inactive (at login, only with the right password); route is for admins only; the personal token does not allow it |
| `404 Not Found` | User does not exist; you have no personal token with this ID |
| `409 Conflict` | Email already registered; the action would leave no admin who can log in; you already have 20 personal tokens; an invite for a user who has a password, is blocked or is inactive |
| `413 Content Too Large` | The body of the request is over 16 KiB |
| `422 Unprocessable Entity` | Invalid request; the new password appears in a data breach |
| `503 Service Unavailable` | Only on `/health/ready`: the database does not answer |

`detail` is a message, except in the `422` of an invalid request, where it is a list. Each error
there has only the keys `type`, `loc` and `msg`, and never repeats what was sent, so a rejected
password does not come back in the answer:

```json
{
  "detail": [
    {
      "type": "string_too_short",
      "loc": ["body", "password"],
      "msg": "String should have at least 8 characters"
    }
  ]
}
```
