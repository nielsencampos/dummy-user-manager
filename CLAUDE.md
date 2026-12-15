# CLAUDE.md

Rules for AI assistants (and humans) working on **Dummy User Manager**: a small user management
API built with Python 3.13, uv, FastAPI and PostgreSQL 19, meant as a clean portfolio/demo backend.
Keep it intentionally small: favor clarity over overengineering.

For the user-facing overview, endpoints and deployment steps, see [README.md](README.md). For
the contribution workflow, see [CONTRIBUTING.md](CONTRIBUTING.md). To start a session with an AI
assistant, paste [docs/SESSION_PROMPT.md](docs/SESSION_PROMPT.md).

## Commands

```bash
uv sync                          # install everything, dev tools included
docker compose --env-file .env -f docker/docker-compose.yml up -d postgres   # local PostgreSQL
uv run --env-file .env migrate   # alembic upgrade head (the API never creates the schema)
uv run serve                     # API on http://localhost:8000, Swagger UI at /docs (reads .env)
uv run --env-file .env seed      # create the 26 dummy users (skips existing ones)
uv run --env-file .env create-admin   # create an admin (ADMIN_* env vars, or asks)
uv run clean                     # remove caches and logs
uv run --extra mcp mcp-server    # read-only MCP server over stdio (an MCP host starts it)
uv run --env-file .env --extra duckdb migrate-from-duckdb data/users.duckdb   # 2.x upgrade, once
uv run alembic revision -m "..." # a new migration (needs DATABASE_URL; see alembic.ini)

uv run pre-commit run --all-files   # codespell, ruff check, ruff format, pyright, file hygiene
uv run pytest                       # tests (PostgreSQL via testcontainers; Docker must run)
uv run pytest --cov                 # the same, with branch coverage per file (fails under 95%)
uv run pytest qa                    # QA: Playwright against a live API, report in qa/output/
scripts/k8s_netpol_check.sh         # NetworkPolicy check on a throwaway kind cluster (infra/local)

# Docs grammar and spelling, en and pt-BR (needs Java 17+; downloads LanguageTool once)
scripts/languagetool.sh --background && uv run python scripts/check_text.py
```

CI (`.github/workflows/ci.yml`) runs on every push and pull request, on `ubuntu-24.04`, with a
read-only token by default and every action pinned to a full commit SHA (the version in a trailing
comment; Dependabot updates both): ruff check, ruff format --check, codespell, pyright,
`terraform fmt -check` and `terraform validate` on `infra/` once (`lint`, no apply and no
credentials), the LanguageTool check (`text`), and pytest with branch coverage (`test`, `pytest --cov`, failing under the
`fail_under` of `[tool.coverage.report]`) on a Python matrix that a
`python-versions` job reads from the files: the floor in `requires-python` and the minor in
`docker/Dockerfile`'s `FROM python:X.Y-slim` (one entry when they match), set through
`UV_PYTHON`. So a Dependabot bump of the image is tested on the new Python with no edit to the
workflow. `test` has a `services: postgres` container (the pinned image) and sets
`TEST_DATABASE_URL` to it. It builds and pushes the image to GHCR only on a push to `main` (the
commit SHA) and on a push of a `v*` tag (the version, e.g. `3.0.0`, and the commit SHA); never a
`latest` tag (`flavor: latest=false`). Other branches and pull requests never publish.

**Never `latest`, anywhere** (maintainer rule): images pinned by tag and digest, runners by
version (`ubuntu-24.04`), tools and actions by exact version or SHA, and the project's own image
deployed by version. The PostgreSQL image (`postgres:19.0-alpine3.25@sha256:...`) is pinned in
`docker/docker-compose.yml`, `k8s/postgres.yaml`, `ci.yml`, `tests/conftest.py` and
`qa/conftest.py`; `tests/test_pins.py` fails until all five match (Dependabot bumps only the first
two).

## Architecture

```text
HTTP request → api/routes → services → repositories → db (PostgreSQL, through a pool)
```

Each layer talks only to its direct neighbor:

