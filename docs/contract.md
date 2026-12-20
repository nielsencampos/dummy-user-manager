# The contract of the API

What any implementation of this API must do, so that a client cannot tell one from another. The
Python API defines it, and CI fails when that API changes without it. English only, like
[CLAUDE.md](../CLAUDE.md).

| Where | What it says |
|---|---|
| `api/openapi.yaml` | Routes, bodies, statuses and descriptions |
| `api/cases/` | The exact answer to more than 1,400 requests |
| This page | What neither can say: what is stored, in which order, how long, what is logged |

All of it holds on PostgreSQL and on MySQL: the tests run every case on both, and no case says which
database it is for.

When this page and the code disagree, the code is right, and this page has a bug.

## The schema

`api/openapi.yaml` is exported from the app, never edited by hand:

```bash
uv run python scripts/export_openapi.py
```

`info.version` is always `0.0.0` in the file. The contract says what the API does, not which release
does it, so a version bump changes nothing here. Each API serves the schema at `/openapi.json` with
its own version in that field.

## The cases

`tests/test_contract.py` sends every case to the app and compares the status, the headers and the
body. The files are plain JSON, so a test suite in any language can read them.

`setup.json` is what every case starts from: the settings, the rows to insert (a token or an invite is
stored as its SHA-256 hash), the breached passwords that the fake Pwned Passwords API knows, the
`Authorization` header behind each `as`, and the headers every answer has. Run each case on those
rows and undo what it wrote, for example with a transaction that is rolled back.

The other files are lists of cases:

```json
{
  "name": "a name that is not a name",
  "request": {"method": "PUT", "path": "/users/me", "as": "user", "json": {"name": "Bia"}},
  "response": {"status": 422, "body": {"detail": ["..."]}}
}
```

- **Request:** `path` goes out as it is written, query included. `as` is a key of `authorization` in the
  setup; without it there is no token. The body is `json` (sent with its content type), `body` (text) or
  `base64` (bytes); `headers` come last and win. With `times` the `body` is repeated that many times.
- **Response:** `headers` has only what differs from the setup's, and `null` is a header that must be
  missing. No other header may appear, except `Connection`, `Content-Length`, `Date` and `Server`. `Allow` is in
  alphabetical order.
- **Before:** a few cases have `before`, a list of requests to send first. Each must succeed, or answer exactly
  the `status` it has, when it has one: a login that must fail says 401.
- **Body:** compared as JSON, with `1`, `1.0` and `true` all different; the order of keys is free.
  A string such as `<uuid>` or `<time>` is a placeholder, whose pattern is in the setup. A body of
  `<any>` is not compared.

To add a case, write its name and request. To record the answers, of new cases and of old ones:

```bash
uv run pytest tests/test_contract.py --record-cases
```

It writes down whatever the app answers, so the review of the diff is the real check. One test fails
until every status a route declares, and a 422 for each field, has a case.

**Outside the contract:**

- Characters that entered Unicode after version 15.1. Python 3.13 and 3.15 already disagree on them.
- How deep JSON may nest before it is the 400 of an unreadable body. Python has no fixed limit.
- The segments `.` and `..` in a path, encoded or not: clients and proxies remove them on the way.
- A path with a broken escape, such as `/users/%zz`. Python takes it as text; Go's HTTP server answers 400 before
  the API sees it.
- A request whose headers are over about 16 KiB. It is refused before the API sees it: 431 in Go and 400 in Python.
  Neither limit is exact.
- The HTML of `/docs` and `/redoc`, though both APIs serve the same files.
- An access token signed with the right key whose claims neither API writes, such as an `exp` that is a text. Only
  whoever has the key can make one.
- Half of a Unicode character (`"\ud800"` alone) in `current_password`. Python takes it, and bcrypt raises on it: a
  500, a known bug. Go refuses it with the `string_unicode` of every other field.
- A multipart body whose `charset` names an encoding other than UTF-8, ASCII or Latin-1. Python decodes it with that
  encoding, and Go as Latin-1. Python 3.13 does not know the name `csutf8`, which 3.15 takes for UTF-8.
