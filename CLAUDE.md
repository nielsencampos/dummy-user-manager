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

## Data Model
Use only **one table**: `users`

Fields:
- `id` — UUID4 (VARCHAR)
- `name` — VARCHAR NOT NULL
- `email` — VARCHAR NOT NULL UNIQUE
- `password` — VARCHAR NOT NULL (bcrypt hashed)
- `is_active` — BOOLEAN DEFAULT true
- `created_at` — TIMESTAMP
- `updated_at` — TIMESTAMP

## Tech Stack
- Python 3.13+
- uv for environment and dependency management
- FastAPI
- DuckDB
- Pydantic v2
- passlib + bcrypt
- Swagger / OpenAPI docs enabled through FastAPI
- pytest + ruff + pyright (dev tools)

## Functional Expectations

### Endpoints
- `GET /users` → list users (pagination + filters)
- `GET /users/{user_id}` → get a user by id
- `POST /users` → create a user
- `PUT /users/{user_id}` → update a user
- `PATCH /users/{user_id}/inactivate` → inactivate a user
- `PATCH /users/{user_id}/reactivate` → reactivate a user
- `DELETE /users/{user_id}` → delete a user
- `GET /health` → health check

### Business Rules
- `email` must be unique
- `email` is normalized to lowercase on input
- `name` must contain at least first and last name, letters only (accents supported)
- `password` must be 8-32 characters and contain at least one uppercase letter, one lowercase letter, one digit, and one special character
- `is_active` defaults to `true`
- `created_at` and `updated_at` are set automatically
- deleting a user removes the record from the database
- inactivating a user only sets `is_active` to `false`

## Project Structure
```text
src/
  dummy_user_manager/
    main.py
    api/
      routes/
        users.py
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
tests/
  conftest.py
  test_dummy.py
  test_schemas.py
  test_repository.py
  test_service.py
scripts/
  seed.py
docker/
  Dockerfile
  docker-compose.yml
k8s/
  namespace.yaml
  configmap.yaml
  pvc.yaml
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
- `docker/docker-compose.yml` — dev setup with hot reload, healthcheck, resource limits (CPU 0.5 / Memory 256M), named volume for DuckDB persistence

### Kubernetes
Manifests located in `k8s/`:

| File | Description |
|------|-------------|
| `namespace.yaml` | Namespace `dummy-user-manager` |
| `configmap.yaml` | Environment variables (`DB_PATH`) |
| `pvc.yaml` | PersistentVolumeClaim (1Gi) for DuckDB data |
| `deployment.yaml` | Single replica deployment with resource limits and health probes |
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

# Apply manifests
kubectl apply -f k8s/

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

## Guidelines
- Keep the project intentionally small and easy to understand
- Favor clarity over overengineering
- Organize code into layers: routes, services, repositories, schemas, db
- Swagger UI should work out of the box
- Include basic error handling for: user not found, duplicated email, invalid payloads

## Database Persistence
The `data/` directory is intentionally **not** ignored by git. This allows the DuckDB file (`data/users.duckdb`) to be committed and kept as an incremental snapshot alongside the codebase if desired.

## Non-Goals
- authentication/authorization
- frontend
- complex domain modeling
- multiple tables
- microservices
