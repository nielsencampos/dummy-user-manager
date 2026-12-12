<p align="center">
  <img src="assets/logo.svg" alt="Dummy User Manager logo: a yellow duck wearing a tie, surrounded by user avatars, next to the project name and its tech stack" width="640">
</p>

# Dummy User Manager

**English** · [Português (Brasil)](README.pt-BR.md)

> A clean, production-ready CRUD backend for managing users — built with FastAPI, DuckDB, and Python 3.13.

[![CI](https://github.com/nielsencampos/dummy-user-manager/actions/workflows/ci.yml/badge.svg)](https://github.com/nielsencampos/dummy-user-manager/actions/workflows/ci.yml)
[![Python 3.13](https://img.shields.io/badge/python-3.13-blue.svg)](https://www.python.org/downloads/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-green.svg)](https://fastapi.tiangolo.com/)
[![DuckDB](https://img.shields.io/badge/DuckDB-1.1+-yellow.svg)](https://duckdb.org/)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)
[![uv](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/uv/main/assets/badge/v0.json)](https://github.com/astral-sh/uv)
![Claude](https://img.shields.io/badge/Claude-claude--code-D97757?logo=anthropic&logoColor=white)

---

## What is this?

Dummy User Manager is a fully-featured user management API that covers the essentials of a real backend service: structured layering, input validation, error handling, structured logging, containerization, and Kubernetes-ready manifests — without the noise of a bloated framework or over-engineered architecture.

It is intentionally small and easy to read. Every layer is explicit: routes delegate to services, services delegate to repositories, repositories talk to DuckDB. There are no magic ORMs, no hidden abstractions.

> I intentionally chose a simple domain so that the engineering decisions would be easier to inspect. The point of the project is not business complexity, but to demonstrate clean implementation, modern Python API design, containerization, testing, and deployment readiness.

---

## Features

- **Full CRUD lifecycle** — create, read, update, inactivate, reactivate, unblock, and delete users
- **Authentication** — login endpoint with failed attempt tracking and automatic lockout after N consecutive failures
- **Reactivation and unblock flows** — dedicated endpoints to restore users from either administrative inactivation or login lockout
- **Pagination + filtering** — list users with limit/offset and optional filters on name, email, and status
- **Input validation and error handling** — 409 conflict, 422 validation, 401 unauthorized, 403 forbidden, 404 not found — all covered
- **Structured logging** — loguru with timestamped file rotation, configurable level via env var
- **Swagger UI** — interactive API docs out of the box at `/docs`
- **Docker support** — `Dockerfile` and `docker-compose.yml` ready to go
- **Kubernetes manifests** — namespace, configmap, deployment with `hostPath` volumes, and service
- **CI/CD** — GitHub Actions pipeline with lint, format, spelling, type-check, tests, a grammar check of the docs, and image push to GHCR
- **Pre-commit hooks** — codespell, ruff, pyright, and standard file hygiene checks
- **Bilingual docs** — English and Brazilian Portuguese, checked with LanguageTool
- **CLI scripts** — `uv run serve`, `uv run seed`, and `uv run clean` registered as project entry points

---

## Tech Stack

| Layer | Technology |
|---|---|
| Language | Python 3.13 |
| Package manager | [uv](https://github.com/astral-sh/uv) |
| Web framework | FastAPI |
| Database | DuckDB (embedded, single-file) |
| Validation | Pydantic v2 |
| Password hashing | bcrypt |
| Logging | loguru |
| Testing | pytest |
| Linting | ruff |
| Type checking | pyright |
| Container | Docker + Kubernetes |

---

## Project Structure

```
src/
  dummy_user_manager/
    main.py                  # FastAPI app, lifespan, router registration
    api/
      routes/
        users.py             # HTTP route handlers for /users
        auth.py              # HTTP route handlers for /login
    schemas/
      user.py                # Pydantic request/response models
    services/
      user_service.py        # Business logic
    repositories/
      user_repository.py     # DuckDB queries
    db/
      connection.py          # Connection management and schema init
    core/
      exceptions.py          # Domain exceptions
    utils/
      setup_logger.py        # loguru configuration
    _scripts/
      serve.py               # Uvicorn entry point (uv run serve)
      seed.py                # Seed 26 dummy users (A-Z)
      clean.py               # Clean caches, logs, and WAL files
tests/
  conftest.py
  test_dummy.py
  test_schemas.py
  test_repository.py
  test_service.py
docker/
  Dockerfile
  docker-compose.yml
k8s/
  namespace.yaml
  configmap.yaml
  deployment.yaml
  service.yaml
scripts/
  languagetool.sh            # local LanguageTool server for the docs check
  check_text.py              # grammar and spelling of the docs (en and pt-BR)
  text_check.toml            # what the docs check allows
docs/
  SESSION_PROMPT.md          # prompt to start a session with an AI assistant
```

---

## Quick Start

### Prerequisites

- Python 3.13+
- [uv](https://docs.astral.sh/uv/getting-started/installation/)

### Run locally

```bash
# Clone and install
git clone https://github.com/nielsencampos/dummy-user-manager.git
cd dummy-user-manager
uv sync

# Start the API
uv run serve

# Seed 26 dummy users (optional)
uv run seed
```

The API will be available at `http://localhost:8000`.
Interactive docs (Swagger UI) at `http://localhost:8000/docs`.

### Run with Docker

```bash
docker-compose -f docker/docker-compose.yml up --build
```

### Run on Kubernetes

```bash
# Build and push the image
docker build -f docker/Dockerfile -t ghcr.io/nielsencampos/dummy-user-manager:latest .
docker push ghcr.io/nielsencampos/dummy-user-manager:latest

# Apply static manifests
kubectl apply -f k8s/namespace.yaml -f k8s/configmap.yaml -f k8s/service.yaml
```

The `deployment.yaml` uses `${LOCAL_PATH}` for `hostPath` volumes — substitute before applying:

**Windows (PowerShell):**

> Docker Desktop exposes Windows drives inside the k8s node at `/run/desktop/mnt/host/{drive}/...`.

```powershell
(Get-Content .\k8s\deployment.yaml -Raw) `
  -replace '\$\{LOCAL_PATH\}', '/run/desktop/mnt/host/d/projects/dummy-user-manager' `
  | kubectl apply -f -
```

**Mac / Linux:**

```bash
LOCAL_PATH=$(pwd) envsubst < k8s/deployment.yaml | kubectl apply -f -
```

```bash
# Port-forward to access locally
kubectl port-forward -n dummy-user-manager svc/dummy-user-manager 8000:80
```

---

## API Reference

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/health` | Health check |
| `GET` | `/users` | List users (pagination + filters) |
| `GET` | `/users/{user_id}` | Get user by ID |
| `POST` | `/users` | Create user |
| `PUT` | `/users/{user_id}` | Update user |
| `PATCH` | `/users/{user_id}/inactivate` | Inactivate user |
| `PATCH` | `/users/{user_id}/reactivate` | Reactivate user |
| `PATCH` | `/users/{user_id}/unblock` | Unblock user |
| `DELETE` | `/users/{user_id}` | Delete user |
| `POST` | `/login` | Authenticate user |

### Create User

```http
POST /users
Content-Type: application/json

{
  "name": "Alice Silva",
  "email": "alice@example.com",
  "password": "Secret@123"
}
```

**Response** `201 Created`

```json
{
  "id": "550e8400-e29b-41d4-a716-446655440000",
  "name": "Alice Silva",
  "email": "alice@example.com",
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
| `password` | 8-32 characters, must contain at least one uppercase letter, one lowercase letter, one digit, and one special character; stored as bcrypt hash |

### Error Responses

| Status | Scenario |
|--------|----------|
| `401 Unauthorized` | Invalid email or password |
| `403 Forbidden` | User is blocked or inactive |
| `404 Not Found` | User does not exist |
| `409 Conflict` | Email already registered |
| `422 Unprocessable Entity` | Invalid request body |

---

## Data Model

```sql
CREATE TABLE users (
    id                    VARCHAR   PRIMARY KEY,
    name                  VARCHAR   NOT NULL,
    email                 VARCHAR   NOT NULL UNIQUE,
    password              VARCHAR   NOT NULL,
    is_active             BOOLEAN   NOT NULL DEFAULT TRUE,
    is_blocked            BOOLEAN   NOT NULL DEFAULT FALSE,
    failed_login_attempts INTEGER   NOT NULL DEFAULT 0,
    created_at            TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at            TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
```

---

## Configuration

All configuration is done via environment variables:

| Variable | Default | Description |
|----------|---------|-------------|
| `DB_PATH` | resolved via `__file__` to `<project-root>/data/users.duckdb` | Path to the DuckDB file |
| `LOGS_PATH` | resolved via `__file__` to `<project-root>/logs` | Directory for log files |
| `LOG_LEVEL` | `INFO` | Logging level: `DEBUG`, `INFO`, or `WARNING` |
| `HOST` | `0.0.0.0` | Server host |
| `PORT` | `8000` | Server port |
| `RELOAD` | `false` | Enable hot reload (development only) |
| `MAX_LOGIN_ATTEMPTS` | `5` | Failed attempts before a user is blocked |

---

## Code Quality

```bash
uv run pytest                 # run tests
uv run ruff check .           # lint
uv run ruff format --check .  # format
uv run codespell              # English spelling
uv run pyright                # type check
```

Tests use an in-memory DuckDB instance — no disk I/O, no cleanup needed.

The docs are checked with [LanguageTool](https://languagetool.org/), in English and in Brazilian Portuguese (needs Java 17+; the script downloads LanguageTool once into `.cache/`):

```bash
scripts/languagetool.sh --background && uv run python scripts/check_text.py
```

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
[Route Handler]      ← HTTP concerns, maps domain exceptions to status codes
    │
    ▼
[UserService]        ← business rules: validation, hashing, timestamps
    │
    ▼
[UserRepository]     ← raw DuckDB queries, returns plain dicts
    │
    ▼
[DuckDB]             ← single-file embedded database
```

Each layer has a single responsibility and communicates only with its direct neighbor.

### Design Decisions

**Why DuckDB?**
DuckDB is an embedded analytical database that requires no server, no connection pooling, and no separate process. For a demo service with a single table and low write volume, it is a perfect fit. The trade-off is that it does not support concurrent writers, so the Kubernetes deployment is locked to `replicas: 1`.

**Why no ORM?**
SQL is expressive and predictable. Raw queries with `cursor.description`-based row mapping keep the repository layer transparent, easy to test, and free of framework magic.

**Why loguru?**
loguru has a far simpler API than the standard `logging` module, supports structured output and file rotation with a single `logger.add()` call, and produces colorized terminal output with no extra configuration.

**Why uv?**
uv resolves and installs dependencies in milliseconds, produces reproducible lockfiles, and doubles as a script runner — replacing pip, virtualenv, and Make targets in one tool.

**Why a new connection per request?**
`get_service()` opens a fresh DuckDB connection on every request rather than sharing a singleton. For a single-replica demo service with low write volume this is perfectly adequate — DuckDB handles per-request connections without issue. A production service with higher write throughput would benefit from a connection pool or a shared singleton, but that complexity is out of scope here.

**Why does `unblock` have the same behavior as `reactivate`?**
Both operations restore a user to a fully operational state: `is_active = true`, `is_blocked = false`, and `failed_login_attempts = 0`. The distinction is semantic — `reactivate` is for administratively inactive users, `unblock` is for users locked out by failed login attempts. Since the recovery state is identical, `unblock` delegates to `reactivate` internally rather than duplicating the SQL.

**Why is there no `POST /users/{id}/block` endpoint?**
Blocking is not an administrative action — it only happens automatically after `MAX_LOGIN_ATTEMPTS` consecutive failed logins. The `/unblock` endpoint exists as the manual recovery path. This keeps the API intentionally asymmetric: blocking is automated, unblocking is manual.

**Why no HTTP integration tests?**
The service and repository layers are tested in full isolation using an in-memory DuckDB instance. The HTTP layer (route handlers, status code mapping) is thin by design — it maps domain exceptions to HTTP responses with no business logic of its own. Adding `TestClient` tests would duplicate coverage without adding meaningful confidence for this scope.

---

## CLI Scripts

```bash
# Start the API server
uv run serve

# Seed the database with 26 dummy users (one per letter A-Z)
uv run seed

# Clean Python caches, tool caches, logs, and DuckDB WAL files
uv run clean
```

---

## Kubernetes Resource Limits

| Resource | Request | Limit |
|----------|---------|-------|
| CPU | 100m | 500m |
| Memory | 128Mi | 256Mi |

> The deployment runs a single replica (`replicas: 1`) because DuckDB is a single-file embedded database and does not support concurrent writes from multiple processes.

---

## QA

![QA Report v1.0.0](docs/qa-v1.0.0.png)

All endpoints were tested programmatically against a live instance, covering both success and failure scenarios:

- **Valid flows** — create, read, update, inactivate, reactivate, unblock, delete
- **Edge cases** — duplicate email, non-existent IDs, empty update payloads
- **Error handling** — 409 conflict, 422 validation, 401 unauthorized, 403 forbidden, 404 not found
- **Authentication lifecycle** — correct credentials, wrong password, unknown email, inactive user, blocked user, login after unblock
- **Automatic lockout** — 5 consecutive failed attempts trigger blocking; 6th attempt with correct credentials still returns 403

---

## Support

The project is free and open source. If it helped you, you can support it on GitHub:
[♥ Sponsor on GitHub](https://github.com/sponsors/nielsencampos)

---

## License

MIT, see [LICENSE](LICENSE).

---

Built with [Claude Code](https://claude.ai/code) by [Anthropic](https://anthropic.com).