- A form over the size limit that does not declare its size and is also broken. Python reads it in pieces and may
  find the error before the 413; Go reads it whole before it parses it, and answers 413.

Broken multipart bodies are read as python-multipart reads them, and only the cases in `login.json` freeze the
answers. Some of the rest is what that library may change, such as dropping the last part of a body that has no
closing boundary. `tests/test_go_matches_python.py`, which CI runs, sends random broken bodies, and half a character
in every text of every JSON body, to both APIs at once, and fails when an answer differs.

## Order of the checks

The cases in `access.json` prove it. The first that fails gives the answer:

1. The size of the body: 413 when the request declares more than 16 KiB (16,384 bytes), on any route, the ones that
   ignore it too. When the size is not declared, the same 413 comes in step 3, once too much of it was read.
2. The route: 404, 405, or 307 for a trailing slash.
3. The body as JSON or as a form: 422 for malformed JSON, 400 for one that cannot be decoded. This
   comes **before** the token.
4. The bearer token (401), the owner's state (403), the `read` scope (403), a route that needs a login
   (403) and the admin role (403).
5. Every error of the query and the body together, in the order of the fields in the schema (422).
6. A password sent with a personal token (403).
7. The service: 404, then the breach check (422), then 409.

See `get_identity()` and the dependencies after it in `api/dependencies.py`.

## Passwords

- bcrypt with cost 12. Python writes the `$2b$` prefix and Go `$2a$`; each reads the other's (`go/internal/service/crossover_test.go`).
- **More than 72 bytes is a wrong password, whatever bcrypt says.** Go's bcrypt refuses to hash more,
  but compares only the first 72 bytes: without the check of the length, a longer password logs in. The first
  72 bytes are compared all the same, for the time it takes: see the unknown email below.
- `current_password`, like every text of a body, refuses a lone surrogate (half of a UTF-16 pair, such as `"\ud800"`)
  with the `422` `string_unicode` of the field, never quoted. It is refused before the route, so it is not counted
  as a wrong password, like any other `422`.
- A new password cannot have a line feed, not even at the end. One stored before 4.0 may end in one: the
  login and `current_password` take any text, so it still works.
- An unknown email costs one bcrypt comparison with a fixed hash of the same cost, so the time of bcrypt does not
  tell which emails exist. Counting a wrong password adds 3 to 5 ms to about 200: whoever can
  measure that, over many logins, still learns it. The rate limit of the ingress is what stops them. A pending user has the hash of a secret nobody keeps.
- **A wrong current password on `PUT /users/me/password` counts as a wrong login**, toward the same
  `MAX_LOGIN_ATTEMPTS`, with the same rules: a user who is blocked, inactive or pending is not counted, the last
  usable admin is never blocked, and the attempt that blocks still gets the same `400`. The next request gets
  `403` from the token's check, before the route. A block keeps the refresh tokens, as at login: a blocked user
  cannot refresh, and a refresh refused that way deletes its token. A change that succeeds clears the count in its
  transaction; one refused for a breached new password does not, since nothing was written. The personal token's
  `403` and the order of the checks are unchanged, so the breach check still runs only after the right password.
- Neither a connection nor a transaction stays open during bcrypt or the breach check. What was read before is
  compared again under the row's lock. See `UserService.login()` and `change_password()`, and
  `tests/test_concurrency.py`.

## Emails

- The address is validated, normalized (NFC, IDNA to Unicode) and then put in lowercase, where a
  final Greek sigma has its own form. `Name <a@example.com>` is accepted and stored as the address.
- The login looks for the email as typed, trimmed and in lowercase, and then for the form a creation would
  store. So a user created as `a@xn--bcher-kva.com`, and stored as `a@bücher.com`, logs in with either.
  The first lookup is needed: storing a stored email again changes a few with Greek accents.
