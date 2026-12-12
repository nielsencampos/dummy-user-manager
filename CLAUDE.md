# CLAUDE.md

## Project
Dummy User Manager

## Goal
Build a small backend application called **Dummy User Manager** using **Python**, **uv**, **FastAPI**, and **DuckDB**.

The project should be simple, clean, and complete enough to serve as a portfolio/demo backend service.

## Main Requirements
The application must expose API endpoints to:
- list users
- create users
- update users
- delete users
- inactivate users
- reactivate users
- unblock users
- authenticate users (login with lockout)

## Data Model
Use only **one table**: `users`

Fields:
- `id` — VARCHAR PRIMARY KEY (UUID4)
- `name` — VARCHAR NOT NULL
- `email` — VARCHAR NOT NULL UNIQUE
- `password` — VARCHAR NOT NULL (bcrypt hashed)
- `is_active` — BOOLEAN NOT NULL DEFAULT TRUE
- `is_blocked` — BOOLEAN NOT NULL DEFAULT FALSE
- `failed_login_attempts` — INTEGER NOT NULL DEFAULT 0
- `created_at` — TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
- `updated_at` — TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP

## Tech Stack
- Python 3.13+
- uv for environment and dependency management
- FastAPI
- DuckDB
- Pydantic v2
- bcrypt
- Swagger / OpenAPI docs enabled through FastAPI
- pytest + ruff + pyright (dev tools)

## Functional Expectations

### Endpoints
- `GET /health` → health check
- `GET /users` → list users (pagination + filters)
- `GET /users/{user_id}` → get a user by id
- `POST /users` → create a user
- `PUT /users/{user_id}` → update a user
- `PATCH /users/{user_id}/inactivate` → inactivate a user (sets `is_active` to `false`)
- `PATCH /users/{user_id}/reactivate` → reactivate a user (sets `is_active` to `true`, clears `is_blocked`, resets counter)
- `PATCH /users/{user_id}/unblock` → unblock a user (same behavior as reactivate)
- `DELETE /users/{user_id}` → delete a user
- `POST /login` → authenticate a user by email and password

### Business Rules
- `email` must be unique
- `email` is normalized to lowercase on input
- `name` must contain at least first and last name, letters only (accents supported)
- `password` must be 8-32 characters and contain at least one uppercase letter, one lowercase letter, one digit, and one special character
- `is_active` defaults to `true`
- `is_blocked` defaults to `false`
- `created_at` and `updated_at` are managed automatically by the database (`DEFAULT CURRENT_TIMESTAMP`)
- deleting a user removes the record from the database
- inactivating a user only sets `is_active` to `false`
- reactivating or unblocking a user sets `is_active` to `true`, `is_blocked` to `false`, and resets `failed_login_attempts` to `0`
- login with an unknown email or wrong password raises `InvalidCredentialsError` (401) — no email enumeration
- after `MAX_LOGIN_ATTEMPTS` (default 5, configurable via env) consecutive wrong passwords, the user is blocked
- login against a blocked user raises `UserBlockedError` (403)
- login against an inactive user raises `UserInactiveError` (403)
- `unblock` and `reactivate` are semantically distinct but share the same recovery state — `unblock` delegates to `reactivate` internally by design
- login checks `is_blocked` before `is_active` — a user that is both blocked and inactive receives `UserBlockedError`, not `UserInactiveError`; this precedence is intentional

## Project Structure
```text
src/
  dummy_user_manager/
    main.py
    api/
      routes/
        users.py
        auth.py
    schemas/
      user.py
    services/
      user_service.py
    repositories/
      user_repository.py
    db/
      connection.py
    core/
      exceptions.py
    utils/
      setup_logger.py
    _scripts/
      serve.py
      seed.py
      clean.py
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
```

## API Contracts

### Create User Request
```json
{
  "name": "Alice Silva",
  "email": "alice@example.com",
  "password": "supersecret123"
}
```

