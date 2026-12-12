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
uv run clean                     # remove caches, logs and DuckDB WAL files

uv run pre-commit run --all-files   # codespell, ruff check, ruff format, pyright, file hygiene
uv run pytest                       # tests (in-memory DuckDB, no file I/O)

# Docs grammar and spelling, en and pt-BR (needs Java 17+; downloads LanguageTool once)
scripts/languagetool.sh --background && uv run python scripts/check_text.py
```

CI (`.github/workflows/ci.yml`) runs ruff check, ruff format --check, codespell, pyright, pytest
and the LanguageTool check, then builds and pushes the image to GHCR on push.

## Architecture

```text
HTTP request → api/routes → services → repositories → db (DuckDB)
```

Each layer talks only to its direct neighbor:

- **`api/routes/`** (`users.py`, `auth.py`): HTTP only. Declare the route, inject the service
  through `get_service()` / `ServiceDep`, call one service method, and map domain exceptions to
  `HTTPException` with the right status code. No business logic, no SQL.
- **`services/`** (`UserService`): business rules: password hashing (bcrypt), login and
  lockout, conversion of repository dicts into response schemas through the module-level
  `_to_response()` helper.
- **`repositories/`** (`UserRepository`): raw parameterized SQL against DuckDB; rows come back
  as plain `dict[str, Any]` built from `cursor.description`. No HTTP, no hashing. Never build
  SQL from user input: values always go through `?` parameters (column names in `update()` come
  from the service, never from the request).
- **`db/`** (`connection.py`): `get_connection()` opens a new connection per request (intentional,
  no pool) and `init_db()` creates the `users` table on startup. `DB_PATH` comes from the
  environment.
- **`schemas/`**: Pydantic v2 request/response models and their validators.
- **`core/exceptions.py`**: domain exceptions.
- **`utils/setup_logger.py`**: loguru setup (stdout plus a rotating file in `LOGS_PATH`).
- **`_scripts/`**: the `serve`, `seed` and `clean` entry points from `[project.scripts]`.

### Exceptions

- Domain errors are plain `Exception` subclasses in `core/exceptions.py`, one per situation
  (`UserNotFoundError`, `EmailAlreadyExistsError`, `InvalidCredentialsError`,
  `UserBlockedError`, `UserInactiveError`, `UserEmailNotFoundError`). Each takes the identifying
  value (`user_id` or `email`), keeps it as an attribute and builds its own message.
- Repositories and services raise them; only routes translate them, with
  `raise HTTPException(status_code=..., detail=str(exception)) from exception`.
- Status codes: 401 invalid credentials, 403 blocked or inactive, 404 not found, 409 duplicated
  email, 422 invalid payload (Pydantic).
- `UserEmailNotFoundError` never reaches HTTP: login turns it into `InvalidCredentialsError` so
  the API does not reveal which emails exist.

### Logging

- Use loguru's `logger` with `{}` placeholders, never f-strings: `logger.info("User created —
  id='{}', email='{}'.", user_id, email)`.
- Levels: `debug` for reads (list, get), `info` for successful writes and logins, `warning` for
  expected client errors logged in routes (not found, duplicate email, failed login) and for a
  lockout.
- Never log passwords or hashes. Identify users by `id`; log the email only where it is the
  subject of the error (duplicate email, failed login).
- `setup_logger()` is called once, in the app lifespan, with `LOG_LEVEL` (`DEBUG`, `INFO` or
  `WARNING`).

## Data Model

One table only, `users`:

| Column | Type | Notes |
|---|---|---|
| `id` | VARCHAR PRIMARY KEY | UUID4 |
| `name` | VARCHAR NOT NULL | |
| `email` | VARCHAR NOT NULL UNIQUE | lowercase |
| `password` | VARCHAR NOT NULL | bcrypt hash |
| `is_active` | BOOLEAN NOT NULL DEFAULT TRUE | |
| `is_blocked` | BOOLEAN NOT NULL DEFAULT FALSE | |
| `failed_login_attempts` | INTEGER NOT NULL DEFAULT 0 | |
| `created_at` | TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP | |
| `updated_at` | TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP | |

The DuckDB file (`data/users.duckdb`) is **not** committed: `*.duckdb` is ignored by git and only
`data/.gitkeep` is tracked. The app creates the table on startup, and `uv run seed` recreates the
26 dummy users from scratch (it skips the ones that already exist).

## Endpoints

- `GET /health`: health check
- `GET /users`: list users (pagination with `limit`/`offset`, filters on `name`, `email`,
  `is_active`)
- `GET /users/{user_id}`: get a user by id
- `POST /users`: create a user
- `PUT /users/{user_id}`: update a user (partial: only the fields sent)
- `PATCH /users/{user_id}/inactivate`: set `is_active` to `false`
- `PATCH /users/{user_id}/reactivate`: set `is_active` to `true`, clear `is_blocked`, reset the
  counter
- `PATCH /users/{user_id}/unblock`: same behavior as reactivate
- `DELETE /users/{user_id}`: delete a user
- `POST /login`: authenticate a user by email and password

## Business Rules

- `email` must be unique and is normalized to lowercase on input.
- `name` must contain at least first and last name, letters only (accents supported).
- `password` must be 8-32 characters with at least one uppercase letter, one lowercase letter,
  one digit and one special character. It is stored as a bcrypt hash and never returned.
- `is_active` defaults to `true`, `is_blocked` to `false`.
- `created_at` and `updated_at` are managed by the database (`DEFAULT CURRENT_TIMESTAMP`).
- Deleting a user removes the record. Inactivating only sets `is_active` to `false`.
- Reactivating or unblocking sets `is_active` to `true`, `is_blocked` to `false` and
  `failed_login_attempts` to `0`. They are semantically distinct but share the same recovery
  state: `unblock` delegates to `reactivate` internally by design.
- Login with an unknown email or a wrong password raises `InvalidCredentialsError` (401): no
  email enumeration.
- After `MAX_LOGIN_ATTEMPTS` (default 5, env var) consecutive wrong passwords, the user is
  blocked. A successful login resets the counter.
- Login against a blocked user raises `UserBlockedError` (403); against an inactive user,
  `UserInactiveError` (403). `is_blocked` is checked before `is_active`, so a user that is both
  gets `UserBlockedError`. This precedence is intentional.

## Configuration

All configuration comes from environment variables: `DB_PATH`, `LOGS_PATH`, `LOG_LEVEL`,
`HOST`, `PORT`, `RELOAD`, `MAX_LOGIN_ATTEMPTS` (defaults in the README). Docker Compose sets
them in `docker/docker-compose.yml`; Kubernetes in `k8s/configmap.yaml`. When you add a
variable, update the README (both languages), the compose file and the configmap.

## Docker and Kubernetes

- Build context is always the project root:
  `docker build -f docker/Dockerfile -t ghcr.io/nielsencampos/dummy-user-manager:latest .`
- `docker/Dockerfile`: `python:3.13-slim`, `uv sync --frozen --no-dev`, non-root user.
- `docker/docker-compose.yml`: dev setup with hot reload, healthcheck, resource limits (CPU 0.5,
  memory 256M), bind mounts for `data/` and `logs/`.
- `k8s/`: namespace, configmap, deployment (`hostPath` volumes through `${LOCAL_PATH}`, limits
  100m/500m CPU and 128Mi/256Mi memory, health probes) and a ClusterIP service on port 80 → 8000.
- The deployment stays at `replicas: 1`: DuckDB is a single-file embedded database and does not
  support concurrent writes from several pods.

## Tests

- `tests/conftest.py` provides `db` (in-memory DuckDB with the table), `repository` and
  `service` fixtures. Tests never touch `data/`.
- `test_schemas.py` covers validators, `test_repository.py` the SQL layer, `test_service.py` the
  business rules (lockout, precedence, recovery).
- Any change to schemas, the service or the repository comes with a test that fails without it.
- `pytest` runs with `-W error`: a new warning fails the suite.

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
- Versions follow SemVer and live in two places: `pyproject.toml` and the `version=` of the
  FastAPI app in `main.py`. Run `uv lock` after changing the first.

## Non-Goals

- frontend
- complex domain modeling or multiple tables
- microservices
- connection pooling or a singleton DB connection: per-request connections are intentional
- HTTP route integration tests (TestClient): service and repository layers are fully tested in
  isolation
- a manual block endpoint (`POST /users/{id}/block`): blocking only happens through login
  lockout; `/unblock` is the recovery path
- `_to_response()` as a class or schema method: it is a module-level helper by design