- **`api/dependencies.py`**: the FastAPI dependencies. `get_db()` borrows a connection from the
  pool in `app.state.pool` for the request and gives it back after the response; `UserServiceDep` and `AuthServiceDep` wire the services to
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
    revokes refresh tokens. `rotate_refresh_token()` consumes the old token and stores the next
    one in one transaction (see Concurrency). Its clock is injectable (aware UTC), so tests move
    time instead of waiting.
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
  through psycopg 3; rows come back as plain `dict[str, Any]` (`dict_row`), ids as text
  (`id::text`). No HTTP, no hashing, no ORM. Never build SQL from user input: values always go
  through `%s` parameters, and the column names `update()` sets are checked against
  `UPDATABLE_COLUMNS` and quoted with `sql.Identifier`. A `UniqueViolation` on the email becomes
  `EmailAlreadyExistsError` (the unique index is the check, inside a savepoint); a user id that is
  not a UUID is "not found", never sent to PostgreSQL. Each repository has `transaction()` for the
  writes that must be atomic.
- **`db/`**: `connection.py` has `open_pool()` (a `psycopg_pool.ConnectionPool`, 1 to 10
  connections, autocommit, `TimeZone=UTC`, checked on checkout), `get_connection()` (one
  connection, for the CLI scripts) and `wait_for_database()`. `migrate.py` runs Alembic
  (`upgrade()`, `downgrade()`, `alembic_config()`, built in code: the URL goes through
  `config.attributes`, never the ini). `migrations/` holds `env.py` (SQLAlchemy engine on
  `postgresql+psycopg`, one transaction, under an advisory lock so concurrent runs take turns) and
  `versions/` (raw SQL DDL through `op.execute`). `DATABASE_URL` comes from the environment.
- **`schemas/`**: Pydantic v2 request/response models and their validators.
- **`core/exceptions.py`**: domain exceptions.
- **`core/config.py`**: `load_database_url()` (`DATABASE_URL`, `postgresql://` or `postgres://`,
  checked on startup and never logged), `load_auth_settings()` (the JWT key and token lifetimes,
  checked on startup), `load_breach_check_mode()` (`BreachCheckMode`, from `BREACHED_PASSWORD_CHECK`, checked
  on startup), `load_log_level()` (`LOG_LEVEL`, any case, normalized by `check_log_level()`) and
  `admin_from_env()` (the optional first admin).
- **`utils/setup_logger.py`**: loguru setup (stdout plus a rotating file in `LOGS_PATH`).
- **`_scripts/`**: the `serve`, `migrate`, `seed`, `create-admin`, `clean`, `mcp-server` and
  `migrate-from-duckdb` entry points from `[project.scripts]`. `migrate` waits up to 60s for the
  database, then runs `alembic upgrade head`; `seed` and `create-admin` need the schema and say so.
  A missing `DATABASE_URL`, a database that does not answer or any other expected error is one
  line on stderr (never the URL nor the driver's message) and exit code 1, not a traceback.
  `migrate-from-duckdb` (extra `duckdb`) copies a 2.x DuckDB file's users and refresh tokens into
  a migrated database: one transaction, `ON CONFLICT DO NOTHING` (idempotent), ids and hashes kept,
  naive DuckDB timestamps read as UTC, orphan tokens skipped, 1.x files (no `role`, no tokens)
  accepted.
- **`mcp_server/`**: the optional, read-only MCP server (stdio), outside the request path above.
  It is an HTTP client of the REST API (`ApiClient`, httpx2), never a layer of it: it must not
  import `api`, `services`, `repositories` or `db`, nor connect to the database. `config.py` reads `DUM_API_*`, `api_client.py` signs in, keeps
  the tokens in memory, refreshes once on a 401 and never retries a refused sign-in, and
  `server.py` registers the tools (`whoami`, `list_users`, `get_user`, `user_counts`), all with
  read-only annotations, validated arguments and outputs built from `UserResponse` and
  `UserListResponse`, so no password, hash or token can reach the model. An API error becomes a
  `ToolError` with the API's public `detail` only (a generic message for 5xx and network
  errors). No write tools: the credential is a full admin, so the server is what stays
  read-only. The `mcp` SDK is the optional extra `mcp` (also pulled into the dev group), so
  `uv sync --no-dev` in the image never installs it. Logs go to stderr: stdout is the protocol.

