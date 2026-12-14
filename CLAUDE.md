# CLAUDE.md

Rules for AI assistants (and humans) working on **Dummy User Manager**: a small user management
API built with Python 3.13, uv, FastAPI and DuckDB, meant as a clean portfolio/demo backend.
Keep it intentionally small: favor clarity over overengineering.

For the user-facing overview, endpoints and deployment steps, see [README.md](README.md). For
the contribution workflow, see [CONTRIBUTING.md](CONTRIBUTING.md). To start a session with an AI
assistant, paste [docs/SESSION_PROMPT.md](docs/SESSION_PROMPT.md).

## Commands

```bash
uv sync                          # install everything, dev tools included
uv run serve                     # API on http://localhost:8000, Swagger UI at /docs
uv run seed                      # create the 26 dummy users (skips existing ones)
uv run create-admin              # create an admin (ADMIN_* env vars, or asks)
uv run clean                     # remove caches, logs and DuckDB WAL files
uv run --extra mcp mcp-server    # read-only MCP server over stdio (an MCP host starts it)

uv run pre-commit run --all-files   # codespell, ruff check, ruff format, pyright, file hygiene
uv run pytest                       # tests (in-memory DuckDB, no file I/O)
uv run pytest qa                    # QA: Playwright against a live API, report in qa/output/
scripts/k8s_netpol_check.sh         # NetworkPolicy check on a throwaway kind cluster (infra/local)

# Docs grammar and spelling, en and pt-BR (needs Java 17+; downloads LanguageTool once)
scripts/languagetool.sh --background && uv run python scripts/check_text.py
```

CI (`.github/workflows/ci.yml`) runs on every push and pull request, with a read-only token by
default and every action pinned to a full commit SHA (the version in a trailing comment;
Dependabot updates both): ruff check, ruff format --check, codespell, pyright, `terraform fmt -check` and `terraform validate`
on `infra/` once (`lint`, no apply and no credentials), the
LanguageTool check (`text`), and pytest (`test`) on a Python matrix that a `python-versions` job
reads from the files: the floor in `requires-python` and the minor in `docker/Dockerfile`'s
`FROM python:X.Y-slim` (one entry when they match), set through `UV_PYTHON`. So a Dependabot bump
of the image is tested on the new Python with no edit to the workflow. It builds and pushes the
image to GHCR only on a push to `main` (`latest` and the commit SHA) and on a push of a `v*` tag
(the version, e.g. `2.0.0`, the commit SHA and, unless it is a pre-release, `latest` as well); other
branches and pull requests never publish.

## Architecture

```text
HTTP request → api/routes → services → repositories → db (DuckDB)
```

Each layer talks only to its direct neighbor:

- **`api/dependencies.py`**: the FastAPI dependencies. `get_db()` opens a connection per request
  and closes it after the response; `UserServiceDep` and `AuthServiceDep` wire the services to
  it; `CurrentUser` resolves the bearer token (401, or 403 for a blocked or inactive user) and
  `AdminUser` also requires the admin role (403).
- **`api/middleware.py`**: `SecurityHeadersMiddleware`, a pure ASGI middleware that adds
  `X-Content-Type-Options`, `X-Frame-Options` and `Referrer-Policy` to every response, a
  `Content-Security-Policy: default-src 'none'` to non-HTML responses (Swagger UI and ReDoc load
  their assets from a CDN, so HTML gets none), and `Cache-Control: no-store` under `/auth/` and
  `/users`. HSTS, rate limiting and the body size limit belong at the ingress, not in the app.
- **`api/routes/`** (`users.py`, `auth.py`): HTTP only. Declare the route, require `CurrentUser`
  or `AdminUser`, inject the service, call one service method, and map domain exceptions to
  `HTTPException` with the right status code. No business logic, no SQL. `/users/me` routes are
  declared before `/users/{user_id}`.
