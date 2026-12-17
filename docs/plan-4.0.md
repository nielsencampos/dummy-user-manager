# Plan for 4.0.0

The working plan for 4.0.0, for the maintainer and for every session that works on it. English only,
and temporary: the release PR deletes it, once its decisions live in `docs/adr/`.

**Every session:** read this file and [CLAUDE.md](../CLAUDE.md) first. Work on one phase only. In the
phase's last commit, tick its box in [Status](#status) and record what was decided.

## Goal

At install time the user picks the API (`python` or `go`), the database (`postgresql` or `mysql`)
and where the database runs (`local` or `external`, for both). Every combination behaves the same,
and the QA suite proves it. Everything ships together in 4.0.0, with no 3.1 or 3.2.

## Status

Each row is one branch and one PR. A row starts when the rows it needs are merged.

| Done | Phase | Content | Needs |
|---|---|---|---|
| [x] | A | Open findings of the PR 39 review | - |
| [x] | B1 | Personal access tokens in the API; the MCP server uses one | A |
| [x] | B2 | Users without a password, and invites | B1 |
| [x] | B3 | Write tools in the MCP server | B1, B2 |
| [x] | 0 | Frozen OpenAPI contract, unwritten behavior, Go stack proposal | B3 |
| [x] | 0b | Two fixes before the freeze: the email at login, a line break in a password | 0 (same PR, 46) |
| [x] | 1a | MySQL in the Python version | 0 |
| [x] | 1b | `migrate-db`, both directions | 1a |
| [x] | 2a | Go: foundation, auth and health | 1a |
| [x] | 2b | Go: users, tokens and invites | 2a |
| [x] | 3 | QA matrix over the 4 combinations, TLS, security review | 1b, 2b |
| [x] | 3b | Comments on every table and column | 3 |
| [x] | B4 | The MCP server as a service, over HTTP, that the install turns on or off | 1a |
| [x] | 4a | Images, Compose, and the script that switches the database | 3b, B4 |
| [x] | 4b | Helm chart, NetworkPolicy, kind, and the EKS and RDS guide | 4a |
| [x] | 5a | Architecture doc, ADRs, the map of the project and the XOK document | 4b |
| [x] | 5b | The site, and the GitHub settings in Terraform | 5a |
| [x] | 6 | New README | 5b |
| [x] | 6b | The audit of the whole project, and its fixes | 5b |
| [ ] | R | Version bump, release notes, full QA, then the tag | 6, 6b |

1b and 2a can run at the same time. The rest is a line: each phase changes what the next one
freezes or copies.

## Rules

- One branch and one PR per row, described with `.github/pull_request_template.md`. Never commit to
  `main`; never merge or tag without the maintainer's approval.
- At the end of a phase, run the checks, show the result and wait for the maintainer's OK. Python:
  those in CLAUDE.md. Go: `go vet`, `golangci-lint`, `go test -race`, `govulncheck`. Docs:
  codespell, `check_docs.py` and LanguageTool in the three languages.
- Coverage never drops below 97% in Python and 95% in Go.
- Never `latest`: images by digest, tools and actions by exact version or SHA.
- Compatibility: a 3.x install on PostgreSQL upgrades to 4.0 with the same Helm values and the same
  `.env`. During the rolling update 3.x pods run on the 4.0 schema, so a migration only adds.

## Decisions

Made by the maintainer:

- MySQL only. MariaDB is neither tested nor promised.
- Alembic (Python) is the only source of the schema. With the Go API it runs from the
  Python image, which is not built a second time for it: an init container in Helm, a one-shot service in
  Compose (2026-12-15, phase 0).
- `migrate-db` copies PostgreSQL to MySQL and back: ids, password hashes, states, refresh tokens.
- No password ever passes through the model in the MCP server.
- The last usable admin is never blocked (2026-12-15, details below).
- The MCP server is also published as a Docker image (2026-12-15, phase 4).
- The admin fetches an invite outside the MCP server (2026-12-15, phase B2).
- A 422 is identical in both APIs, `msg` included (2026-12-15, phase 0).
- The Go stack, folders and CI (2026-12-15, phase 0).
- Odd ids and the incomplete `Allow` are copied to Go as they are (2026-12-15, phase 0).
- A new password cannot end in a line break (2026-12-15, phase 0b).
- MySQL 9.7 LTS, the only MySQL line tested (2026-12-15, phase 1a).
- The admin bypass of the `main` ruleset goes away (2026-12-15, phase 5).
- The MCP server can also run as a service next to the API, chosen at install time and off by default
  (2026-12-15, phase B4). The stdio server stays.
- PyMySQL with SQLAlchemy's pool; filters in lowercase in the app, on both engines; an index on `role` on
  MySQL only; one CI job for both engines (2026-12-15, phase 1a).
- `migrate-db` reads `SOURCE_DATABASE_URL` and writes to `DATABASE_URL`, refuses two databases of the same
  engine, and has `--check` (2026-12-15, phase 1b).
- The Go tests cover at least 95% of statements (2026-12-15, phase 2a).
- The Go API accepts a database with a newer schema than it knows, with a warning in the log (2026-12-15, phase 2a).
- The Python API sets `READ COMMITTED` on every PostgreSQL connection, whatever the server's default (2026-12-15,
  phase 2a).
- A path with a broken escape (`/users/%zz`) is outside the contract: Python takes it as text, and Go's net/http answers
  400 before our code runs (2026-12-15, phase 2b).

- From the security review (2026-12-16, phase 3), in both APIs unless it says otherwise:
  - The `Location` of a 307 is a path.
  - A body over 16 KB (16,384 bytes) is a 413. It was an ingress matter until five requests of 1 MB killed a pod.
  - Headers over about 16 KB are refused by the server, 431 in Go and 400 in Python, where that needs uvicorn's `h11`
    parser: the default one has no limit. It costs about 0.1 ms a request.
  - Python: the text of a driver's error is never logged, there is no access log, `/docs` is the Go page, and a stop
    waits 25 seconds at most.
  - Left as they are, and written down: the 3 to 5 ms of a login that tell a known email, the 403 to the right
    password of a blocked user, and the odd tokens that only who has the key can sign.
- The site is made with Starlight, with its default look (2026-12-16, for phase 5b).
- The description opens with the line of the home page, and then tells the choice (2026-12-16, phase 5b).

Nothing waits for the maintainer now.

### Decision 1: the last admin (decided)

**Never block the last usable admin.** The temporary lockout was rejected; the table says why.

Today 5 wrong passwords block any account until an admin unblocks it, and a blocked admin still
counts as active. Anyone who knows the only admin's email can leave the system with no admin.

| | Never block the last usable admin | Temporary lockout |
|---|---|---|
| Rule | An admin is usable when active and not blocked. A failed login never blocks the last one: it logs a warning. | Every lockout ends by itself after N minutes. |
| Closes the hole | Yes: one admin can always log in. | Partly: 5 wrong passwords every N minutes keep the admin out. |
| Cost | No migration, no API change. | A `locked_until` column, a new setting, and a new meaning for `is_blocked`, in both APIs. |
| Weak side | Unlimited guesses on that one account. bcrypt and the password rules slow them; rate limiting belongs at the ingress. | Guessing continues, slowly, on every account. |

`lock_active_admins()` must count usable admins, and the block itself must take that lock, or two admins
attacked at once are both blocked.

## Phase A: findings of the PR 39 review

