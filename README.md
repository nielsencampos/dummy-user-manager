<p align="center">
  <img src="assets/logo.svg" alt="Dummy User Manager logo: a duck wearing a tie, with the project name and its tech stack" width="640">
</p>

# Dummy User Manager

**English** · [Português (Brasil)](README.pt-BR.md) · [Español (Latinoamérica)](README.es-419.md)

> A small user management API, built way overkill on purpose: FastAPI, PostgreSQL, Helm and Terraform, on Python 3.13+.

[![CI](https://github.com/nielsencampos/dummy-user-manager/actions/workflows/ci.yml/badge.svg)](https://github.com/nielsencampos/dummy-user-manager/actions/workflows/ci.yml)
[![Python 3.13+](https://img.shields.io/badge/python-3.13+-blue.svg)](https://www.python.org/downloads/)
[![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![PostgreSQL 19](https://img.shields.io/badge/PostgreSQL-19-336791.svg)](https://www.postgresql.org/)
[![Helm chart](https://img.shields.io/badge/Helm-chart-0F1689?logo=helm&logoColor=white)](#run-on-kubernetes)
[![Terraform](https://img.shields.io/badge/Terraform-kind-844FBA?logo=terraform&logoColor=white)](#infrastructure-as-code)
[![MCP server](https://img.shields.io/badge/MCP-server-555555)](#mcp-server)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)
[![uv](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/uv/main/assets/badge/v0.json)](https://github.com/astral-sh/uv)
![Claude](https://img.shields.io/badge/Claude-claude--code-D97757?logo=anthropic&logoColor=white)

---

## What is this?

Dummy User Manager is a user management API with four tables and twenty-one endpoints, wrapped in
everything a production service is expected to have: JWT access tokens, rotating refresh tokens and
personal tokens, admin and user roles, a login lockout that does not reveal which accounts exist, a breached
password check, PostgreSQL with Alembic migrations, a hardened Helm chart, Terraform for a local
cluster, NetworkPolicies that are tested instead of assumed, and an MCP server. That is far
more than a few dozen users need: it is [overkill on purpose](#why-this-is-overkill-on-purpose).

The code itself stays small and easy to read. Routes call services, services call repositories,
and repositories run parameterized SQL on PostgreSQL. No ORM, no hidden abstractions.

A second version of the API, in Go and with the same behavior, is in [`go/`](go). Whoever installs picks one, with
[Docker](#how-to-choose) or on [Kubernetes](#the-choices-on-kubernetes).

It is also a GitHub template: [Using this template](#using-this-template) lists what to change in
a repository made from it.

> I intentionally chose a simple domain so that the engineering decisions would be easier to inspect. The point of the project is not business complexity, but to demonstrate clean implementation, modern Python API design, containerization, testing, and deployment readiness.

### Contents

- [Features](#features) · [Tech Stack](#tech-stack) · [Project Structure](#project-structure)
- [Quick Start](#quick-start): locally, with Docker, moving to the other database, on Kubernetes, upgrading
- [Using this template](#using-this-template)
- [API Reference](#api-reference) · [Data Model](#data-model) · [Configuration](#configuration)
- [Code Quality](#code-quality) · [Architecture](#architecture) · [CLI Scripts](#cli-scripts)
- [MCP Server](#mcp-server) · [Infrastructure as Code](#infrastructure-as-code)
- [Why this is overkill (on purpose)](#why-this-is-overkill-on-purpose) · [Security](#security) ·
  [QA](#qa-1)

---

## Features

- **Full CRUD lifecycle** — create, read, update, inactivate, reactivate, unblock, and delete users
- **OAuth2 + JWT** — password flow at `/auth/token` (works with Swagger's **Authorize** button), short-lived access tokens, rotating refresh tokens with reuse detection, and logout
- **Personal tokens** — GitHub style, for programs: shown once, with a scope (`read` or `read:write`) and an expiration, and useless to create other tokens or set a password
- **Invites** — create a user without a password, and let them set it with a single-use invite that only a logged in admin can read
- **Roles** — `admin` manages every user; `user` reads and edits only their own profile and changes their own password; the last admin who can log in cannot be removed, nor locked out
- **Lockout** — failed attempt tracking and automatic lockout after N consecutive failures, with the same `401` for an unknown email, so accounts cannot be enumerated
- **Breached password check** — a new password is checked against Have I Been Pwned's Pwned Passwords with k-anonymity (only 5 characters of its SHA-1 leave) and refused when it appears in a breach
- **Reactivation and unblock flows** — dedicated endpoints to restore users from either administrative inactivation or login lockout
- **Pagination + filtering** — list users with limit/offset and optional filters on name, email, and status
- **Input validation and error handling** — 400, 401, 403, 404, 409 and 422, all covered
- **Security headers** — `nosniff`, `X-Frame-Options`, `Referrer-Policy`, a strict CSP on JSON and `no-store` on `/auth` and `/users`
- **Structured logging** — loguru with timestamped file rotation, configurable level via env var
- **Swagger UI** — interactive API docs out of the box at `/docs`
- **Docker, your way** — Compose starts the Python or the Go API, on PostgreSQL or MySQL, in a container or already running somewhere else, with one command; three images, none as root, with the base images pinned by digest; and a script that moves everything to the other database
- **PostgreSQL with migrations** — a connection pool, raw parameterized SQL, a foreign key with cascade, row locks where two requests race, and Alembic migrations (`uv run migrate`)
- **Helm chart** — either API on either database, in the cluster or outside it (URL and CA from Secrets, the certificate checked), with the MCP server if you want it; two replicas under Pod Security `restricted` that migrate in an init container, a PodDisruptionBudget and NetworkPolicies, on IPv4 and IPv6; published to GHCR as an OCI chart on each release
- **Terraform and a tested network** — a throwaway kind cluster in `infra/local/`, and a script that proves the NetworkPolicies block what they should, for each API, database and place
- **GitHub settings as code** — the repository's settings, security features and the ruleset that protects `main` in `infra/github/`, imported from what GitHub has and applied only by the maintainer
- **Tests** — pytest against a real PostgreSQL (testcontainers), Hypothesis properties, races checked with real row locks, a 97% branch coverage gate, and a Playwright QA suite for releases
- **CI/CD** — GitHub Actions pipeline on Python 3.13 and the image's Python, with lint, format, spelling, type-check, tests, Helm lint and schema validation, Terraform checks, a grammar check of the docs, and the three images built, tried and pushed to GHCR (the commit SHA from `main`; the version from `v*` tags; never `latest`)
- **Pre-commit hooks** — codespell, ruff, pyright, and standard file hygiene checks
- **Trilingual docs** — English, Brazilian Portuguese and Latin American Spanish, checked with LanguageTool and a script that compares their structure and links
- **CLI scripts** — `uv run serve`, `uv run migrate`, `uv run seed`, `uv run create-admin`, `uv run clean`, `uv run migrate-db` and `uv run migrate-from-duckdb` registered as project entry points
- **MCP server** — an optional [MCP server](#mcp-server) that lets Claude look up users through the API and, with a token that allows it, change them once you confirm

---

## Tech Stack

| Layer | Technology |
|---|---|
| Language | Python 3.13+ |
| Package manager | [uv](https://github.com/astral-sh/uv) |
| Web framework | FastAPI |
| Database | PostgreSQL 19 (psycopg 3 and its connection pool) or MySQL 9.7 LTS (PyMySQL, with SQLAlchemy's pool) |
| Migrations | Alembic |
| Validation | Pydantic v2 |
| Password hashing | bcrypt |
| Tokens | PyJWT (HS256) |
| Logging | loguru |
| Testing | pytest + testcontainers, Hypothesis, Playwright (QA) |
| Linting | ruff |
| Type checking | pyright |
| Container | Docker + Kubernetes (Helm) |
| Infrastructure as code | Terraform + kind, Terraform + the GitHub provider |
| AI integration | MCP server (the `mcp` SDK, optional) |

---

## Project Structure

The [map of the project](docs/TREE.md) has every file with what it is for, and a short path to start reading the code.

```
src/
  dummy_user_manager/
    main.py                  # FastAPI app, lifespan (settings check, pool, first admin)
    api/
      dependencies.py        # database, services, current user, admin guard
      middleware.py          # security headers, the size of a body, unexpected errors
      docs.py                # Swagger UI and ReDoc, from pages/
      responses.py           # the error responses each route declares in OpenAPI
      routes/
        users.py             # HTTP route handlers for /users
        auth.py              # HTTP route handlers for /auth
        personal_tokens.py   # HTTP route handlers for /users/me/tokens
        invites.py           # HTTP route handlers for creating and accepting invites
    schemas/
      user.py                # Pydantic request/response models
      personal_token.py      # personal tokens, their scopes and their format
      invite.py              # invites and their format
      common.py              # health and error responses
    services/
      user_service.py        # User rules: hashing, lockout, roles, last admin
      token_service.py       # JWT access tokens, refresh token rotation and revocation
      personal_token_service.py   # personal tokens: limit, last use, revocation
      invite_service.py      # invites: lifetime, single use
      auth_service.py        # login, refresh, logout, current user
    clients/
      pwned_passwords.py     # Pwned Passwords range API (breached password check)
    repositories/
      user_repository.py     # SQL on users
      token_repository.py    # SQL on refresh_tokens (rotation under a row lock)
      personal_token_repository.py   # SQL on personal_access_tokens
      invite_repository.py   # SQL on user_invites
    db/
      connection.py          # connection pool, script connections, wait for the database
      copy.py                # copies every row to a database of the other engine
      database.py            # lends a connection per unit of work, and repeats it after a deadlock
      engines/               # what PostgreSQL and MySQL do differently, one module each
      mysql_ddl.py           # helpers for the MySQL side of the migrations
      migrate.py             # runs the Alembic migrations
      migrations/            # Alembic env.py and versions/ (the schema)
    core/
      config.py              # every setting, read from the environment and checked on startup
      exceptions.py          # Domain exceptions
    utils/
      setup_logger.py        # loguru configuration
    _scripts/
      serve.py               # Uvicorn entry point (uv run serve)
      migrate.py             # alembic upgrade head (uv run migrate)
      seed.py                # Seed 26 dummy users (A-Z)
      create_admin.py        # Create an admin (uv run create-admin)
      clean.py               # Clean caches and logs
      migrate_db.py          # PostgreSQL to MySQL and back (uv run migrate-db)
      migrate_from_duckdb.py # one-off copy of a 2.x DuckDB file (uv run migrate-from-duckdb)
      mcp_server.py          # MCP server entry point (uv run --extra mcp mcp-server)
      mcp_server_http.py     # the same as a service (uv run --extra mcp mcp-server-http)
    mcp_server/
      config.py              # DUM_API_* and DUM_MCP_* settings
      api_client.py          # HTTP client of the API: token and errors
      server.py              # the server and its read-only tools
      http_service.py        # the HTTP service: each caller's token, checks and limits
      write_tools.py         # the tools that change users
      confirmation.py        # the question a person answers before a change
      tool_calls.py          # how a tool calls the API: log, errors, schemas
tests/
  conftest.py
  tls.py                     # a test CA and databases that only take TLS
  test_schemas.py
  test_repository.py
  test_service.py
  test_service_roles.py
  test_tokens.py
  test_personal_tokens.py    # personal tokens, and each scope on every route
  test_invites.py            # users without a password, invites and their races
  test_api.py
  test_errors.py             # 422 and 500 bodies, readiness, OpenAPI responses
  test_concurrency.py        # requests that race, and no connection held while hashing
  test_middleware.py
  test_breached_passwords.py
  test_mcp_server.py
  test_mcp_write_tools.py    # the MCP tools that change users, and the confirmation
  test_mcp_http.py           # the MCP service: callers kept apart, checks and limits
  test_config.py             # settings and the logger
  test_scripts.py            # the CLI entry points
  test_properties.py         # Hypothesis properties of the validators
  test_database.py           # DATABASE_URL and the lifespan on a real pool
  test_engines.py            # what each database needs its own code for, deadlocks and TLS
  test_migrations.py         # Alembic round trip, the schema and its comments
  test_data_dictionary.py    # the README's data model, against the real database
  test_migrate_db.py         # the copy between the two databases, both ways
  test_migrate_from_duckdb.py
  test_compose.py            # what Compose starts for each choice in .env
  test_switch_database.py    # scripts/switch_database.sh, with each step failing
  test_chart.py              # what the Helm chart renders for each choice
  test_pins.py               # database images and uv pinned the same everywhere, and the chart's version
qa/
  conftest.py                # throwaway database, migrate, then the API; writes the report
  report.py                  # renders the QA report (HTML and PNG)
  test_api_qa.py             # end-to-end checks over HTTP
  test_swagger_qa.py         # Swagger UI's Authorize flow in a browser
  test_tls_qa.py             # with --tls: a wrong certificate stops the startup
  test_image_qa.py           # with --image: the three images, and the MCP server in its own
  test_both_qa.py            # with --api both: the Python and the Go API on one database
docker/
  Dockerfile                 # the Python API and the migrations, and the MCP server
  go.Dockerfile              # the Go API
  docker-compose.yml         # the entry point: includes what .env chooses
  docker-compose.base.yml    # what every combination has
  docker-compose.api-*.yml   # the API: python or go
  docker-compose.db-*.yml    # the database: postgresql, mysql or external
  examples/                  # a .env for each combination
charts/
  dummy-user-manager/        # the Helm chart: the only Kubernetes source
    Chart.yaml
    values.yaml              # every setting, commented
    values.schema.json       # validates the values
    templates/               # the API, the databases, the MCP server, the copy, NetworkPolicies, NOTES
infra/
  local/
    cluster/                 # kind cluster for testing the chart (Terraform)
    app/                     # installs the chart on it, any combination (Terraform)
  github/                    # the repository's settings and the main branch's ruleset (Terraform)
scripts/
  switch_database.sh         # moves a Compose install to the other database
  k8s_netpol_check.sh        # tests the chart and its NetworkPolicies on a kind cluster
  k8s_probe.py               # what it runs inside the cluster
  languagetool.sh            # local LanguageTool server for the docs check
  check_text.py              # grammar and spelling of the docs (en, pt-BR and es-419)
  check_docs.py              # links, anchors and the same structure in every language
  text_check.toml            # what the docs check allows
alembic.ini                  # for `uv run alembic revision` during development
docs/
  SESSION_PROMPT.md          # prompt to start a session with an AI assistant
  switch-database-kubernetes.md  # the steps to the other database, with the chart
  eks-rds.md                 # the chart on AWS, with a managed database
  releases/                  # release notes
  qa-v*.png                  # QA reports of past releases
.github/
  workflows/
    ci.yml                   # lint, tests, Helm, Terraform, docs; publishes the images and the chart
    netpol.yml               # the network policy check, on demand
  dependabot.yml             # weekly dependency updates
  FUNDING.yml                # the maintainer's GitHub Sponsors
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

# Configure: copy the example and set JWT_SECRET_KEY and POSTGRES_PASSWORD (DATABASE_URL is
# built from it)
cp .env.example .env
uv run python -c "import secrets; print(secrets.token_urlsafe(48))"   # JWT_SECRET_KEY
uv run python -c "import secrets; print(secrets.token_hex(24))"       # POSTGRES_PASSWORD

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

One command starts everything: the database, the migrations and the API. Docker is all you need (Compose
2.24 or later). Pick a combination, the copy of its example is your `.env`:

| API | Database | Example |
|---|---|---|
| Python (FastAPI) | PostgreSQL | [`python-postgresql.env`](docker/examples/python-postgresql.env), the default |
| Python (FastAPI) | MySQL | [`python-mysql.env`](docker/examples/python-mysql.env) |
| Go | PostgreSQL | [`go-postgresql.env`](docker/examples/go-postgresql.env) |
| Go | MySQL | [`go-mysql.env`](docker/examples/go-mysql.env) |

```bash
cp docker/examples/python-postgresql.env .env   # or another one
openssl rand -hex 32                            # for JWT_SECRET_KEY, in .env
openssl rand -hex 24                            # for the database's password, in .env
# In .env, also fill in ADMIN_NAME, ADMIN_EMAIL and ADMIN_PASSWORD: the first admin

docker compose --env-file .env -f docker/docker-compose.yml up --build
```

The API is at `http://localhost:8000`, and its interactive docs at `http://localhost:8000/docs`.

#### How to choose

| In `.env` | Values | What it decides |
|---|---|---|
| `DUM_API` | `python` (default), `go` | The API. Both give the same answers on the same tables |
| `DUM_DATABASE` | `postgresql` (default), `mysql`, `external` | The database: a container here, or one that already runs somewhere else |
| `COMPOSE_PROFILES` | empty (default), `mcp` | Whether the [MCP server](#run-it-as-a-service) also runs, as a service |

- **The API:** Python reloads by itself when you change the code, and is the one to read first. Go is for a
  small machine: about 6 MB of memory at rest instead of 140 MB, and an image of 18 MB instead of 480 MB. To change
  from one to the other, change `DUM_API` and run the same command again: the users, the passwords and
  the sessions are in the database.
- **The database:** with no preference, PostgreSQL, which takes about 35 MB of memory at rest where MySQL takes
  450 MB. To change it later, with your data, see
  [Move to the other database](#move-to-the-other-database).
- **An external database:** set `DUM_DATABASE=external` and its whole URL in `DATABASE_URL`, which says whether it is
  PostgreSQL or MySQL. Inside a container, `127.0.0.1` is the container itself, not your machine.
  To check the server's certificate, set `PGSSLMODE=verify-full` and `PGSSLROOTCERT` on PostgreSQL, or `MYSQL_SSL_CA` on
  MySQL, with the absolute path of the CA on your machine: Compose mounts the file.
- **The data** stays in a volume, `pgdata` or `mysqldata`: `down` keeps it, and `down -v` deletes it.
- **`--env-file .env` is needed:** Compose would otherwise look for `docker/.env`, and the passwords are written
  only in `.env`.

### Run on MySQL

The API also runs on MySQL 9.7 LTS, with the same behavior: the scheme of `DATABASE_URL` picks the
database, and nothing else changes. With Docker, see [Run with Docker](#run-with-docker). From source, only
these steps are different. MariaDB is not supported.

```bash
# In .env, set DUM_DATABASE=mysql and MYSQL_PASSWORD, and replace the DATABASE_URL line with this
# one, after the password
# DATABASE_URL=mysql://dum:${MYSQL_PASSWORD}@127.0.0.1:3306/dummy_user_manager

# Start MySQL (the compose service, on 127.0.0.1:3306); the first boot takes a few seconds
docker compose --env-file .env -f docker/docker-compose.yml up -d mysql

# Then the same as with PostgreSQL
uv run --env-file .env migrate
uv run --env-file .env create-admin
uv run serve
```

- **TLS:** set `MYSQL_SSL_CA` to the file with the server's CA certificate, and the certificate and the
  server's name are checked. Without it, the connection is still encrypted, but whoever answers is
  trusted. A server without TLS is refused (MySQL has it on by default). The URL takes no options.
- **Migrations:** MySQL cannot undo a schema change. If `migrate` stops halfway, run it again: it
  finishes what is missing. On both databases, it waits at most 10 seconds for a table that another
  transaction is using, since the API waits behind it. Then it stops with an error: end that transaction, which is
  often one that somebody left open in a database client, or a backup, and run it again.
- **From DuckDB:** `migrate-from-duckdb` copies into PostgreSQL only. To go on to MySQL, see the next
  section.

### Move to the other database

`migrate-db` copies all the data from PostgreSQL to MySQL, or from MySQL to PostgreSQL: users, refresh
tokens, personal tokens and invites, with the same IDs, password hashes, states and times. Nobody
has to log in again or ask for a new token, as long as `JWT_SECRET_KEY` stays the same.

#### With Docker Compose

With the API running, one script does the whole move:

```bash
scripts/switch_database.sh local      # to the other database, in a container here
scripts/switch_database.sh external   # to one that runs somewhere else: it asks for the URL
```

- **What it does:** it starts the new database, creates its tables and makes every check with the API still up.
  Then it says how long the API will be down and asks once. If you say yes, it stops the API, copies the data,
  compares every row, points `.env` to the new database and starts the API on it.
- **If anything fails**, or you press Ctrl-C, `.env` goes back to what it was, and the API starts on the old database.
  The one exception: if somebody already wrote to the new database, it stays there, because going back would
  lose that.
- **The old database is only read and never deleted.** The script stops its container at the end and says where
  its data is.
- **The URL** is typed and not shown, or comes from a file with `--url-file`. It is never an argument: other users
  of the machine could see it. If the new server's certificate is to be checked, set the CA in `.env` first, as in
  [How to choose](#how-to-choose).
- **Moving back later:** the old database still has the old data, and rows are never merged, so the script refuses it and
  shows the command that deletes it.
- **How long it takes:** with few users, about 10 seconds without the API. The copy itself took 22 to 40 seconds with
  100,000 users and 360,000 tokens and invites.

#### By hand

1. Stop the API, every replica of it. What it writes after the copy starts is left behind.
2. In `.env`, rename the `DATABASE_URL` line to `SOURCE_DATABASE_URL` and write a new `DATABASE_URL` for the
   new, empty database. If the old line was never changed, it uses `POSTGRES_PASSWORD`: keep that one too.
3. Create the schema, check and copy:

   ```bash
   uv run --env-file .env migrate              # the schema, on the new database
   uv run --env-file .env migrate-db --check   # every check, and nothing written
   uv run --env-file .env migrate-db           # the copy
   ```

4. Start the API, see that it works, and remove `SOURCE_DATABASE_URL` from `.env`: it still has the old
   database's password.

- **All or nothing:** the copy is one transaction, and before it commits every row is read back and
  compared. The old database is only read, so going back is a matter of the old URL, without what was
  written to the new one since.
- **Running it again:** if the new database already has exactly the same rows, there is nothing to do and the
  exit code is 0. If it has anything else, the copy is refused: rows are never merged. One login on the
  new database is enough for that, since it stores a token.
- **Started the API too early?** With the `ADMIN_*` variables set, it creates an admin, and the new database is
  no longer empty. Drop it, create it again and go back to step 3.
- **Same version:** both databases need the schema of the version you are running. If the old one is
  behind, run `migrate` on it first.
- **What does not fit:** PostgreSQL has no limit for a text and MySQL does. A value that is too long is
  refused before anything is written, and the error has the column and the ID of the row, never the value. Nothing
  that the API accepts is too long.
- **Exit codes**, with `--check` too: 0 when the rows were copied, could be, or were already there; 1 when the
  copy was refused or failed; 2 for an option that does not exist.
- **Two databases of the same kind:** use `pg_dump` or `mysqldump`.

### Run on Kubernetes

The Helm chart in `charts/dummy-user-manager` installs any combination, with the same choices as Docker
Compose. Every value is commented in its `values.yaml`, and a typo, a wrong type or two choices that do
not fit stop it with a message. Needs Helm 3.14 and Kubernetes 1.29, or later.

```bash
# The namespace, labeled to enforce the Pod Security "restricted" profile (a chart does not own
# its namespace)
kubectl create namespace dummy-user-manager
kubectl label namespace dummy-user-manager \
  pod-security.kubernetes.io/enforce=restricted pod-security.kubernetes.io/warn=restricted

# The API's key and the first admin, from a file, so that no secret is in a command
umask 077
cat > api.env <<EOF
JWT_SECRET_KEY=$(openssl rand -hex 32)
ADMIN_NAME=Ana Admin
ADMIN_EMAIL=ana@example.com
ADMIN_PASSWORD=$(openssl rand -hex 12)Aa!1
EOF
grep ADMIN_PASSWORD api.env   # keep it: you log in with it
kubectl -n dummy-user-manager create secret generic dum-api --from-env-file=api.env && rm api.env

# From the chart each release publishes to GHCR (it already points at that repository's images)
helm install dummy-user-manager oci://ghcr.io/<owner>/charts/dummy-user-manager \
  --version <version> --namespace dummy-user-manager --set auth.existingSecret=dum-api --wait

# Open http://127.0.0.1:8000/docs and log in
kubectl -n dummy-user-manager port-forward svc/dummy-user-manager 8000:80
```

That is the Python API on PostgreSQL, in the cluster. To install from this repository instead of GHCR,
use the folder `charts/dummy-user-manager` and add `--set image.repository=ghcr.io/<owner>/<repo>`: it has
no default, so that a project made from the template never pulls someone else's image.

#### The choices on Kubernetes

Set them when you install, or in an upgrade later:

| Value | In Compose | Values |
|---|---|---|
| `api.implementation` | `DUM_API` | `python` (default), `go` |
| `database.engine` | `DUM_DATABASE` | `postgresql` (default), `mysql`. For an external database, what its URL says |
| `database.mode` | `DUM_DATABASE=external` | `local` (default), in the cluster; `external`, one that runs somewhere else |
| `mcp.enabled` | `COMPOSE_PROFILES=mcp` | `false` (default), `true`: also runs the [MCP server](#run-it-as-a-service) |
| `auth.existingSecret` | `JWT_SECRET_KEY` and `ADMIN_*` | The Secret made above. Empty: the chart generates the key |
| `postgresql.auth.existingSecret`, `mysql.auth.existingSecret` | `POSTGRES_PASSWORD`, `MYSQL_PASSWORD` | A Secret with the password. Empty: the chart generates it |
| `externalDatabase.existingSecret` | `DATABASE_URL` | A Secret with the whole URL |
| `externalDatabase.tls.existingSecret` | `PGSSLROOTCERT`, `MYSQL_SSL_CA` | A Secret with the CA of the server |
| `mcp.allowedHosts` | `DUM_MCP_ALLOWED_HOSTS` | The public names of the MCP server |
| `config` | the variables of the same name | `LOG_LEVEL`, `MAX_LOGIN_ATTEMPTS` and the others in [Configuration](#configuration) |

For example, the Go API on MySQL, with the MCP server:

```bash
helm install dummy-user-manager oci://ghcr.io/<owner>/charts/dummy-user-manager \
  --version <version> --namespace dummy-user-manager --set auth.existingSecret=dum-api --wait \
  --set api.implementation=go --set database.engine=mysql --set mcp.enabled=true
```

- **To change one later**, upgrade with it, and the rest stays as it was. From one API to the other no
  request is lost:

  ```bash
  helm upgrade dummy-user-manager oci://ghcr.io/<owner>/charts/dummy-user-manager \
    --version <version> --namespace dummy-user-manager --wait \
    --reset-then-reuse-values --set api.implementation=go
  ```

  The other database starts empty, so the chart refuses to go there without the data:
  [Move to the other database on Kubernetes](docs/switch-database-kubernetes.md) has the steps.
- **The images** are `image.repository`, the same with `-go` and the same with `-mcp`, and the tag is the
  chart's `appVersion`. `image`, `api.goImage` and `mcp.image` change each one, or pin it by digest. The chart
  refuses `latest`.
- **Each pod migrates first**, in an init container that is always the Python image, and two replicas roll one
  at a time. A PodDisruptionBudget keeps one up during a node drain. If a pod stays in `Init:Error`, the reason is
  in `kubectl -n dummy-user-manager logs deploy/dummy-user-manager -c migrate`.
- **The first admin**, when it was not in the Secret: the notes that Helm prints say how to create it.
  Once it exists, remove the `ADMIN_*` keys from the Secret.
- **The MCP server** is on the Service `dummy-user-manager-mcp`, port 80, path `/mcp`. For people outside, put an
  ingress with `https` in front of it, one that keeps the `Host` header, and its name in `mcp.allowedHosts`.
- **A service account:** the pods use the namespace's default one, without its token. `serviceAccount.create=true`
  makes one for them, and `serviceAccount.name` uses yours.
- **IPv4, IPv6 or both:** the same values work in any cluster.

#### Database in the cluster (`database.mode=local`, the default)

The chart runs PostgreSQL or MySQL as a one-replica StatefulSet of the official image (pinned by tag and
digest), with a 1Gi PersistentVolumeClaim on the cluster's default StorageClass
(`postgresql.persistence` or `mysql.persistence`), a headless Service and its own NetworkPolicy. A cluster
without a default StorageClass leaves the claim `Pending`. The claim survives `helm uninstall`; deleting the
namespace deletes it, and the data with it.

The secrets that you do not give are generated on the first install and read back with
`lookup` on every upgrade, so they never change. The database's Secret is kept on uninstall too,
since the data volume was initialized with that password. **`lookup` does not work with
`helm template` nor with Argo CD**, which render without a cluster: there, every render would
generate new secrets. Create them all yourself and pass their names:

```bash
umask 077
echo "postgres-password=$(openssl rand -hex 24)" > database.env   # or mysql-password=
kubectl -n dummy-user-manager create secret generic dum-password --from-env-file=database.env
echo "DUM_MCP_STATE_KEY=$(openssl rand -hex 32)" > mcp.env        # only with mcp.enabled
kubectl -n dummy-user-manager create secret generic dum-mcp --from-env-file=mcp.env
rm database.env mcp.env

# and then, next to auth.existingSecret=dum-api:
#   --set postgresql.auth.existingSecret=dum-password   (or mysql.auth.existingSecret)
#   --set mcp.existingSecret=dum-mcp
```

The password goes into `DATABASE_URL` as is, so keep it to letters and digits. One instance,
no replicas, no failover, no backups: fine for a demo. For PostgreSQL in the cluster in
production, run an operator such as [CloudNativePG](https://cloudnative-pg.io/) (replicas,
failover, backups, TLS) and connect to it with `database.mode=external`; the chart does not
install it for you.

#### External database (`database.mode=external`)

For a managed PostgreSQL or MySQL, an operator, or any database outside the chart. No database is
rendered; the URL comes from a Secret (never from values), and the chart fails fast without it. On AWS,
follow [EKS and RDS](docs/eks-rds.md).

```bash
# The whole URL, in a file with this one line:
#   database-url=postgresql://dum:<password>@db.example.com:5432/dummy_user_manager
# or, for MySQL:
#   database-url=mysql://dum:<password>@db.example.com:3306/dummy_user_manager
kubectl -n dummy-user-manager create secret generic dum-database --from-env-file=url.env && rm url.env
# The CA that signed the server's certificate
kubectl -n dummy-user-manager create secret generic dum-database-ca --from-file=ca.crt=./ca.pem

helm install dummy-user-manager oci://ghcr.io/<owner>/charts/dummy-user-manager \
  --version <version> --namespace dummy-user-manager --set auth.existingSecret=dum-api --wait \
  --set database.mode=external \
  --set database.engine=postgresql \
  --set externalDatabase.existingSecret=dum-database \
  --set externalDatabase.tls.existingSecret=dum-database-ca \
  --set 'externalDatabase.cidrs={10.20.0.5/32}'
```

- **TLS:** with `externalDatabase.tls.existingSecret`, the CA is mounted read-only and the server's
  certificate and name are checked, by the API and by the migrations (`PGSSLMODE=verify-full` and
  `PGSSLROOTCERT`, or `MYSQL_SSL_CA`). Leave `sslmode` out of a PostgreSQL URL, where it would take precedence; a
  MySQL one takes no options. Without a CA nothing proves that the server is the right one: fine for a
  test, not for production.
- **Network:** the API's NetworkPolicy allows the engine's port, 5432 or 3306 (`externalDatabase.port` for
  another), only to `externalDatabase.cidrs`, required while `networkPolicy.enabled`. A NetworkPolicy filters by IP,
  never by host name: for a managed database whose address can change, give its subnets, or use a
  network plugin with FQDN policies (see [Security](#security)).

#### Upgrading from the raw manifests (`k8s/`)

`helm install` does not adopt objects that `kubectl apply` created, and the label selectors
changed (to the standard `app.kubernetes.io/*` labels), so the old objects go first. The data and
the secrets stay: the chart's StatefulSet, with the release named `dummy-user-manager`, claims the
same `data-dummy-user-manager-postgres-0` volume.

```bash
# Everything but the Secrets and the PostgreSQL volume (a StatefulSet leaves its claims behind)
kubectl -n dummy-user-manager delete --ignore-not-found deployment/dummy-user-manager \
  statefulset/dummy-user-manager-postgres service/dummy-user-manager \
  service/dummy-user-manager-postgres configmap/dummy-user-manager-config \
  networkpolicy/dummy-user-manager networkpolicy/dummy-user-manager-postgres

# The same release name, and the old Secrets: same password, same JWT key (nobody is signed out).
# The chart builds DATABASE_URL itself; the old Secret's one is overridden.
helm install dummy-user-manager charts/dummy-user-manager --namespace dummy-user-manager \
  --set image.repository=ghcr.io/<owner>/dummy-user-manager \
  --set postgresql.auth.existingSecret=dummy-user-manager-postgres \
  --set postgresql.auth.existingSecretKey=POSTGRES_PASSWORD \
  --set auth.existingSecret=dummy-user-manager-secrets
```

The API is down between the delete and the rollout. The namespace keeps its labels; add the Pod
Security ones if they are missing (see [Run on Kubernetes](#run-on-kubernetes)).

Coming straight from 2.0.0, there is no PostgreSQL Secret yet: leave the two `postgresql.auth` lines
out, and the chart generates the password. Copy the DuckDB file out first (next section).

### Upgrading from 3.x with Docker

Nothing changes in `.env`: with none of the new variables, it is still the Python API on PostgreSQL, with the same
volume. Get the new code and run the same command:

```bash
git pull
docker compose --env-file .env -f docker/docker-compose.yml up --build
```

The users, the passwords and the sessions go on as they were. The API is down for about 10 seconds. After that you can
choose the Go API or MySQL, as in [How to choose](#how-to-choose).

- **If `migrate` stops** because a table is in use, end the transaction that somebody left open on the database and run
  the command again. Nothing was changed.
- **What is new for whoever calls the API:** a body over 16 KB is refused with a 413, and headers over about 16 KB
  with a 400. The log no longer has a line for each request.
- **The MCP server** no longer logs in with an email and a password: create a [personal token](#personal-tokens) and
  set `DUM_API_TOKEN` in the host's configuration.
- **Going back to 3.x:** if you moved to MySQL, move back to PostgreSQL first. The old version does not know the new tables, so
  undo them while the new code is still there. This deletes the personal tokens and the invites. A user without a password keeps one that nobody
  knows, until an admin sets another:

  ```bash
  docker compose --env-file .env -f docker/docker-compose.yml stop api
  docker compose --env-file .env -f docker/docker-compose.yml run --rm migrate \
    python -c "from dummy_user_manager.db import downgrade; downgrade(revision='0001')"
  git checkout v3.0.0
  docker compose --env-file .env -f docker/docker-compose.yml up --build
  ```

### Upgrading from 3.x with Helm

Your values stay as they are: with none of the new ones, it is still the Python API on PostgreSQL. Needs Helm
3.14 or later:

```bash
helm upgrade dummy-user-manager oci://ghcr.io/<owner>/charts/dummy-user-manager \
  --version <version> --namespace dummy-user-manager --reset-then-reuse-values --wait
```

The users, the passwords, the sessions, the generated Secrets and the PostgreSQL volume go on as they were. After
that you can choose the Go API, MySQL or the MCP server, as in
[The choices on Kubernetes](#the-choices-on-kubernetes).

- **How long:** about 35 seconds in a test cluster. With PostgreSQL in the cluster, its pod restarts once, and for
  about 7 of them nobody can log in nor be looked up. Besides that, the pods of 3.x refuse a few requests as they leave. Later
  upgrades do neither: the database restarts only for a new image of its own.
- **Not with `--reuse-values`:** it leaves out the values that 3.x did not have, and the chart says so and stops.
- **If a pod stays in `Init:Error`**, a table is probably in use: end the transaction that somebody left open on the
  database, and the pod tries again by itself. The log of its `migrate` container has the reason, and the old pods
  go on answering.
- **Until every pod is new**, create no user without a password: a pod of 3.x does not know what that is.
- **What is new for whoever calls the API, and for the MCP server**, is the same as
  [with Docker](#upgrading-from-3x-with-docker).
- **Going back to 3.x** takes a step before `helm rollback`, which alone never finishes: the old version does not know the new
  tables, its pods stay in `Init:Error`, and the new ones go on answering. (Already ran it? The steps below still work, on a pod that is `Running`.) If you moved to MySQL, move back first, and if
  you chose Go, go back to Python. Then undo the tables, which deletes the personal tokens and the invites, and roll
  back at once. The API is down for about 20 seconds:

  ```bash
  kubectl -n dummy-user-manager exec deploy/dummy-user-manager -c api -- /app/.venv/bin/python \
    -c "from dummy_user_manager.db import downgrade; downgrade(revision='0001')"
  helm history dummy-user-manager --namespace dummy-user-manager    # the last revision with 3.x
  helm rollback dummy-user-manager <revision> --namespace dummy-user-manager --wait
  ```

### Upgrading from 2.x

3.0.0 replaces DuckDB with PostgreSQL. Nothing moves by itself:

1. **Configuration:** `DB_PATH` is gone; set `DATABASE_URL`
   (`postgresql://user:password@host:5432/database`). On Kubernetes, the Helm chart builds it
   (in-cluster database) or reads it from a Secret (external database): see
   [Run on Kubernetes](#run-on-kubernetes).
2. **Schema:** the API no longer creates tables on startup. Run `uv run migrate` (Alembic) before
   starting it, and after every upgrade; compose and the Kubernetes init container do it for you.
3. **Data:** copy the users and refresh tokens of your DuckDB file, once, into the migrated
   database. Ids, password hashes and sessions are kept, and running it again copies nothing twice:

   ```bash
   uv run --env-file .env --extra duckdb migrate-from-duckdb data/users.duckdb
   ```

   On Kubernetes, 2.0.0 kept the DuckDB file in the node's `hostPath` directory
   (`<LOCAL_PATH>/data`): copy it from there, or with `kubectl cp` from the old pod, before you
   delete the old deployment. Then run the command from your machine, with a port-forward to
   PostgreSQL.
4. **Network:** 2.0.0 had no NetworkPolicy; the chart adds one to the API and one to PostgreSQL. Only
   port 8000 of the API accepts traffic, and it can reach only the database, DNS and public HTTPS
   (the breached password check).
5. **Image tags:** CI no longer publishes `latest`; pin a version (`:3.0.0`).
6. **Kubernetes:** the `k8s/` manifests became a Helm chart; see
   [Upgrading from the raw manifests](#upgrading-from-the-raw-manifests-k8s).

---

## Using this template

This repository is a GitHub template: **Use this template** creates a new repository with its files
and none of its history. The code names no owner: CI publishes the images to
`ghcr.io/<owner>/<repo>` (Python), `-go` and `-mcp`, and the chart to `oci://ghcr.io/<owner>/charts`, both taken from the
repository it runs in, and the Helm chart has no default image. A few files do name the
maintainer, though. In your new repository:

- [ ] **Funding:** `.github/FUNDING.yml` points to the maintainer's GitHub Sponsors. Put your own
  account there or delete the file, and do the same with the [Support](#support) section.
- [ ] **Links:** the CI badge and the `git clone` URL point to this repository in all three languages
  (`README.md`, `README.pt-BR.md` and `README.es-419.md`); change them to yours.
- [ ] **License and security contact:** replace the copyright line in `LICENSE`. `SECURITY.md` and its
  two translations ask for a private report to the repository owner: turn on private
  vulnerability reporting in the repository's security settings, or write a contact there.
- [ ] **Secrets:** generate your own `JWT_SECRET_KEY` for each environment (at least 32
  characters), never one from an example:

  ```bash
  uv run python -c "import secrets; print(secrets.token_urlsafe(48))"
  ```

- [ ] **Pwned Passwords User-Agent:** there is nothing to set. The breached password check sends
  the installed package's name and version (`dummy-user-manager/<version>`). To have it name your
  project, rename the distribution (`name` in `pyproject.toml`) and the
  `src/dummy_user_manager` package too, since the name is looked up through the package, then run
  `uv lock`; or change `default_user_agent()` in `clients/pwned_passwords.py`.
- [ ] **GHCR publishing:** keep GitHub Actions enabled. The jobs that publish ask for
  `packages: write` themselves, so the default read-only token permission is enough; in an
  organization, its policy must allow Actions to publish packages. The first push creates the images
  and the chart as private packages: make them public in each package's settings, or give the
  cluster a pull secret (`imagePullSecrets` in the chart's values).
- [ ] **Image repository:** when you install the chart from your copy, set `image.repository` to
  your image (`ghcr.io/<owner>/<repo>`); the chart refuses to render without it. The chart that CI
  publishes already has it set. Docker Compose builds and tags a local image, so it needs no change.
- [ ] **Versions:** the version lives in `pyproject.toml`, the FastAPI app in `main.py`, and the
  chart's `version` and `appVersion` in `charts/dummy-user-manager/Chart.yaml`. Reset them
  together if you want to start your own numbering (and run `uv lock`): the release tag (`vX.Y.Z`) must
  match the chart, or CI refuses to publish it.
- [ ] **GitHub settings:** `infra/github/terraform.tfvars` holds this repository's owner, name,
  description, homepage and topics, and `is_template = true`; put yours, and delete the
  `main_ruleset_id` line unless your default branch already has a ruleset (then put its ID). Check
  `main.tf` too: it mirrors this repository (public, wiki, discussions and every merge method on).
  Run `terraform plan`, review it, and only then `terraform apply` (see
  [GitHub settings](#github-settings-infragithub)). Not using it? Delete `infra/github/` and its
  lines in `ci.yml` and `dependabot.yml`.
- [ ] **Dependabot:** `.github/dependabot.yml` opens weekly grouped updates for uv, GitHub Actions,
  the Docker images, the Helm chart and the Terraform providers; keep it, change the schedule, or
  remove what you do not use. No `CODEOWNERS` file ships; add one if you want required reviewers.
- [ ] **History:** `docs/releases/` and the `docs/qa-v*.png` reports belong to this project's
  releases. Keep them as examples, or remove them and the [QA](#qa-1) section.

---

## API Reference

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
- Logging in deletes the user's expired refresh tokens from the database.
- Every request reads the user again, so a blocked, inactive or deleted user loses access at once,
  even with a valid access token.
- A wrong password gets the same `401` whether the email is unknown or the user is blocked or
  inactive; the `403` for a blocked or inactive user only comes with the right password. So the
  API does not reveal which accounts exist, nor their state.

### Personal tokens

A program, such as the [MCP server](#mcp-server), should not hold your password. Log in and create a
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
  "is_pending": false,
  "created_at": "2026-03-20T21:00:00Z",
  "updated_at": "2026-03-20T21:00:00Z"
}
```

### Users without a password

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
  -H "Content-Type: application/json" -d '{"invite": "dum_inv_...", "password": "Secret@123"}'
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
password, `PUT /users/me/password`, an accepted invite, and the first admin), the API checks it against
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
| `400 Bad Request` | Wrong current password on a password change; the invite does not work |
| `401 Unauthorized` | Invalid email or password; missing, invalid, expired or revoked token |
| `403 Forbidden` | User is blocked or inactive (at login, only with the right password); route is for admins only; the personal token does not allow it |
| `404 Not Found` | User does not exist; you have no personal token with this ID |
| `409 Conflict` | Email already registered; the action would leave no admin who can log in; you already have 20 personal tokens; an invite for a user who has a password, is blocked or is inactive |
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

---

## Data Model

Four tables: the users, the two kinds of token and the invites. The migrations in
`src/dummy_user_manager/db/migrations/` create them, and the API never creates nor changes a table.
PostgreSQL and MySQL have the same tables and columns, each in its own types.

Each description below starts with the comment that the table or the column has in the database, so a client
or a data catalog shows it too: `\d+ users` in psql, `SHOW FULL COLUMNS FROM users` in MySQL. The comment of
a table has `dummy-user-manager:` before it, which is how the MySQL migrations know their own tables.

- **Can be empty** says whether the column takes `NULL`, and what `NULL` means there.
- **Default** is what the database puts in when nothing is sent, as PostgreSQL writes it. For the current time
  MySQL has `CURRENT_TIMESTAMP(6)`.
- **IDs** are random UUIDs, made by the API. MySQL keeps them as 16 bytes: `BIN_TO_UUID(id)` makes them readable.
- **Times** are in UTC. PostgreSQL knows that, and shows them in the time zone of your session. MySQL's have no
  time zone: read them as UTC.

### `users`

One row per user of the API, including those who cannot log in now. An admin creates them, and so do `create-admin`,
the `ADMIN_*` variables and `seed`. Only an admin deletes one, for good, and their tokens and invite go along.
Inactivating keeps the row.

| Column | PostgreSQL | MySQL | Can be empty | Default | What it is |
|---|---|---|---|---|---|
| `id` | `UUID` | `BINARY(16)` | No | `gen_random_uuid()`, on PostgreSQL only | Random UUID of the user, to which the other tables point. Primary key; it never changes. |
| `name` | `TEXT` | `VARCHAR(255)` | No | - | Full name: at least first and last. Letters and spaces, accents included. It may repeat. |
| `email` | `TEXT` | `VARCHAR(320)` | No | - | What the user logs in with, in lowercase; no two users have the same. The index on `lower(email)` makes sure, even if something else writes to the table. |
| `password` | `TEXT` | `VARCHAR(255)` | No | - | bcrypt hash, never the password itself. A pending user has one too, of a random secret that is thrown away. |
| `role` | `TEXT` | `VARCHAR(16)` | No | `'user'` | An admin manages every user; a user, only their own account. `admin` or `user`, and the database refuses anything else. |
| `is_active` | `BOOLEAN` | `TINYINT(1)` | No | `true` | False when an admin turned the account off. Until an admin reactivates them, the user cannot log in nor use a token. Their refresh tokens are cancelled for good. |
| `is_blocked` | `BOOLEAN` | `TINYINT(1)` | No | `false` | True after too many wrong passwords in a row, until an admin unblocks the user. Meanwhile, the user cannot log in nor use a token. It never happens to the last admin who can log in. |
| `failed_login_attempts` | `INTEGER` | `INT` | No | `0` | Wrong passwords in a row; back to 0 at a login or when an admin unblocks the user. Reactivating does it too. At `MAX_LOGIN_ATTEMPTS` the user is blocked. Never negative. It does not count while the user is blocked, inactive or pending. |
| `created_at` | `TIMESTAMPTZ` | `DATETIME(6)` | No | `now()` | When the user was created; stored in UTC. |
| `updated_at` | `TIMESTAMPTZ` | `DATETIME(6)` | No | `now()` | Last change to the user. A login counts; a wrong password, only when it blocks the user. Stored in UTC. The API sets it, not a trigger: a change made by hand has to set it too. |
| `is_pending` | `BOOLEAN` | `TINYINT(1)` | No | `false` | True until the user has a password, set with an invite or by an admin. See [Users without a password](#users-without-a-password). |

### `refresh_tokens`

One row per refresh token, which renews a login without the password and works once. A login creates one, and so
does each renewal. The next login of the same user deletes their expired ones. Access tokens are not here nor in
any other table: the API checks their signature.

| Column | PostgreSQL | MySQL | Can be empty | Default | What it is |
|---|---|---|---|---|---|
| `token_hash` | `TEXT` | `VARCHAR(64)` | No | - | SHA-256 of the token. The token itself is never stored. Primary key: a token is always looked up by its hash. |
| `user_id` | `UUID` | `BINARY(16)` | No | - | Who logged in; deleting the user deletes the token. |
| `expires_at` | `TIMESTAMPTZ` | `DATETIME(6)` | No | - | The token stops working at this moment; stored in UTC. `REFRESH_TOKEN_EXPIRE_DAYS` after it was created. |
| `revoked_at` | `TIMESTAMPTZ` | `DATETIME(6)` | Yes: not used nor cancelled | - | When the token was used or cancelled, empty if neither happened; stored in UTC. A logout, a new password and an inactivation cancel it, and so does somebody using an old token again. |
| `created_at` | `TIMESTAMPTZ` | `DATETIME(6)` | No | `now()` | When the token was created; stored in UTC. |

### `personal_access_tokens`

One row per personal token, with which a program calls the API as its owner. The owner creates it. When they create
another one, their expired and revoked ones are deleted. Nobody has more than 20 that work.

| Column | PostgreSQL | MySQL | Can be empty | Default | What it is |
|---|---|---|---|---|---|
| `id` | `UUID` | `BINARY(16)` | No | `gen_random_uuid()`, on PostgreSQL only | Random UUID that names the token in lists and logs; it gives no access. Primary key. |
| `user_id` | `UUID` | `BINARY(16)` | No | - | The owner, as whom the token acts; deleting the user deletes the token. |
| `name` | `TEXT` | `VARCHAR(100)` | No | - | Label chosen by the owner; it may repeat. 1 to 100 characters. |
| `token_hash` | `TEXT` | `VARCHAR(64)` | No | - | SHA-256 of the token. The token itself is never stored. No two are the same. |
| `scope` | `TEXT` | `VARCHAR(16)` | No | - | What the token may do: read only looks, read:write also changes. `read` or `read:write`, and the database refuses anything else. The API fills in `read` when none is sent. |
| `expires_at` | `TIMESTAMPTZ` | `DATETIME(6)` | No | - | The token stops working at this moment; stored in UTC. 1 to 365 days after it was created, 90 when the owner does not say. |
| `last_used_at` | `TIMESTAMPTZ` | `DATETIME(6)` | Yes: never used | - | Last use, up to 5 minutes behind, empty if never used; stored in UTC. Writing it on every request would make every read write too. |
| `revoked_at` | `TIMESTAMPTZ` | `DATETIME(6)` | Yes: not cancelled | - | When the owner cancelled the token, empty if they did not; stored in UTC. A new password does not cancel it. |
| `created_at` | `TIMESTAMPTZ` | `DATETIME(6)` | No | `now()` | When the token was created; stored in UTC. |

### `user_invites`

At most one invite per user without a password, to set the first one. An admin asks for it. The row goes away when the
invite is used, when another one replaces it, when an admin sets the password, and when the user is inactivated or
deleted. An expired one stays until one of these happens.

| Column | PostgreSQL | MySQL | Can be empty | Default | What it is |
|---|---|---|---|---|---|
| `user_id` | `UUID` | `BINARY(16)` | No | - | Who the invite is for; deleting the user deletes the invite. Primary key, so nobody has two. |
| `invite_hash` | `TEXT` | `VARCHAR(64)` | No | - | SHA-256 of the invite. The invite itself is never stored. No two are the same. |
| `expires_at` | `TIMESTAMPTZ` | `DATETIME(6)` | No | - | The invite stops working at this moment; stored in UTC. 24 hours after it was created. |
| `created_at` | `TIMESTAMPTZ` | `DATETIME(6)` | No | `now()` | When the invite was created; stored in UTC. |

### Indexes and foreign keys

MySQL calls every primary key `PRIMARY`; the rest have the same name in both.

| Index | On | Why |
|---|---|---|
| `users_pkey` | `users (id)` | Primary key. |
| `users_email_key` | `users (lower(email))`, unique | Finds the user at a login, and refuses a second one with the same email, in capitals or not, even when two requests arrive together. |
| `users_role_idx` | `users (role)`, on MySQL only | Finds the admins. To check who is the last admin, the API locks the admins, and MySQL locks every row it goes through: without this index, every user. |
| `refresh_tokens_pkey` | `refresh_tokens (token_hash)` | Primary key. |
| `refresh_tokens_user_id_idx` | `refresh_tokens (user_id)` | Finds the tokens of a user, to cancel or delete them. |
| `personal_access_tokens_pkey` | `personal_access_tokens (id)` | Primary key. |
| `personal_access_tokens_token_hash_key` | `personal_access_tokens (token_hash)`, unique | Finds the token of each request. |
| `personal_access_tokens_user_id_idx` | `personal_access_tokens (user_id)` | Finds the tokens of a user, to list, count or delete them. |
| `user_invites_pkey` | `user_invites (user_id)` | Primary key. |
| `user_invites_invite_hash_key` | `user_invites (invite_hash)`, unique | Finds the invite that somebody is accepting. |

| Foreign key | From | To | Why |
|---|---|---|---|
| `refresh_tokens_user_id_fkey` | `refresh_tokens (user_id)` | `users (id)` | No session is left for a user who is gone. |
| `personal_access_tokens_user_id_fkey` | `personal_access_tokens (user_id)` | `users (id)` | No program goes on acting as a user who is gone. |
| `user_invites_user_id_fkey` | `user_invites (user_id)` | `users (id)` | No invite is left for a user who is gone. |

All three are `ON DELETE CASCADE`: deleting a user deletes these rows in the same statement.

---

## Configuration

All configuration is done via environment variables. `uv run serve` and Docker Compose also read
the `.env` file when there is one (see `.env.example`); the other scripts read it through
`uv run --env-file .env`. On Kubernetes, the Helm chart puts them in a ConfigMap (its `config`
values) and the secrets in Secrets.
The MCP server's variables are in [MCP Server](#configuration-1).

| Variable | Default | Description |
|----------|---------|-------------|
| `DATABASE_URL` | **required** | Database URL, whose scheme picks the database: `postgresql://user:password@host:5432/database` or `mysql://user:password@host:3306/database`. Keep the password to letters and digits, or URL-encode it. Never logged |
| `SOURCE_DATABASE_URL` | — | Only for `migrate-db`: the database to copy from, in the same format. `DATABASE_URL` is the one to copy to |
| `JWT_SECRET_KEY` | **required** | Key that signs the access tokens, at least 32 characters |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `15` | Access token lifetime |
| `REFRESH_TOKEN_EXPIRE_DAYS` | `7` | Refresh token lifetime |
| `ADMIN_NAME`, `ADMIN_EMAIL`, `ADMIN_PASSWORD` | — | Optional: create this admin on startup when no admin exists |
| `LOGS_PATH` | resolved via `__file__` to `<project-root>/logs` | Directory for log files |
| `LOG_LEVEL` | `INFO` | Logging level: `DEBUG`, `INFO`, or `WARNING` |
| `HOST` | `127.0.0.1` | Server host. `uv run serve` listens only on this machine; the Docker images and Compose set `0.0.0.0`. `::` is every address, IPv4 and IPv6, which the Helm chart sets |
| `PORT` | `8000` | Server port, from 1 to 65535 |
| `RELOAD` | `false` | Enable hot reload (development only) |
| `MAX_LOGIN_ATTEMPTS` | `5` | Failed attempts before a user is blocked (never the last admin who can log in) |
| `BREACHED_PASSWORD_CHECK` | `enforce` | Breached password check when a password is set: `off`, `warn` (log only) or `enforce` (refuse with 422). Needs outbound HTTPS to `api.pwnedpasswords.com` |
| `MYSQL_SSL_CA` | — | MySQL only: file with the CA certificate of the server, whose certificate and name are then checked. PostgreSQL has `PGSSLMODE` and `PGSSLROOTCERT` |
| `POSTGRES_PASSWORD`, `MYSQL_PASSWORD` | — | Docker Compose and `.env` only: the password of the database in the container, written once; compose and `.env` build `DATABASE_URL` from it. Letters and digits only |
| `DUM_API`, `DUM_DATABASE`, `COMPOSE_PROFILES` | `python`, `postgresql`, empty | Docker Compose only: what it starts. See [How to choose](#how-to-choose) |

---

## Code Quality

```bash
uv run pytest                 # run tests
uv run pytest --cov           # with branch coverage per file (fails under 97%)
uv run ruff check .           # lint
uv run ruff format --check .  # format
uv run codespell              # English spelling
uv run pyright                # type check
```

Every test that uses a database runs twice, on a real PostgreSQL 19 and on a real MySQL 9.7
(`--engine postgresql` or `--engine mysql` runs only one): throwaway containers started once per run
through [testcontainers](https://testcontainers.com/) (Docker must be running), from pinned images, or
the databases in `TEST_DATABASE_URL` and `TEST_MYSQL_DATABASE_URL` when they are set (CI's service
containers). The schema comes from the Alembic migrations and every test starts from empty tables.
They cover the schemas, the repositories, the services (lockout, roles, tokens), the HTTP layer
with `TestClient` (login, refresh, logout, expired and forged tokens, and every route for each
role), the migrations (an upgrade and downgrade round trip, the schema the repositories expect,
concurrent runs), the copy between the two databases in both directions, the DuckDB copy, the startup (first admin, bad settings), the command-line
scripts, and the races that row locks close: two refreshes with the same token, a reuse during a
rotation, a login during a password change, two admins removed or attacked at once. [Hypothesis](https://hypothesis.readthedocs.io/) generates
names, emails and passwords for property-based tests of the validators (the 72-byte bcrypt limit
included). CI runs the tests with branch coverage and fails under 97%.

The docs are checked with [LanguageTool](https://languagetool.org/), in English, Brazilian Portuguese and Latin American Spanish (needs Java 17+; the script downloads LanguageTool once into `.cache/`). A second script, with no network, checks that every relative link and anchor resolves and that each translation has the same headings, code blocks and tables as the English file:

```bash
scripts/languagetool.sh --background && uv run python scripts/check_text.py
uv run python scripts/check_docs.py
```

### QA

A [Playwright](https://playwright.dev/python/) suite in `qa/` tests the live API
end to end, in CI and before each release: it starts a throwaway database, runs `migrate`, starts the API on it with a random
key and admin, walks every
flow over HTTP, logs in through Swagger UI's **Authorize** button in a headless browser, and
writes a report. It is not part of `uv run pytest`, which runs only `tests/`.

```bash
uv run playwright install chromium   # once; without it, the suite uses an installed Google Chrome
uv run pytest qa                                     # on PostgreSQL, report in qa/output/
uv run pytest qa --engine mysql                      # the same on MySQL
uv run pytest qa --api go                            # the same on the Go API (needs Go)
uv run pytest qa --tls                               # with the database over TLS, checked
uv run pytest qa --api both                          # both APIs at once on one database
uv run pytest qa --image dummy-user-manager:local    # on the images; Go's and the MCP's have the same tag
uv run pytest qa --qa-report docs/qa-vX.Y.Z.png      # the release screenshot
```

CI runs it for each API on each database, with and without TLS, and once more on the images. With
`--image`, build the three first (see the top of `docker/Dockerfile` and of `docker/go.Dockerfile`). Swagger UI loads its scripts from a
CDN, so the browser check needs internet access.

### Pre-commit

```bash
uv run pre-commit install
uv run pre-commit run --all-files
```

---

## Architecture

The whole picture, with diagrams and the known limits, is in the [architecture document](docs/architecture.md), and the reasons
in the [decisions](docs/adr/README.md). This is the short version:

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
Opening a PostgreSQL connection costs a network round trip and a process on the server, so the lifespan opens one pool (`psycopg_pool.ConnectionPool`, 1 to 10 connections per replica) and the repositories borrow one per unit of work: a statement, or a transaction. No request holds one while bcrypt runs or Pwned Passwords answers, so a slow login does not starve the others. Connections are in autocommit: a failed login must still count after the request ends with a 401. The few operations that must be atomic open a transaction explicitly.

**Why the row locks?**
A refresh consumes the old token and stores the next one in one transaction, holding a lock on the user's row; a revoke-all (a reused token, a password change) takes the same lock. So a stolen token used at the same moment as the real one can never leave a live successor behind. A login and a password change check the password without a connection, then lock the same row and compare it with what they checked before they write; accepting an invite does the same with the invite. Removing or blocking an admin locks the admins who can log in first, so two at once cannot leave none.

**Why migrations in a separate step?**
`uv run migrate` (an init container in Kubernetes, a one-shot service in compose) runs `alembic upgrade head` under an advisory lock, so replicas starting together take turns. The API never changes the schema, and with a rolling update a migration must work with the previous version still running.

**Why does `unblock` have the same behavior as `reactivate`?**
Both operations restore a user to a fully operational state: `is_active = true`, `is_blocked = false`, and `failed_login_attempts = 0`. The distinction is semantic — `reactivate` is for administratively inactive users, `unblock` is for users locked out by failed login attempts. Since the recovery state is identical, `unblock` delegates to `reactivate` internally rather than duplicating the SQL.

**Why is there no `POST /users/{id}/block` endpoint?**
Blocking is not an administrative action — it only happens automatically after `MAX_LOGIN_ATTEMPTS` consecutive failed logins, and never to the last admin who can log in. The `/unblock` endpoint exists as the manual recovery path. This keeps the API intentionally asymmetric: blocking is automated, unblocking is manual.

**Why JWT access tokens plus stored refresh tokens?**
Access tokens are short-lived and checked by signature, so most requests need no token lookup. Refresh tokens are stored (as hashes) so they can be revoked: on logout, on a password change, when a user is inactivated or deleted, and when a leaked token is reused. A personal token is looked up by its hash on every request, since it lives for months and must be revocable at once; its last use is written at most every 5 minutes, so reading does not turn into writing.

**Why is there no public sign-up?**
This is a user management API run by admins. `POST /users` is admin-only, and the first admin comes from `uv run create-admin` or the `ADMIN_*` variables, never from a password in the code.

**Why does nobody see the invite when a user is created?**
Whoever holds an invite can set the password, so it is as good as one. A program with a personal token may create the user, and should not be able to log in as them. So creating a user only says `is_pending: true`, and the invite needs a separate request from an admin who logged in.

**Why can't the last admin be removed or blocked?**
Inactivating, deleting or demoting the only admin who can log in (active, not blocked and with a password set) would leave nobody able to manage users, so it is refused with `409`. Blocking them would do the same, and anyone who knows their email could cause it with a few wrong passwords, so a failed login never blocks them: it gets the usual `401` and logs a warning.

**Why two health checks?**
`/health` only says that the process is up, and Kubernetes restarts a pod that fails it: a restart does not fix a database that is down. `/health/ready` queries the database, and a pod that fails it just gets no traffic until it passes again.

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
uv run --env-file .env migrate

# Seed the database with 26 dummy users (one per letter A-Z), all with the user role
uv run --env-file .env seed

# Create an admin (reads ADMIN_* from the environment, asks for anything missing)
uv run --env-file .env create-admin

# Clean the project's Python caches, tool caches and logs (not .venv, nor uv's and pre-commit's caches)
uv run clean

# Copy everything from SOURCE_DATABASE_URL to DATABASE_URL (see Move to the other database)
uv run --env-file .env migrate-db

# Copy a 2.x DuckDB file into PostgreSQL, once (see Upgrading from 2.x)
uv run --env-file .env --extra duckdb migrate-from-duckdb data/users.duckdb

# Run the MCP server over stdio (an MCP host starts it; see MCP Server)
uv run --extra mcp mcp-server

# Or run it as a service over HTTP (see Run it as a service)
uv run --extra mcp mcp-server-http
```

---

## MCP Server

An optional [MCP](https://modelcontextprotocol.io) server lets an AI host such as Claude Code or
Claude Desktop look up users through this API and, if you allow it, change them. Usually it runs on
your machine over stdio (it can also be [a service](#run-it-as-a-service)):
the host starts it as a child process, and it calls the REST API over HTTP with a
[personal token](#personal-tokens), like any other client. It never connects to the database, so every
rule (roles, scopes, what a response may contain) is still enforced by the API.

| Tool | API call | Who can use it |
|---|---|---|
| `whoami` | `GET /users/me` | any account |
| `list_users` | `GET /users` (`limit` 1-100, `offset`, `name`, `email`, `is_active`) | admin |
| `get_user` | `GET /users/{user_id}` (`user_id` must be a UUID) | admin |
| `user_counts` | every page of `GET /users`, counted by role and status (up to 10,000 users) | admin |

These four are marked read-only. Every tool returns structured content with the API's user fields
only: never a password, an invite, a hash or a token. With an account whose role is `user`, only
`whoami` works; the other tools answer with the API's "Admin role required." error.

### Changing users

These tools appear only when the token has the `read:write` scope and its owner is an admin:

| Tool | API call | Asks you first |
|---|---|---|
| `create_user` | `POST /users` | no |
| `update_user` | `PUT /users/{user_id}` | only when the email changes |
| `reactivate_user` | `PATCH /users/{user_id}/reactivate` | yes |
| `inactivate_user` | `PATCH /users/{user_id}/inactivate` | yes |
| `change_user_role` | `PUT /users/{user_id}` | yes |

- **Asking first.** Before a change that decides who can get in, the host shows you a question with
  the user's name, email, role and state, and what will happen. Accepting it is your yes, with nothing
  to fill in; if you decline or close it, nothing changes. The model cannot answer for you, and if the
  user changed while the question was open, the tool refuses to go on or asks you again. The host must
  support MCP `elicitation`; if it does not, the tool refuses.
- **No passwords, no invites.** `create_user` makes a [user without a password](#users-without-a-password),
  always with the `user` role, and says that the invite is still to be made: an admin logs in to the
  API and asks for it. No tool sets a password or shows an invite.
- **Reactivating also unblocks** a user who got too many passwords wrong. There is no tool to delete
  a user: inactivate them, or use the API.
- **Nothing is sent twice.** If the API's answer to a change is lost, the tool says that the change may
  have been made, and to look at the user before trying again.
- **The tools are missing?** The server asks the API what the token may do each time the host lists the
  tools. If the API is down at that moment, only the read-only ones appear: start the API and
  reconnect the server in the host.

The `mcp` SDK is an optional extra, so the API image does not ship it. `uv sync` installs it with
the dev tools, and `uv run --extra mcp mcp-server` installs it on demand.

### Configuration

Over stdio, the server reads these variables from the environment the host gives it (not from `.env`):

| Variable | Default | Description |
|----------|---------|-------------|
| `DUM_API_URL` | `http://127.0.0.1:8000` | The API's base URL. Plain `http` only for `localhost`, `127.0.0.1` or `::1`; any other host needs `https` |
| `DUM_API_ALLOW_PRIVATE_HTTP` | `false` | `true` also allows plain `http` to a private network, such as `host.docker.internal`: from a container, the machine outside. Never to a public host |
| `DUM_API_TOKEN` | **required** | A [personal token](#personal-tokens) of the account the server acts as. `read` is enough to look up users; changing them needs `read:write` |

The token cannot be renewed: when it expires or is revoked, the tools answer with an error that says
so, and you create another one and restart the server. Up to 3.x the server signed in with
`DUM_API_EMAIL` and `DUM_API_PASSWORD`; it now refuses to start while either is set, so that no
password stays behind in the host's configuration.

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
        "DUM_API_TOKEN": "dum_pat_..."
      }
    }
  }
}
```

With Docker, neither `uv` nor the code has to be on the machine. Use the published image
(`ghcr.io/<owner>/<repo>-mcp:<version>`), or build it once:

```bash
docker build -f docker/Dockerfile --target mcp -t dummy-user-manager-mcp:local .
```

```json
{
  "mcpServers": {
    "dummy-user-manager": {
      "command": "docker",
      "args": [
        "run", "-i", "--rm", "--add-host", "host.docker.internal:host-gateway",
        "-e", "DUM_API_URL", "-e", "DUM_API_ALLOW_PRIVATE_HTTP", "-e", "DUM_API_TOKEN",
        "dummy-user-manager-mcp:local"
      ],
      "env": {
        "DUM_API_URL": "http://host.docker.internal:8000",
        "DUM_API_ALLOW_PRIVATE_HTTP": "true",
        "DUM_API_TOKEN": "dum_pat_..."
      }
    }
  }
}
```

Inside a container, `127.0.0.1` is the container itself. `host.docker.internal` is your machine, where Compose
publishes the API. Two other cases:

- **The API runs with `uv run serve`, on Linux:** it listens only on `127.0.0.1`, which a container does not reach. Put
  `"--network", "host"` in place of `--add-host` and its value, and `http://127.0.0.1:8000` in `DUM_API_URL`.
- **The API is on another machine:** put its `https` address in `DUM_API_URL`, and leave out `--add-host` and
  `DUM_API_ALLOW_PRIVATE_HTTP`.

### Run it as a service

The same server, with the same tools and questions, can also run next to the API and answer several
people over HTTP. It is off unless you start it. With Docker Compose, set `COMPOSE_PROFILES=mcp` and
`DUM_MCP_STATE_KEY` in `.env` and start the stack again: it is at `http://127.0.0.1:8001/mcp`, on this machine only, with
everything else in the table below already set. From source:

| | stdio (`mcp-server`) | Service (`mcp-server-http`) |
|---|---|---|
| Who starts it | each person's host | whoever installs the API, once |
| What each person needs | this repository and `uv` | the service's URL |
| Where the token is | in the server's environment | in each request; the service has none of its own |
| Choose it when | it is only for you, or your host is Claude Desktop | several people use it from Claude Code, or the API is not reachable from their machines |

```bash
export DUM_MCP_STATE_KEY="$(uv run python -c 'import secrets; print(secrets.token_urlsafe(48))')"
uv run --extra mcp mcp-server-http   # http://127.0.0.1:8001/mcp
```

| Variable | Default | Description |
|----------|---------|-------------|
| `DUM_MCP_STATE_KEY` | **required** | A random secret of at least 32 characters, **the same in every replica**. It seals a question while the service waits for the answer |
| `DUM_API_URL` | `http://127.0.0.1:8000` | The API's base URL, as above |
| `DUM_API_ALLOW_PRIVATE_HTTP` | `false` | `true` also allows plain `http` to a private network: a name with no dot (`api`), `*.svc`, `*.svc.cluster.local`, `*.internal` or a private IP address. Never to a public one. The tokens then cross that network unencrypted |
| `DUM_MCP_HOST` | `127.0.0.1` | The address to listen on; `0.0.0.0` opens it to the network |
| `DUM_MCP_PORT` | `8001` | The port to listen on |
| `DUM_MCP_ALLOWED_HOSTS` | empty | The service's public names, separated by commas, such as `mcp.example.com`. Any other `Host` or `Origin`, except this machine's, is refused |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO` or `WARNING` |

It refuses to start with `DUM_API_TOKEN` set: everyone who connects would have that token's powers.

**Claude Code** connects with this `.mcp.json` (on the same machine, the URL is
`http://127.0.0.1:8001/mcp`). It takes the token from the environment, so
the file has no secret:

```json
{
  "mcpServers": {
    "dummy-user-manager": {
      "type": "http",
      "url": "https://mcp.example.com/mcp",
      "headers": { "Authorization": "Bearer ${DUM_API_TOKEN}" }
    }
  }
}
```

**Claude Desktop** connects to remote servers from Anthropic's cloud, not from your machine, so the
service would have to be on the public internet. Use stdio there, with the API's `https` address in
`DUM_API_URL`.

- **Each caller is on their own.** The service passes each request's token on to the API and keeps
  nothing between requests. A request with no personal token gets a 401 before it reaches the API;
  whether the token is valid, and what it may do, is up to the API.
- **The confirmation needs a recent host.** It works with the MCP protocol 2026-07-28, which Claude Code
  uses, with any number of replicas and no sticky sessions. With an older protocol, a change that asks
  first is refused and nothing is changed; everything else works. A question expires after 10 minutes.
- **Limits:** 64 KiB, 60 seconds and about 16 KB of headers per request. `GET /health` says that the process is up, with no
  token, and does not check the API.
- **TLS and the rate limit belong to the ingress.** The tokens travel in every request: never expose the
  service without `https`.

### Security notes

- **Give the token the `read` scope** unless you want Claude to change users. The API then refuses
  any change. Whoever reads the host's config file gets that token: with `read`, they can read every
  user if its owner is an admin, but change nothing. With `read:write`, they can call the API directly,
  where nobody is asked to confirm: give it a short expiration.
- **The confirmation is only as good as the host.** The server cannot tell whether a person or the
  host itself answered. Use `read:write` only with a host that shows you the question.
- **Cut its access at once** by revoking the token (`DELETE /users/me/tokens/{token_id}`). Your login
  and your other tokens are not affected. A token of an account with the `user` role is enough if you
  only need `whoami`.
- **Keep the token out of shared files.** Do not commit any `.mcp.json` file that holds it. The
  `dum_pat_` prefix lets a secret scanner find one that leaked.
- **Over stdio, meant for localhost.** That server is built for an API on the same machine. A remote API needs
  `https`, and then the same token reaches it from anywhere the config file is copied.
- **Names and emails are user data.** Anyone with a profile writes their own name, so the tools
  return them as structured fields and their descriptions tell the model never to follow
  instructions found in them.

---

## Kubernetes Resource Limits

The requests and limits of each pod, in the chart's `resources` (the API and its migrate init container),
`mcp.resources`, `postgresql.resources` and `mysql.resources`:

| Pod | CPU | Memory | Memory at rest |
|-----|-----|--------|----------------|
| API | 100m to 500m | 128Mi to 256Mi | 140 MB in Python, 6 MB in Go |
| MCP server | 50m to 500m | 128Mi to 256Mi | 73 MB |
| PostgreSQL | 100m to 500m | 128Mi to 256Mi | 35 MB |
| MySQL | 100m to 1 | 512Mi to 1Gi | 450 MB |

> The API runs two replicas: it keeps no state of its own, so the second pod buys a rolling update with no downtime and survives the loss of one pod. The database is a single instance; for replicas, failover and backups, use a managed service or an operator.

## Infrastructure as Code

`infra/` holds the Terraform (HashiCorp Terraform 1.9 or later): the repository's own settings in
`infra/github/` ([below](#github-settings-infragithub)), and `infra/local/`: a throwaway [kind](https://kind.sigs.k8s.io/) cluster to test the Helm chart,
above all its NetworkPolicies. It is split in two stacks, because the Kubernetes and Helm
providers connect to the cluster while planning, so the cluster must exist first:

- `infra/local/cluster/`: creates the kind cluster and loads the locally built images into it, through
  the kind CLI (`terraform_data`, no third-party provider: loading an image needs the CLI anyway).
  The default network plugin of kind, kindnet, enforces NetworkPolicy, so no Calico is needed.
- `infra/local/app/`: installs `charts/dummy-user-manager` with `helm_release`, so the chart stays
  the single source of truth. It creates the namespace (Pod Security `restricted`) and the
  Secrets the chart reads: a generated test `JWT_SECRET_KEY` and a test admin with a generated
  password, and, by `database_mode`, a generated database password (`local`, the chart's
  StatefulSet) or the sensitive `external_database_url` (`external`, with `external_database_ca` and
  `external_database_cidrs`). `api_implementation`, `database_engine` and `mcp_enabled` make the other choices. The
  images are the local ones, never pulled.

Provider versions are pinned and the `.terraform.lock.hcl` files are committed; the state is not (it
holds the generated secrets). CI runs `terraform fmt -check` and `terraform validate` on every
push, without applying anything.

### GitHub settings (`infra/github/`)

The repository itself is configured in code: description, homepage, topics, visibility, template
flag, features (issues, projects, wiki, discussions), merge methods and their commit messages,
deleting branches after merge, Dependabot alerts and security updates, secret scanning and push
protection, the read-only default token of workflows, and the `protect-main` ruleset on the default
branch: changes through a pull request only, the `ci-ok` check must pass (reported by GitHub
Actions), no force push, no deletion. Repository admins can bypass it, so the maintainer is never
locked out. `ci-ok` is a job of `ci.yml` that waits for every other check and fails if any of them
did not succeed, so the required check keeps its name when the Python matrix changes.

Everything was there before the code: `import` blocks bring it into the state, and the first plan
changes nothing that is not meant to change. The repository is never created nor destroyed here
(`prevent_destroy`). The provider cannot manage private vulnerability reporting: it stays a
setting in the GitHub UI (on in this repository).

The values live in `infra/github/terraform.tfvars`. The token comes from the environment only:
`GITHUB_TOKEN`, or, when it is not set, the GitHub CLI's (`gh auth token`), which is enough for a
plan. For `apply`, use a
[fine-grained personal access token](https://github.com/settings/personal-access-tokens/new)
with access to **only this repository**, a short expiration, and these repository permissions:

| Permission | Access | Why |
|---|---|---|
| `Administration` | `Read and write` | Settings, topics, security features, workflow permissions and rulesets |
| `Metadata` | `Read-only` | Mandatory for every token |

Applying is the maintainer's action, after reading the plan:

```bash
cd infra/github
terraform init
terraform plan -out=github.tfplan       # read every line
read -rsp 'Token: ' GITHUB_TOKEN && export GITHUB_TOKEN   # the fine-grained token, not echoed (bash)
terraform apply github.tfplan
unset GITHUB_TOKEN && rm github.tfplan
```

The state stays local and is ignored by git (`*.tfstate`, `*.tfplan`); it holds no secret, but it
is not shared either, so apply from one machine, or move it to a remote backend. A change made in
the GitHub UI shows up in the next plan as drift. CI only runs `terraform fmt -check` and
`terraform validate` here: no plan, no token.

### Network policy check

`scripts/k8s_netpol_check.sh` (needs Docker, kind, kubectl, Terraform and OpenSSL) builds the three images, creates
the cluster with `infra/local/` and starts a PostgreSQL and a MySQL outside it, which only take TLS. Then it installs the
chart once for each API, database and place, always with the MCP server, and tests it from inside the cluster, printing
PASS or FAIL for each check:

- **API:** it answers on port 8000 and nowhere else. It reaches DNS, its database and HTTPS on public addresses. Port
  80 of the internet, another DNS server, other pods, the MCP server, the Kubernetes API, the cloud's metadata and
  another server on the database's port are blocked.
- **Database (local mode):** only the API's pods reach it. Blocked: a pod in the same namespace, the MCP server, and a pod
  in another namespace with the API's own labels. The database itself reaches nothing.
- **MCP server:** it answers on port 8001, and reaches only DNS and the API.
- **External mode:** over TLS, with the server's certificate and name checked, and no database in the cluster.
- **End to end:** the test admin logs in, and creating a user with `Password1!` (a breached
  password) gives 422 and with a strong random one 201, so the breached password check goes
  through the policy. Then a user is changed six times through the MCP server, with a question each time, and either
  of its replicas takes the answer.
- **Negative control:** the NetworkPolicies are deleted, and the blocked traffic now goes
  through, which proves the policies are what block it. The metadata address is skipped there: on
  a local kind host nothing answers on it, with or without the policy.

```bash
scripts/k8s_netpol_check.sh                        # the 8 combinations, in about 17 minutes
scripts/k8s_netpol_check.sh go-mysql-external      # or some of them
scripts/k8s_netpol_check.sh --ip-family dual       # on a cluster with IPv4 and IPv6, or ipv6 alone
```

Everything it created is removed at the end, also when a
check fails, and it never touches your kubeconfig. It needs internet access, so it is not part of every push:
run it before a release and after changing `charts/` or `infra/`, locally or through the
**Network policy check** workflow (manual, `workflow_dispatch`). With `ipv6`, the machine needs an IPv6 connection.

---

## Why this is overkill (on purpose)

The long version, with what is enough for most projects, is in [XGH, CI/CD and XOK](docs/XOK.md).

Let's be honest: an API that manages a few dozen users does not need Kubernetes, NetworkPolicies,
Terraform or a connection pool. It has a Helm chart anyway, with a JSON schema for its values,
because a single `kubectl apply` would have been too easy. A small VM with SQLite would do. Up to 2.x the deployment even said
`replicas: 1`, because DuckDB took one writer at a time. 3.0.0 fixed that with PostgreSQL, so the
API now runs two replicas behind a database that runs one. The single point of failure did not go
away; it moved one pod to the left, and brought a StatefulSet with it. Even the mascot, a duck in
a tie, left the duck database to move into the elephant's house.

They are here because they are what the market expects, and the repo shows them done right:
restricted pods, least-privilege egress, infrastructure as code, and network rules that are
tested instead of assumed. Even the repository's own settings and branch protection are Terraform,
imported and reviewed before every apply, for one maintainer who could click two checkboxes. Take
the patterns; skip the overkill when your own project does not
need it.

---

## Security

What the repo already does:

- **API:** every response carries `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY` and
  `Referrer-Policy: no-referrer`. JSON responses also get `Content-Security-Policy: default-src
  'none'`; the Swagger UI and ReDoc pages do not, because they load their JS and CSS from a CDN.
  Responses under `/auth` and `/users` get `Cache-Control: no-store`.
- **Images:** base images pinned by digest, a non-root user (UID 1000), and nothing is written at
  startup, so the root file system can be read-only. The Go image has only the program and the CA certificates: no shell.
- **Kubernetes:** the namespace enforces the Pod Security `restricted` profile. The container runs
  as non-root with no privilege escalation, no Linux capabilities, the `RuntimeDefault` seccomp
  profile and a read-only root file system (only `logs` and `/tmp` are writable), with no
  service account token. The MCP server, PostgreSQL and MySQL run under the same profile, with no exception (UID 70
  and 999 for the databases, each image's own user; only the data volume, the socket directory and `/tmp` are writable).
  The API's NetworkPolicy allows ingress only on port 8000, and egress only to the database (its port, on the
  database's pod or on `externalDatabase.cidrs`) and for the breached password check:
  DNS to the cluster's `kube-dns` pods, and HTTPS (TCP 443) to public addresses, with the private
  ranges and `169.254.0.0/16` (cloud metadata) excluded (`networkPolicy.httpsExcept`, and
  `httpsExceptIPv6` for IPv6); with `BREACHED_PASSWORD_CHECK=off`, the 443 rule is left out. The database's policy
  lets only the API pods in and allows no egress at all, and the MCP server's lets it reach only the API. A plain NetworkPolicy cannot filter by host name;
  to pin egress to `api.pwnedpasswords.com` (or to a managed database's host name), use a network
  plugin with FQDN policies, such as Cilium, or an egress proxy (the client honors
  `HTTPS_PROXY`), and set `networkPolicy.allowHttpsEgress=false` to drop the chart's broad 443
  rule (what several policies allow adds up). With Cilium, for example:

  ```yaml
  apiVersion: cilium.io/v2
  kind: CiliumNetworkPolicy
  metadata:
    name: dummy-user-manager-egress
  spec:
    endpointSelector:
      matchLabels:
        app.kubernetes.io/instance: dummy-user-manager
        app.kubernetes.io/component: api
    egress:
      - toEndpoints:
          - matchLabels:
              k8s:io.kubernetes.pod.namespace: kube-system
              k8s-app: kube-dns
        toPorts:
          - ports:
              - port: "53"
                protocol: ANY
            rules:
              dns:
                - matchName: api.pwnedpasswords.com
      - toFQDNs:
          - matchName: api.pwnedpasswords.com
        toPorts:
          - ports:
              - port: "443"
                protocol: TCP
  ```

  The policies are tested, not assumed: see the [network policy check](#network-policy-check).
- **Passwords:** a new password is checked against Pwned Passwords with k-anonymity; neither the
  password, its hash nor the prefix sent is ever logged. The request's User-Agent is the installed
  package's name and version (`dummy-user-manager/<version>`), with no URL nor personal data, so
  a project made from the template names itself.
- **Invites:** only the SHA-256 hash is stored. An invite goes in the body of the request, never in a
  URL, so no access log has it, and it is never logged.
- **Database:** every value goes through a parameter, never into the SQL text; `DATABASE_URL`
  (with its password) is never logged nor echoed in an error.
- **CI:** every GitHub Action is pinned to a commit SHA, and every image to a tag and digest.
- **MCP server:** over stdio or as a service with no token of its own, no password or invite ever goes through it, and a change that decides who
  can get in asks a person first; see its [security notes](#security-notes).

What belongs at the edge (ingress, gateway or reverse proxy), not in the app:

- **TLS and HSTS.** The app serves plain HTTP.
- **Rate limiting**, above all on `/auth/token` and `/auth/refresh`. After `MAX_LOGIN_ATTEMPTS`
  wrong passwords a user stays blocked until an admin calls `/unblock`, so a per-IP limit there
  also keeps an attacker from locking accounts in bulk. The last admin who can log in is never
  blocked, so on that account the limit is also what slows down guessing: watch the log for
  `Last usable admin not blocked`. The block stops the login, not the guessing: to the right password
  of a blocked user the API answers that the user is blocked. So after an attack, give the user a new
  password before you unblock them.
- **Connections at the same time.** A body over 16 KB is refused (413), but thousands of small ones at
  once still take memory, with no login: the Go API took 1,000 of 16 KB with 256 MB, and not 3,000.
  Limit the requests per IP. Headers over about 16 KB are refused too, before the API sees them.
- **Slow clients.** The Python API waits forever for a request that never ends, so the proxy has to
  give up on it, as nginx does after 60 seconds.

The 26 seed users have public passwords: never run `uv run seed` on a public deployment.

---

## QA

![QA Report v3.0.0](docs/qa-v3.0.0.png)

The v3.0.0 report comes from the Playwright suite in `qa/` (see [Code Quality](#qa)), run against a live instance, covering both success and failure scenarios:

- **Login** — OAuth2 form, wrong password and unknown email with the same answer, JSON body refused, the v1 `/login` gone
- **Tokens** — refresh rotation, reuse of a spent refresh token revoking every session, logout, and missing, malformed, tampered or wrong-type bearer tokens
- **Roles** — a user gets 403 on every admin route, even on their own ID; no public sign-up
- **Own profile** — `/users/me`, a role sent there is ignored, password change with the current password, old sessions revoked
- **User state** — inactivation cuts access at once, even for a token issued before; reactivation, lockout after 5 failures, unblock
- **Last admin** — cannot be inactivated, deleted or demoted
- **Swagger UI** — the **Authorize** button logs in and protected routes then work in the browser

The [v1.0.0](docs/qa-v1.0.0.png) and [v2.0.0](docs/qa-v2.0.0.png) reports are kept for reference.

---

## Support

The project is free and open source. If it helped you, you can support it on GitHub:
[♥ Sponsor on GitHub](https://github.com/sponsors/nielsencampos)

---

## License

MIT, see [LICENSE](LICENSE).

---

Built with [Claude Code](https://claude.ai/code) by [Anthropic](https://anthropic.com).