- **`services/`**: business rules.
  - `UserService`: password hashing (bcrypt), the breached password check, login and lockout,
    roles, the last admin protection, refresh token revocation when a user changes password, is
    inactivated or deleted, and conversion of repository dicts into response schemas through the
    module-level `_to_response()` helper.
  - `TokenService`: signs and checks the JWT access tokens (HS256) and issues, rotates and
    revokes refresh tokens. Its clock is injectable, so tests move time instead of waiting.
  - `AuthService`: login, refresh, logout, and `authenticate()`, which reads the user again on
    every request.
- **`clients/`** (`PwnedPasswordsClient`): the API's one outbound call. It SHA-1s a password, sends
  only the first 5 hex characters to the HIBP range API (`Add-Padding: true`, a User-Agent with
  no personal data, a 3-second timeout, httpx2), matches the suffix locally (a padded entry has a
  count of 0) and raises `BreachCheckUnavailableError` on a network error, timeout or non-200.
  Its transport is injectable, so tests pass a mocked one. `api/dependencies.py` builds one shared
  instance (`get_pwned_passwords_client()`) and hands it, with `get_breach_check_mode()`, to
  `UserService`; the lifespan closes it on shutdown. No business rule lives there.
- **`repositories/`** (`UserRepository`, `RefreshTokenRepository`): raw parameterized SQL
  against DuckDB; rows come back
  as plain `dict[str, Any]` built from `cursor.description`. No HTTP, no hashing. Never build
  SQL from user input: values always go through `?` parameters (column names in `update()` come
  from the service, never from the request).
- **`db/`** (`connection.py`): `get_connection()` opens a new connection (one per request,
  intentional, no pool) and `init_db()` runs `create_schema()` on startup: both tables, plus the
  `role` column on a v1 database. `DB_PATH` comes from the environment.
- **`schemas/`**: Pydantic v2 request/response models and their validators.
- **`core/exceptions.py`**: domain exceptions.
- **`core/config.py`**: `load_auth_settings()` (the JWT key and token lifetimes, checked on
  startup), `load_breach_check_mode()` (`BreachCheckMode`, from `BREACHED_PASSWORD_CHECK`, checked
  on startup) and `admin_from_env()` (the optional first admin).
- **`utils/setup_logger.py`**: loguru setup (stdout plus a rotating file in `LOGS_PATH`).
- **`_scripts/`**: the `serve`, `seed`, `create-admin`, `clean` and `mcp-server` entry points from
  `[project.scripts]`.
- **`mcp_server/`**: the optional, read-only MCP server (stdio), outside the request path above.
  It is an HTTP client of the REST API (`ApiClient`, httpx2), never a layer of it: it must not
  import `api`, `services`, `repositories` or `db`, nor open DuckDB (another process cannot,
  while the API holds the file). `config.py` reads `DUM_API_*`, `api_client.py` signs in, keeps
  the tokens in memory, refreshes once on a 401 and never retries a refused sign-in, and
  `server.py` registers the tools (`whoami`, `list_users`, `get_user`, `user_counts`), all with
  read-only annotations, validated arguments and outputs built from `UserResponse` and
  `UserListResponse`, so no password, hash or token can reach the model. An API error becomes a
  `ToolError` with the API's public `detail` only (a generic message for 5xx and network
  errors). No write tools: the credential is a full admin, so the server is what stays
  read-only. The `mcp` SDK is the optional extra `mcp` (also pulled into the dev group), so
  `uv sync --no-dev` in the image never installs it. Logs go to stderr: stdout is the protocol.

### Exceptions

- Domain errors are plain `Exception` subclasses in `core/exceptions.py`, one per situation
  (`UserNotFoundError`, `EmailAlreadyExistsError`, `InvalidCredentialsError`,
  `UserBlockedError`, `UserInactiveError`, `UserEmailNotFoundError`, `InvalidTokenError`,
  `IncorrectPasswordError`, `LastAdminError`, `BreachedPasswordError`,
  `BreachCheckUnavailableError`, `ConfigurationError`). Each takes the identifying value
  (`user_id`, `email` or, for `InvalidTokenError` and `BreachCheckUnavailableError`, a `reason`
  for the log), keeps it as an attribute and builds its own message.