Python only. A test for each behavior change. The table in
[PR 39](https://github.com/nielsencampos/dummy-user-manager/pull/39) has the original wording.

1. Never block the last usable admin, and stop counting a blocked admin as active: decision 1.
2. Login deletes the user's expired `refresh_tokens` rows. An expired token already answers the same
   401 as an unknown one, so nothing visible changes.
3. With 5: login checks the hash, then locks the user's row and compares the stored hash and state
   with what it checked, and only then issues the tokens. `change_password` does the same before it
   writes.
4. Read the user again after `lock_active_admins()`.
5. No database connection is held during bcrypt or the Pwned Passwords call. Today `get_db` holds one
   for the whole request, and `get_current_user` depends on it, so moving one call is not enough: the
   repositories must borrow a connection per unit of work. Keep that seam small and free of psycopg
   types where possible: phase 1a puts MySQL behind it.
6. Security headers on an unhandled 500, in an exception handler.
7. The 422 body is only `type`, `loc` and `msg` for each error, with no `input`. Both APIs must
   produce this shape, so this is the moment to settle it. Check that no `msg` quotes the input.
8. `uv run clean` touches only the project's own files: not `.venv`, not the global uv and pre-commit
   caches.
9. `text` in the `needs` of `build-and-push`.
10. Explicit `description` and `responses` (401, 403, 404, 409, 422) on every route.
11. `GET /health/ready` runs a query with a short timeout and answers 503 when it fails. `/health`
    stays as the liveness check. The chart's readiness probe uses the new route.
12. Remove `consume_refresh_token`; a malformed IPv6 `DUM_API_URL` is a `ConfigurationError`.

Done: each item has its test, the concurrency tests fail without their lock, and the README (three
languages), CLAUDE.md, the chart and the QA suite match.

Decided while building it, for the phases that copy or freeze this behavior:

- **The seam for 1a** is `db/database.py`: `Database` lends a connection per unit of work and
  `transaction()` groups several repositories. Its type hints still name psycopg's `Connection`.
- **Lock order:** the usable admins first, in id order, then the user's row. A transaction that
  holds a user's row never asks for the admins.
- **The failed login count commits on its own**, before the transaction that may block the user, so
  a wrong password always counts.
- **State changed during the slow hash:** a login answers as a new one would (401 or 403).
  `PUT /users/me/password` answers 400 if the password changed, 403 if the user was blocked or
  inactivated and 401 if they were deleted.
- **422:** an email that is not valid has one message of ours, since the library's quotes the input.
  Types and locations are still Pydantic's.
- **Readiness:** the app keeps the 2-second deadline, not the driver, so it also holds for a database
  that accepts connections and never answers. The 503 says only "Database unavailable.". One query
  runs at a time, and the pool gives up a vanished server in about 10 seconds: without that, the one
  query stays on the dead connection and the pod out of service after the database is back. MySQL and
  Go need both.
- **An expired refresh token that was also revoked** still revokes every token of its user when it is
  reused, until a login deletes its row. After that it is an unknown token, with the same 401.

## Phase B: write actions in the MCP server

The server keeps calling the API with the user's credential and never opens the database.

### B1: personal access tokens

- A `personal_access_tokens` table: id, owner, name, SHA-256 hash, scope (`read` or `read:write`),
  expiration (required), last use, revocation. Deleting the user deletes them.
- `GET` and `POST /users/me/tokens`, `DELETE /users/me/tokens/{id}`. The token is shown once and
  starts with a fixed prefix, so secret scanners can find a leaked one.
- It is accepted where an access token is. The owner is read on every request, so role, block and
  inactivation apply at once. Scope `read` allows only `GET`; a write answers 403.
- A personal token cannot create or revoke tokens, change a password or read an invite: those need a
  real login. Otherwise a leaked token could renew itself.
- Changing the password does not revoke them.
- `DUM_API_TOKEN` replaces `DUM_API_EMAIL` and `DUM_API_PASSWORD`. The old pair gets an error that
  names the new variable. This breaks MCP hosts set up on 3.x: it goes in the upgrade guide.

Decided while building it, for the phases that copy or freeze this behavior:

- **The token** is `dum_pat_` and 43 random URL-safe characters (256 bits). The hash covers the whole
  string, prefix included. The prefix alone decides whether a bearer token is a personal one or a JWT.
- **Limits**, all constants: `expires_in_days` 1 to 365, default 90; scope `read` by default; a name of
  1 to 100 characters after trimming, with no control character (U+0000 to U+001F, U+007F to U+009F)
  and not unique; 20 usable tokens per user, then 409. The creation locks the owner's row to count.
- **A personal token never sets a password**, which is wider than the list above: `PUT /users/{id}`
  with a `password` is a 403, and so is `POST /users`, since it needs one today. Otherwise an admin's
  leaked token could set a password and log in. B2 opens `POST /users` to a `read:write` token, but
  only without a password.
- **Personal tokens are refused by default.** A route opts in by taking `CurrentUserOrToken` or
  `AdminUserOrToken`, so the route that reads an invite in B2 is safe as long as it does not. The
  `read` scope is checked once, against the method. Go needs the same default, and the same test that
  goes through every route with each scope.
- **Order of the answers:** 401 for the token, 403 for the owner's state, 403 for the scope, 403 for a
  route that needs a login, 403 for the role. A valid body is needed to reach the password 403.
- **The list** (`{"tokens": [...]}`, no pages) has the expired tokens and not the revoked ones. Creating
  a token deletes both kinds of that user. Revoking twice, another user's id and an id that is not a
  UUID are the same 404.
- **The last use** is written once the owner is accepted, before the scope is checked, and at most every
  5 minutes: the request compares the value it read, and the `UPDATE` repeats the condition. It never
  locks or writes the owner's row. MySQL's `FOUND_ROWS` does not matter here: nobody reads the count.
- **Inactivating and blocking do not revoke** personal tokens, unlike refresh tokens: the owner's state
  gives the 403, and they work again after a reactivation.
- **The MCP server** refuses to start when an old variable is set, even next to `DUM_API_TOKEN`, so no
  password is left behind. It checks the token's whole format and never quotes it.
- **Rolling back to 3.x:** 3.0.0 was run on the new schema and works, deleting a user who has personal
  tokens included. But its init container fails there: 3.x Alembic does not know revision 0002. So a
  3.x pod that (re)starts after the migration does not come up, and a rollback needs a downgrade to
  0001 with the 4.0 image first, which drops the personal tokens. This holds for any new revision; the
  upgrade guide must say it.

### B2: users without a password, and invites

`POST /users` without a password creates a pending user. An admin then asks for a single-use,
short-lived invite, stored as a hash. The person sets their password at a public route that takes the invite, with the usual
password rules and breach check.

An invite is as good as the password, so the model must not see it. The maintainer chose option 1:

1. **Chosen.** The MCP tool answers only "created, invite pending". The admin logs in (Swagger
   UI, curl or a small CLI) and asks for the invite, which is shown once and replaces any previous
   one. Personal tokens get a 403 there. No new infrastructure; the admin passes it on.
2. Rejected: the API sends it by email. The most convenient, but it brings SMTP settings, a new Secret, an
   egress rule and an email server in every test, in both APIs.
3. The tool returns the invite. Rejected: the model would hold a credential.

Decided while building it, for the phases that copy or freeze this behavior:

- **The pending state** is `users.is_pending` (revision 0003), shown in `UserResponse`. `password` stays
  `NOT NULL`, with the bcrypt hash of a random, discarded secret. A missing `password` and a `null` one
  both create a pending user.
- **The creation makes no invite**, since nobody would see it: the answer only says `is_pending: true`,
  which is what B3's tool reports. `POST /users/{id}/invite` makes it: 201 with `invite` and `expires_at`,
  404, or 409 when the user has a password, is blocked or is inactive. It takes a login (`AdminUser`).
- **The invite** is `dum_inv_` and 43 random URL-safe characters. It lasts 24 hours, a constant. One row
  per user in `user_invites`; a used, replaced or cancelled invite is deleted, so it is an unknown one.
- **`POST /auth/accept-invite`** takes `invite` and `password` in the body and answers 204, with no
  login. The order is: 422 for the body, 400 for the invite (one message, whatever the reason), 422 for a
  breached password, then 400 again if the invite or the user changed meanwhile. The invite is looked
  up before the breach check and bcrypt, so an unknown one costs neither. A refused password does not
  spend it. An invite longer than 51 characters is a 422, like a long refresh token.
- **Blocked or inactive:** the same 400, and an invite never lifts either state. Inactivating cancels
  it; a block only suspends it.
- **Any new password** (invite, admin's update, own change) ends the pending state, cancels the invite and
  revokes the refresh tokens, in one transaction.
- **Wrong logins of a pending user** get the usual 401, are not counted and never block.
- **The last usable admin:** usable now means active, not blocked and not pending, and `has_admin()` on
  startup ignores pending admins. `lock_active_admins()` returns ids instead of a count. With a count, a
  pending admin removed while they accept their invite would get a wrong 409: they are not among the
  admins that were locked, but are usable once their own row is. MySQL and Go need the same comparison.
- **Locks:** accepting, creating and cancelling an invite all lock the user's row before they touch
  `user_invites`. Accepting does not lock the admins: it can only add a usable one.
- **`POST /users` with a personal token** is a 403 only with a `password`, so, as in
  `PUT /users/{id}`, the body is validated first.
- **No CLI:** Swagger UI or the two curl commands in the README are enough.
- **3.x pods during the rolling update**, tried with 3.0.0 on the new schema. They work, but do not know
  `is_pending`, so the upgrade guide must say:
  - Five wrong passwords on a 3.x pod block a pending user. They cannot get or accept an invite until
    an admin unblocks them.
  - A 3.x pod counts a pending admin as one who can log in, so it lets the last real admin be removed.
    Create no admin without a password until the rollout ends.
  - A password set through a 3.x pod works, but leaves the user pending, with any invite still valid and
    with wrong logins not counted by 4.0 pods. Set it again on 4.0.
  - The rollback note in B1 also holds for revision 0003: the downgrade drops the invites, and pending
    users become users whose password nobody knows, until an admin sets one.

### B3: write tools

Create, update, activate, inactivate and change role. They appear only with scope `read:write` and the
admin role; the API enforces both anyway. Inactivate and change role ask for confirmation in the MCP
flow and say so in their description. A host that cannot ask gets a refusal, not a silent write.
Nothing sensitive in logs or answers. Tests for each tool: admin, plain user, no token, read scope,
and the last admin rule; the read-only tools behave as before.

Decided while building it, for the phases that copy or freeze this behavior:

- **`GET /users/me` has `token_scope`**: the scope of the personal token in the request, or `null` after a
  login. It has its own response model, so `PUT /users/me` and the admin routes keep theirs. Part of the
  contract. The MCP server treats a missing field as "may not write".
- **The tools:** `create_user`, `update_user` (name and email), `reactivate_user`, `inactivate_user`
  and `change_user_role`. Unblock and delete stay out: reactivating already unblocks, as in the API, and
  a deletion has no way back.
- **`create_user` takes no role**: always a pending `user`. An admin is made with `change_user_role`,
  which asks. Its answer says that an admin must log in to the API for the invite.
- **Hidden, not refused:** the server asks `GET /users/me` on every listing. When the API is down or
  refuses the token, it lists only the read-only tools and logs a warning; the person reconnects the
  server in the host. A hidden tool that is called anyway ends in the API's 403. With a `read` token
  that 403 comes after the question, which is harmless: nothing is written.
- **What asks:** every change of role, state or email, for any user. A new name does not, nor does the
  same email or role. The form has no fields: accepting it is the yes, declining or
  closing it is the no. A first version had a required box, which confused the person (below).
- **Two protocols:** up to 2025-11-25 the question is a request in the middle of the call; from
  2026-07-28 on, the host repeats the call with the answer. `ctx.elicit()` only works in the first, so
  the server uses the SDK's `Resolve` and `Elicit`, and the tests run both.
- **The question** has three lines and no blank one: what will happen, in our words (with the new email,
  when that is the change); the name and the email; the role and the state. Only the first 60 characters
  of a name are shown, so that a long one cannot push the email out of sight. Names and emails are
  quoted, with line breaks and invisible characters escaped; in an email, so is every character
  outside ASCII, since a look-alike letter would go unnoticed.
- **A user who changes while the question is open:** the server reads them again after the yes and
  refuses if what the person saw changed (the newer protocol asks again by itself). This narrows the
  race and does not close it: the API has no conditional update. The last admin rule holds in the API
  either way.
- **Tried in a real host**, Claude Code 2.1.345, by the planning session, with the first version of the
  question. The tools were listed, a decline wrote nothing and an accept inactivated the user with one
  `PATCH`. But it shows only the first three lines ("… (+3 more lines)"), which hid the email, the role
  and the state, and accepting with the box unchecked gave "This field is required". Hence the three
  lines and the form with no fields.
  A second try with them, same host: the reactivation question showed its three lines, uncut, with only
  Accept and Decline. Accepting the empty form wrote a reactivation and an email change, with one
  `PATCH` and one `PUT`; declining a change of role wrote nothing.
- **What the server cannot know:** whether a person or the host itself answered. And whoever holds a
  `read:write` token can call the API with no question at all. The README says both.
- **Errors of a change:** one request, never repeated. A lost answer, a 5xx or a body that is not a user
  says that the change may have been made. A 422 now shows each field and the API's message, which
  never quotes the input; this also applies to the read-only tools.

### B4: the MCP server as a service

Today each person's MCP host starts the server over stdio. As a service it runs next to the API, over the
protocol's HTTP transport, and whoever installs decides whether it goes up: `mcp.enabled` in Helm and a
variable in Compose, both off by default, so a 3.x install sees nothing new. Phase 4 adds those switches; this
phase is the server. It can run at the same time as 1b and the Go phases. Start with a short proposal.

- **Whose token:** each client sends its own personal token, and the server passes it on to the API. The
  service has no token of its own, or everyone who connects would have its powers. No token, or one that is
  not a personal token, is a 401. Nothing about one caller may reach another: not the client, not the list of
  tools, not a cached answer. Test two callers at once.
- **The same tools and questions** as over stdio, from the same code. The confirmation must work with more than
  one replica: find out which of the two protocol versions needs a session, and say what happens to it.
- **The address of the API:** `DUM_API_URL` refuses plain `http` to another host, and inside a cluster or a Compose
  network the API is exactly that. Allow it on purpose and narrowly, never by default.
- **Exposure:** checks of `Host` and `Origin`, as the protocol asks, a health check, and no token in a log.
  TLS and the rate limit stay at the ingress.
- **NetworkPolicy, in phase 4:** the service talks only to the API and DNS, and the API accepts it. The API needs
  no new way out.
- The same image as the stdio one, with another command.

Decided while building it, for phase 4:

- **Transport:** the SDK's Streamable HTTP at `/mcp`, with no session in either protocol, and plain JSON
  answers. A stream said 200 before the answer existed: the time limit could only cut it, and a stop of the
  process ended it empty, even after a change.
- **The two protocols**, tried with two processes behind a balancer that always switches:

  | | 2026-07-28 | Up to 2025-11-25 |
  |---|---|---|
  | Reading, and changes that do not ask | Work | Work |
  | Changes that ask | Work: the question travels sealed, and any replica takes the answer | Refused, with the reason, and nothing changes |

  The older one asks in the middle of the call, so it needs a session in the memory of one process. With
  sessions, even reading failed behind that balancer ("Session not found"), and a confirmation hung.
  Claude Code 2.1.347 speaks 2026-07-28 over HTTP.
- **The sealed question** is bound to the token, the tool and the arguments, for 10 minutes, by the SDK with
  our key. Another caller, another tool or other arguments: refused. A new key refuses the questions open
  at that moment; they are asked again on another try.
- **The same yes sent twice** for the very same call: the server reads the user again each time, and a yes
  counts only for the question it answered, word for word. After an inactivation the state in the question
  is another, so the second time it asks again. It counts twice only if the user is exactly as the person
  saw them: the change left them as they were (inactivating who was already inactive, which repeats
  nothing new), or someone put them back within the 10 minutes. Accepted: only that caller's host holds the
  sealed question, and whoever has the token can make the change in the API with no question at all. Stopping
  it would need a memory of used answers shared by the replicas.
- **The token** is only checked for its format. A tool error, not a 401, says that the API refused it, with a
  text of its own: the stdio one talks about `DUM_API_TOKEN`.
- **`DUM_API_ALLOW_PRIVATE_HTTP`** judges the host as it is written: one label, `*.svc`,
  `*.svc.cluster.local`, `*.internal`, or an address in 10/8, 172.16/12, 192.168/16 or fc00::/7. A cluster
  with another domain uses the `.svc` form. Clouds' metadata services are refused: the link-local ranges were
  never in, and AWS's and Google's IPv6 addresses (`fd00:ec2::/32`, `fd20:ce::/32`) and names (such as
  `metadata.google.internal`) are taken out.
- **A name that looks private and resolves to a public address is accepted.** The service does not resolve it: the
  answer could change right after the check, and DNS may not be up yet when the process starts. Whoever
  could make `api` or `*.svc` point elsewhere already controls the network or its DNS, and plain `http` is no
  defense there: use `https`. The NetworkPolicy of phase 4, which lets the service reach only the API, is the
  real limit.
- `DUM_API_ALLOW_PRIVATE_HTTP` would also solve `host.docker.internal` for the stdio image,
  but today only the service reads it.
- **Claude Desktop** stays on stdio: its remote connectors come from Anthropic's cloud.
- **Tried in a real host**, Claude Code 2.1.347 over HTTP, by the maintainer, with the planning session reading
  the database and the logs: two processes behind a balancer that always switches. An inactivation and a
  reactivation, accepted, sent one `PATCH` each; for the first, one process asked and the other took the answer.
  A reactivation declined and a change of role closed with Esc sent nothing. The question showed its three
  lines, uncut. No token in any log. The `read` token was not tried by hand; the tests cover it.

What phase 4 needs:

- **Command:** `mcp-server-http`, from the image with the `mcp` extra. It writes to stderr only, so a
  read-only root works. Port 8001, path `/mcp`.
- **Settings:** `DUM_MCP_HOST=0.0.0.0`, `DUM_API_URL` (`http://<the API's Service>`) with
  `DUM_API_ALLOW_PRIVATE_HTTP=true`, `DUM_MCP_ALLOWED_HOSTS` (the ingress's name, and the Service's own name
  for clients inside the cluster; an ingress must keep the original `Host`), and optionally `DUM_MCP_PORT`
  and `LOG_LEVEL`. Never `DUM_API_TOKEN`: the process does not start with it.
- **Secret:** `DUM_MCP_STATE_KEY`, the same in every replica, generated once like the chart's other keys or
  from an existing Secret. It is not `JWT_SECRET_KEY`.
- **Probes:** `GET /health` for both. It needs no token, accepts any `Host` and does not ask the API.
- **Network:** out to the API's port and DNS, nothing else; in on 8001. The API must accept the service. No
  database, and no internet.
- **Stopping:** on SIGTERM it waits up to 20 seconds for the requests in progress, under the 30 that
  Kubernetes gives. No sticky sessions.
- **Ingress:** TLS, the rate limit, and a read timeout over 60 seconds, the limit of a request.
- Try in kind: a confirmation with two replicas, from a client that answers.

## Phase 0: contract and Go proposal

It comes after B because B adds routes. No behavior changes.

- Export `api/openapi.yaml`; CI fails when the Python API differs from it.
- Write down what OpenAPI does not capture, with a shared set of cases both test suites read. Known
  traps:
  - bcrypt: Python uses cost 12, Go's default is 10; set it. Go must refuse more than 72 bytes itself.
  - The password rule uses lookaheads, which Go's `regexp` does not have, and lengths count
    characters, not bytes.
  - A 422 has the same `type`, `loc`, `msg` and order of errors in both APIs, Pydantic's and
    `email-validator`'s generic texts included. Record every message a route can produce in the shared
    cases, malformed JSON included. The Python tests read them too, so a dependency bump that rewords
    one fails CI instead of breaking parity unnoticed.
  - Email validation (`email-validator`: IDNA, reserved domains) has no standard Go equivalent.
  - Pydantic converts some JSON types (`"true"` to a boolean). Decide whether that is in the contract.
  - Refresh rotation and reuse, the breach check's modes, 3-second timeout and fail-open, log fields,
    environment variables, startup errors, security headers.
- Migration image: with the Python API, the init container keeps using the API image, so a 3.x install
  with a mirrored registry pulls nothing new. With the Go API it uses the Python image, since
  the Go one has no scripts (details below).
- MCP server: keep the Python one for both APIs. It is an HTTP client, so the contract is all it needs.

Decided while building it, for the phases that use the contract:

- **`api/openapi.yaml`** has `0.0.0` as its version, always. Each API puts its own version there when it
  serves the schema, so a release bump changes nothing in the file.
- **`api/cases/`** is plain JSON: one starting state (`setup.json`) and 1,404 requests with their exact
  answers, recorded from the app by `pytest --record-cases`, never written by hand. Every status a route
  declares and a 422 for every field need a case, or a test fails.
- **[docs/contract.md](contract.md)** is the reference for what the cases cannot say. Phase 5 turns it into
  part of the architecture doc.
- **Checked against a real server:** 1,115 of the requests also went to uvicorn over a plain socket, with the
  same answers. Python 3.13 and 3.15 give the same answers too, except for characters newer than Unicode
  15.1, which stay out of the contract.
- **A dependency change fails the test:** with Pydantic 2.11.0 and `email-validator` 2.1.0, 5 cases fail.
  One of them is an email with a line break at the end, which that Pydantic accepts.
- **No `msg` quotes the input**, and no case ends in a 500.

### The Go API (approved on 2026-12-15)

Versions checked on 2026-12-15 on the [Go downloads page](https://go.dev/dl/), the
[module proxy](https://proxy.golang.org/) and each repository. All of them had a release or a commit in the
last two months, unless noted.

| Need | Proposal | Why |
|---|---|---|
| Language | Go 1.27.5 | Current release |
| HTTP | `net/http` | The most used router ([JetBrains, 2025](https://blog.jetbrains.com/go/2025/11/10/go-language-trends-ecosystem-2025/)). 21 operations need no framework |
| Database | `database/sql`, for both engines | One `*sql.Tx` and one pool, so the services are written once |
| PostgreSQL | `jackc/pgx` v5.13.0, through its `stdlib` package | The most complete driver, released in November |
| MySQL | `go-sql-driver/mysql` v1.11.0 | The standard one |
| JWT | `golang-jwt/jwt` v5.4.0 | The standard one |
| Password | `golang.org/x/crypto/bcrypt` v0.62.0 | The Go team's |
| Email | `golang.org/x/net/idna` v0.65.0 and `golang.org/x/text` v0.45.0 | The Go team's; see below |
| UUID | `uuid`, from the standard library | [New in Go 1.27](https://go.dev/doc/go1.27), so `google/uuid` is not needed |
| Logs | `log/slog` | Standard library |
| Tests | `testing`, `stretchr/testify` v1.12.1, `testcontainers-go` v0.45.0 | As planned |
| Checks | `golangci-lint` v2.16.0, `govulncheck` v1.11.0 | As planned |

**Left out of the first list:** `caarlos0/env`. There are 13 variables, and their rules and error messages are
already in the contract (ASCII digits only, an empty value is an error, a secret is never quoted). The
library's own errors can quote the value, so each would be replaced. About 100 lines of `os.LookupEnv`, as
`core/config.py` does, are simpler. The binary does not read `.env`: Compose does, and a shell can.

**Folders**, as the [Go team advises for a server](https://go.dev/doc/modules/layout):

```text
go/
  go.mod
  cmd/api/            main: settings, pool, first admin, server
  internal/api/       routes, middleware, validation, the embedded contract and /docs
  internal/service/   business rules
  internal/repository/  SQL: shared, then one file per engine where they differ
  internal/client/    Pwned Passwords
  internal/config/    settings
```

**Routes** are one table: method, path, handler, and who may call. It feeds `ServeMux` and the test that goes
through every route with each scope; a route that says nothing refuses personal tokens. A wrapper of about 40
lines gives Starlette's 404, 405, `Allow` and 307, since `ServeMux` answers those its own way.

**The contract in Go:** `go:embed` cannot read above its module, so the export script will also write
`go/internal/api/openapi.json`, from the same data, and the same test compares it. The binary needs no YAML
library. It puts its version in the file and serves it at `/openapi.json`. `/docs` and `/redoc` are small HTML
pages that load Swagger UI 5.36.0 and ReDoc from the CDN, pinned and with an integrity hash, as FastAPI
does (but FastAPI asks for `@5`, whatever that is on the day).

**The hard parts**, tried in a throwaway program against every case that needs no database or token, and
then against Python with random input. In the end 786 whole answers (every 422 of validation, 404, 405 and 307)
and 295 accepted inputs matched, as did the 24 about JWTs and the 38 about ids. What needs the database was
not tried: that is phase 2. The first version missed the 8 cases
with a body of `null`.

| Part | Answer | Lines | Compared with Python |
|---|---|---|---|
| Malformed JSON | A scanner of our own, which counts characters like Python's | 344 | 1,200,000 random texts, no difference |
| Email | `x/net/idna`, then the IDNA 2008 rules it does not check, on Go's Unicode tables | 148 | Every character of Unicode 17, in the name and in the domain, and 400,000 random addresses: no difference |
| Types, order and texts of a 422 | A list of fields per body, checked in order | 227 | The cases |
| Password | One loop that looks for each kind of character; no regular expression | 20 | The cases |
| Ids | Python's `UUID()`, odd spellings included | 15 | The cases |

`encoding/json` could not do the first: in 30 of the 72 cases about JSON it gives another position (19), or
accepts or refuses something else (11). `go-playground/validator` would not help with the third: its
messages, its order and its strict types are all different.

Two traps for the security review of phase 3, both already in the cases or in `docs/contract.md`:

- Go's bcrypt compares only the first 72 bytes, so a longer password would log in. Check the length first.
- `golang-jwt` ignores an `aud` nobody asked for, and PyJWT refuses it.

**Logs in Go:** the same events, levels and fields as `docs/contract.md`, as `slog` text on stdout. No file:
`LOGS_PATH` stays in the Python API. The library for rotating files, `lumberjack`, had its last release in
2023, and containers log to stdout anyway.

**Migration image:** use the Python image as it is, at the same version, instead of building
`<repo>-migrate`. It already has Alembic and every script (`migrate`, `seed`, `create-admin`, and `migrate-db`
from 1b). A separate one would save little: FastAPI, uvicorn and what they bring are about 20 of the 69 MB
of packages.

- Helm: with `api.implementation: python` the init container uses `image`, as today, so a 3.x install pulls
  nothing new. With `go` it uses `migration.image`, whose default is the Python image.
- Compose: the `migrate` service always runs the Python image; only `api` changes.

**MCP server:** the Python one, for both APIs, unchanged. Phase 3 runs its tests against the Go API.

**CI**, next to the Python jobs and in the `needs` of `ci-ok` and `build-and-push`:

- `go-lint`: `actions/setup-go` v7.1.0 and `golangci-lint-action` v9.3.0, pinned by SHA, with the
  exact `golangci-lint` version; then `go vet`, `go mod tidy -diff` and `govulncheck` by exact version.
- `go-test`: `go test -race` on both databases as service containers, with the shared cases and coverage.
- The Go version lives in `go.mod`, which `setup-go` reads, and in the `golang` image of the Dockerfile, pinned by
  digest. `test_pins.py` compares the two.
- Dependabot: `gomod` on `/go`, grouped and weekly like the others.

### Found on the way

The maintainer chose to fix 1 and 4, in phase 0b, and to copy 2 and 3 to Go as they are.

1. **A login can refuse the email as it was registered.** An address is normalized when stored, but the login
   only lowers it. Created as `a@xn--bcher-kva.com`, a user is stored as `a@bücher.com`, and the first
   spelling gets a 401. The same goes for an accent typed as two characters.
2. **`Allow` in a 405 is incomplete:** `GET` for `/users`, which also takes `POST`. Starlette stops at the first
   route with that path.
3. **Ids have spellings nobody means**, from Python's `UUID()`: `0x`, a plus sign or Arabic digits in place
   of leading zeros.
4. **A password may end in a line break**, since `$` matches before it.

## Phase 0b: two fixes before the freeze

Python only, in PR 46 with phase 0, so that MySQL and Go copy the right behavior. Three recorded answers
changed: one login with `Name <email>` (401 to 200), and two passwords that end in a line break (201 to 422).

- **Login:** the email as typed, trimmed and in lowercase, as before; when nobody has it, the form a creation
  would store. Only normalizing was not enough: of 581,508 emails tried, 5 change when their stored form is
  normalized again, all with Greek accents, and those users would no longer log in.
- **Password:** `\Z` instead of `$`, so a line feed at the end is refused on every route that sets a
  password, in `create-admin` and in `ADMIN_PASSWORD`. A lone carriage return is still a special character.
  `NAME_PATTERN` keeps its `$`: the name is trimmed first.
- **Old passwords** that end in a line feed still log in and still work as `current_password`.
- **For the upgrade guide:** an `ADMIN_PASSWORD` from a file may end in a line feed. With no admin in the
  database yet, the API now refuses to start and names the variable. With an admin, it is not read.
- The first admin and `create-admin` already normalized the email, through the same schema.

## Phase 1: MySQL in the Python version

### 1a: the engine

- The scheme of `DATABASE_URL` (`postgresql://` or `mysql://`) picks the engine. The app has no second
  setting that could disagree with it; `DB_ENGINE` exists only in Compose.
- Revision 0001 is released, so its PostgreSQL DDL stays byte for byte. It gains a MySQL branch, which
  no existing database has ever run. Later revisions have both branches. `test_migrations.py` runs
  on both engines.
- Image: 9.7 LTS (9.7.4 today), the current long-term line. The 26.x tags are innovation releases.
- Driver: PyMySQL, with a pool (it has none). SQLAlchemy's `QueuePool` is already installed for
  Alembic and would be used only as a pool. Confirm in the phase.

Where MySQL differs, and what keeps it equal:

| PostgreSQL today | MySQL |
|---|---|
| `READ COMMITTED` by default | Defaults to `REPEATABLE READ`: a read after waiting for a lock can return the old row, which breaks rotation and the last admin check. Set `READ COMMITTED` on every connection, in both APIs. |
| `RETURNING` | None. Generate the id in the app; lock, write and read in one transaction. |
| Row count | Counts changed rows, not matched ones, unless the driver sets `FOUND_ROWS`. |
| `FOR NO KEY UPDATE` | `FOR UPDATE`. Check for deadlocks and retry on error 1213. |
| `ILIKE`, unique `lower(email)` | The default collation ignores accents: "jose" would match "José". Use `utf8mb4_0900_bin`, a unique index on `(lower(email))`, and `lower()` in the filters. |
| `UUID` | `BINARY(16)`, which keeps the same sort order for the list. |
| `TIMESTAMPTZ` | `DATETIME(6)` in UTC, with the session time zone fixed. `TIMESTAMP` ends in 2038. |
| `TEXT` | Sized `VARCHAR`; a key or index cannot cover a whole `TEXT`. Check the limits against the schemas. |
| `BOOLEAN` | Comes back as 0 or 1; convert it in the repository. |
| Transactional DDL, advisory lock | DDL commits at once, so one change per revision. `GET_LOCK` for concurrent runs. |
| `PGSSLMODE`, `PGSSLROOTCERT` | libpq only. MySQL needs its own CA setting, with the server name checked. |

CI runs the tests on both engines.

Decided while building it, for 1b, the Go API and the phases that deploy it:

- **The contract holds as it was:** the 1,404 cases pass on MySQL with none changed, skipped or marked. Eight
  new ones fix the lowercase of the filters.
- **Driver:** PyMySQL 1.2.4, the most used one, with a release in November and an MIT license, as the project's.
  Oracle's and mysqlclient are GPL. It opens on a socket of ours, which Oracle's does not allow by default:
  that is how a dead server is found in about 10 seconds without cutting a slow query. In Go,
  `go-sql-driver/mysql` takes the same options through `RegisterDialContext`.
- **The seam:** repositories have one SQL for both engines, and `db/engines/` has the rest, about 500 lines for
  MySQL, docstrings included. Go can copy that SQL as it is, except for the placeholders of pgx.
  - No `RETURNING`: ids are made in the app (`uuid4`), and a write is read back in the same transaction.
  - The only clauses that differ: the row lock (`FOR NO KEY UPDATE` or `FOR UPDATE`) and the filter.
- **Each connection sets** `READ COMMITTED`, `time_zone='+00:00'`, a strict `sql_mode` with no
  `NO_BACKSLASH_ESCAPES` nor `ANSI_QUOTES`, the collation `utf8mb4_0900_bin` and `FOUND_ROWS`
  (`clientFoundRows=true` in Go). A test puts hostile values on the server and checks that none gets in.
- **Letters:** `LOWER()` of MySQL differs from PostgreSQL's in 114 characters, and turns `Ⱥ` and `Ⱦ` into
  nothing. Every letter a name or an email may be stored with is safe in both. A filter is put in lowercase
  by the app, one character into one (`unicode.ToLower` on each rune in Go), so both engines find the same users.
  PostgreSQL now also finds 69 rare capitals its locale does not know, such as `Ⓐ`. There the condition is
  `ILIKE` with the text as typed or in lowercase, so a database whose locale is `C` loses nothing.
- **Sizes:** `name` 255, `email` 320 (a local part of `İ` doubles when put in lowercase), hashes 64, `scope` and
  `role` 16, a token's `name` 100. The largest values the schemas accept are tested on both.
- **Deadlocks:** a whole transaction runs again, up to 3 attempts, on both engines; a deadlock on PostgreSQL was
  a 500 before. Every transaction is a function given to `run()`. Go needs the same shape. A
  test undoes the first attempt of every write of the API and checks that the answer is the same and that no
  password is hashed twice. Two more force a real deadlock, in a login and in a block, and count the refresh
  tokens, the failed logins and the log lines. With 16 threads on 8 users for 25 seconds, MySQL had 20 deadlocks and no error;
  PostgreSQL had 37, and 2 requests gave up after the third.
- **InnoDB's own locks** made four race tests pass without our lock. They were staged again, and now each lock,
  the isolation level and the index have a test that fails without them, on MySQL. Go needs
  `test_tokens_wait_for_the_users_row` and `test_rotation_that_waited_sees_the_block` above all.
- **One difference that stays:** while an invite of an admin is being accepted, a removal of the other admin gets
  its 409 at once on PostgreSQL and waits for the commit on MySQL. `docs/contract.md` says so.
- **Index on `users.role`, MySQL only:** a locking read there locks every row it reads. Without the index, locking
  the admins would wait for any login. The query names it in a hint, which PostgreSQL takes for a comment.
- **Migrations:** each revision has a MySQL branch that can run again after it stopped halfway, so the rule is
  not "one change per revision". Tables carry the comment `dummy-user-manager`: one without it is never taken
  for a leftover. The lock is `GET_LOCK`, whose names are shared by the whole server, so it has the database's
  name in it, hashed with `SHA2` (9.7 has no `SHA1()`).
- **TLS:** always required on MySQL. With `MYSQL_SSL_CA` the certificate and the name are checked; without it,
  whoever answers is trusted. The URL takes no options, so none is ignored in silence. The tests have a
  server with a test CA: right, wrong CA, wrong name. Phase 3 still owes the same for PostgreSQL and for Go.
  - A server with no TLS at all is refused on startup, with a clear error. Tried on one: PyMySQL logs in to it
    only while the server remembers the user, so the API worked and then failed after the server's next
    restart. `PyMySQL[rsa]` would fix that with 15 MB more in the image and everything else in the
    open, and no server with default settings needs it. In Go, use `tls=skip-verify` or a config with the
    CA, never `preferred`.
- **Tests:** one run covers both engines, with bcrypt at its lowest cost except where the cost is the subject.
  It takes less time than one engine did.
- **For 1b:** `migrate-db` gets two `Database` objects at once, one per engine, and both give and take the same
  Python values. `created_at` and `updated_at` have to be copied, not left to the defaults.
- **For phase 4:** `MYSQL_SSL_CA` goes into Compose and into the chart, which know PostgreSQL only until then. The
  MySQL image is pinned in CI, in the tests, in the QA and in the READMEs, and Dependabot sees none of them:
  once it is in Compose or in the chart, it will. The description of the API (`main.py`, in the contract) still
  says only PostgreSQL: the release changes it.

### 1b: `migrate-db`

- Copies users, refresh tokens, personal tokens and invites, in one transaction on the destination.
- "Idempotent" and "empty destination or refuse" fit together like this: an empty destination gets
  the copy; one that already holds exactly the source's rows is a no-op with exit code 0; anything else
  is refused and nothing is written.
- Both databases must be migrated to the same revision. The API should be stopped during the copy;
  the docs say so.
- CI tests both directions, and a round trip that gives back identical rows.
- `migrate-from-duckdb` still targets PostgreSQL only. From 2.x to MySQL, go through PostgreSQL.

Decided while building it, for the phases that deploy or document it:

- **The URLs:** `DATABASE_URL` is the destination, as in every other script, so `migrate` creates its schema with no
  trick. The old URL goes to `SOURCE_DATABASE_URL`. So `DATABASE_URL` changes before the copy, not after it: stop
  the API, change `.env`, `migrate`, `migrate-db`, start. Never an argument: it would show in `ps`.
- **Two databases of one engine** are refused, with `pg_dump` and `mysqldump` named. It also means that the source
  and the destination are never the same database.
- **`--check`** makes every check in two read-only transactions and writes nothing. It cannot see two emails that
  only the destination takes for the same, which no email stored by the API is.
- **What it prints:** one line per table with a count, and what was done. A refusal is one line on stderr, exit code 1,
  with the column and the row's id (the owner's, for a refresh token or an invite). Another error of a
  driver shows only its class.
- **Exit codes**, for a script that drives it (phase 4), the same with `--check`: 0 for copied, could be copied or
  already there, 1 for refused or failed, 2 for an unknown option. A script needs no more: after a 0 without
  `--check`, the destination has exactly the source's rows. A copy and a no-op end with a reminder to
  remove `SOURCE_DATABASE_URL`, which still has the old password.
- **The revision** must be this version's, not only the same on both: the copy names the columns it knows, and a
  test fails when a migration adds one that it does not.
- **Compared before the commit:** every row is read back from the destination. It also catches something else
  writing there during the copy. An API that writes after that is an API started on the new database.
- **Two runs at once:** a lock on the destination (`pg_advisory_xact_lock` or `GET_LOCK`), not the migrations'
  one. The second waits, and then it is a no-op or a refusal. Without it, two sources with no row in common
  would both commit.
- **How long:** 100,000 users, 300,000 refresh tokens, 50,000 personal tokens and 10,000 invites, with both
  databases in containers on one machine: 22 seconds to MySQL and 30 to 40 to PostgreSQL, a third of it comparing. The
  time grows with the rows (25, 50 and 100 thousand users were measured), and the memory does not: 83 MB with 28 users and 90
  with 100,000.
- **Tests:** each protection was removed in turn, on both engines, and a test failed. One needs both servers, so
  `--engine` still starts the two for `test_migrate_db.py`.
- **For phase 4:** the image has the command already. Compose and the chart need a way to give it
  `SOURCE_DATABASE_URL`, and in the chart a NetworkPolicy that lets it reach both databases. An API started on
  the empty database with `ADMIN_*` set creates an admin, and the copy is then refused: scale it to zero first.
- **For phase 5:** the upgrade guide can point to the README's "Move to the other database".

## Phase 2: the Go API

Every route in the contract, on both databases. Go never creates or changes a table; it refuses to
start when the schema is missing. It creates the first admin from `ADMIN_*` like Python, and serves
the frozen contract at `/openapi.json` with Swagger UI at `/docs`, which the QA suite uses.

- **2a:** module, config, logs, both repositories, middleware, health, login, refresh, logout, CI jobs.
- **2b:** users, roles, personal tokens, invites, breach check.

Decided while building 2a, for 2b and the phases that deploy it:

- **The contract holds as it was.** 307 of the 1,415 cases run, on both databases, over a real socket, and none
  was changed. The other 1,108 wait for 2b, listed by route in `go/internal/api/pending_test.go`. They already run
  against stand-ins: whatever is decided before a handler (404, 405, 307, 401, 403, every 422 of the validation) is
  the whole recorded answer, and the rest reaches the handler with the right values.
- **For 2b:** take each route out of `pendingRoutes()`, which has its access, body and query as they must be, and put
  it in `routes.go` with a real handler. Then delete its line in `pendingCases`, its test in `GO_TESTS`
  (`qa/conftest.py`), and in the end all three. `before()` in `contract_test.go` creates a user through the service
  until `POST /users` exists. `Authenticate` refuses every `dum_pat_` token until it looks for them.
- **Already there for 2b:** the breach check and its client (the first admin needs them), `Scope`, `ParseID`, every
  list of fields, `lockUser` with the last admin rule, savepoints.
- **For 2b, compare every write with Python's, column by column,** `updated_at` included, and give each one its line in
  `TestColumnsThatEachWriteChanges`. In the first version of 2a a wrong password moved `updated_at`, which Python leaves
  alone, and no case saw it: the review did. Three new cases in `routes.json` read the user after a login, after a
  wrong password and after the one that blocks. For that, a request in `before` may now say the `status` it must fail with.
- **Days are counted in UTC** (`s.now().UTC().AddDate`), as Python does: in a local time zone, 7 days across a change of
  the clock are 167 or 169 hours. 2b has the same with personal tokens.
- **The seam:** `Database.Run(ctx, func(tx *Database) error)`. The transaction is a value that the repositories are made
  from, not something hidden in the context, so the code shows what takes part in it.
- **A client that leaves:** net/http cancels its request. Sending a wrong password and closing that side of the
  connection would stop the count of failed logins, with the answer still readable: unlimited guesses. So no request
  is canceled by its client, as in Python. `docs/contract.md` says it now, and a test does the attack.
- **The schema check:** none or older is refused, newer is accepted with a warning. In a rolling update the new pods
  migrate first, and an old one may restart meanwhile. This needs revisions with four digits in order, and
  migrations that only add.
- **PostgreSQL URLs:** pgx does not know every option of libpq, and would send the others to the server, which
  refuses the connection. The ones that change nothing here (`keepalives*`, `tcp_user_timeout` and others) are
  dropped, and the ones that matter (`sslcrl`, `requirepeer` and others) stop the startup by name. The upgrade guide
  has to say it.
- **Errors:** the driver's text never gets out. The log says `SQLSTATE 28P01`, `connection refused` or that the
  certificate is for another name.
- **TLS is tested on both databases** with a test CA: right, wrong CA, wrong name. Phase 3 still owes PostgreSQL
  with the Python API.
- **Ids:** random input found one more spelling that `UUID()` takes, an underscore between digits. Go follows it.
- **A sentence of the contract was wrong:** a 204 has a `Content-Type`; only the 307 has none.
- **Coverage:** 95.5% of statements, and the minimum is 95. Go's tool does not count branches, and most of what is
  left is `if err != nil { return err }`.
- **Locks:** each one was taken away on purpose, and so were the isolation level, the index hint, the second look at
  the state, the retry and the limit of 72 bytes: 22 changes, and a test fails for each, on the databases it is about.
- **For phase 3:** Starlette builds the `Location` of a 307 with `https` when a proxy on the same machine sends
  `X-Forwarded-Proto`, and Go always writes `http`. In both, behind an ingress, it is `http`.
- **For phase 4:** the binary is static with `CGO_ENABLED=0`, takes its version from `-ldflags "-X main.version=..."`,
  and the probes need no shell. `tests/test_pins.py` already checks a `golang` image in any Dockerfile of `docker/`
  against `go/go.mod`.

Found on the way, and fixed in the Python API:

- **`READ COMMITTED` was not set on PostgreSQL.** The contract says every connection has it, but there the Python API
  took the server's default. With another `default_transaction_isolation`, a request that waited for a lock failed with a
  500 instead of reading the new row, and of several `migrate` at once only one succeeded. Now the pool, the scripts and
  the migrations set it, as Go does. The snapshot of `migrate-db` asks for its own level, and a test checks that.

Decided while building 2b, for the phases that test and deploy it:

- **Every case of the contract runs on Go**, 1,424 on each database, and the whole QA suite too. `pendingRoutes()`,
  `pendingCases` and `GO_TESTS` are gone.
- **Both APIs were compared side by side**, with a throwaway script: each of the 1,415 cases that existed, and 940
  random requests, sent to both on equal databases, comparing the answer and every row of every table after it. 339 of the cases and 331 of the random
  ones write something. No row differed. The only answers that did are the pages of `/docs` and
  `/redoc`, the version in `/openapi.json`, and the paths with a broken escape. The scripts are in the notes of the session, for
  phase 3.
- **Two differences that no case saw, now fixed in Go and in the cases** (8 new ones, recorded from Python; no old one
  changed): a line feed after a path whose end is fixed (`/users/me%0A` is `/users/me`, since Starlette's patterns end in `$`), and bytes that are not
  UTF-8 in an ID, where Python puts one U+FFFD for a character that was cut and one for each other byte.
- **A password sent with a personal token is refused in `api.go`, on any route,** after the validation and before the
  handler. A new route that takes a `password` has the protection without asking for it.
- **The services say what happened and the HTTP layer writes the ID in the message,** since the contract shows it as it
  was sent (`urn:uuid:...`), and only that layer has it.
- **An empty field is one that was not sent** (`UserUpdate`, `UserFilter`, the password of `UserCreate`): no valid value is
  empty, and an empty filter matches everybody. So there is no pointer but the one of `is_active`.
- **Locks:** 31 changes, each one taking away a lock, a transaction, a second look or a rule, and a test fails for
  each. All of them fail on both databases but one: counting the admins instead of comparing IDs is wrong only on
  PostgreSQL, because MySQL waits for the pending admin. Five had no test at first. The one worth knowing is the lock on the
  user's row in `lockUser`: it matters only when no other admin is usable and a promotion is not committed yet
  (`TestRemovalWaitsForAPromotion`). The Python code had the same
  lock and no test of it: now it has one.
- **Deadlocks** are staged with a trigger that fails the first write, so the retry of each write of the API is tested on
  the real databases, with one log line and one hash.
- **A broken escape stays outside of the contract.** A listener that mended the request line before net/http parsed it was
  written and dropped: it depended on the internals of net/http (how much it reads, when `ConnState` is called), and still
  left the 400 for requests sent together. A 400 is a right answer to a path that no normal client sends.
- **The `Location` of a 307** is quoted as Starlette does, which leaves a `%`, `[` or `!` of the path alone. Go escaped them,
  in valid paths too, and now there is a case.
- **Log lines:** in the Python API an ID in the path was logged as it was sent, so a line break in it forged a line. It is
  escaped and cut now, as the username of a login (`loggable()`), and a real ID is logged as the database has it, since
  `UUID()` also takes a line break. Go escaped it already, and now cuts it too.
- **For phase 3:** the 4 combinations of the QA pass by hand; the CI matrix is what is missing. A read of the list is two
  statements, the count and the page, on two connections, where Python uses one for both. Neither is a transaction,
  so the answers are the same.
- **For phase 4:** no new setting, dependency, port nor outbound call.

Tests for the critical rules: breach check with a fake transport, roles, racing refresh tokens and the
last admin, with the same proof as in Python (they fail without the lock).

## Phase 3: parity

- The Playwright QA takes the API and the database as options and runs the 4 combinations in a CI
  matrix, all passing. It starts the Go binary directly, so it needs no image from phase 4.
- Tokens cross over: a hash, access token, refresh token or personal token made by one API works in
  the other, on the same database.
- TLS, once per database and per API: the QA against a container with a test CA, plus a wrong CA and a
  wrong host name that must fail.
- Security review by hand: logs, constant-time comparison, hashes, scopes.

Decided while building it:

- **The `qa` job** is a matrix of two APIs and two databases. Each one runs the suite as it is and again with `--tls`,
  and the Go ones also run `--api both`. On GitHub, in its first run (PR 53), each took between 1 min 41 s and
  3 min 5 s, about 9 and a half minutes of runner time for the four. The whole CI takes no longer: `test` needs almost 6.
- **Crossover:** `crossover_test.go` already had the five things, both ways and on both databases, between the
  services. What was missing is the same between the real processes, over HTTP: `qa/test_both_qa.py`.
- **A part of `race.py` stays, as a permanent test.** Changing `api.implementation` is a rolling update, so for a
  while both APIs write to one database, and each one's own tests never see the other's locks. Kept: the last
  admin, the limit of 20 tokens, one invite and one refresh. But not as it was: with requests sent at the same moment
  the Go API always won, and taking its locks away failed no test. Now a trigger makes the first write slow, and each
  race runs with each API arriving late. With the lock on the admins or the one on the user's row taken away, in
  either API, a test fails on both databases.
- **TLS:** the certificates are made by the tests (`tests/tls.py`), and the server refuses anything else. The Python API
  on PostgreSQL has the tests that MySQL had.
- **The MCP server is unchanged.** Its 390 tests also run with `--api go`, and 232 of them use the API. By hand, the
  real commands too, over stdio and over HTTP, with a change that asks first.
- **`/docs` depends on a CDN**, which failed once in the first four runs of the QA. The test loads the page up to 3
  times.

### Security review

By hand, on both APIs and both databases, running as they are deployed. "Same" is the same answer from the two.

| Checked | How | Found |
|---|---|---|
| Secrets in the logs | Every flow that carries one, well and badly, at `DEBUG`; then each password, token, invite, key, URL and its SHA-256 and SHA-1 searched in both logs | None |
| Forged log lines | Line breaks in the username, the ID, the path and the header of a JWT | **Fixed:** PyJWT quotes the header in its errors, and the Python API logged it. Anybody, with no login, could write a line such as a login that never was. Go never did |
| Unexpected errors | A constraint added by hand, a wrong password of the database, a wrong CA | The client gets only the 500. In the log, Go has a code. **Fixed:** Python had the driver's text: host and user, and on PostgreSQL the row with its hash. No route got there |
| Access log | `GET /users?email=...` | **Fixed:** uvicorn logged the query. Now neither has an access log |
| SHA-1 prefix | `enforce` with a proxy that does not answer | Not in any log, nor the URL |
| Comparisons in constant time | Read: the hashes of passwords (bcrypt, and `subtle` in Go when compared again), the signature (PyJWT and golang-jwt). Tokens and invites are found by their SHA-256 | Nothing to fix |
| Time of a login | 60 logins with a known email and 60 with unknown ones, interleaved | **Fixed:** with more than 72 bytes neither API ran bcrypt, so one request told whether an email exists (0.5 against 2.3 ms in Go, with no overlap). 3 to 5 ms in 200 are left, and stay |
| 72 bytes of bcrypt | The same, and a stored password of 72 bytes plus one | A wrong password in both |
| Lockout | 40 wrong passwords at once, then the right one | Blocked. The right password still gets a 403 that says so, and that stays: the README says what to do after an attack |
| JWT | 106 tokens: other algorithms, `none`, another key, `crit`, `jwk`, `kid`, cut or padded signatures, and odd values in each claim | Every token without the key is refused, the same. 23 signed with the key differ, and three of them are a 500 in Python: outside the contract |
| Scopes | Every route with no token, after a login and with each scope, as an admin and as a user: 161 requests to each | Same, and as `docs/contract.md` says. The `read` scope only reads, and no personal token touches a credential |
| SQL built from input | Read: `LiteralString` in Python, fixed assignments in Go. And 20 texts (quotes, comments, `SLEEP`, placeholders) in every filter, ID, field and login | No 500, no extra row, no delay, and a text stored is the same text read |
| Size of a body | 100 MB, 1,000,000 keys, 1,000,000 levels, 1,000,000 digits, with no login | Right answers, but the memory was about 3 times the body in Python and 22 times in Go. One request of 16 MB, or five of 1 MB as arrays, killed a Go pod of 256 MB. **Fixed:** 413 over 16 KB. After it, with the same pod: 1,000 of 16 KB at once pass (169 MB), 1,000 of 1 MB are refused, chunked or not, and 3,000 of 16 KB still kill it |
| Size of the headers | With 1 MB of them, in one or in many: 200 and 1,000 requests at once, on a pod of 256 MB | **Fixed:** 200 killed the Python pod and 1,000 the Go one. Now all are refused, with a peak of 125 MB in Python and 42 MB in Go |
| Slow texts | 1,000,000 characters in each field that is validated | At most 20 ms |
| Slow clients | 200 connections that send nothing, half a header or half a body, for 90 seconds | The others are answered as before. Go cuts them after 10 and 60 seconds, Python never: it is in the README. **Fixed:** Python did not stop while one was left |
| Headers | 200, 307, 401, 404, 405, 422, 500 and the HTML pages | Same, but for `Server: uvicorn` and the `Connection: close` of Go's 413. No cookie, no CORS |
| `Location` of a 307 | As an ingress would send it, from this machine and from another; then followed with curl and httpx2 | **Fixed:** it was `http://` in both, and both clients sent the password again in the clear |
| `/docs` | The scripts it loads | **Fixed:** Go had the version and the hash, and Python neither |

For phase 4:

- Nothing new in the settings. `PGSSLMODE`, `PGSSLROOTCERT` and `MYSQL_SSL_CA` are proven in both APIs, over the whole
  QA, so the chart can use the same Secret for either one.
- The example of the ingress needs a rate limit and a timeout for a request that never ends. The limit of the body is
  in the APIs now.
- The memory of the Go pod: 1,000 bodies of 16 KB at once took 169 MB of 256, and 3,000 killed it. The
  Python one took the same 1,000 with 130 MB. `GOMEMLIMIT=200MiB`, for where the chart and Compose set the memory, kept
  the Go pod alive with 200 requests of 64 KB before the limit of the body existed: it goes with that limit, not in its
  place.
- The Python image has a new folder, `api/pages`, which the wheel already includes.
- The MCP service (`mcp-server-http`) has uvicorn's default parser, with no limit of the headers. It was not part of
  this phase: give it the same two settings when its image is made.
- The upgrade guide: a body over 16 KB is now a 413, headers over about 16 KB are refused, and the access log of uvicorn is gone.
- The job of the images can start from the `qa` one: `--api` would need a way to take an image.
- `qa` builds Go in each job. If that gets slow, build it once and pass the binary on.

## Phase 3b: comments in the database

Asked by the maintainer on 2026-12-16. Whoever opens the database in a client or a data catalog understands it without the
code. Revision `0004` puts a comment in English on each of the four tables and on every column, on both engines.

- One short sentence each, that says what the name does not: `password` is "bcrypt hash, never the password itself.", and
  `token_hash` "SHA-256 of the token. The token itself is never stored." No example of a real value.
- The texts are written once and used for both engines. A test fails when a table or a column has no comment, or when the
  engines differ. `alembic_version` belongs to Alembic and stays out.
- It is a new revision: 0001 was released with 3.0.0. It changes no type, default, index nor constraint, so a 3.x pod keeps working during
  the rolling update. `downgrade()` puts back what was there.
- **PostgreSQL:** `COMMENT ON TABLE` and `COMMENT ON COLUMN`.
- **MySQL:** a column's comment needs `MODIFY COLUMN` with its whole definition again, and whatever is left out is lost. A test
  compares `information_schema` before and after: type, size, collation, default, `NULL`, keys and foreign keys. It is safe to run again after it
  stopped halfway. Check how it locks a table with rows, and say it in the upgrade notes if it does.
- **The table's comment on MySQL is also a mark:** `mysql_ddl.create_table()` takes a table for a leftover only when its comment is
  exactly `dummy-user-manager`. The new text starts with it, and the tests of interrupted migrations still pass.
- Go: `SchemaRevision` becomes `0004`. CLAUDE.md's data model mentions the comments.
- The docs say the same as the database (in `docs/data-model.md` since 5a). The README's Data Model is SQL with little explanation: it becomes a complete
  dictionary, in the three languages. For each of the four tables, what it keeps and when a row comes and goes; then **every** column,
  the obvious ones too, with its type on PostgreSQL and on MySQL, whether it may be empty and what empty means, its default, its
  rules, and what it is for. Then the indexes and the foreign keys, each with its reason. A test compares the names, the types and the
  English sentences with the real database, so the dictionary cannot get old in silence.

Decided while building it:

- **The same text on both engines, mark included.** A table's comment is `dummy-user-manager: ` and a sentence, on PostgreSQL too,
  where nothing looks for the mark. `create_table()` takes the mark alone or followed by `: `, so `dummy-user-manager-old` is
  still somebody else's table.
- **MySQL checks the definitions too.** Each `MODIFY COLUMN` asks for `ALGORITHM = INSTANT`, and MySQL refuses it when the type, the
  size, the collation or `NULL` is not the column's. It takes another default or an `ON UPDATE`, which the test catches. Seven
  wrong definitions were tried: MySQL refused five, the test the other two. The comment of a table has no `INSTANT`: it asks for `INPLACE, LOCK = NONE`.
- **Two statements per table**, 8 on MySQL. The tests stop the run before each one, up and down, and the next run finishes it.
- **A comment that somebody wrote by hand is replaced**, and `downgrade()` does not bring it back: it leaves the database as
  revision 0003 did.
- **The test of the dictionary** also compares the defaults, `NULL`, the indexes and the foreign keys. The English sentence is
  compared word by word; the translations, only the names, types and values.
- `is_pending` is the last column of `users` in the database, so it is the last one in the dictionary too.

How it locks, measured with 300,000 users, 300,000 refresh tokens and 8 clients reading and writing without a pause, on one machine:

| | PostgreSQL | MySQL |
|---|---|---|
| The revision | 0.05 s | 0.1 s. The first run, right after the load, took 2.3 s |
| The slowest request meanwhile | 24 ms | 26 ms. In the first run, 0.8 s |
| With a transaction on `users` left open for 8 s | The same: it does not wait | It waits the 8 s, and so does every request that comes after it |
| The tables | Not rebuilt | Not rebuilt |

No request failed. For the upgrade notes:

- A 3.x install is on PostgreSQL, and there this revision blocks nobody. Its upgrade also runs 0002 and 0003, which were not measured here.
  They alter `users` and refer to it, so they wait for the transactions open on it, in the same transaction as 0004.
- On MySQL any migration waits for a transaction left open, for up to a year (`lock_wait_timeout`), with the API behind it. The README
  says it. **For phase 4 (done in 4a):** with the init container this would look like a pod that never starts; consider a short
  `lock_wait_timeout` in the migrations' connection, so that it fails with a message and tries again.

**`api/` keeps its name** (the maintainer's decision, 2026-12-16, after thinking of `contract/`). Many projects, above all in Go,
keep the OpenAPI file in an `api/` at the root. But next to `src/dummy_user_manager/api/` and `go/internal/api/`, which are the
routes, the name may confuse who arrives. So the folder gets a short `README.md`, in English, which GitHub shows when somebody opens
it: this is the contract that both APIs follow, not an API; what is in it; and where the routes are. The map of phase 5 says the same.

## Phase 4: delivery

Split in two on 2026-12-16, one PR each, since together they were too much to review. The notes "for phase 4" in the rest of this
plan belong to the one whose files they touch.

- **4a, one machine:** the three images and their CI, Compose with the four combinations and the MCP service, the example `.env` files,
  `scripts/switch_database.sh`, and the upgrade from 3.0.0 on Docker. Also what the images need from the code: a short
  `lock_wait_timeout` for the migrations on MySQL, and the limit of the headers in the MCP service.
- **4b, a cluster:** the chart, the NetworkPolicies, `k8s_netpol_check.sh`, `infra/local`, IPv6, the upgrade from 3.0.0 on kind, and the
  guide for EKS and RDS.

The images are built and tried on every pull request, and published only from `main` and from a tag, as today. A package that
GHCR sees for the first time may be born private: after the first merge the maintainer checks `-go` and `-mcp`.

- Images on GHCR: `<repo>` (Python, unchanged), `<repo>-go` (distroless or scratch, non-root),
  and `<repo>-mcp`. Migrations run from `<repo>`, with either API. `ci-ok` and `build-and-push` need every new check job.
- MCP image: Python with the `mcp` extra, non-root, base pinned by digest, same version tags as the
  others. The API images still leave the extra out.
  - It speaks stdio, so the MCP host starts it: `docker run -i --rm -e DUM_API_URL -e DUM_API_TOKEN
    <image>`. With another command it is the service of phase B4.
  - In the container, `127.0.0.1` is the container itself, and `DUM_API_URL` refuses plain `http` to any
    other host. So an API on the same machine needs `--network host`, or a narrow exception for
    `host.docker.internal`. Choose in the phase, without allowing `http` to remote hosts.
  - CI starts the image and lists its tools over stdio. The README's MCP section shows the host
    configuration for both ways, `uv run` and Docker.
- Helm:
  - `api.implementation` (default `python`) and `database.engine` (default `postgresql`) join
    `database.mode`. The existing `postgresql` and `image` values keep their names and meaning; a
    `mysql` block is added.
  - `externalDatabase.port` defaults to 5432, which is wrong for MySQL. Make the default empty and
    derive it from the engine; a value already set still wins.
  - The MySQL pod needs more than PostgreSQL's 256Mi, UID 999, writable `emptyDir`s, and probes over
    TCP: the image's first boot answers on the socket before it is ready.
  - NetworkPolicy per combination: 5432 or 3306, to the database pod or to the external CIDRs.
  - A `serviceAccount` block (`create`, `name`, `annotations`). Today the pods use the namespace's default
    account, which many clusters forbid, and nobody can attach a role to them. The default keeps what 3.x
    does, and the token stays unmounted. A pod that gets a role through EKS Pod Identity also needs an
    egress rule: its agent is in `169.254.0.0/16`, which the NetworkPolicy blocks on purpose.
  - IPv6: the HTTPS egress allows only `0.0.0.0/0`, so in an IPv6 cluster the breach check never gets out, and
    since it fails open, a breached password is accepted with only a warning in the log. Add `::/0` with
    its own exceptions (`fc00::/7`, `fe80::/10`; the metadata and Pod Identity addresses are inside the first),
    kept apart from `httpsExcept`, whose values 3.x installs may have changed. Check the rest of the chart
    too (the address the API listens on, `HOST`, the probes, `externalDatabase.cidrs`), and try it on a kind
    cluster with `ipFamily: ipv6` or `dual`.
- Compose: `include` with variables, for example `db.${DB_ENGINE:-postgresql}.yml`. Tried on
  2026-12-15: with no variable set it gives Python and PostgreSQL, so a 3.x `.env` still works. The
  3.x commands and the `pgdata` volume keep their names. One example `.env` per combination.
- `scripts/switch_database.sh`, the maintainer's idea: give it the new database, and it does the whole move on a
  Compose install, so that nobody follows six steps by hand at night.
  1. Checks with the API still up (`migrate-db --check`), and stops there if the copy would be refused.
  2. Says what it will do and how long the API may be down, and asks once.
  3. Stops the API, keeps a copy of `.env`, migrates the new database and copies the data.
  4. Points `.env` to the new database, starts the API and waits for `/health/ready`.
  5. Removes `SOURCE_DATABASE_URL` from `.env`, and says where the old database still is.

  Any failure puts `.env` back and starts the API on the old database, which was only read. It never deletes the
  old database nor its volume. The new URL is typed or read from a file, never an argument. The copy of
  `.env` holds passwords: same permissions, ignored by git, deleted at the end. Test each failure by making it
  happen. On Kubernetes the same steps are a page of the docs, since there the values and the Secrets belong
  to whoever deploys.
- `k8s_netpol_check.sh` covers both engines and both modes, external with a Secret and TLS.
- Upgrade test from 3.0.0 with the 3.x values and `.env` untouched, on Docker and on kind.
- A short guide, "EKS and RDS", in the three languages, as the example of external mode in a managed cloud,
  for both databases. Check each point against the AWS docs when writing it:
  - The chart creates NetworkPolicies, but EKS enforces them only when the VPC CNI's option is on. Off,
    they block nothing and nothing says so. Give a command that proves they work.
  - `externalDatabase.cidrs` takes the ranges of the RDS subnets, since the address of an instance can
    change. The CA is the RDS bundle, in `externalDatabase.tls.existingSecret`.
  - The chart exposes the API only inside the cluster: HTTPS, the domain and the rate limit belong to the
    ingress, such as an ALB.
  - `database.mode: local` needs the EBS driver and a storage class. With RDS it does not apply.
  - IAM: the API calls nothing in AWS, so it needs no role. The EBS driver, the ALB controller and External
    Secrets do, and without one the error shows up far from its cause (a volume pending, an ALB that is
    never created). Logging in to RDS with IAM does not work: its password lasts 15 minutes and
    `DATABASE_URL` is fixed.
  - Two layers of network: the NetworkPolicy lets the API out, and the security group of RDS must let it in.
    Without the second, a connection just hangs until it times out.
  - Limits: every read and write goes to the primary, and each pod opens up to 10 connections. RDS Proxy was
    never tried.
  - It says clearly that the chart was tested on kind, not on EKS, unless someone runs it there first.

### 4a: one machine

Decided while building it (2026-12-16), for the phases that deploy or document it:

- **Three images, two Dockerfiles.** `docker/Dockerfile` has two targets, `api` (the last one, so a build with no target gives
  what it gave in 3.x) and `mcp`, so the pins of Python and uv are written once. `docker/go.Dockerfile` has `go/` as its context.
  Sizes: 480 MB, 345 MB and 18 MB (115, 82 and 5 MB compressed). All run as 1000:1000, with a read-only root and no capability.
- **Go on `scratch`**, not distroless: one image less to pin, and all it needs is the CA certificates. For Docker's health check the
  program has `/api healthcheck`. Kubernetes does not need it.
- **The version of the Go image** is the one in `pyproject.toml`, given by CI. A build by hand without `VERSION` says `dev`.
- **The MCP container and an API on the same machine:** `DUM_API_ALLOW_PRIVATE_HTTP=true`, which the service had, now also works over
  stdio, with `http://host.docker.internal:8000` and `--add-host host.docker.internal:host-gateway`. Off by default, and never for a
  public host. The same line works on every system when the API is in Compose. With `uv run serve` on Linux, `--network host`.
- **Compose:** three variables, `DUM_API`, `DUM_DATABASE` (`postgresql`, `mysql` or `external`) and Compose's own
  `COMPOSE_PROFILES=mcp`. One variable for the database and not two, as in the chart, since the URL already says the engine of an
  external one. The files are merged by one `include`, and are named `docker-compose.<word>.yml` because Dependabot sees no other name.
- **A 3.x `.env` gives the same stack**: for PostgreSQL, the same container even, which the upgrade does not recreate.
- **MySQL in Compose:** 1 GB, since it takes 450 MB at rest. The root password is the user's, and root only logs in from inside: the
  image's random one is printed in the log. The health check is over TCP and needs no password.
- **The wait of the migrations:** 10 seconds for a table in use, then an error in one line. PostgreSQL waited forever
  in the same case, with the API behind it, so both have the limit. Below the 30 seconds that a request waits for a connection
  of the pool, so no request fails because of it. The migrations' own lock still waits without a limit: whoever has it now always ends.
- **Headers of the MCP service:** the parser and the limit of the API, 16 KB, then a 400.
- **`scripts/switch_database.sh`** takes `local` or `external`; the new database is always of the other engine.
  - The schema of the new database is created before the question, with the API up: `migrate-db --check` needs it.
  - `SOURCE_DATABASE_URL` never goes to `.env`: it is in the environment of one container. The script removes an old one.
  - A password made for the new database stays in `.env` even when nothing else changes: its volume keeps the first one.
  - **The exception to "any failure goes back":** when somebody already wrote to the new database, going back would lose it, so the install
    stays there. The script knows by comparing the two, with `migrate-db --check`.
  - `kill -9` or a reboot in the middle leaves `.env.before-switch`. The next run stops and says how to go back.
- **Tried for real**, with each call to `docker` failing, failing after doing its work, and interrupted by INT, TERM and HUP: 38 cases.
  Also the port in use, the new database dying at the end, a wrong password, a wrong CA, `.env` edited meanwhile, and `kill -9`. Then each
  move between local and external, both ways. The same cases run in the tests with a `docker` that pretends.
- **Upgrade from 3.0.0** with its real stack and 27 users: 13 seconds, 8 of them without the API. Users, hashes, a session and a block
  went on, then on MySQL, then on Go. Going back to 3.0.0 works after a downgrade to 0001 with the new image.
- **CI runs the QA on the images**, on the four combinations, in one job that builds them once. Here: 77 seconds to build the
  three from nothing, and 35 for each QA. Only trying them would save the 2 minutes of the QA, which is the part that proves them.

For 4b:

- **Images:** `<repo>`, `<repo>-go` and `<repo>-mcp`, with the same tags. The init container is always `<repo>`. `chart-release` still sets
  only `image.repository`.
- **Commands:** `/api` is the entrypoint of the Go image, so the Deployment must not have the `command` of the Python one
  (`/app/.venv/bin/serve`). For the MCP service, `/app/.venv/bin/mcp-server-http`. Go writes no file: it needs neither the volume of
  the logs nor `/tmp`.
- **Memory at rest:** Python 140 MB, Go 6, MCP 73, PostgreSQL 35, MySQL 450. `GOMEMLIMIT=200MiB` with the limit of 256Mi.
- **MySQL's pod:** do not use `MYSQL_RANDOM_ROOT_PASSWORD`. `MYSQL_ROOT_HOST=localhost` closes root to the network.
- **`migrate` now ends with exit code 1** when a table is in use for 10 seconds, so the init container starts again and the pod shows
  `Init:Error` with the reason in its log, instead of waiting in silence.
- **TLS:** local PostgreSQL has no certificate, and local MySQL makes its own, so only external mode sets `PGSSLMODE`, `PGSSLROOTCERT` or
  `MYSQL_SSL_CA`.
- **`k8s_netpol_check.sh` and `infra/local`** build `docker/Dockerfile` with no target, which still gives the API.
- The chart's values keep `api.implementation`, `database.engine` and `database.mode`. The README can say which Compose variable each one is.
- The upgrade guide of the README is only for Docker. The one for Helm is missing.

The Python image has uv and its cache inside, which is most of its 480 MB. **It stays as it is** (the maintainer's decision, 2026-12-16): who
wants a small image has the Go one, with 18 MB.

**MySQL changed its version numbers.** After 9.7 LTS come 26.7 and 26.10, year and month, which are Innovation releases; Oracle announced the
next LTS as 28.4, in April 2028. Only 9.7 LTS is tested here, so Dependabot ignores a new major of MySQL and still proposes 9.7.x.

### 4b: a cluster

Decided while building it (2026-12-16), for the phases that document and release it:

- **The choices:** `api.implementation`, `database.engine`, `database.mode` and `mcp.enabled`. One repository and one tag give the three images
  (`-go` and `-mcp` after the name), so `chart-release` did not change and the published chart needs no extra value. With the values of 3.x, the
  chart renders what 3.0.0 did, but for the new egress over IPv6, `HOST`, the probe that 4.0 already had, the way a pod leaves and the labels
  of the database's pod. `tests/test_chart.py` has the fields that cannot change written down.
- **The move to the other database is a value, `copyFrom`** (the maintainer's decision): the old database keeps running, a Job makes the tables and
  copies, and the policies let only it reach both. The chart refuses each step taken too early: an engine that changes without
  it, the API still running, a pod still finishing, a copy that did not end. 55 seconds in all with 27 users and 503 sessions. Five
  of the eight moves were tried (both ways in the cluster, PostgreSQL in the cluster to an external MySQL, that one to an external PostgreSQL, and from
  there to MySQL in the cluster), and a refused copy followed by `helm rollback`.
- **The scheme of an external URL is compared with `database.engine`,** through `lookup`. Without it, a MySQL URL under the default engine would open the
  wrong port, and no certificate would be checked. With Argo CD or `helm template` there is no `lookup`, and only the port is left to stop it.
- **`--reuse-values` is refused** with a message: it leaves out the values that 3.x did not have. `--reset-then-reuse-values` needs Helm 3.14.
- **IPv6:** uvicorn takes `HOST=::` as IPv6 only, and Go as both. Now both APIs and the MCP service take it as every address, and the chart uses it.
  It is in the pod and not in the ConfigMap: a 3.x container that restarts during the upgrade reads the ConfigMap again.
  `httpsExceptIPv6` also has the private IPv4 ranges as a NAT64 gateway writes them (`64:ff9b::a00:0/104` and so on), another way into the private
  network.
- **A pod that leaves sleeps 5 seconds first** (`preStop`, Kubernetes' own sleep, since the Go image has no shell). Without it every rollout lost requests, in
  3.x too.
- **The database's pod no longer has the chart's version in its labels,** which restarted it on every upgrade. The upgrade from 3.0.0 still
  restarts it once, because the labels change.
- **MySQL under "restricted":** no exception needed. Its data is in a subdirectory of the volume, since a new disk has a `lost+found`, and the first boot
  has 10 minutes before the liveness probe counts: killed halfway, it leaves files that never start again.
- **The service account** is off, as in 3.x, and is the same for every pod.
- **The check:** 53 checks for a combination in the cluster and 44 for an external one, with the negative control in them; 8 combinations in 1,008
  seconds. It probes from an ephemeral container in the pod itself, because the Go image has no shell. The manual workflow runs the 8 on IPv4, or on a dual
  cluster. IPv6 alone needs a machine with an IPv6 connection, which GitHub's runners are not.
- **The QA has `--url`,** for an API that already runs. 17 of 17 in the 8 combinations on kind.

Measured on kind, one node, with requests all the time, each on a new connection:

| | Time | What was lost |
|---|---|---|
| 3.0.0 to 4.0, PostgreSQL in the cluster | 34 s | The database's pod restarts: 7 s with no login and no user. And about 13 requests of each kind, refused by 3.0.0 pods that were leaving |
| 3.0.0 to 4.0, external database | 31 s | Only those refused requests |
| Python to Go, Go to Python, or another setting | 31 s | Nothing |
| `helm rollback` to 3.0.0 alone | Never ends | Nothing: the 4.0 pods go on answering |
| Downgrade to 0001 and then `helm rollback` | 37 s | 20 s without the database's routes |

What AWS's documentation changed here, read on 2026-12-16:

- **The VPC CNI wants a Service's port to be the container's.** Ours are 80 and 8000, so the MCP server's policy names both.
- **RDS has MySQL 9.7.4, the version tested here, and no PostgreSQL 19:** 18.7 is its newest. The whole suites of both APIs passed on 18.7, once, by hand.
- **An ALB does not keep the `Host` header** by default, and the MCP service refuses the ones it does not know.

For 5a:

- The order in which the way to the database fails, as seen from the log of `migrate`: `Database not ready yet` every 6 seconds is nobody answering
  (a policy, a security group, a route), and every second is a server that refuses (the certificate, the password, the name). The log does not say
  which one: a message of our own for each would save whoever installs it the guess.
- The steps are in `docs/eks-rds.md` and `docs/switch-database-kubernetes.md`, in the three languages. Link them, do not repeat them.

For 5b: the two guides are pages of the site, and the links to AWS in them need a check now and then.

For the release:

- The chart's `description` and keywords still say FastAPI and PostgreSQL, and so do `main.py` and `pyproject.toml`.
- The upgrade guide is in the README, for Docker and for Helm. The notes link to it, and say that 4.0.0 asks for Helm 3.14.
- Run the workflow **Network policy check** on GitHub once before the tag: its new shape never ran there. 60 minutes is its limit.
- After the tag, install the published chart with no `image` value and with `api.implementation=go` and `mcp.enabled=true`: only then is it proven that
  the three images are found.

## Phase 5: architecture doc and site

Split in two on 2026-12-16 (the maintainer agreed), one PR each:

- **5a, the texts:** `docs/architecture.md`, `docs/adr/`, `docs/xok.md` and, at the end, `docs/tree.md` with its check, all in the three
  languages. They have to read well on GitHub, with no site.
- **5b, the site:** the generator, chosen with the maintainer, which shows the texts of 5a and has no copy of its own; the home page; the
  build in CI; and the Terraform of Pages, the description, the topics and the admin bypass, which the maintainer applies. It adds its own
  files to the map.

### 5a: the texts

Decided while writing them (2026-12-16), for the phases that show, link or check them:

- **Twelve ADRs** and an index, in `docs/adr/`. Number 13 is for the admin bypass. A new one goes in the three indexes too.
- **The diagrams are flowcharts in the levels of C4**, not Mermaid's own `C4Context`, which is still experimental. All 33 (11 for each language) were
  rendered with Mermaid 12.4.1 and looked at. Nothing in CI does that.
- **The map:** `scripts/project_tree.py` writes `docs/tree.md` from `git ls-files` and `scripts/tree.toml`. `--check` runs in the `text` job, and
  `tests/test_project_tree.py` proves that it fails when it should. It also fails when a function of "follow a login" moves. `*` in a path is for files of one kind.
- **"The way to the database" was tried on kind**, with an external PostgreSQL over TLS: the command works while the pod is in `Init`, a wrong `cidrs` gives
  `TimeoutError`, and a name that does not exist `gaierror`. The overlap of networks, the MTU and everything about a VPN were not tried.
- **Left out, since nothing proves it any more:** the spelling checker that refused the proverb twice, and the 20 deadlocks of the load test.

Where this plan and the code disagree:

- The contract has 1,431 cases now, not 1,404. The texts say "more than 1,400", and the golden rule "1,400".
- "Two login bugs" were one about the login and one about the rule of new passwords. The texts say what each was.
- Memory right after the start, with no request: 92 MB in Python and 3 in Go. The README says 140 and 6, which 4a measured in another way. The new texts say
  "about a hundred" and "a few". Phase 6 should measure again and say how.
- The pull request of B3 says 680 tests, and this plan 685. The texts say "hundreds".

For 5b: `docs/adr/0013-...` about the bypass; its files in `scripts/tree.toml`; `<details>` and Mermaid have to work in the generator; the security section of the
architecture does not mention the bypass today.

For 6: the manifesto and the stories are in `docs/xok.md`, so the README needs only the short version. Its section Documentation links to each page
of `docs/`: Architecture, Design Decisions, Project Structure and Data Model left the README in 5a. The statement that is not a joke is in the architecture; the README and SECURITY still need it.

**What in the README still describes 3.x**, found on 2026-12-16 and left for phase 6, which writes it from zero:

- The line under the title, the badges and the description in "What is this?": FastAPI, PostgreSQL and Python, with Go in a paragraph of its own and MySQL missing.
- Features: the log (loguru only), "PostgreSQL with migrations", the tests ("a real PostgreSQL") and CI/CD (no Go).
- Tech Stack: no Go, its libraries nor its linter.
- Prerequisites: "any PostgreSQL 19 you can reach".
- Using this template: Dependabot without Go, and nothing about the texts of 5a, which tell this project's story and not the one of the copy.
- Code Quality: no command for the Go tests nor for its linter, and the map is not mentioned.
- Why this is overkill: it stops at 3.0.0, with neither Go nor MySQL.
- QA: the picture and the list are from 3.0.0.
- The memory at rest, as above.

For the release: when this file is deleted, its sentence in `scripts/tree.toml` goes with it, and then run `scripts/project_tree.py`. Give the new report of the QA no
sentence: the pattern `docs/qa/qa-*.png` has it. The texts already speak of 4.0.0 as released. XOK says "a phase 0b" and "this text near the end" about this plan, with no link.

### 5b: the site

Decided while making it (2026-12-16):

- **No text of 5a had to change for the site.** `site/prepare.mjs` makes the pages during the build (title, language folder, links, images,
  diagrams), and git ignores them. `site/home.md` is the only text of its own.
- **What the site shows:** `docs/` without this plan, README, CONTRIBUTING, SECURITY, CODE_OF_CONDUCT and the release notes. A page with no
  translation (the contract, the notes of 2.0.0 in Spanish) shows the English one with a notice. CLAUDE.md and the code are links to GitHub, at the tag.
- **The checks** are ours, in `scripts/check_site.py`: each link and anchor of the finished pages, with the base path, and each diagram drawn
  in a browser. Tried by breaking a diagram, a file name and an anchor: each one failed. It also found that the sitemap was never written, since
  its library refuses `es-419`: the site calls that language `es`, which is also the only Spanish that Starlight has words in.
- **`site-release` waits for `chart-release`**, so the site never describes a version that cannot be installed yet. It never ran: the first
  time is the tag.
- **Pages was already on** at GitHub, published by the workflow, and the `github-pages` environment only takes the `main` branch. Terraform
  imports Pages and adds the `v*` tag. It does not take `main` out: see the order under [Release](#release).
- **`require_extra_approval_for_unattributed_changes` blocks nothing here.** GitHub's docs say that it is about pull requests that Copilot opens under
  its own name, and that it has no effect when the ruleset asks for zero approvals, as ours does. It is in public preview, so read it again before the apply:
  <https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/available-rules-for-rulesets>
- **The bypass only leaves with the apply.** The ADR 13, the READMEs and CLAUDE.md already speak of 4.0.0. Until then an admin can still pass over the rule.
- **`npm audit` gave 6 moderate alerts**, all from one library (`css-what`, through `svgo`) that only runs in the build, on our own files. 6b forces the version with the
  fix (`overrides` in `site/package.json`), since svgo still asks for the old one: 0 alerts, and the pages came out the same. It leaves when svgo asks for 8 by itself.

- **The logo** is the same duck, with the choice in large letters and seven badges. `assets/duck.svg` is the duck alone, for the site. The social preview was
  made from it and given to the maintainer as a file. It is not in the repository.

For 6: the README needs the link to the site, and the site shows the README as "Install and use", so its first screen is seen there too, badges included.
The description, for the first line: "Nobody needs another user manager. Until they see this one." and the choice.

### The plan of phase 5

- `docs/architecture.md` in the three languages: goals, C4 diagrams in Mermaid, sequences (login,
  refresh, password change, MCP tool call), data model, migrations, security, deployment, parity, known
  limits. One ADR per file in `docs/adr/`, also in three languages, from this plan's decisions.
  It is the most technical and descriptive document of the project: it explains why, not only what, and
  shows the limits with the strengths.
- Its deployment part has three views, each with a Mermaid diagram: Compose on one machine, the chart with
  the database in the cluster, and a reference for a managed cloud (EKS with RDS, either API, either
  database). The last one shows the ingress, the pods, the init container, the Secrets, what each
  NetworkPolicy allows and the database outside, then what scales by adding pods, what does not (one
  primary for every write and read, connections per pod, the search by part of a name), and the service's
  place as one piece of a larger system. The steps stay in phase 4's guide, linked from here, with the same
  warning about what was tested.
- External mode gets a part of its own, "the way to the database": everything that has to say yes before a
  connection works, as a diagram and as a checklist in the order to check it, with how each one fails:
  1. The name resolves, and to which address: the private one, and IPv4 or IPv6 as the network can reach.
  2. There is a route: the same network, or a peering, transit gateway, VPN or private endpoint, with the
     route tables of **both** sides.
     And no overlap: when Docker, the pods or the services of the cluster use a range that the VPN or the company's
     network also uses (the database, or its DNS server), the packets stay inside and never leave. Docker takes
     `172.17.0.0/16` and the ranges after it by default, kind and others take from `10.0.0.0/8`. Show how to
     see the ranges in use, and how to choose others: `default-address-pools` in Docker, `networks` in
     Compose, the pod and service ranges when the cluster is created, since later is too late.
     As the example, a true story from the maintainer, with no name of a company or a system: a Compose stack
     (Airflow) came up, its new network took the range that the machine was reached through, and the server
     dropped off the network. It was up and healthy, and nobody could get in to fix it.
  3. The NetworkPolicy lets the pods out: `externalDatabase.cidrs` and `externalDatabase.port` (5432 or 3306).
  4. The firewall or security group of the database lets them in, from the address it really sees (the pod's, the
     node's or a NAT's).
  5. TLS: the CA, and the name in the certificate matches the name in the URL. If the port answers and the
     handshake hangs, suspect the MTU of a VPN or a tunnel: the certificate is the first large packet.
  6. The user, the password, and the right to connect from there (MySQL ties a user to a host; PostgreSQL has
     `pg_hba.conf`).

  Steps 2 to 4 all look the same from the API, a connection that hangs, so it gives a command for each.
  It says which are the chart's job (3, and the CA of 5) and which belong to whoever runs the network, and
  stops there, since it is a checklist and not a course on networks, and never suggests a public database, `0.0.0.0/0` or its IPv6 twin, `::/0`, as a shortcut.
- **A map of the project** (asked by the maintainer on 2026-12-16): `docs/tree.md` in the three languages, with every
  folder and file and what it is for. It is complete on GitHub, with folders that open and close (`<details>`), and the
  site shows the same content, so there is one map and not two.
  - A folder says what it is for and what must not go in it (no SQL in the routes). A file has one sentence and a
    link to it. Files of one kind, such as the cases of the contract, share one explanation.
  - It opens with a short path for a newcomer, "follow a login": route, service, repository, database, with the Python
    file and the Go one side by side.
  - It is generated: the list comes from `git ls-files`, and the sentences from one file with the three languages. CI
    fails when a file has no explanation, or an explanation has no file, so the map cannot get old in silence. The
    sentences are still read by a person: no check knows whether one is true.
  - `docs/architecture.md` shows only the main folders and links to it, and so does the README.
  - Write it at the end of phase 5, when the files stop moving. Phase 6 and the release keep it up to date.
- Site generator: the PyPI page of MkDocs Material 9.8.2 announces its end of life for 2027-05-05, and
  MkDocs itself has had no release since 2024. Its successor, Zensical, is at 0.1.6. Compare them when
  the phase starts, i18n and Mermaid first, and choose with the maintainer.
  Looked at again on 2026-12-16 (npm, PyPI and GitHub, with the dates of the last stable release):

  | Generator | Last release | For this project |
  |---|---|---|
  | Hugo | 0.172.3, 2026-12-14 | Takes translations by the file name, which is how ours are named (`architecture.pt-BR.md`), and mounts files from other folders. One binary and no npm. The theme is the work |
  | Starlight (Astro) | 0.43.3, 2026-12-11 | Made for documentation and good-looking from the start. It wants a title in the front matter and a folder per language, so it needs a loader of ours, and it brings npm and many packages |
  | Docusaurus | 3.10.2, 2026-07-10 | Complete and heavy. One folder per language, so copies of the texts |
  | VitePress | 1.6.4, 2025-08-05 | No stable release for more than a year |
  | Zensical | 0.1.6, 2026-12-08 | Promising and too new |
  | MkDocs Material | 9.8.2, 2026-11-19 | Its end of life is announced |

  **Starlight** (the maintainer's choice, 2026-12-16): it has the search, the menu, the languages and the dark theme from the start, and the site is not the place
  for XOK. So no trial of two, as few plugins and as little code of ours as possible, and its default look with our logo and colors.
  - It reads the texts where they are. If it needs a title or a folder per language, something small makes them while it builds, and
    no copy of a text is ever in git. If that turns out to be hard, stop and ask: Hugo is the second choice.
  - Exact versions and a lock file, Dependabot in one weekly group, and Node only for the site: nothing else in the project needs it.

- **What 5b changes in the texts of 5a** (the maintainer's warning, 2026-12-16), so that it stays small: the site adapts to the texts, and not the
  texts to the site. They still read first on GitHub, with no front matter and no tag that only the site knows. Links, anchors, diagrams and the
  folders that open have to work in both places, and what does not is fixed in the build. Expected changes: the files of the site in `docs/TREE.md`,
  an ADR for the site and one for the admin bypass, a mention in the architecture, and the same in the three languages. A larger change to a
  text that the maintainer already approved is asked first.
- CI builds the site on every PR and fails on a broken link or diagram. It publishes only on a `v*`
  tag, so the public site never describes an unreleased version. The `github-pages` environment must
  allow those tags.
- The home page opens with the maintainer's line, big, next to the duck, and right below it one plain sentence
  that says what the project is:
  - pt-BR: "Ninguém precisa de mais um gerenciador de usuários. Até ver este."
  - en: "Nobody needs another user manager. Until they see this one."
  - es-419: "Nadie necesita otro gestor de usuarios. Hasta que ve este."

  Only on the site: the README opens with what the project is.
- Besides the docs, the site has a page about the overkill, in the three languages: what XGH is, why XOK is
  its answer, the badge and the manifesto, then the serious half. For each excess: what it costs,
  what it paid back here (the contract found two login bugs, a try by hand found two in the MCP
  question), and when a project does not need it. The home page links to it. The README has the short
  version.
  Its thread, from the maintainer: the project is a showcase of both ends, carelessness (XGH) and excess (XOK),
  to help the reader find the right point between them. So each subject has three parts, short: what XGH
  would do and what it costs later, what this project does, and **what is enough for most projects**. The third
  is the one people take home, and it must be honest: sometimes it is closer to XGH than to this. Subjects to
  start from: tests, secrets, migrations, choosing a database, network rules, versions, documentation,
  deploying on a Friday. It laughs at the habits, the author's own included, never at the reader.
- **That page is also a document of the repository** (asked by the maintainer on 2026-12-16): `docs/xok.md` in the three
  languages, with the same content as the site, so there is one text and not two. The README keeps the short version and links
  to it. It is for who never heard of any of the three, so it opens with each one in a few plain sentences, before any joke:
  - **XGH:** where it comes from, what it makes fun of, and why people laugh: everybody has done it.
  - **CI/CD:** what each half means, what it does for a person who writes code, and what this project's does, step by
    step, from a push to the image. This one is serious, and correct.
  - **XOK:** ours, made in this project as the answer to XGH. It says so, and never passes for a known term.

  Then how the three meet: the same change made the XGH way, with CI/CD, and the XOK way. The maintainer chose the
  pages to start from. They are linked as sources and told in our own words: nothing is copied.
  - XGH: <https://gohorse.com.br/extreme-go-horse-xgh.html>, its 22 axioms, in Portuguese only. It does not say who wrote them or
    when, so the document does not either, unless a better source does. Its humor has insults, and one axiom has a
    homophobic slur: none of it comes over, and the link says that the language is rude. Ideas enough to laugh at: the first idea is the
    one, each fix brings new problems, an error exists only once somebody sees it, a test is for the weak, the `TODO` that
    ends the guilt.
  - CI/CD: <https://github.com/resources/articles/ci-cd>, by GitHub. The "CD" has two meanings, and the document keeps them apart:
    delivery leaves the version ready and a person says yes; deployment goes to production by itself. This
    project does **delivery**: a tag publishes the image and the chart, and nothing is installed anywhere by itself.
  - **How this project was made** (asked by the maintainer on 2026-12-16): a few paragraphs of the same document. First how
    Agile, Scrum, Kanban and Waterfall work, in one plain paragraph each, with a link to a good source. As short as it can be with
    nothing essential missing: how the work goes from the idea to the delivery, who decides, what happens when the plan changes, where it fits
    and where it hurts. Enough for a reader who never heard of them, and not a lesson for a project manager. Then, the longer part, what was used here, with examples from this plan: Waterfall on the outside (phases in order, a plan written first, one release at the end),
    iterative on the inside (each phase is built, tested, reviewed and merged, and the plan changes on the way), and a board like
    Kanban's in the middle (the Status table). No sprints, roles nor ceremonies, so not Scrum. And what a single release at the end costs.
- **5b prepares the whole front window** (decided on 2026-12-16): besides the Terraform below, the logo with its new badges, the image for the social
  preview, and the same description in `pyproject.toml`, `main.py` (then the contract is exported again) and the chart. The details are
  under [Release](#release). **The maintainer applies it once, right before the tag,** and not when 5b is merged: until then the last release is 3.0.0, and
  the site, which `homepage` points to, is only published with the tag.
- **Five proposals to choose from** (the maintainer, 2026-12-16): 5b brings five descriptions for GitHub that are really different from each other, and not one sentence in five
  forms, such as: straight, what it does and with what; the choice, two APIs and two databases that answer the same; the joke, overkill on purpose;
  for who learns, a real service small enough to read; and for who hires, what it shows about engineering. Each within GitHub's limit of 350 characters, in English, true
  today, and with its 20 topics, the ones that leave and the ones that come in. The maintainer picks one, or mixes them, **before** anything is written in
  Terraform, in the code or in the chart, since all of them say the same thing. A first idea for the topics: `go`, `golang`, `mysql` and `openapi` in, and `python3`,
  `psycopg`, `pydantic` and `hypothesis` out.
- **The logo first, then the social preview** (the maintainer, 2026-12-16). The logo is made again for 4.0, the same duck, and the maintainer approves it. From the approved
  one comes the version for GitHub's social preview: 1280 by 640, under 1 MB, square corners, and fewer and larger words, since people see it small, in a link. It does
  **not** go into the repository: it is given to the maintainer as a file, and they upload it in the settings page.
- Pages, `homepage`, the description and the topics are Terraform in `infra/github`. The maintainer applies
  it.
- The same apply removes the admin bypass: delete the `bypass_actors` block in `infra/github/main.tf`
  and update its comment, the README in three languages and CLAUDE.md. The last 30 pushes to `main`
  passed without it. In an emergency the owner can still disable the ruleset in the settings. The ADR
  explains why the bypass was there and why it left.
- Before that, check `require_extra_approval_for_unattributed_changes`, which GitHub turned on by
  itself and provider 6.13.0 does not manage. Without the bypass, a commit GitHub cannot link to an
  account could block a merge, since nobody can approve their own PR.

## Phase 6: the README

**The rule** (the maintainer, 2026-12-16, after reading the PR of 5a): the README is for who is going to use the project, light to read and straight to the
point. What explains how it is made, or is looked up once in a while, lives in `docs/`, in the three languages, and the README only has the links, in one list
("Documentation"), with a few words for each.

- Moved in 5a: the architecture (`docs/architecture.md`), the decisions (`docs/adr/`), the project tree (`docs/tree.md`), the data model
  (`docs/data-model.md`), the code quality with the QA (`docs/quality.md`) and the reference of the API (`docs/api-reference.md`).
- **The rest stays in the README**: what it is, the choices, installing with Docker and on Kubernetes, the settings, upgrading, moving to the other database, the
  MCP server, the infrastructure, the template, security, and the invitation at the end. This phase makes it shorter and better ordered, and does not send it away.
  If a part is still too long for somebody who only wants to use it, propose where to cut or move it, and ask.
- Names in `docs/` are lowercase with hyphens, except `SESSION_PROMPT.md`, which keeps the name it had.
- **Security stays in the README** (the maintainer, 2026-12-16): what the project protects and what is left to whoever installs it, HTTPS and the limit of requests
  above all. Nobody may say that they did not see it. `SECURITY.md`, at the root, is another thing: how to report a flaw, where GitHub looks for it.
- Nothing is copied: a subject has one home. Links from outside to the old headings break, so the release notes say where each one went.
- What nobody would miss is cut, and listed in the report for the maintainer.
- 5b comes first, so it makes the site for pages that do not exist yet: its menu follows the folders, and a new page shows up by itself.

Rewritten from zero in the three languages: what it is, "built overkill on purpose", logo, site link,
"Use this template", a quick start in 3 commands, the table of combinations with the command for each
(API, database, local or external), then the rest by subject with a table of contents. Long details
move to the site.

It gets the XOK (eXtreme OverKill engineering) manifesto, the answer to XGH (eXtreme Go Horse), ending with the
real lesson: take the patterns, skip the excess. The joke must sound natural in Portuguese and Spanish;
the English version explains XGH in one sentence.

The manifesto opens with its badge, `assets/xok.svg` (and `.png`): "eXtreme OverKill engineering", a
parody of the Go Horse Process seal, with lightning striking the duck, who keeps his tie on. Give it
alt text in each language. Always write the name with this exact case: X, O and K are the capitals.

Next to the duck goes a joke about him being a polyglot and a perfectionist. Each language has its own
version, not a translation. Drafts, to polish in the phase:

- en: "The most polyglot duck on GitHub: he speaks Python and Go, PostgreSQL and MySQL, and quacks in
  three languages (*quack*, *quá*, *cuac*). He is also a perfectionist: he reviewed this sentence in
  all three and still thinks the comma could be better."
- pt-BR: "O pato mais poliglota do GitHub: fala Python e Go, PostgreSQL e MySQL, e faz *quá*, *quack* e
  *cuac* sem sotaque. Também é perfeccionista: só entra na lagoa depois que o CI fica verde."
- es-419: "El pato más políglota de GitHub: habla Python y Go, PostgreSQL y MySQL, y dice *cuac*,
  *quack* y *quá* sin acento. También es perfeccionista: no entra al agua hasta que el CI está en
  verde."

The manifesto gains a rule from the B3 try, where hundreds of passing tests missed what one person
pressing Enter found: "Have hundreds of automated tests, and still ask someone to click." Write it
in each language, with the real number of tests at release time.

And one from the maintainer, YAGNI upside down, in a mock-solemn voice. Drafts, to polish in the phase:

- pt-BR: "Requisitar-me-á Vossa Senhoria, em era vindoura, aquilo que esta etapa já ora resolve."
  Signed "provérbio em português arcaico", with the translation below it: "um dia você pediria isso,
  então já fiz". The other two languages get the same two-part joke.
- en: "Thou shalt request, in an age yet to come, that which the current sprint hath already solved."
- es-419: "Vuestra Merced solicitará, en una era futura, aquello que la etapa actual ya está
  resolviendo."

One more, from the API contract, whose recording found two login bugs before any Go was written:

- pt-BR: "Todo exagero é desnecessário, até achar o primeiro bug."
- en: "All overkill is pointless, until it finds its first bug."
- es-419: "Todo exceso es innecesario, hasta que encuentra el primer bug."

One about size, from the maintainer (2026-12-16). Size alone proves nothing, so the line is about what comes with it:

- pt-BR: "Pode crescer à vontade, desde que o teste cresça junto."
- en: "Grow as much as you like, as long as the tests grow with you."
- es-419: "Puede crecer todo lo que quiera, siempre que las pruebas crezcan también."

With a comment below it. pt-BR: "É grande? É. Mas cada pedaço tem um teste, um motivo e alguém que tentou derrubar."

One about emergencies, from the maintainer (2026-12-16), about the admin bypass that goes away in phase 5b:

- pt-BR: "Em caso de emergência, quebre o vidro. Atrás dele tem um bilhete: conserte o CI."
- en: "In case of emergency, break the glass. Behind it there is a note: fix the CI."
- es-419: "En caso de emergencia, rompe el vidrio. Detrás hay una nota: arregla el CI."

One about confirmations, from the maintainer (2026-12-16). The line stands alone, with the script that changes databases as its serious half:

- pt-BR: "Todo 'tem certeza?' foi escrito por alguém a quem ninguém perguntou."
- en: "Every 'Are you sure?' was written by someone nobody asked."
- es-419: "Todo '¿estás seguro?' lo escribió alguien a quien nadie se lo preguntó."

And the golden rule, which closes the manifesto:

- pt-BR: "Deploy na sexta à noite, nem com 1.404 testes verdes. O pato também tem fim de semana."
- en: "No deploy on a Friday night, not even with 1,404 green tests. The duck has weekends too."
- es-419: "Nada de deploys el viernes por la noche, ni con 1.404 pruebas en verde. El pato también tiene
  fin de semana."

The 4.0.0 tag follows it.

- **The last lines of the README and of CONTRIBUTING** (the maintainer's idea, 2026-12-16): an invitation, in the three languages.
  The draft, to translate for its readers and not word by word:

  > **Achou que exageramos? Dá para piorar.**
  >
  > Este projeto já tem duas APIs, dois bancos e um pato de gravata. Se você sabe como deixá-lo ainda mais **OverKill**, abra uma
  > issue ou mande um PR: a próxima versão pode levar a sua assinatura.
  >
  > E não precisa de nada grandioso. Corrigir uma vírgula, apontar uma frase confusa ou fazer uma pergunta também é contribuir. Para
  > uma ideia grande, comece por uma issue, e a gente conversa antes de você gastar o seu fim de semana.
  >
  > *Só não vale deploy na sexta à noite.* 🦆

  - en: "Think we overdid it? It can get worse."
  - es-419: "¿Crees que exageramos? Se puede empeorar."

  The release notes then have to name who contributed, since it is a promise. CONTRIBUTING also says what stays out (the Non-Goals of
  CLAUDE.md), so that nobody works for nothing.

### What was decided (2026-12-16)

The maintainer approved the order, the cuts and the first screen, which follows the description on GitHub, as they asked. The README has 440 lines in each language (it had 1,151 in
English). It keeps a short version of each subject, and five new pages in `docs/` received the rest: `upgrading`, `switch-database`, `mcp-server`, `infrastructure` and `template`.

- **The Helm commands and the MCP image have the real owner and version** (`nielsencampos`, `4.0.0`), so that they can be pasted. Each release changes the number: CLAUDE.md has the `git grep` that
  finds them. They do not work before the tag. The release adds a test that fails when one of them differs from the version in `pyproject.toml`. Today they are in the three
  languages of `README`, `docs/upgrading`, `docs/mcp-server` and `docs/architecture`. `docs/eks-rds` and `docs/switch-database-kubernetes` still have `<owner>` and `<version>`, since 6b edits them: make
  them the same at the release.
- **Written before the code of 6b, so check them once it is merged:** Compose obeys `BREACHED_PASSWORD_CHECK` and `LOG_LEVEL` (`docs/upgrading`), and `options` in a PostgreSQL URL is ignored with a warning
  (settings table). The maximum of the two token lifetimes, in the same table, comes from its commit `3f531ae`.
- **The site's menu has two groups**, "Use it" and "How it is made", as in the README's list. `guides` in `site/astro.config.mjs` has the first one, and the second is the rest of `docs/`.
- **Memory at rest, measured again** with `docker stats`, 30 seconds after 100 requests. Python: 140 to 150 MB with Compose and 97 without `RELOAD`, whose second process is the difference
  between the two old numbers. Go: 8 to 18. PostgreSQL: 35 to 60. MySQL: 450 to 505. MCP: 73. Images: 479, 18.1 and 345 MB.
- **Compose cuts an `ADMIN_PASSWORD` at a `$`**, with only a warning: the README asks for single quotes. The examples in `docker/examples/` do not say it.
- **Compose publishes the API on every address of the machine** (`8000:8000`), with no HTTPS. The README says so now. Whether to change it to `127.0.0.1` is a decision, and 3.x did the same.

**Where each old heading went**, for the release notes (links from outside break):

| Old heading of the README | Now |
|---|---|
| Features, Tech Stack | Cut. What is this?, and the architecture |
| Prerequisites, Run locally, Run on MySQL, CLI Scripts | Run from source |
| How to choose | Choose your combination, and Run with Docker |
| With Docker Compose (moving the database) | Same heading, and `docs/switch-database.md` |
| By hand (moving the database) | `docs/switch-database.md` |
| Upgrading from the raw manifests, from 3.x with Docker, from 3.x with Helm, from 2.x | `docs/upgrading.md`, with a short Upgrading in the README |
| Using this template | `docs/template.md`, with a short Using it as a template |
| MCP Server, and what was inside: Changing users, Configuration, Add it to Claude, Run it as a service, Security notes | `docs/mcp-server.md`, with a short MCP server |
| Kubernetes Resource Limits | `values.yaml` of the chart. The memory at rest is in Choose your combination |
| Infrastructure as Code, GitHub settings, Network policy check | `docs/infrastructure.md`, with a short Infrastructure |
| The Cilium example, in Security | `docs/infrastructure.md`, Tighten what the API can reach |
| Why this is overkill (on purpose) | `docs/xok.md` |
| Support, License | Support and license |

### A statement that is not a joke

From the maintainer, for the README (next to the known limits), the architecture document (the opening of
its limits) and SECURITY (before how to report a problem). Same meaning in each language, no joke near it:

- pt-BR: "Não existe solução sem falhas. Este projeto faz o possível para evitar cada uma, encontrar cedo as
  que escaparem e limitar o estrago. As que conhecemos estão escritas aqui."
- en: "No solution is free of bugs. This project does what it can to prevent each one, to find early those that
  slip through, and to limit the damage. The ones we know about are written here."
- es-419: "No existe una solución sin fallas. Este proyecto busca evitar cada una, encontrar
  pronto las que se escapen y limitar el daño. Las que conocemos están escritas aquí."

Each verb needs its proof next to it: prevent (locks in the database, the contract, pinned versions), find
early (tests on both engines, readiness, the review of each phase), limit (network policies, short tokens,
the last usable admin, no secret in a log).

### Stories worth telling

Picked from the planning of 4.0, for the README (one or two, short) and the site's overkill page (the
rest). Everything here happened; check the numbers again before they are published.

- **Why "dummy", and why a duck.** Told by the maintainer: the users are made up, and the name nods to the old "For
  Dummies" books, which explained hard things in plain words. That is what this project tries to do with
  Kubernetes, locks and contracts. Say it in words only: the series is a registered trademark, so no
  look-alike cover, logo or slogan. And the duck is a rubber duck, yellow on purpose: the one programmers
  explain their code to, line by line, until they find the bug themselves. This one wears a tie because it
  also sits in the architecture meetings.
- **Two kitchens, one menu.** The Python and the Go API are two kitchens, the OpenAPI contract is the menu,
  and the 1,404 recorded requests are the tasting, for a restaurant with 26 customers, all made up. The
  best explanation of the contract for someone who has never seen one.
- **The scoreboard.** What each excess found: recording the contract, two login bugs that were already in
  3.0.0; a person pressing Enter in a real MCP host, a question cut in half and a confusing box, with 685
  tests passing; a review before the merge, a health check that left threads behind.
  On MySQL (as phase 1a reported it; confirm before publishing): taking each lock away on purpose, race tests
  that passed for the wrong reason, since InnoDB's own locks hid the missing one; a load of 16 threads, 20
  deadlocks, all retried with no error.
  And one found by a pun: a joke about `0.0.0.0/0` and its IPv6 twin led to the chart's own egress rule, where in
  an IPv6 cluster the breach check would never get out (tell it once phase 4 has fixed it).
  The lesson: no kind of test is enough alone, each has its blind spot, and somebody has to test the tests.
- **Where even XOK stops.** No microservices: one service, whose parts can be swapped, and never two APIs at
  once. No Bitnami chart, no ORM, no frontend. Knowing what to refuse is half of the joke's lesson.
- **Agnostic has a price.** The rule about the last admin is written once and does not know its database.
  Someone pays for that: accents, locks and migrations differ. Most projects should pick one database and be
  happy. A good entry to ports and adapters, with an example that can be read.
- **CI for the joke.** The English spell checker refused the manifesto's Portuguese twice, so the proverb was
  rewritten until it passed.
- **Four badges** for one duck, before a single line of Go.
- **5.0, codename "XOKzão":** 26 users split into 5 services that talk through a queue. It will not happen. Say
  so.
- **The test that did not run** (2026-12-16, phase 3). Go repeats an old result when it thinks that nothing changed, and it does not see
  the recorded answers in `api/`, outside its module. With an answer broken on purpose, the tests still said "passed". The session of
  phase 3 noticed the word `(cached)` on the screen; the planning session had missed the same word twice, in its reviews of 2a and 2b,
  and reported runs that never were. CI had run everything for real, so nothing wrong reached `main`. The fix is one flag,
  `-count=1`. What it teaches: a test that lies is worse than none, and "passed" is not enough, look whether it ran.
  Next to it, the maintainer's joke, from the days of Java: something is wrong? Close everything, clear the cache and run it again, just to
  be sure. It is the oldest ritual of the trade, XGH in its method, and this time it was the right answer.
- **Faith, with a way back.** Born while the switch of database was being interrupted on purpose, twenty times, and the maintainer said
  that a bit of XGH in the blood, or faith, was needed. A line for `docs/xok.md`:
  - pt-BR: "XGH é ter fé. XOK é ter fé e um script que volta sozinho."
  - en: "XGH is having faith. XOK is having faith, and a script that rolls back by itself."
  - es-419: "XGH es tener fe. XOK es tener fe y un script que vuelve atrás solo."
- **The doorman** (2026-12-16), named by the maintainer: Severino in pt-BR, Jethro in en, Jesús in es-419. The week's two Dependabot pull requests met the project's tests. One updated uv in the image and not in CI: a
  test asks for the same version in both, so it could not be merged. The other took MySQL from 9.7 to 26.7, which looked like a mistake: it is
  the new numbering, by year and month, but not an LTS. Told as a scene at the door:

  > — Boa tarde, vim atualizar o uv.
  > — Só na imagem? E no CI?
  > — ...volto outro dia.
  > — E esse MySQL 26.7 aí?
  > — Esse nem entra. Aqui é só LTS, com crachá.

  The line that closes it, the maintainer's: "é, Dependabot, não é mais assim não". What it teaches, with no joke: a robot that updates is
  good company for a test that says no, and one without the other is half of the work.
- **What robust costs** (2026-12-16), the honest half of the doorman's story, for `docs/xok.md`. Here, changing one version number meets a contract, a
  test and a doorman. It became harder to make a mistake, not harder to change things: a whole API in Go, a second database and three
  images came in with nobody crossing their fingers at a merge. But it has a price: each change takes longer, there is more to keep, and a
  shortcut that would do in an afternoon does not pass. For a bank or a telephone company that is cheap. For a shopping list it would be
  madness. Robustness is not free, so the question is how much of it a project needs. This one took all of it, on purpose, to show what
  it looks like.
- **"It is only a package update"** (2026-12-16): famous last words, next to "it will be quick" and "no need to test, I changed one line".
  The doorman's two pull requests looked the same, with the same green button. One was only a package. The other changed the database from
  a long-term version to another line.
  It carries the part that people take home, **what is enough for most projects**, which is plain CI/CD and what the maintainer uses in their
  other ones:
  1. Versions locked, so that nothing changes by itself.
  2. One test that goes through the main path, in every pull request.
  3. Nobody merges on red, the owner included. The hardest of the three, since the hurry is always the owner's.

  With these, a package update goes back to what it should be: boring. The rest of this project is the exaggeration.

Every command is run and every link checked.

## Phase 6b: the audit

Added on 2026-12-16 (the maintainer's idea). The `ponytail-audit` skill reads the whole project, except the READMEs, while phase 6 writes them: after 5b the code
is in its final form. It only reports. The maintainer chooses what is fixed before the tag, what becomes an issue and what is a matter of taste. The fixes go in a pull
request of their own, each with a test that fails without it. Before the tag, `ponytail-review` reads only what changed after the audit: the READMEs and the fixes.

The whole repository was read with the `ponytail-audit` skill, and the maintainer chose to fix all the 21 findings (2026-12-16). No hole was found in the
login, the tokens, the invites, the locks nor the SQL. What was decided while fixing:

- **The Python health checks are `async`.** With the database frozen, the requests held the 40 threads and `/health` waited for one: Kubernetes would have
  restarted pods that were fine. Go never had it.
- **The end of a move of database on Kubernetes.** A step that ran out of time made the next one start the API on the old database, in silence, and the last one
  deleted the volume in use. Now the copy says where it went (`copies-to`, on the Job), and while the API is stopped the chart starts it only there. A copy that
  failed no longer blocks the upgrades that follow. Tried on kind, in both directions, and in CI against a server that pretends to be the cluster.
- **`switch_database.sh` runs once at a time.** A second terminal could end with the database in use stopped, and the advice to delete it.
- **Compose takes `LOG_LEVEL` and `BREACHED_PASSWORD_CHECK` from `.env`**, where 3.x ignored both. It is the one thing that a 3.x `.env` may change.
- **`options` in a PostgreSQL URL, and `PGOPTIONS`,** are ignored by both APIs, as 3.x did, and now the log says so.
- **The lifetimes of the tokens have a maximum**, a hundred years, so that a wrong number stops the startup and not every login.

Phase 6 wrote the README and `docs/upgrading` from these commits, and they match the code. Left out there, on purpose or not: `MAX_LOGIN_ATTEMPTS` has a maximum
too (2,147,483,647), and `PGOPTIONS` is ignored as `options` is. The memory right after the start, for who needs it: 98 MB in Python and 3 in Go, in the images as Kubernetes runs them.
The 140 MB of 4a were with the hot reload of Compose.

For the release: the new step of `build-and-push` that compares the tag, the one that runs the hooks and `retention-days` never ran on GitHub. The first two were
run here.

## Release

Version bump in the four places, notes for 4.0.0 in three languages with the upgrade guide from 3.x,
and the checklist in CLAUDE.md over every combination. Then a person tries it by hand, on throwaway
data: the MCP write tools in a real host (Claude Code or Claude Desktop), one change declined and one
accepted, and an invite from creation to the first login. Add this step to the checklist in CLAUDE.md. The two `ponytail-*` skills were updated in 5a: read them
once more, with the non-goals in CLAUDE.md. Delete this file. The maintainer tags.

Before the tag, one last read of every text, in a session of its own that did not write them: the README,
the site, the architecture document, the ADRs, the guides, the release notes, CONTRIBUTING, SECURITY and
the session prompt, in the three languages.

- **As a newcomer:** is it clear in one minute what this is, whom it is for and how to run it? Nothing may
  need this plan or the conversations behind it to make sense.
- **As a fact checker:** every number, version, command, link and claim against the code as it is that day. The
  same thing is said the same way everywhere, and nothing still describes 3.x.
- **As an editor, for context:** the maintainer likes the tone and the jokes as they are. The question is whether
  each one is in the right place: next to what it explains, after the reader knows what it refers to (XGH,
  the 26 users, the two kitchens), and told once. Move it before thinking of cutting it. In a reference, a
  security note or an upgrade step, the instruction comes first.
- **In each language** on its own, not against the English one: does it sound like someone wrote it there?
- The maintainer reads the result last. Their OK on the texts is part of the OK for the tag.

Before the tag, the project's front window has to show what 4.0 is. 5b leaves it ready, and here it is applied and looked at:

- **Description and topics** in `infra/github/terraform.tfvars`: Go, MySQL, the choice of API and
  database, the MCP server. GitHub takes 20 topics at most and all 20 are in use, so `go`, `golang`, `mysql` and
  `openapi` need four others to leave. The maintainer applies it.
- **The logo** (`assets/logo.svg` and `.png`): its text and its badges describe 3.x, Python only. Same
  duck, new badges. Not the XOK badge, which is the joke's own.
- **The social preview** of the repository, if it uses the logo: GitHub takes it only in the settings page, by
  hand.
- The description in `pyproject.toml`, in `main.py` and in the chart, which say the same thing in
  other words. The one in `main.py` is in the contract: export it again.

**The order of the maintainer's steps, right before and after the tag:**

1. The release PR is merged and `main` is green: from here on, nothing else goes in.
2. In `infra/github`, `terraform plan` says that there is nothing to change. The maintainer already applied it on 2026-12-16, right after 5b was merged, and took `main` out of
   the `github-pages` environment: the description, the topics, the homepage, the ruleset that nobody bypasses and the `v*` tag were read back from GitHub. Until the
   tag, the link to the site is a 404 and the description speaks of a version that is not out yet.
3. The social preview is already uploaded (2026-12-16). Look at it once more in Settings, General.
4. Create the tag. The CI publishes the images, then the chart, then the site.
5. Open the site from the link in the repository's description, in the three languages, and share the link somewhere to see the preview.

If `site-release` fails, run only that job again: the images and the chart are already out.