### Concurrency

The API runs several replicas against one PostgreSQL, so every race is closed in the database:

- **Email uniqueness:** the unique index on `lower(email)`, not a check before the insert.
- **Failed logins:** `increment_failed_attempts()` is one `UPDATE ... RETURNING`.
- **Refresh rotation:** `RefreshTokenRepository.consume()` locks the owner's row in `users`
  (`FOR NO KEY UPDATE`), then revokes the token with a conditional `UPDATE ... RETURNING`.
  `TokenService.rotate_refresh_token()` runs it and stores the successor in one transaction, so the
  lock covers the whole rotation. `revoke_all_for_user()` takes the same lock, so a reuse (or a
  password change) that lands during a rotation waits for it and then revokes the successor too.
  When the user is refused (blocked, inactive, gone) the transaction still commits (the old token
  stays revoked) and the error is raised after it.
- **Last admin:** `UserService` removes, inactivates or demotes an admin inside
  `repository.transaction()`, after `lock_active_admins()` (`SELECT ... FOR UPDATE` in id order),
  so two removals at once serialize and the second sees one admin left.
- **Migrations:** `env.py` takes `pg_advisory_xact_lock` before running them.

Connections are autocommit: each statement commits on its own (a failed login counts even though
the request ends in 401). Anything that must be atomic opens `transaction()` explicitly; nested
calls become savepoints.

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
  `WARNING`, in any case; another value is a `ConfigurationError`). `serve` reads it the same way
  and hands it to uvicorn in lowercase.

## Data Model

The schema belongs to Alembic (`src/dummy_user_manager/db/migrations/versions/`); the API never
creates or changes it. Two tables. `users`:

| Column | Type | Notes |
|---|---|---|
| `id` | UUID PRIMARY KEY DEFAULT gen_random_uuid() | text outside the repository |
| `name` | TEXT NOT NULL | |
| `email` | TEXT NOT NULL | lowercase; unique index `users_email_key` on `lower(email)` |
| `password` | TEXT NOT NULL | bcrypt hash |
| `role` | TEXT NOT NULL DEFAULT 'user' | check: `admin` or `user` |
| `is_active` | BOOLEAN NOT NULL DEFAULT TRUE | |
| `is_blocked` | BOOLEAN NOT NULL DEFAULT FALSE | |
| `failed_login_attempts` | INTEGER NOT NULL DEFAULT 0 | check: `>= 0` |
| `created_at` | TIMESTAMPTZ NOT NULL DEFAULT now() | |
| `updated_at` | TIMESTAMPTZ NOT NULL DEFAULT now() | set by the repository on every update |

`refresh_tokens`:

| Column | Type | Notes |
|---|---|---|
| `token_hash` | TEXT PRIMARY KEY | SHA-256 hex of the token; the token itself is never stored |
| `user_id` | UUID NOT NULL REFERENCES users (id) ON DELETE CASCADE | indexed |
| `expires_at` | TIMESTAMPTZ NOT NULL | |
| `revoked_at` | TIMESTAMPTZ | `NULL` while the token is usable |
| `created_at` | TIMESTAMPTZ NOT NULL DEFAULT now() | |

Times are aware and come back in UTC (the pool sets `TimeZone=UTC`); the code uses aware UTC
datetimes too (`utc_now()`). Deleting a user deletes their tokens through the foreign key.

A schema change is a new Alembic revision (`uv run alembic revision -m "..."`, raw SQL in
`op.execute`, with a working `downgrade()`), never an edit of a released one. With a rolling update
the previous version still runs while the new pods migrate, so a revision must not break it: add
first, remove in a later release. `tests/test_migrations.py` round-trips every revision and checks
the schema the repositories expect.