- `BreachCheckUnavailableError` never reaches HTTP: `UserService` catches it, logs a warning and
  lets the password through (fail-open). Its `reason` is the exception class or the status code,
  never the exception's message, which may carry the URL and so the prefix.
- Repositories and services raise them; only routes translate them, with
  `raise HTTPException(status_code=..., detail=str(exception)) from exception`.
- Status codes: 400 wrong current password, 401 invalid credentials or token (with
  `WWW-Authenticate: Bearer`), 403 blocked, inactive (at login, only after the right password) or
  not an admin, 404 not found, 409
  duplicated email or last admin, 422 invalid payload (Pydantic) or a breached password
  (`BreachedPasswordError`).
- `InvalidTokenError` always has the same message ("Invalid or expired token."); the reason goes
  only to the log.
- `UserEmailNotFoundError` never reaches HTTP: login turns it into `InvalidCredentialsError` so
  the API does not reveal which emails exist.
- `UserBlockedError` and `UserInactiveError` keep the `user_id` for the log, but their messages
  ("User is blocked.", "User is inactive.") leave it out, so a login 403 does not reveal it.

### Logging

- Use loguru's `logger` with `{}` placeholders, never f-strings: `logger.info("User created —
  id='{}', email='{}'.", user_id, email)`.
- Levels: `debug` for reads (list, get), `info` for successful writes and logins, `warning` for
  expected client errors logged in routes (not found, duplicate email, failed login) and for a
  lockout.
- Never log passwords, hashes, tokens, or the SHA-1 prefix sent to Pwned Passwords. Identify users by `id`; log the email only where it is the
  subject of the error (duplicate email, failed login).
- A value that did not pass validation (the login `username`) is logged through `repr()` and
  truncated, so a line break in it cannot forge a log line.
- `setup_logger()` is called once, in the app lifespan, with `LOG_LEVEL` (`DEBUG`, `INFO` or
  `WARNING`).

## Data Model

Two tables. `users`:

| Column | Type | Notes |
|---|---|---|
| `id` | VARCHAR PRIMARY KEY | UUID4 |
| `name` | VARCHAR NOT NULL | |
| `email` | VARCHAR NOT NULL UNIQUE | lowercase |
| `password` | VARCHAR NOT NULL | bcrypt hash |
| `role` | VARCHAR NOT NULL DEFAULT 'user' | `admin` or `user` |
| `is_active` | BOOLEAN NOT NULL DEFAULT TRUE | |
| `is_blocked` | BOOLEAN NOT NULL DEFAULT FALSE | |
| `failed_login_attempts` | INTEGER NOT NULL DEFAULT 0 | |
| `created_at` | TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP | |
| `updated_at` | TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP | |

`refresh_tokens`:

| Column | Type | Notes |
|---|---|---|
| `token_hash` | VARCHAR PRIMARY KEY | SHA-256 hex of the token; the token itself is never stored |
| `user_id` | VARCHAR NOT NULL | no foreign key (see below) |
| `expires_at` | TIMESTAMP NOT NULL | naive UTC |
| `revoked_at` | TIMESTAMP | `NULL` while the token is usable |
| `created_at` | TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP | |

DuckDB cannot cascade deletes nor add a column with a constraint, so: there is no foreign key
(`UserService.delete_user()` deletes the tokens first), and a v1 database gets `role` through
`ADD COLUMN IF NOT EXISTS ... DEFAULT 'user'` without `NOT NULL`.

The DuckDB file (`data/users.duckdb`) is **not** committed: `*.duckdb` is ignored by git and only
`data/.gitkeep` is tracked. The app creates the tables on startup, and `uv run seed` recreates the
26 dummy users from scratch (it skips the ones that already exist).

## Endpoints

Public:

- `GET /health`: health check
- `POST /auth/token`: OAuth2 password form (`username` is the email); returns an access and a
  refresh token
- `POST /auth/refresh`: exchange a refresh token for a new pair (rotation)
- `POST /auth/logout`: revoke a refresh token; always 204