- An email that is not valid has only the first lookup. Whatever the email, there is one bcrypt check.
- A filter of `GET /users` is plain text inside the name or email, in any case, accents included: `%`, `_`
  and `\` are themselves.
- The application puts the filter in lowercase, not the database: the two know different letters, and MySQL's
  `LOWER()` turns `Ⱥ` into nothing. A stored name or email can go through either database's.
- **Two rules of lowercase**, and no library has both as its default. The cases in `query.json` and
  `emails.json` prove them.

  | | Rule | `ΟΔΟΣ` | `İ` | Python | Go |
  |---|---|---|---|---|---|
  | An email, stored or typed at login | Unicode's full mapping, on the whole text | `οδος` | `i̇` (two characters) | `str.lower()` | not `strings.ToLower` |
  | A filter | One character into one, wherever it is | `οδοσ` | `i` | `_lower()` in `user_repository.py` | `unicode.ToLower` on each rune |

## Breach check

`PwnedPasswordsClient` and `UserService._ensure_not_breached()`; `tests/test_breached_passwords.py`.

- Only the first 5 characters of the password's SHA-1 leave, with the headers
  `Add-Padding: true` and `User-Agent` (name and version). An entry with a count of 0 is padding, not a breach.
- 3 seconds for each step (connect, send, each read). A proxy in `HTTPS_PROXY` is used. Redirects are
  not followed: any status but 200 counts as no answer.
- With no answer the password is accepted, with a warning. The warning has the kind of error or the
  status, never the error's text, which may carry the URL and so the 5 characters.
- `enforce` refuses a breached password, `warn` logs and accepts it, `off` sends nothing.
- `PUT /users/me/password` checks the current password first, and `accept-invite` the invite, so a wrong
  one sends nothing.

## Tokens

| | Format | Stored | Lifetime |
|---|---|---|---|
| Access | JWT, HS256 | no | `ACCESS_TOKEN_EXPIRE_MINUTES` |
| Refresh | 64 URL-safe characters (48 random bytes) | SHA-256 in hexadecimal | `REFRESH_TOKEN_EXPIRE_DAYS` |
| Personal | `dum_pat_` and 43 (32 random bytes) | SHA-256 of the whole token | 1 to 365 days |
| Invite | `dum_inv_` and 43 | SHA-256 of the whole invite | 24 hours |

- **Claims of an access token:** `sub` (the user's ID), `role`, `type` (`access`), `jti` (a random UUID),
  `iat` and `exp`, in whole seconds. `sub`, `type`, `iat` and `exp` are required. A token with an
  `aud`, or with an `nbf` in the future, is refused; an `iat` in the future is not. `role` is not trusted:
  the user is read on every request.
- The prefix alone tells a personal token from a JWT. Its last use is written after the owner's state is
  checked, but before the scope is, at most every 5 minutes.
- **Rotation:** lock the owner's row, revoke the token only if it is still usable, store the next one, commit.
  If the owner may not log in, the old token is deleted, since it was exchanged for nothing, and the error
  comes after the commit.
- **Reuse:** a known token that could not be consumed ends every session of its owner, unless it had only
  expired. Under the same lock it is read again, then every refresh token of the owner is deleted, the spent
  ones too: the same copy sent again is unknown, and does not end the sessions of a later login. A login
  deletes the owner's expired ones.
- **Logout:** lock the owner's row and read the token again, in one transaction. An unknown one changes
  nothing. One that was not exchanged, live or expired, is deleted alone. A spent one is a reuse, as at a
  refresh: every refresh token of the owner is deleted in the same transaction, with the same warning. The
  answer is `204` in every case. Leaving a spent one alone would hide a theft: the thief exchanges a copy, the
  client logs out with the old token and throws it away, and the new one is renewed for good. The logout takes
  only the owner's row, never the admins.
- **A logout and a rotation of the same token** wait for each other on the owner's row. A rotation first leaves
  the token spent, and the logout then ends every session, the new token included. A logout first deletes the
  token, and the rotation then finds it unknown: it answers `401`, with no reuse. So a client that refreshes
  and then logs out with the old token (a bug, or a logout sent while its refresh was still on the way) ends
  every session of the user, as two refreshes with one token already do. Accepted: the server cannot tell that client
  from a thief, and the mistake costs a login, where the other answer costs a session that a thief keeps.
- A new password and an inactivation delete every refresh token of the owner, the spent ones too, in the same
  transaction. So only a refresh that gave new tokens leaves `revoked_at` set, and a token that ended in any
  other way is unknown. None of them touches the personal ones.
- A database that 4.0.0 used may still have tokens that it marked on a logout, a new password, an
  inactivation or a refused refresh. Nothing tells them from the spent ones, so the first use of one, at a
  refresh or at a logout, still ends every session, once: it deletes them all. So does a logout that 4.0.0
  marked, sent again by a client. It lasts while such rows do: a new password, or their expiration and the
  next login, deletes them, and during a rolling update from 4.0.0 its pods still mark some.

See `TokenService`, `PersonalTokenService` and `InviteService`, with `tests/test_tokens.py`,
`test_personal_tokens.py` and `test_invites.py`.

## Locks and the last admin

- **What starts, ends.** A client that leaves does not stop its request: the failed login it sent is counted,
  and each write is a transaction, so nothing is left halfway. A server that cancels the work of a client that
  is gone would let anyone guess passwords with no lockout.
- The order is always the usable admins, by ID, then the user's row. Whoever already holds a user's
  row never asks for the admins. An invite or a token is touched only under its owner's lock.
- An admin is usable when active, not blocked and not pending. The last one is never blocked, inactivated,
  deleted or demoted. The check compares IDs, not a count, and reads the user after both locks: see
  `UserService._lock_user()`.
- A failed login, or a wrong current password, counts in a statement of its own, which commits whatever happens next. The block that may
  follow is another transaction, which reads the state and the count again.
- **`updated_at` moves with every write of a user but one:** a wrong password, which only counts. If it did,
  anybody who knows an email could change a date that `GET /users` shows. The block that may follow moves it, and so
  does a login or a password change, which clears the count. The cases about `updated_at` in `routes.json` prove it.
- The unique index decides who gets an email, not a query before the insert.
- Every connection is in `READ COMMITTED`: what is read after waiting for a lock is what is there now.
- A deadlock runs the whole transaction again, up to 3 attempts, and only the outermost one: a nested one is
  already gone. Nothing in it reaches outside the database, the slow work before it is not repeated, and
  what it logs at `INFO` or above comes after the commit. So a login that ran twice leaves one refresh
  token and one line, and a failed one counts once. `TestDeadlocks` in `tests/test_engines.py` forces it.
- While an admin's invite is being accepted, PostgreSQL answers a removal of the other admin at once (409,
  still the last one), and MySQL waits to see whether the password is committed, then answers by that. Both are
  right, and neither leaves the system without an admin.

Each race has a test that fails without its lock, in `tests/test_concurrency.py`, `test_tokens.py`,
`test_invites.py`, `test_service_roles.py` and `test_personal_tokens.py` (the limit of 20). Another implementation needs the same tests.

## Headers

Every answer has the headers of `setup.json`, with three exceptions. An HTML page has no
`Content-Security-Policy`, only paths that start with `/auth/` or `/users` have `Cache-Control: no-store`,
and a 307 has no `Content-Type`. Its `Location` is a path, with no scheme and no host: behind an ingress the API only
knows `http`, and a client that follows it there would send a password or a token in the clear.

An unexpected error is a 500 with the text `Internal Server Error`, the same headers and nothing about
what happened. The log has the method, the path and the kind of error, never its text. There is no CORS, HSTS nor rate limit: those belong to the ingress.

Times are in UTC, end in `Z`, and have six decimals or, at a whole second, none.

## Health

- `/health` never touches the database.
- `/health/ready` runs `SELECT 1` and gives up after 2 seconds, with a deadline of its own, so it also holds
  for a database that accepts connections and never answers. The answer is then a 503 with
  `{"detail": "Database unavailable."}`.
- One query runs at a time, whatever the number of checks: the route is public. The others wait for their
  turn inside the same 2 seconds.
- A slow query is never cut: only the login to the database has a timeout.
- A connection to a server that vanished is given up in about 10 seconds: TCP keepalive after 5 seconds, 3
  probes 2 seconds apart, and a limit of 10 seconds on data sent and not acknowledged. Without it, the one
  query would stay on the dead connection after the database is back.

See `readiness_check()` in `main.py`, `db/engines/`, and `tests/test_errors.py` and `test_engines.py`.

## Settings

Read from the environment on startup. A wrong one stops the API, with a message that names it.
`core/config.py` has the messages and `tests/test_config.py` checks them.

| Variable | Default | Valid |
|---|---|---|
| `DATABASE_URL` | required | `postgresql://`, `postgres://` or `mysql://`, which picks the database; never quoted in an error. A MySQL one takes no options. In a PostgreSQL one, `options` is ignored with a warning, and so is `PGOPTIONS`. Go refuses, by name, the few options of libpq that its driver does not have and that matter for security, such as `sslcrl` and `requirepeer` |
| `MYSQL_SSL_CA` | none | MySQL only: an existing file. With it, the server's certificate and name are checked. Without it, the connection still uses TLS, and a server that has none stops the startup |
| `JWT_SECRET_KEY` | required | at least 32 characters |
| `ACCESS_TOKEN_EXPIRE_MINUTES`, `REFRESH_TOKEN_EXPIRE_DAYS`, `MAX_LOGIN_ATTEMPTS` | 15, 7, 5 | ASCII digits, more than 0. At most 52,560,000 and 36,500 (a hundred years), and 2,147,483,647 |
| `BREACHED_PASSWORD_CHECK` | `enforce` | `off`, `warn`, `enforce`; any case, spaces around ignored |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`; any case, spaces around ignored |
| `HOST` | `127.0.0.1` | empty is the default, not every interface; `::` is every address, IPv4 and IPv6, and works on a machine with no IPv6 |
| `PORT` | 8000 | 1 to 65535 |
| `ADMIN_NAME`, `ADMIN_EMAIL`, `ADMIN_PASSWORD` | none | all three or none; an error never quotes the value |

- Set but empty is an error for the numbers, `LOG_LEVEL` and `BREACHED_PASSWORD_CHECK`.
- The API never creates the schema. It waits up to 30 seconds for the first connection.
- The Go API also refuses to start on a database with no schema, or with one older than it needs. It accepts a
  newer one, with a warning: in a rolling update the new version migrates first, and migrations only add.
- The first admin is created when no admin with a password exists, through the same validation and breach
  check as any user. When the email is taken, it changes nobody: it logs a warning, or an `INFO` line if
  another replica just created that admin.
- `LOGS_PATH` and `RELOAD` belong to the Python API.

## Log events

The levels and what each event carries are part of the contract; the layout of a line is not.

| Level | Events |
|---|---|
| `DEBUG` | Users listed (total, limit, offset); a user read (`id`); a transaction run again after a deadlock (attempt) |
| `INFO` | Start, stop and pool open. A user created (`id`, email, role, pending), updated (`id`, names of the fields), inactivated, reactivated, unblocked or deleted. Login, refresh and password changed (`id`). An invite created or accepted (`id`). A personal token created (`id`, token `id`, scope) or revoked (`id`, token `id`). The first admin created |
| `WARNING` | Anything refused: a token, an invite or a refresh token (the reason), a login (the email), the state, the role or the scope (`id`), not found, conflicts, a breached password. A wrong current password (`id`). A block after wrong passwords, at login or as the current one, and the last admin not blocked (count, `id`). A reused refresh token (`id`). A breach check with no answer, or a breached password allowed. The `options` of a PostgreSQL URL ignored. Not ready (the kind of error) |

- Never a password, a hash, a token, an invite or the first characters of the SHA-1 digest.
- A user is an `id`. The email appears only where it is the subject: a creation, a duplicate, a failed login.
- The username of a failed login, and an ID of the path that belongs to nobody or is quoted in a refusal, are cut to
  254 characters and escaped, so they cannot forge a line. Any other ID is logged as the database has it.
- The reason a token or an invite was refused is only in the log: the client gets one message for all.