`data/` only keeps `data/.gitkeep`, the default place of a 2.x DuckDB file for
`migrate-from-duckdb`; `*.duckdb` is ignored by git.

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
- `created_at` and `updated_at` are managed by the database (`DEFAULT now()`; the repository sets
  `updated_at = now()` on every update).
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

All configuration comes from environment variables: `LOGS_PATH`, `LOG_LEVEL`, `HOST`, `PORT`,
`RELOAD`, `MAX_LOGIN_ATTEMPTS`, `ACCESS_TOKEN_EXPIRE_MINUTES`, `REFRESH_TOKEN_EXPIRE_DAYS`,
`BREACHED_PASSWORD_CHECK` (defaults in the README), and the secrets `DATABASE_URL` and
`JWT_SECRET_KEY` (both required: the app does not start without them; the key has at least 32
characters) and the optional `ADMIN_NAME`, `ADMIN_EMAIL`, `ADMIN_PASSWORD`. The pool sizes are
constants in `db/connection.py`, not settings.

- Locally, `uv run serve` reads a `.env` file when there is one; the other scripts read it through
  `uv run --env-file .env`. `.env.example` lists every variable. `.env` is never committed.
- Docker Compose sets the plain settings in `docker/docker-compose.yml`, reads the secrets from
  `../.env`, and needs `--env-file .env` to put `POSTGRES_PASSWORD` into `DATABASE_URL`.
- Kubernetes: plain settings in `k8s/configmap.yaml`; `JWT_SECRET_KEY`, `DATABASE_URL` and
  `ADMIN_*` in the `dummy-user-manager-secrets` Secret, `POSTGRES_PASSWORD` in the
  `dummy-user-manager-postgres` Secret (`k8s/secret.example.yaml` is the template for both;
  `k8s/secret.yaml` is ignored by git). The PostgreSQL password goes into a URL unencoded, so it is
  letters and digits only.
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
  `docker build -f docker/Dockerfile -t dummy-user-manager:local .` (never tag a build `latest`)
- `docker/Dockerfile`: `python:X.Y-slim@sha256:...` and the uv image, both pinned by tag and
  digest (Dependabot bumps both; the uv image is a `FROM ... AS uv` stage so Dependabot sees it,
  and CI reads the Python minor from the `FROM python:X.Y-slim` line, so keep that shape),
  `uv sync --frozen --no-dev`, non-root `appuser` with UID/GID 1000, and `CMD ["serve"]` from
  `/app/.venv/bin` (no `uv run` at runtime, so a read-only root works).
- `docker/docker-compose.yml`: dev setup. `postgres` (the pinned image, a healthcheck, the
  `pgdata` named volume on `/var/lib/postgresql`, published on `127.0.0.1:5432` only), `migrate`
  (the app image running `migrate` once `postgres` is healthy) and `api` (hot reload, healthcheck,
  resource limits CPU 0.5 and memory 256M, bind mounts for `src/` and `logs/` only, started once
  `migrate` completed). The API runs the image's `serve` from its own `.venv`; never mount the
  whole repo or use `uv run` there: uv would sync the dev dependencies into the mounted `.venv` and
  exceed the memory limit. A dependency change needs `up --build`.
- `k8s/`: namespace (enforces Pod Security `restricted`), configmap, the API deployment
  (`replicas: 2`, `RollingUpdate` with `maxSurge: 1` and `maxUnavailable: 0`, a soft topology
  spread over nodes, a `migrate` init container on the same image, limits 100m/500m CPU and
  128Mi/256Mi memory, health probes, logs on an `emptyDir`), a ClusterIP service on port 80 → 8000,
  the API's NetworkPolicy (ingress only on 8000; egress to the PostgreSQL pods on 5432, DNS to
  kube-dns pods in `kube-system`, and TCP 443 to `0.0.0.0/0` except the private ranges and
  `169.254.0.0/16`, for the breached password check), and `postgres.yaml`: a headless Service
  (`dummy-user-manager-postgres`, the host in `DATABASE_URL`), a one-replica StatefulSet (the
  pinned image, a 1Gi `ReadWriteOnce` claim template on `/var/lib/postgresql`, `pg_isready`
  probes) and its NetworkPolicy (ingress 5432 only from the API pods, no egress: `Egress` in
  `policyTypes` with no rules, never `egress: []`, which the API server drops and the Terraform
  provider then reports as inconsistent). A vanilla NetworkPolicy cannot filter by FQDN; the file
  has a commented Cilium example for pinning egress to `api.pwnedpasswords.com`. A new outbound
  call needs its own egress rule. No `hostPath`: Pod Security `baseline` and `restricted` refuse
  it, and on a Linux node it creates root-owned directories the app cannot write to.