Any authenticated user:

- `GET /users/me`, `PUT /users/me` (name and email only), `PUT /users/me/password` (needs the
  current password)

Admin only:

- `GET /users`: list users (pagination with `limit`/`offset`, filters on `name`, `email`,
  `is_active`)
- `GET /users/{user_id}`: get a user by id
- `POST /users`: create a user, with a role (there is no public sign-up)
- `PUT /users/{user_id}`: update a user (partial: only the fields sent), role and password
  included
- `PATCH /users/{user_id}/inactivate`: set `is_active` to `false`
- `PATCH /users/{user_id}/reactivate`: set `is_active` to `true`, clear `is_blocked`, reset the
  counter
- `PATCH /users/{user_id}/unblock`: same behavior as reactivate
- `DELETE /users/{user_id}`: delete a user

## Business Rules

- `email` must be unique and is normalized to lowercase on input.
- `name` must contain at least first and last name, letters only (accents supported).
- `password` must be 8-32 characters, at most 72 bytes in UTF-8 (the bcrypt limit; an accented
  letter takes 2 bytes, an emoji 4), with at least one uppercase letter, one lowercase letter,
  one digit and one special character. It is stored as a bcrypt hash and never returned. A login
  or current password over 72 bytes is a wrong password (counted toward the lockout), not an
  error.
- `is_active` defaults to `true`, `is_blocked` to `false`.
- `created_at` and `updated_at` are managed by the database (`DEFAULT CURRENT_TIMESTAMP`).
- Deleting a user removes the record. Inactivating only sets `is_active` to `false`.
- Reactivating or unblocking sets `is_active` to `true`, `is_blocked` to `false` and
  `failed_login_attempts` to `0`. They are semantically distinct but share the same recovery
  state: `unblock` delegates to `reactivate` internally by design.
- Login checks the password first. An unknown email or a wrong password raises
  `InvalidCredentialsError` (401), for a blocked or inactive user too: no email enumeration, and
  only someone who knows the password learns the account's state. An unknown email is still
  checked against a dummy bcrypt hash, so every 401 takes as long as a wrong password.
- After `MAX_LOGIN_ATTEMPTS` (default 5, env var) consecutive wrong passwords, the user is
  blocked; the attempt that blocks still gets 401. A wrong password on a user that is already
  blocked or inactive changes nothing (no count, no state). A successful login resets the counter.
- With the right password, a blocked user gets `UserBlockedError` (403) and an inactive user
  `UserInactiveError` (403). `is_blocked` is checked before `is_active`, so a user that is both
  gets `UserBlockedError`. This precedence is intentional.
- Roles: `admin` manages every user; `user` only reads and edits their own profile and changes
  their own password. `role` defaults to `user`, and `uv run seed` only creates users.
- The last active admin cannot be inactivated, deleted or demoted (`LastAdminError`, 409).
- The first admin comes from `uv run create-admin` or from `ADMIN_NAME`, `ADMIN_EMAIL` and
  `ADMIN_PASSWORD` on startup (only when no admin exists). Never a password in the code.
- Access tokens are JWT (HS256) with `sub`, `role`, `type="access"`, `jti`, `iat` and `exp`,
  valid for `ACCESS_TOKEN_EXPIRE_MINUTES` (default 15). The user is read again on every request,
  so blocking, inactivating or deleting a user cuts access at once.
- Refresh tokens are random (`secrets.token_urlsafe`), stored as SHA-256 hashes, valid for
  `REFRESH_TOKEN_EXPIRE_DAYS` (default 7), and work once: refresh revokes the old one and issues
  a new pair. Reusing a revoked refresh token revokes every refresh token of that user.
- Changing a password (own or by an admin), inactivating and deleting a user revoke their
  refresh tokens.