### User Response Example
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

## Docker Support
The application includes Docker and Kubernetes support.

### Docker
Files in `docker/`. Build context is always the project root:
```bash
docker build -f docker/Dockerfile -t ghcr.io/nielsencampos/dummy-user-manager:latest .
docker-compose -f docker/docker-compose.yml up --build
```
- `docker/Dockerfile` — build with `python:3.13-slim`, installs via `uv sync --frozen --no-dev`, runs as non-root user
- `docker/docker-compose.yml` — dev setup with hot reload, healthcheck, resource limits (CPU 0.5 / Memory 256M), bind mounts for `data/` and `logs/`

### Kubernetes
Manifests located in `k8s/`:

| File | Description |
|------|-------------|
| `namespace.yaml` | Namespace `dummy-user-manager` |
| `configmap.yaml` | Environment variables (`DB_PATH`, `LOGS_PATH`) |
| `deployment.yaml` | Single replica deployment with `hostPath` volumes, resource limits and health probes |
| `service.yaml` | ClusterIP service on port 80 → 8000 |

**Resource limits (Deployment):**

| Resource | Request | Limit |
|----------|---------|-------|
| CPU | 100m | 500m |
| Memory | 128Mi | 256Mi |

> Deployment uses `replicas: 1` — DuckDB is a single-file embedded database and does not support concurrent writes from multiple pods.

### Running on Kubernetes
```bash
# Build and push the image
docker build -f docker/Dockerfile -t ghcr.io/nielsencampos/dummy-user-manager:latest .
docker push ghcr.io/nielsencampos/dummy-user-manager:latest

# Apply static manifests
kubectl apply -f k8s/namespace.yaml -f k8s/configmap.yaml -f k8s/service.yaml
```

`deployment.yaml` uses `${LOCAL_PATH}` for hostPath volumes — substitute before applying:

**Windows (PowerShell):**
> Docker Desktop exposes drives at `/run/desktop/mnt/host/{drive}/...`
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

## Code Quality

```bash
uv run pytest            # run tests
uv run ruff check src/   # lint
uv run pyright           # type check
```

Tests use an in-memory DuckDB instance — no file I/O required.

## Coding Conventions
- `from __future__ import annotations` at the top of every file
- `Final` for module-level constants
- `X | None` instead of `Optional[X]`
- Explicit type annotations on all local variables
- Multi-line docstrings on all classes, methods, and functions
- Blank line before `return` when there is logic above it
- `description=` on all Pydantic `Field()` definitions
- `__all__` in every `__init__.py` mirroring its exports
- Always import via the package `__init__.py` when the symbol is exported there (e.g. `from dummy_user_manager.db import get_connection`, not `from dummy_user_manager.db.connection import get_connection`)
- Docstring arg format: `arg_name (type): description`
- No `Returns: None` in docstrings — omit the `Returns` section entirely for void functions

## Guidelines
- Keep the project intentionally small and easy to understand
- Favor clarity over overengineering
- Organize code into layers: routes, services, repositories, schemas, db
- Swagger UI should work out of the box
- Include basic error handling for: user not found, duplicated email, invalid payloads

## Database Persistence
The DuckDB file (`data/users.duckdb`) is **not** committed: `*.duckdb` is ignored by git and only `data/.gitkeep` is tracked. The app creates the table on startup, and `uv run seed` recreates the 26 dummy users from scratch (it skips the ones that already exist).

## Non-Goals
- authentication/authorization
- frontend
- complex domain modeling
- multiple tables
- microservices
- connection pooling or singleton DB connection — per-request connections are intentional for simplicity
- HTTP route integration tests (TestClient) — service and repository layers are fully tested in isolation
- manual block endpoint (`POST /users/{id}/block`) — blocking only happens via login lockout; `/unblock` exists as the recovery path
- `_to_response()` as a class method or schema method — it is a module-level helper by design, consistent with the simplicity goal
