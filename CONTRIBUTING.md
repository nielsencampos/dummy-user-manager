# Contributing

Thanks for your interest in contributing to this project!

## Getting Started

1. Fork the repository
2. Clone your fork:
   ```bash
   git clone https://github.com/<your-username>/dummy-user-manager.git
   cd dummy-user-manager
   ```
3. Install [uv](https://docs.astral.sh/uv/) and sync dependencies:
   ```bash
   uv sync
   ```
4. Install the pre-commit hooks, once:
   ```bash
   uv run pre-commit install
   ```
5. Start the API and, optionally, seed it with 26 dummy users:
   ```bash
   uv run serve
   uv run seed
   ```
   See the [README](README.md) for Docker, Kubernetes and the full API reference.

## Making Changes

- Branch off `main` for your change; keep commits focused on one logical change each.
- Keep the layers apart: routes handle HTTP and map domain exceptions to status codes, services
  hold the business rules, repositories run the DuckDB queries. [CLAUDE.md](CLAUDE.md) lists the
  coding conventions.
- Run the checks before opening a pull request:
  ```bash
  uv run ruff check . && uv run ruff format --check .
  uv run pyright
  uv run pytest
  ```
  The pre-commit hooks run Ruff, Pyright and basic file hygiene on every commit. CI runs the
  same checks.
- Tests use an in-memory DuckDB instance. Add or update tests in `tests/` for any change to
  the schemas, the service or the repository.
- The database file (`data/users.duckdb`) is not committed. Recreate it with `uv run seed`.

## Submitting a Pull Request

1. Push your branch and open a pull request against `main`.
2. Fill in the pull request template: what changed, why, and how you tested it.
3. CI (lint, format, type check and tests) must pass before a PR is merged.

## Reporting Bugs or Suggesting Features

Use the issue templates (Bug report or Feature request) when opening an issue. For security
issues, follow [SECURITY.md](SECURITY.md) instead of opening a public issue.