- Breached passwords: every new password (admin create, admin update with a password, own
  password change, `create-admin` and the first admin from the environment) is checked against
  HIBP Pwned Passwords with k-anonymity. `BREACHED_PASSWORD_CHECK`: `enforce` (default) refuses a
  breached password with `BreachedPasswordError` (422), `warn` logs a warning and accepts it, `off`
  sends nothing. On a network error, timeout or non-200 the password is accepted with a warning
  (fail-open). Own password change checks the current password first, so a wrong one sends
  nothing. Login never checks. `uv run seed` writes through the repository and never checks; the
  QA server runs with `off`. `UserService` defaults to no check (`pwned=None`, `OFF`), so only
  callers wired to the setting reach the network.

## Configuration

All configuration comes from environment variables: `DB_PATH`, `LOGS_PATH`, `LOG_LEVEL`,
`HOST`, `PORT`, `RELOAD`, `MAX_LOGIN_ATTEMPTS`, `ACCESS_TOKEN_EXPIRE_MINUTES`,
`REFRESH_TOKEN_EXPIRE_DAYS`, `BREACHED_PASSWORD_CHECK` (defaults in the README), and the secrets `JWT_SECRET_KEY`
(required, at least 32 characters; the app does not start without it) and the optional
`ADMIN_NAME`, `ADMIN_EMAIL`, `ADMIN_PASSWORD`.

- Locally, `uv run serve` reads a `.env` file when there is one; `.env.example` lists every
  variable. `.env` is never committed.
- Docker Compose sets the plain settings in `docker/docker-compose.yml` and reads the secrets
  from `../.env`.
- Kubernetes: plain settings in `k8s/configmap.yaml`, secrets in the `dummy-user-manager-secrets`
  Secret (`k8s/secret.example.yaml` is the template; `k8s/secret.yaml` is ignored by git).
- `HOST` defaults to `127.0.0.1`, so `uv run serve` is reachable only from the machine; the
  Docker image (`ENV HOST=0.0.0.0`), the compose file and the configmap set `0.0.0.0`.
- When you add a variable, update the README (both languages), `.env.example`, the compose file
  and the configmap (or the secret example, for a secret).
- The MCP server reads its own variables, `DUM_API_URL` (default `http://127.0.0.1:8000`; plain
  `http` only to a loopback host), `DUM_API_EMAIL` and `DUM_API_PASSWORD`, from the environment
  its MCP host passes, not from `.env`. It is not deployed, so they stay out of the compose file
  and the configmap; `.env.example` lists them commented out, and the README's MCP section
  documents them.

## Docker and Kubernetes

- Build context is always the project root:
  `docker build -f docker/Dockerfile -t ghcr.io/nielsencampos/dummy-user-manager:latest .`
- `docker/Dockerfile`: `python:X.Y-slim@sha256:...` and the uv image, both pinned by tag and
  digest (Dependabot bumps both; the uv image is a `FROM ... AS uv` stage so Dependabot sees it,
  and CI reads the Python minor from the `FROM python:X.Y-slim` line, so keep that shape),
  `uv sync --frozen --no-dev`, non-root `appuser` with UID/GID 1000, and `CMD ["serve"]` from
  `/app/.venv/bin` (no `uv run` at runtime, so a read-only root works).
- `docker/docker-compose.yml`: dev setup with hot reload, healthcheck, resource limits (CPU 0.5,
  memory 256M) and bind mounts for `src/`, `data/` and `logs/` only. It runs the image's `serve`
  from its own `.venv`; never mount the whole repo or use `uv run` there: uv would sync the dev
  dependencies into the mounted `.venv` and exceed the memory limit. A dependency change needs
  `up --build`.
- `k8s/`: namespace (enforces Pod Security `restricted`), configmap, two PersistentVolumeClaims
  (`pvc.yaml`: data and logs, 1Gi each, default StorageClass, `ReadWriteOnce`), deployment
  (`strategy: Recreate`, limits 100m/500m CPU and 128Mi/256Mi memory, health probes), a ClusterIP
  service on port 80 → 8000 and a NetworkPolicy (ingress only on 8000; egress only for the
  breached password check: DNS to kube-dns pods in `kube-system`, and TCP 443 to `0.0.0.0/0`
  except the private ranges and `169.254.0.0/16`). A vanilla NetworkPolicy cannot filter by FQDN;
  the file has a commented Cilium example for pinning egress to `api.pwnedpasswords.com`. A new
  outbound call needs its own egress rule. No
  `hostPath`: Pod Security `baseline` and `restricted` refuse it, and on a Linux node it creates
  root-owned directories the app cannot write to.