- `infra/` is the Terraform (HashiCorp, not OpenTofu), one directory per environment; a later
  `infra/github/` will manage the repository settings. `infra/local/` is a throwaway kind cluster
  in two stacks: `cluster/` (the kind CLI through `terraform_data`, plus `kind load docker-image`;
  kindnet enforces NetworkPolicy) and `app/`, which applies every `k8s/*.yaml` through
  `kubernetes_manifest` and `yamldecode`, so `k8s/` stays the single source of truth. It changes
  only the image (the local one, `imagePullPolicy: Never`, for the containers and the init
  containers of a Deployment) and the secrets (built from each document of `secret.example.yaml`
  with a generated test `JWT_SECRET_KEY`, PostgreSQL password and test admin; `secret.yaml` is
  never read), applies StatefulSets (waiting for their rollout) before the Deployment, and refuses
  to plan when a `${...}` placeholder is left in a manifest. Providers
  are pinned and `.terraform.lock.hcl` is committed; state, `.terraform/` and the kubeconfig are
  ignored. A new manifest in `k8s/` is picked up by itself; a new outbound call or port needs the
  NetworkPolicy and `scripts/k8s_netpol_check.sh` updated together.
- `scripts/k8s_netpol_check.sh` builds the image, applies `infra/local/` in its own Terraform
  workspace, checks ingress, egress (PostgreSQL included), PostgreSQL's policy (only the API pods
  reach 5432; a probe pod in the namespace and one outside are blocked; from the PostgreSQL pod,
  DNS and the internet are blocked) and the breached password flow end to end, then deletes both
  NetworkPolicies as a negative control; a trap always deletes the cluster, the workspace and the
  image. It needs the internet, so CI runs it only on demand (`.github/workflows/netpol.yml`,
  `workflow_dispatch`, tools pinned by version and checksum).
- The deployment follows the Pod Security "restricted" profile: UID/GID 1000 (the image's
  `appuser`), `allowPrivilegeEscalation: false`, `capabilities.drop: [ALL]`, `seccompProfile:
  RuntimeDefault`, `readOnlyRootFilesystem: true` with the two claims and an `emptyDir` on `/tmp`
  as the only writable paths, `automountServiceAccountToken: false`, and
  `command: ["/app/.venv/bin/serve"]`. A new path the app writes to needs a volume.
  PostgreSQL runs under the same profile with no exception: UID/GID 70 (the alpine image's
  `postgres` user, whose entrypoint then needs no root), `fsGroup: 70`, read-only root, and
  `emptyDir`s on `/var/run/postgresql` and `/tmp`.
  The deployment pins the image to the release version CI publishes (`:2.0.0`, not `latest`), in
  the container and the init container; each release bumps both tags in `k8s/deployment.yaml` and
  in the README (both languages).
- The API runs `replicas: 2`: it keeps no state (users and tokens in PostgreSQL, access tokens
  checked with the shared key), so the second pod buys a zero-downtime rolling update and survives
  one pod's loss. PostgreSQL stays a single instance; replicas, failover and backups belong to a
  managed service or an operator, out of scope here.

## Tests

