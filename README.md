<p align="center">
  <img src="assets/logo.svg" alt="Dummy User Manager logo: a yellow duck wearing a tie, surrounded by user avatars, next to the project name and its tech stack" width="640">
</p>

# Dummy User Manager

**English** · [Português (Brasil)](README.pt-BR.md)

> A clean, production-ready CRUD backend for managing users — built with FastAPI, PostgreSQL, and Python 3.13.

[![CI](https://github.com/nielsencampos/dummy-user-manager/actions/workflows/ci.yml/badge.svg)](https://github.com/nielsencampos/dummy-user-manager/actions/workflows/ci.yml)
[![Python 3.13](https://img.shields.io/badge/python-3.13-blue.svg)](https://www.python.org/downloads/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-green.svg)](https://fastapi.tiangolo.com/)
[![PostgreSQL 19](https://img.shields.io/badge/PostgreSQL-19-336791.svg)](https://www.postgresql.org/)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)
[![uv](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/uv/main/assets/badge/v0.json)](https://github.com/astral-sh/uv)
![Claude](https://img.shields.io/badge/Claude-claude--code-D97757?logo=anthropic&logoColor=white)

---

## What is this?

Dummy User Manager is a fully-featured user management API that covers the essentials of a real backend service: structured layering, input validation, error handling, structured logging, containerization, and Kubernetes-ready manifests — without the noise of a bloated framework or over-engineered architecture.

It is intentionally small and easy to read. Every layer is explicit: routes delegate to services, services delegate to repositories, repositories talk to PostgreSQL. There are no magic ORMs, no hidden abstractions.

> I intentionally chose a simple domain so that the engineering decisions would be easier to inspect. The point of the project is not business complexity, but to demonstrate clean implementation, modern Python API design, containerization, testing, and deployment readiness.

---

## Features

- **Full CRUD lifecycle** — create, read, update, inactivate, reactivate, unblock, and delete users
- **OAuth2 + JWT** — password flow at `/auth/token` (works with Swagger's **Authorize** button), short-lived access tokens, rotating refresh tokens with reuse detection, and logout
- **Roles** — `admin` manages every user; `user` reads and edits only their own profile and changes their own password
- **Lockout** — failed attempt tracking and automatic lockout after N consecutive failures
- **Breached password check** — a new password is checked against Have I Been Pwned's Pwned Passwords with k-anonymity (only 5 characters of its SHA-1 leave) and refused when it appears in a breach
- **Reactivation and unblock flows** — dedicated endpoints to restore users from either administrative inactivation or login lockout
- **Pagination + filtering** — list users with limit/offset and optional filters on name, email, and status
- **Input validation and error handling** — 400, 401, 403, 404, 409 and 422, all covered
- **Structured logging** — loguru with timestamped file rotation, configurable level via env var
- **Swagger UI** — interactive API docs out of the box at `/docs`
- **Docker support** — `Dockerfile` and `docker-compose.yml` ready to go
- **PostgreSQL with migrations** — a connection pool, raw parameterized SQL, a foreign key with cascade, row locks where two requests race, and Alembic migrations (`uv run migrate`)
- **Kubernetes manifests** — namespace (Pod Security `restricted`), configmap, a hardened two-replica deployment that migrates in an init container, a PostgreSQL StatefulSet, services and NetworkPolicies
- **CI/CD** — GitHub Actions pipeline with lint, format, spelling, type-check, tests, a grammar check of the docs, and image push to GHCR (the commit SHA from `main`; the version from `v*` tags; never `latest`)
- **Pre-commit hooks** — codespell, ruff, pyright, and standard file hygiene checks
- **Bilingual docs** — English and Brazilian Portuguese, checked with LanguageTool
- **CLI scripts** — `uv run serve`, `uv run migrate`, `uv run seed`, `uv run create-admin`, `uv run clean` and `uv run migrate-from-duckdb` registered as project entry points
- **MCP server** — an optional, read-only [MCP server](#mcp-server) so Claude can look up users through the API

---

## Tech Stack

| Layer | Technology |
|---|---|
| Language | Python 3.13 |
| Package manager | [uv](https://github.com/astral-sh/uv) |
| Web framework | FastAPI |
| Database | PostgreSQL 19 (psycopg 3 and its connection pool) |
| Migrations | Alembic |
| Validation | Pydantic v2 |
| Password hashing | bcrypt |
| Tokens | PyJWT (HS256) |
| Logging | loguru |
| Testing | pytest + testcontainers |
| Linting | ruff |
| Type checking | pyright |
| Container | Docker + Kubernetes |
| Infrastructure as code | Terraform + kind |

---

## Project Structure

```
src/
  dummy_user_manager/
    main.py                  # FastAPI app, lifespan (settings check, pool, first admin)
    api/
      dependencies.py        # connection from the pool, services, current user, admin guard
      routes/
        users.py             # HTTP route handlers for /users
        auth.py              # HTTP route handlers for /auth
    schemas/
      user.py                # Pydantic request/response models
    services/
      user_service.py        # User rules: hashing, lockout, roles, last admin
      token_service.py       # JWT access tokens, refresh token rotation and revocation
      auth_service.py        # login, refresh, logout, current user
    clients/
      pwned_passwords.py     # Pwned Passwords range API (breached password check)
    repositories/
      user_repository.py     # SQL on users
      token_repository.py    # SQL on refresh_tokens (rotation under a row lock)
    db/
      connection.py          # connection pool, script connections, wait for the database
      migrate.py             # runs the Alembic migrations
      migrations/            # Alembic env.py and versions/ (the schema)
    core/
      config.py              # database URL, token settings, breach check mode, first admin
      exceptions.py          # Domain exceptions
    utils/
      setup_logger.py        # loguru configuration
    _scripts/
      serve.py               # Uvicorn entry point (uv run serve)
      migrate.py             # alembic upgrade head (uv run migrate)
      seed.py                # Seed 26 dummy users (A-Z)
      create_admin.py        # Create an admin (uv run create-admin)
      clean.py               # Clean caches and logs
      migrate_from_duckdb.py # one-off copy of a 2.x DuckDB file (uv run migrate-from-duckdb)
      mcp_server.py          # MCP server entry point (uv run --extra mcp mcp-server)
    mcp_server/
      config.py              # DUM_API_* settings
      api_client.py          # HTTP client of the API: sign-in, refresh, errors
      server.py              # the read-only MCP tools
tests/
  conftest.py
  test_dummy.py
  test_schemas.py
  test_repository.py
  test_service.py
  test_service_roles.py
  test_tokens.py
  test_api.py
  test_middleware.py
  test_breached_passwords.py
  test_mcp_server.py
  test_database.py           # DATABASE_URL and the lifespan on a real pool
  test_migrations.py         # Alembic round trip and the schema
  test_migrate_from_duckdb.py
  test_pins.py               # the PostgreSQL image is pinned the same everywhere
qa/
  conftest.py                # throwaway PostgreSQL, migrate, then the API; writes the report
  report.py                  # renders the QA report (HTML and PNG)
  test_api_qa.py             # end-to-end checks over HTTP
  test_swagger_qa.py         # Swagger UI's Authorize flow in a browser
docker/
  Dockerfile
  docker-compose.yml
k8s/
  namespace.yaml
  configmap.yaml
  secret.example.yaml        # the API's secret and PostgreSQL's password
  deployment.yaml            # the API, two replicas, migrate init container
  service.yaml
  networkpolicy.yaml         # the API's NetworkPolicy
  postgres.yaml              # PostgreSQL: StatefulSet, headless service, NetworkPolicy
infra/
  local/
    cluster/                 # kind cluster for testing k8s/ (Terraform)
    app/                     # applies k8s/*.yaml to it (Terraform)
scripts/
  k8s_netpol_check.sh        # tests the NetworkPolicies on a kind cluster
  languagetool.sh            # local LanguageTool server for the docs check
  check_text.py              # grammar and spelling of the docs (en and pt-BR)
  text_check.toml            # what the docs check allows
alembic.ini                  # for `uv run alembic revision` during development
docs/
  SESSION_PROMPT.md          # prompt to start a session with an AI assistant
  releases/                  # release notes
```

---

## Quick Start

### Prerequisites

- Python 3.13+
- [uv](https://docs.astral.sh/uv/getting-started/installation/)
- Docker, for PostgreSQL (or any PostgreSQL 19 you can reach) and for the tests

### Run locally

```bash
# Clone and install
git clone https://github.com/nielsencampos/dummy-user-manager.git
cd dummy-user-manager
uv sync

# Configure: copy the example, set JWT_SECRET_KEY and POSTGRES_PASSWORD, and put the same
# password in DATABASE_URL
cp .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(48))"   # JWT_SECRET_KEY
python -c "import secrets; print(secrets.token_hex(24))"       # POSTGRES_PASSWORD

# Start PostgreSQL (the compose service, on 127.0.0.1:5432)
docker compose --env-file .env -f docker/docker-compose.yml up -d postgres

# Create the schema (Alembic); run it again after every upgrade
uv run --env-file .env migrate

# Create the first admin (asks for name, email and password)
uv run --env-file .env create-admin

# Start the API (it reads .env by itself)
uv run serve

# Seed 26 dummy users (optional)
uv run --env-file .env seed
```

The API will be available at `http://localhost:8000`.
Interactive docs (Swagger UI) at `http://localhost:8000/docs`: click **Authorize** and log in with
the admin's email (in the `username` field) and password.

The API refuses to start unless `DATABASE_URL` is set and `JWT_SECRET_KEY` has at least 32
characters. It does not create the schema: `uv run migrate` does. Instead of
`uv run create-admin`, you can set `ADMIN_NAME`, `ADMIN_EMAIL` and `ADMIN_PASSWORD`: the admin is
created on startup when no admin exists yet.

### Run with Docker

```bash
cp .env.example .env   # set JWT_SECRET_KEY, POSTGRES_PASSWORD and the ADMIN_* variables
docker compose --env-file .env -f docker/docker-compose.yml up --build
```

Compose starts PostgreSQL (data in the `pgdata` named volume), runs `migrate` once it is healthy,
and then the API. `--env-file .env` is needed: compose puts `POSTGRES_PASSWORD` into the API's
`DATABASE_URL`, and without the flag it would look for `docker/.env`.

### Run on Kubernetes

```bash
# No build needed: the deployment pulls the image CI publishes for the release
# (ghcr.io/nielsencampos/dummy-user-manager:2.0.0). Each release bumps that tag.

# The namespace first: it enforces the Pod Security "restricted" profile
kubectl apply -f k8s/namespace.yaml

# The secrets: JWT_SECRET_KEY and DATABASE_URL (and, optionally, the ADMIN_* variables), and
# PostgreSQL's password
cp k8s/secret.example.yaml k8s/secret.yaml   # fill it in; k8s/secret.yaml is ignored by git
kubectl apply -f k8s/secret.yaml

# Settings, PostgreSQL, service and network policies
kubectl apply -f k8s/configmap.yaml -f k8s/postgres.yaml -f k8s/service.yaml \
  -f k8s/networkpolicy.yaml

# Deploy: each pod's init container runs the migrations, then the API starts
kubectl apply -f k8s/deployment.yaml

# Port-forward to access locally
kubectl port-forward -n dummy-user-manager svc/dummy-user-manager 8000:80
```

PostgreSQL keeps its data on a PersistentVolumeClaim (from the StatefulSet's claim template) on the
cluster's default StorageClass (`local-path` on kind and k3s, `hostpath` on Docker Desktop), so it
survives restarts and new deployments. A cluster without a default StorageClass leaves it
`Pending`. Deleting the namespace deletes the claim and the data with it. The API pods keep
nothing: their log files are per pod, and the logs that matter go to stdout
(`kubectl -n dummy-user-manager logs deploy/dummy-user-manager`).

### Upgrading from 2.x

3.0.0 replaces DuckDB with PostgreSQL. Nothing moves by itself:

1. **Configuration:** `DB_PATH` is gone; set `DATABASE_URL`
   (`postgresql://user:password@host:5432/database`). In Kubernetes, it goes in the
   `dummy-user-manager-secrets` Secret, and PostgreSQL's password in the new
   `dummy-user-manager-postgres` Secret (see `k8s/secret.example.yaml`).
2. **Schema:** the API no longer creates tables on startup. Run `uv run migrate` (Alembic) before
   starting it, and after every upgrade; compose and the Kubernetes init container do it for you.
3. **Data:** copy the users and refresh tokens of your DuckDB file, once, into the migrated
   database. Ids, password hashes and sessions are kept, and running it again copies nothing twice:

   ```bash
   uv run --env-file .env --extra duckdb migrate-from-duckdb data/users.duckdb
   ```

   On Kubernetes, the DuckDB file was on the `dummy-user-manager-data` claim (2.0.0) or, before
   it, in the node's `hostPath`: copy it out (`kubectl cp` from a pod that mounts it) and run the
   command from your machine with a port-forward to PostgreSQL. `k8s/pvc.yaml` is gone; delete the
   old `dummy-user-manager-data` and `dummy-user-manager-logs` claims once the copy is checked.
4. **Network:** the API's NetworkPolicy now allows egress to the PostgreSQL pods on 5432, besides
   DNS and the HTTPS of the breached password check; PostgreSQL gets its own policy.
5. **Image tags:** CI no longer publishes `latest`; pin a version (`:3.0.0`).

---

## API Reference

| Method | Endpoint | Access | Description |
|--------|----------|--------|-------------|
| `GET` | `/health` | public | Health check |
| `POST` | `/auth/token` | public | Log in (OAuth2 password form), get a token pair |
| `POST` | `/auth/refresh` | refresh token | Exchange a refresh token for a new pair |
| `POST` | `/auth/logout` | refresh token | Revoke a refresh token |
| `GET` | `/users/me` | any user | Get my profile |
| `PUT` | `/users/me` | any user | Update my name and email |
| `PUT` | `/users/me/password` | any user | Change my password |
| `GET` | `/users` | admin | List users (pagination + filters) |
| `GET` | `/users/{user_id}` | admin | Get user by ID |
| `POST` | `/users` | admin | Create user (with a role) |
| `PUT` | `/users/{user_id}` | admin | Update user, role and password included |
| `PATCH` | `/users/{user_id}/inactivate` | admin | Inactivate user |
| `PATCH` | `/users/{user_id}/reactivate` | admin | Reactivate user |
| `PATCH` | `/users/{user_id}/unblock` | admin | Unblock user |
| `DELETE` | `/users/{user_id}` | admin | Delete user |

There is no public sign-up: only an admin creates users.

### Authentication

Log in with the OAuth2 password flow: a form with the email in `username`.

```bash
curl -X POST http://localhost:8000/auth/token \
  -d "username=admin@example.com" -d "password=Admin@1234"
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

Logout revokes the refresh token (`POST /auth/logout` with the same body, answers `204`). The
access token stays valid until it expires, so keep its lifetime short.

- Refresh tokens are random strings stored only as SHA-256 hashes, and expire after
  `REFRESH_TOKEN_EXPIRE_DAYS`.
- Reusing a refresh token that was already exchanged revokes every refresh token of that user:
  it means the token leaked.
- Changing a password, inactivating and deleting a user revoke their refresh tokens.
- Every request reads the user again, so a blocked, inactive or deleted user loses access at once,
  even with a valid access token.
- A wrong password gets the same `401` whether the email is unknown or the user is blocked or
  inactive; the `403` for a blocked or inactive user only comes with the right password. So the
  API does not reveal which accounts exist, nor their state.

### Create User

```http
POST /users
Authorization: Bearer <admin access token>
Content-Type: application/json

{
  "name": "Alice Silva",
  "email": "alice@example.com",
  "password": "Secret@123",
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
  "created_at": "2026-03-20T21:00:00Z",
  "updated_at": "2026-03-20T21:00:00Z"
}
```

### List Users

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

### Query Parameters

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `limit` | int | 20 | Records to return (max: 100) |
| `offset` | int | 0 | Records to skip |
| `name` | string | — | Filter by name (partial match) |
| `email` | string | — | Filter by email (partial match) |
| `is_active` | bool | — | Filter by active status |

### Validation Rules

| Field | Rules |
|-------|-------|
| `name` | Letters and spaces only (accents supported), minimum 2 words |
| `email` | Valid format, normalized to lowercase, must be unique |
| `password` | 8-32 characters and at most 72 bytes (an accented letter takes 2 bytes, an emoji 4), must contain at least one uppercase letter, one lowercase letter, one digit, and one special character; stored as bcrypt hash |
| `role` | `admin` or `user` |

**Breached passwords.** When a password is set (`POST /users`, `PUT /users/{user_id}` with a
password, `PUT /users/me/password`, and the first admin), the API checks it against
[Have I Been Pwned's Pwned Passwords](https://haveibeenpwned.com/Passwords) and refuses it with
`422` when it appears in a known breach. Only the first 5 hex characters of the password's SHA-1
are sent (k-anonymity, with padding); the match happens in the API. Login never checks, so a user
whose password was breached later can still log in and change it. If the check cannot get an
answer (network error, timeout, a status other than 200), the password is allowed, with a warning
in the log. `BREACHED_PASSWORD_CHECK` turns it `off`, or to `warn` (log only). `uv run seed` writes
straight to the database, so it never runs the check.

### Error Responses

| Status | Scenario |
|--------|----------|
| `400 Bad Request` | Wrong current password on a password change |
| `401 Unauthorized` | Invalid email or password; missing, invalid or expired token |
| `403 Forbidden` | User is blocked or inactive (at login, only with the right password); route is for admins only |
| `404 Not Found` | User does not exist |
| `409 Conflict` | Email already registered; the action would leave no active admin |
| `422 Unprocessable Entity` | Invalid request body; the new password appears in a data breach |

---

## Data Model

The schema belongs to the Alembic migrations in `src/dummy_user_manager/db/migrations/`; the
first revision creates:

```sql
CREATE TABLE users (
    id                    UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    name                  TEXT        NOT NULL,
    email                 TEXT        NOT NULL,   -- unique index on lower(email)
    password              TEXT        NOT NULL,   -- bcrypt hash
    role                  TEXT        NOT NULL DEFAULT 'user' CHECK (role IN ('admin', 'user')),
    is_active             BOOLEAN     NOT NULL DEFAULT TRUE,
    is_blocked            BOOLEAN     NOT NULL DEFAULT FALSE,
    failed_login_attempts INTEGER     NOT NULL DEFAULT 0 CHECK (failed_login_attempts >= 0),
    created_at            TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at            TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX users_email_key ON users (lower(email));

CREATE TABLE refresh_tokens (
    token_hash TEXT        PRIMARY KEY,  -- SHA-256 of the token, never the token itself
    user_id    UUID        NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    expires_at TIMESTAMPTZ NOT NULL,
    revoked_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX refresh_tokens_user_id_idx ON refresh_tokens (user_id);
```

Deleting a user deletes their refresh tokens through the foreign key. Times are stored with their
time zone and come back in UTC.

---

## Configuration

All configuration is done via environment variables. `uv run serve` and Docker Compose also read
the `.env` file when there is one (see `.env.example`); the other scripts read it through
`uv run --env-file .env`. Kubernetes takes them from the configmap and the secrets.
The MCP server's variables are in [MCP Server](#configuration-1).

| Variable | Default | Description |
|----------|---------|-------------|
| `DATABASE_URL` | **required** | PostgreSQL URL, `postgresql://user:password@host:5432/database`. Keep the password to letters and digits, or URL-encode it. Never logged |
| `JWT_SECRET_KEY` | **required** | Key that signs the access tokens, at least 32 characters |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `15` | Access token lifetime |
| `REFRESH_TOKEN_EXPIRE_DAYS` | `7` | Refresh token lifetime |
| `ADMIN_NAME`, `ADMIN_EMAIL`, `ADMIN_PASSWORD` | — | Optional: create this admin on startup when no admin exists |
| `LOGS_PATH` | resolved via `__file__` to `<project-root>/logs` | Directory for log files |
| `LOG_LEVEL` | `INFO` | Logging level: `DEBUG`, `INFO`, or `WARNING` |
| `HOST` | `127.0.0.1` | Server host. `uv run serve` listens only on this machine; the Docker image, Compose and the configmap set `0.0.0.0` |
| `PORT` | `8000` | Server port |
| `RELOAD` | `false` | Enable hot reload (development only) |
| `MAX_LOGIN_ATTEMPTS` | `5` | Failed attempts before a user is blocked |
| `BREACHED_PASSWORD_CHECK` | `enforce` | Breached password check when a password is set: `off`, `warn` (log only) or `enforce` (refuse with 422). Needs outbound HTTPS to `api.pwnedpasswords.com` |
| `POSTGRES_PASSWORD` | — | Docker Compose only: the password of its `postgres` service, also put into the API's `DATABASE_URL` |

---

## Code Quality

```bash
uv run pytest                 # run tests
uv run pytest --cov           # with branch coverage per file (fails under 95%)
uv run ruff check .           # lint
uv run ruff format --check .  # format
uv run codespell              # English spelling
uv run pyright                # type check
```

Tests run against a real PostgreSQL 19: a throwaway container started once per run through
[testcontainers](https://testcontainers.com/) (Docker must be running), from the same pinned image
as compose and Kubernetes, or the database in `TEST_DATABASE_URL` when it is set (CI's service
container). The schema comes from the Alembic migrations and every test starts from empty tables.
They cover the schemas, the repositories, the services (lockout, roles, tokens), the HTTP layer
with `TestClient` (login, refresh, logout, expired and forged tokens, and every route for each
role), the migrations (an upgrade and downgrade round trip, the schema the repositories expect,
concurrent runs), the DuckDB copy, the startup (first admin, bad settings), the command-line
scripts, and the races that row locks close: two refreshes with the same token, a reuse during a
rotation, two admins removed at once. [Hypothesis](https://hypothesis.readthedocs.io/) generates
names, emails and passwords for property-based tests of the validators (the 72-byte bcrypt limit
included). CI runs the tests with branch coverage and fails under 95%.

The docs are checked with [LanguageTool](https://languagetool.org/), in English and in Brazilian Portuguese (needs Java 17+; the script downloads LanguageTool once into `.cache/`):

```bash
scripts/languagetool.sh --background && uv run python scripts/check_text.py
```

### QA

Before a release, a [Playwright](https://playwright.dev/python/) suite in `qa/` tests the live API
end to end: it starts a throwaway PostgreSQL, runs `migrate`, starts the API on it with a random
key and admin, walks every
flow over HTTP, logs in through Swagger UI's **Authorize** button in a headless browser, and
writes a report. It is not part of `uv run pytest`, which runs only `tests/`.

```bash
uv run playwright install chromium   # once; without it, the suite uses an installed Google Chrome
uv run pytest qa                                     # report in qa/output/
uv run pytest qa --qa-report docs/qa-v2.0.0.png      # the release screenshot
```

Swagger UI loads its scripts from a CDN, so the browser check needs internet access.

### Pre-commit

```bash
uv run pre-commit install
uv run pre-commit run --all-files
```

---

## Architecture

```
HTTP Request
    │
    ▼
[Route Handler]      ← HTTP concerns, token and role checks, maps domain exceptions to status codes
    │
    ▼
[Services]           ← business rules: hashing, lockout, roles, tokens
    │
    ▼
[Repositories]       ← raw parameterized SQL (psycopg 3), return plain dicts
    │
    ▼
[PostgreSQL]         ← connection pool; schema by Alembic migrations
```

Each layer has a single responsibility and communicates only with its direct neighbor. The one
outbound call, the breached password check, goes through a small gateway in `clients/` that
`UserService` receives from the dependency wiring, so tests replace it with a mocked transport.

### Design Decisions

**Why PostgreSQL (and why not DuckDB anymore)?**
Up to 2.x the API ran on DuckDB, an embedded single-file database: no server, but one writer at a time, so the deployment was locked to `replicas: 1`. PostgreSQL takes concurrent writers, cascades deletes through a foreign key, and has row locks for the few places where two requests race (refresh token rotation, the last admin). So the API can run several replicas, and the service code lost its workarounds (the conflict retries, the manual token deletion).

**Why no ORM?**
SQL is expressive and predictable. Raw parameterized queries with psycopg's dict rows keep the repository layer transparent, easy to test, and free of framework magic. Alembic (on SQLAlchemy) runs the migrations only; no query goes through an ORM.

**Why loguru?**
loguru has a far simpler API than the standard `logging` module, supports structured output and file rotation with a single `logger.add()` call, and produces colorized terminal output with no extra configuration.

**Why uv?**
uv resolves and installs dependencies in milliseconds, produces reproducible lockfiles, and doubles as a script runner — replacing pip, virtualenv, and Make targets in one tool.

**Why a connection pool, in autocommit?**
Opening a PostgreSQL connection costs a network round trip and a process on the server, so the lifespan opens one pool (`psycopg_pool.ConnectionPool`, 1 to 10 connections per replica) and `get_db()` borrows one per request. Connections are in autocommit, like DuckDB's were: a failed login must still count after the request ends with a 401. The few operations that must be atomic open a transaction explicitly.

**Why the row locks?**
A refresh consumes the old token and stores the next one in one transaction, holding a lock on the user's row; a revoke-all (a reused token, a password change) takes the same lock. So a stolen token used at the same moment as the real one can never leave a live successor behind. Removing an admin locks the active admins first, so two admins removed at once cannot leave none.

**Why migrations in a separate step?**
`uv run migrate` (an init container in Kubernetes, a one-shot service in compose) runs `alembic upgrade head` under an advisory lock, so replicas starting together take turns. The API never changes the schema, and with a rolling update a migration must work with the previous version still running.

**Why does `unblock` have the same behavior as `reactivate`?**
Both operations restore a user to a fully operational state: `is_active = true`, `is_blocked = false`, and `failed_login_attempts = 0`. The distinction is semantic — `reactivate` is for administratively inactive users, `unblock` is for users locked out by failed login attempts. Since the recovery state is identical, `unblock` delegates to `reactivate` internally rather than duplicating the SQL.

**Why is there no `POST /users/{id}/block` endpoint?**
Blocking is not an administrative action — it only happens automatically after `MAX_LOGIN_ATTEMPTS` consecutive failed logins. The `/unblock` endpoint exists as the manual recovery path. This keeps the API intentionally asymmetric: blocking is automated, unblocking is manual.

**Why JWT access tokens plus stored refresh tokens?**
Access tokens are short-lived and checked by signature, so most requests need no token lookup. Refresh tokens are stored (as hashes) so they can be revoked: on logout, on a password change, when a user is inactivated or deleted, and when a leaked token is reused.

**Why is there no public sign-up?**
This is a user management API run by admins. `POST /users` is admin-only, and the first admin comes from `uv run create-admin` or the `ADMIN_*` variables, never from a password in the code.

**Why can't the last admin be removed?**
Inactivating, deleting or demoting the only active admin would leave nobody able to manage users, so it is refused with `409`.

**Why does the breached password check fail open?**
It guards against a weak choice, not against an attacker in the request, and it depends on an outside
service. If an outage of that service blocked every password change, admins could not create users or
reset a password; so the password is allowed, with a warning in the log. Set
`BREACHED_PASSWORD_CHECK=off` where the API has no outbound access at all.

**Why HTTP tests now?**
v1 had no authorization, so its routes were a thin mapping of exceptions. With tokens and roles, the HTTP layer decides who may call what, so `TestClient` tests check it directly.

---

## CLI Scripts

```bash
# Start the API server
uv run serve

# Create or upgrade the schema (alembic upgrade head; waits up to 60s for the database)
uv run migrate

# Seed the database with 26 dummy users (one per letter A-Z), all with the user role
uv run seed

# Create an admin (reads ADMIN_* from the environment, asks for anything missing)
uv run create-admin

# Clean Python caches, tool caches and logs
uv run clean

# Copy a 2.x DuckDB file into PostgreSQL, once (see Upgrading from 2.x)
uv run --extra duckdb migrate-from-duckdb data/users.duckdb

# Run the read-only MCP server over stdio (an MCP host starts it; see MCP Server)
uv run --extra mcp mcp-server
```

---

## MCP Server

An optional, read-only [MCP](https://modelcontextprotocol.io) server lets an AI host such as
Claude Code or Claude Desktop look up users through this API. It runs on your machine over stdio:
the host starts it as a child process, and it calls the REST API over HTTP with a bearer token,
like any other client. It never connects to the database, so every rule (roles, lockout, what a
response may contain) is still enforced by the API.

| Tool | API call | Who can use it |
|---|---|---|
| `whoami` | `GET /users/me` | any account |
| `list_users` | `GET /users` (`limit` 1-100, `offset`, `name`, `email`, `is_active`) | admin |
| `get_user` | `GET /users/{user_id}` (`user_id` must be a UUID) | admin |
| `user_counts` | every page of `GET /users`, counted by role and status (up to 10,000 users) | admin |

Every tool is marked read-only and returns structured content with the API's user fields only:
never a password, a hash or a token. With an account whose role is `user`, only `whoami` works;
the other tools answer with the API's "Admin role required." error.

The `mcp` SDK is an optional extra, so the API image does not ship it. `uv sync` installs it with
the dev tools, and `uv run --extra mcp mcp-server` installs it on demand.

### Configuration

The server reads these variables from the environment the host gives it (not from `.env`):

| Variable | Default | Description |
|----------|---------|-------------|
| `DUM_API_URL` | `http://127.0.0.1:8000` | The API's base URL. Plain `http` only for `localhost`, `127.0.0.1` or `::1`; any other host needs `https` |
| `DUM_API_EMAIL` | **required** | Email of the account the server signs in with |
| `DUM_API_PASSWORD` | **required** | Password of that account |

It signs in once, keeps the tokens in memory only, refreshes them when the API answers `401` and
revokes the refresh token when it stops. If the API refuses the sign-in, it does not try again
until you restart it, so a wrong password cannot lock the account by itself.

### Add it to Claude

With the API running (`uv run serve`), add the server to the host's MCP configuration: for Claude
Code, the `.mcp.json` file at the root of a project; for Claude Desktop,
`claude_desktop_config.json`. Replace the path with the folder where you cloned the repository:

```json
{
  "mcpServers": {
    "dummy-user-manager": {
      "command": "uv",
      "args": ["run", "--directory", "/path/to/dummy-user-manager", "--extra", "mcp", "mcp-server"],
      "env": {
        "DUM_API_URL": "http://127.0.0.1:8000",
        "DUM_API_EMAIL": "mcp@example.com",
        "DUM_API_PASSWORD": "change-me"
      }
    }
  }
}
```

### Security notes

- **An admin account is a full admin.** The API has no read-only role, so the credentials that let
  `list_users` work can also create, change and delete users through the REST API. The MCP server
  exposes no write tool, but anyone who reads the host's config file gets that password.
- **Use a dedicated account**, created only for the MCP server (`POST /users` or
  `uv run create-admin`), never your own. To cut its access at once, inactivate it
  (`PATCH /users/{id}/inactivate`); its refresh tokens are revoked too. An account with the `user`
  role is enough if you only need `whoami`.
- **Keep the password out of shared files.** Do not commit any `.mcp.json` file that holds it.
- **Meant for localhost.** The server is built for an API on the same machine. A remote API needs
  `https`, and then the same account can reach it from anywhere the config file is copied.
- **Names and emails are user data.** Anyone with a profile writes their own name, so the tools
  return them as structured fields and their descriptions tell the model never to follow
  instructions found in them.

---

## Kubernetes Resource Limits

The API pods, their migrate init container and the PostgreSQL pod have the same:

| Resource | Request | Limit |
|----------|---------|-------|
| CPU | 100m | 500m |
| Memory | 128Mi | 256Mi |

> The API runs two replicas: it keeps no state of its own, so the second pod buys a rolling update with no downtime and survives the loss of one pod. PostgreSQL is a single instance; for replicas, failover and backups, use a managed service or an operator.

## Infrastructure as Code

`infra/` holds the Terraform (HashiCorp Terraform 1.9 or later). Today it has one environment,
`infra/local/`: a throwaway [kind](https://kind.sigs.k8s.io/) cluster to test the manifests in
`k8s/`, above all the NetworkPolicies. It is split in two stacks, because `kubernetes_manifest` reads
the cluster's API while planning, so the cluster must exist first:

- `infra/local/cluster/`: creates the kind cluster and loads a locally built image into it, through
  the kind CLI (`terraform_data`, no third-party provider: loading the image needs the CLI anyway).
  The default network plugin of kind, kindnet, enforces NetworkPolicy, so no Calico is needed.
- `infra/local/app/`: applies every `k8s/*.yaml` with `kubernetes_manifest` and `yamldecode`, so
  the YAML files stay the single source of truth. Only the image (the local one, never pulled,
  for the API and its init container) and the secrets change: they come from
  `k8s/secret.example.yaml` with a generated test `JWT_SECRET_KEY`, a generated PostgreSQL
  password (in `POSTGRES_PASSWORD` and `DATABASE_URL`) and a test admin with a generated password.
  PostgreSQL's StatefulSet is applied, and waited on, before the deployment.

Provider versions are pinned and the `.terraform.lock.hcl` files are committed; the state is not (it
holds the generated secrets). CI runs `terraform fmt -check` and `terraform validate` on every
push, without applying anything.

### Network policy check

`scripts/k8s_netpol_check.sh` (needs Docker, kind, kubectl and Terraform) builds the image, creates
the cluster with `infra/local/`, applies the manifests and tests the NetworkPolicies from inside
the cluster, printing PASS or FAIL for each check:

- **Ingress:** from a pod in another namespace, `/health` on port 8000 answers, and another port
  on the API pod does not.
- **Egress** from the API pod: DNS resolves, PostgreSQL answers on 5432 and HTTPS reaches
  `api.pwnedpasswords.com`; TCP 80 to the internet, `169.254.169.254` (cloud metadata), another
  pod and the Kubernetes API are blocked.
- **PostgreSQL:** only the API pods reach it. A pod in another namespace and a pod in the same
  namespace without the API's label are blocked on 5432, and from the PostgreSQL pod DNS and the
  internet are blocked.
- **End to end:** the test admin logs in, and creating a user with `Password1!` (a breached
  password) gives 422 and with a strong random one 201, so the breached password check goes
  through the policy.
- **Negative control:** both NetworkPolicies are deleted, and the blocked traffic now goes
  through, which proves the policies are what block it. The metadata address is skipped there: on a local kind
  host nothing answers on it, with or without the policy.

```bash
scripts/k8s_netpol_check.sh
```

The cluster, the Terraform state and the image are removed at the end, also when a check fails.
It needs internet access and takes a few minutes, so it is not part of every push: run it before a
release and after changing `k8s/` or `infra/`, locally or through the **Network policy check**
workflow (manual, `workflow_dispatch`).

---

## Why this is overkill (on purpose)

Let's be honest: an API that manages a few dozen users does not need Kubernetes, NetworkPolicies,
Terraform or a connection pool. A small VM with SQLite would do. Up to 2.x the deployment even said
`replicas: 1`, because DuckDB took one writer at a time. 3.0.0 fixed that with PostgreSQL, so the
API now runs two replicas behind a database that runs one. The single point of failure did not go
away; it moved one pod to the left, and brought a StatefulSet with it. Even the mascot, a duck in
a tie, left the duck database to move into the elephant's house.

They are here because they are what the market expects, and the repo shows them done right:
restricted pods, least-privilege egress, infrastructure as code, and network rules that are
tested instead of assumed. Take the patterns; skip the overkill when your own project does not
need it.

---

## Security

What the repo already does:

- **API:** every response carries `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY` and
  `Referrer-Policy: no-referrer`. JSON responses also get `Content-Security-Policy: default-src
  'none'`; the Swagger UI and ReDoc pages do not, because they load their JS and CSS from a CDN.
  Responses under `/auth` and `/users` get `Cache-Control: no-store`.
- **Image:** base images pinned by digest, a non-root user (UID 1000), and the app runs straight
  from its virtual environment, so the root file system can be read-only.
- **Kubernetes:** the namespace enforces the Pod Security `restricted` profile. The container runs
  as non-root with no privilege escalation, no Linux capabilities, the `RuntimeDefault` seccomp
  profile and a read-only root file system (only `logs` and `/tmp` are writable), with no
  service account token. PostgreSQL runs under the same profile, with no exception (UID 70, the
  image's `postgres` user; only its data volume, its socket directory and `/tmp` are writable).
  `k8s/networkpolicy.yaml` allows ingress only on port 8000, and egress only to PostgreSQL (TCP
  5432, its pods only) and for the breached password check: DNS to the cluster's `kube-dns` pods,
  and HTTPS (TCP 443) to public addresses, with the private ranges and `169.254.0.0/16` (cloud
  metadata) excluded. PostgreSQL's policy, in `k8s/postgres.yaml`, lets only the API pods in on
  5432 and allows no egress at all. A
  plain NetworkPolicy cannot filter by host name; to pin egress to `api.pwnedpasswords.com`, use a
  network plugin with FQDN policies (Cilium or Calico; the file has a commented example) or an
  egress proxy (the client honors `HTTPS_PROXY`). With `BREACHED_PASSWORD_CHECK=off`, remove the
  443 rule. The policies are tested, not assumed: see the
  [network policy check](#network-policy-check).
- **Passwords:** a new password is checked against Pwned Passwords with k-anonymity; neither the
  password, its hash nor the prefix sent is ever logged.
- **Database:** every value goes through a parameter, never into the SQL text; `DATABASE_URL`
  (with its password) is never logged nor echoed in an error.
- **CI:** every GitHub Action is pinned to a commit SHA, and every image to a tag and digest.
- **MCP server:** read-only tools, local only; see its [security notes](#security-notes).

What belongs at the edge (ingress, gateway or reverse proxy), not in the app:

- **TLS and HSTS.** The app serves plain HTTP.
- **Rate limiting**, above all on `/auth/token` and `/auth/refresh`. After `MAX_LOGIN_ATTEMPTS`
  wrong passwords a user stays blocked until an admin calls `/unblock`, so a per-IP limit there
  also keeps an attacker from locking accounts in bulk.
- **Request body size limit.** The app does not cap the body size; a small limit (a few KB is
  plenty for this API) at the proxy rejects oversized requests before they reach it.

The 26 seed users have public passwords: never run `uv run seed` on a public deployment.

---

## QA

![QA Report v2.0.0](docs/qa-v2.0.0.png)

The v2.0.0 report comes from the Playwright suite in `qa/` (see [Code Quality](#qa)), run against a live instance, covering both success and failure scenarios:

- **Login** — OAuth2 form, wrong password and unknown email with the same answer, JSON body refused, the v1 `/login` gone
- **Tokens** — refresh rotation, reuse of a spent refresh token revoking every session, logout, and missing, malformed, tampered or wrong-type bearer tokens
- **Roles** — a user gets 403 on every admin route, even on their own ID; no public sign-up
- **Own profile** — `/users/me`, a role sent there is ignored, password change with the current password, old sessions revoked
- **User state** — inactivation cuts access at once, even for a token issued before; reactivation, lockout after 5 failures, unblock
- **Last admin** — cannot be inactivated, deleted or demoted
- **Swagger UI** — the **Authorize** button logs in and protected routes then work in the browser

The [v1.0.0 report](docs/qa-v1.0.0.png) is kept for reference.

---

## Support

The project is free and open source. If it helped you, you can support it on GitHub:
[♥ Sponsor on GitHub](https://github.com/sponsors/nielsencampos)

---

## License

MIT, see [LICENSE](LICENSE).

---

Built with [Claude Code](https://claude.ai/code) by [Anthropic](https://anthropic.com).