- `infra/` is the Terraform (HashiCorp, not OpenTofu), one directory per environment; a later
  `infra/github/` will manage the repository settings. `infra/local/` is a throwaway kind cluster
  in two stacks: `cluster/` (the kind CLI through `terraform_data`, plus `kind load docker-image`;
  kindnet enforces NetworkPolicy) and `app/`, which applies every `k8s/*.yaml` through
  `kubernetes_manifest` and `yamldecode`, so `k8s/` stays the single source of truth. It changes
  only the image (the local one, `imagePullPolicy: Never`) and the secret (built from
  `secret.example.yaml` with a generated test `JWT_SECRET_KEY` and test admin; `secret.yaml` is
  never read), and refuses to plan when a `${...}` placeholder is left in a manifest. Providers
  are pinned and `.terraform.lock.hcl` is committed; state, `.terraform/` and the kubeconfig are
  ignored. A new manifest in `k8s/` is picked up by itself; a new outbound call or port needs the
  NetworkPolicy and `scripts/k8s_netpol_check.sh` updated together.
- `scripts/k8s_netpol_check.sh` builds the image, applies `infra/local/` in its own Terraform
  workspace, checks ingress, egress and the breached password flow end to end, then deletes the
  NetworkPolicy as a negative control; a trap always deletes the cluster, the workspace and the
  image. It needs the internet, so CI runs it only on demand (`.github/workflows/netpol.yml`,
  `workflow_dispatch`, tools pinned by version and checksum).
- The deployment follows the Pod Security "restricted" profile: UID/GID 1000 (the image's
  `appuser`), `allowPrivilegeEscalation: false`, `capabilities.drop: [ALL]`, `seccompProfile:
  RuntimeDefault`, `readOnlyRootFilesystem: true` with the two claims and an `emptyDir` on `/tmp`
  as the only writable paths, `automountServiceAccountToken: false`, and
  `command: ["/app/.venv/bin/serve"]`. A new path the app writes to needs a volume.
  The deployment pins the image to the release version CI publishes (`:2.0.0`, not `latest`);
  each release bumps that tag in `k8s/deployment.yaml` and in the README (both languages).
- The deployment stays at `replicas: 1`: DuckDB is a single-file embedded database and does not
  support concurrent writes from several pods.

## Tests

- `tests/conftest.py` provides `db` (in-memory DuckDB with both tables), the repositories and
  services, a movable `clock` for the token service, `admin` and `user` fixtures, and `client`:
  a `TestClient` whose `get_db` and `get_auth_settings` are overridden to use the same in-memory
  connection and a test key, and whose breached password check is enforced through `pwned`, a
  `PwnedPasswordsClient` on a `MockTransport` to `pwned_range` (a fake range API that records
  requests, pads its answers and can fail on demand; `BREACHED_PASSWORD` is its breached
  password). The lifespan does not run in tests. Tests never touch `data/` or the network.
- `test_schemas.py` covers validators, `test_repository.py` the SQL layer, `test_service.py` the
  business rules (lockout, precedence, recovery), `test_service_roles.py` roles, the last admin
  and token revocation, `test_tokens.py` the token and auth services, `test_api.py` the HTTP
  layer: login, refresh, logout, bad tokens, and every route for each role,
  `test_middleware.py` the security headers, `test_breached_passwords.py` the Pwned Passwords
  client, the check's modes and the 422 on each route that sets a password, and
  `test_mcp_server.py` the MCP server through the SDK's in-process client, its HTTP calls sent to
  the app with an ASGI transport (no network).
- Any change to schemas, a service, a repository or a route's access comes with a test that
  fails without it.