- The tests run against a real PostgreSQL. `tests/conftest.py` provides `database_url` (session:
  `TEST_DATABASE_URL` when set, CI's service container, otherwise a testcontainers
  `PostgresContainer` from `POSTGRES_IMAGE`, the pinned image; migrated with Alembic once),
  `empty_database_url` (a new database with no schema, dropped after the test), `open_connection()`
  (a connection set up like the pool's), `db` (one connection per test; `TRUNCATE refresh_tokens,
  users` afterwards), the repositories and services on it, a movable `clock` (aware UTC) for the
  token service, `admin` and `user` fixtures, and `client`: a `TestClient` whose `get_db` and
  `get_auth_settings` are overridden to use the same connection and a test key, and whose breached
  password check is enforced through `pwned`, a `PwnedPasswordsClient` on a `MockTransport` to
  `pwned_range` (a fake range API that records requests, pads its answers and can fail on demand;
  `BREACHED_PASSWORD` is its breached password). The lifespan does not run there. Tests never touch
  the network (Docker pulls the image once).
- `test_schemas.py` covers validators, `test_repository.py` the SQL layer (and the row locks, with a
  second connection), `test_service.py` the business rules (lockout, precedence, recovery),
  `test_service_roles.py` roles, the last admin (and two removed at once) and token revocation,
  `test_tokens.py` the token and auth services (with threads racing the same refresh token, and a
  reuse landing mid-rotation), `test_api.py` the HTTP layer: login, refresh, logout, bad tokens,
  and every route for each role, `test_middleware.py` the security headers,
  `test_breached_passwords.py` the Pwned Passwords client, the check's modes and the 422 on each
  route that sets a password, `test_mcp_server.py` the MCP server through the SDK's in-process
  client, its HTTP calls sent to the app with an ASGI transport (no network),
  `test_database.py` `DATABASE_URL` and the lifespan on a real pool, `test_migrations.py` the
  Alembic round trip, concurrent `migrate` processes, the schema and the `migrate` command,
  `test_migrate_from_duckdb.py` the 2.x copy, `test_scripts.py` the other `_scripts/` entry points
  (called as functions: uvicorn and the MCP stdio loop replaced, `seed` and `create-admin` on the
  test database, prompts through monkeypatched `input`/`getpass`), `test_config.py` the settings
  and `setup_logger()`, `test_properties.py` the Hypothesis properties of the validators and
  `_to_response()`, and `test_pins.py` the PostgreSQL pin.
- Hypothesis profiles live in `tests/conftest.py`: `dev` (50 examples) locally, `ci` (200) when
  `CI` is set, both without a deadline. A strategy that must cross a boundary (the 72-byte cap)
  draws its way there on purpose; check that both sides come up.
- Coverage: `[tool.coverage]` in `pyproject.toml` (source `dummy_user_manager`, branch on,
  `fail_under = 95`); CI runs `pytest --cov` and prints the per-file report. Raise the threshold
  when coverage grows; never lower it to make a change pass.
- A known bug a test reveals, not fixed in the same change, is recorded as
  `@mark.xfail(strict=True, reason="Known bug, reported: ...")`, so the fix turns it into a
  failure that asks for the marker to go.
- A concurrency test proves its lock: it must fail when the lock (or the transaction) is removed.
- Any change to schemas, a service, a repository or a route's access comes with a test that
  fails without it. A schema change comes with a migration and `test_migrations.py` updated.
- `pytest` runs with `-W error`: a new warning fails the suite.
- `qa/` is the release QA, outside `testpaths` and outside CI. `qa/conftest.py` starts a throwaway
  PostgreSQL (testcontainers, the pinned image), runs `migrate` on it in a subprocess, then starts
  the API in a subprocess (random `JWT_SECRET_KEY` and admin password), and the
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
`ponytail-audit` audits the whole repo. Both are tuned for this FastAPI service (written when it
ran on DuckDB) and only report; they never change code.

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
- an ORM for queries: SQLAlchemy is there only because Alembic runs on it
- database replicas, failover or backups in `k8s/`: one PostgreSQL pod; use a managed service or
  an operator for more
- public sign-up: only an admin creates users
- an access token denylist: logout revokes the refresh token, and access tokens are short-lived
- a manual block endpoint (`POST /users/{id}/block`): blocking only happens through login
  lockout; `/unblock` is the recovery path
- `_to_response()` as a class or schema method: it is a module-level helper by design