- `pytest` runs with `-W error`: a new warning fails the suite.
- `qa/` is the release QA, outside `testpaths` and outside CI. `qa/conftest.py` starts the API
  in a subprocess (throwaway database, random `JWT_SECRET_KEY` and admin password), and the
  tests walk the flows in file order, each section building on the previous one, through
  Playwright's request context and, for Swagger UI's Authorize flow, a headless browser (its
  own Chromium, or the installed Google Chrome). Every check goes through `report.check()`, which
  records it and then asserts; the run writes an HTML report and a PNG
  (`--qa-report docs/qa-vX.Y.Z.png` for a release). A change to an endpoint, its access or a
  flow updates the QA suite too.

## Coding Conventions

- `from __future__ import annotations` at the top of every Python file.
- `Final` for module-level constants.
- `X | None` instead of `Optional[X]`.
- Explicit type annotations on all local variables.
- Multi-line docstrings on all modules, classes, methods and functions. Arg format:
  `arg_name (type): description`. No `Returns: None`: omit `Returns` for void functions.
- Blank line before `return` when there is logic above it.
- `description=` on every Pydantic `Field()`.
- `__all__` in every `__init__.py`, mirroring its exports.
- Import through the package `__init__.py` when the symbol is exported there (e.g.
  `from dummy_user_manager.db import get_connection`, not
  `from dummy_user_manager.db.connection import get_connection`).
- Line length 100 (Ruff).

## Language and Docs

- Code, identifiers, comments, docstrings, commits, branch names, PR and issue titles and
  descriptions are in **English**.
- The docs are **bilingual**, English and Brazilian Portuguese, side by side: `README.md` and
  `README.pt-BR.md`, and the same for `CONTRIBUTING`, `CODE_OF_CONDUCT`, `SECURITY` and
  `docs/SESSION_PROMPT`. Each file links to the other language at the top.
- **Every change to a bilingual doc updates both versions in the same PR.** The pt-BR text is
  written for Brazilian readers, not machine-translated: natural phrasing, the dev jargon
  Brazilians use in English (commit, branch, deploy, endpoint), and the same structure as the
  English file (headings, tables, code blocks).
- This file (`CLAUDE.md`) is English only.
- After changing any doc, run the LanguageTool check. When it flags something that is not a
  real error (a product name, accepted jargon), allow it in `scripts/text_check.toml` with a
  comment; never allow a real error.
- codespell checks English text and code; `*.pt-BR.*` files are skipped there and checked by
  LanguageTool instead.

## Reviews

Two project skills live in `.claude/skills/`: `ponytail-review` reviews a change and
`ponytail-audit` audits the whole repo. Both are tuned for this FastAPI and DuckDB service and
only report; they never change code.

## Workflow

- One branch and one PR per piece of work, from an up-to-date `main`.
- Commit, push, open a PR, merge, tag or release only when the maintainer asks.
- If something contradicts the code or is ambiguous, ask instead of guessing.
- Release checklist: `uv run pre-commit run --all-files`, `uv run pytest`, the Playwright QA
  (`uv run pytest qa --qa-report docs/qa-vX.Y.Z.png`) and the network check
  (`scripts/k8s_netpol_check.sh`, or the **Network policy check** workflow), all passing; then
  bump the version (next item) and the image tag (see Docker and Kubernetes).
- Versions follow SemVer and live in two places: `pyproject.toml` and the `version=` of the
  FastAPI app in `main.py`. Run `uv lock` after changing the first.

## Non-Goals

- frontend
- complex domain modeling: two tables, `users` and `refresh_tokens`, are enough
- microservices
- connection pooling or a singleton DB connection: per-request connections are intentional
- public sign-up: only an admin creates users
- a foreign key from `refresh_tokens` to `users`: DuckDB cannot cascade, so the service deletes
  the tokens
- an access token denylist: logout revokes the refresh token, and access tokens are short-lived
- a manual block endpoint (`POST /users/{id}/block`): blocking only happens through login
  lockout; `/unblock` is the recovery path
- `_to_response()` as a class or schema method: it is a module-level helper by design
