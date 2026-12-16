# Contributing

**English** · [Português (Brasil)](CONTRIBUTING.pt-BR.md) · [Español (Latinoamérica)](CONTRIBUTING.es-419.md)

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
5. Start PostgreSQL and the API, with 26 dummy users if you want them:
   ```bash
   cp .env.example .env   # set JWT_SECRET_KEY and POSTGRES_PASSWORD
   docker compose --env-file .env -f docker/docker-compose.yml up -d postgres
   uv run --env-file .env migrate
   uv run --env-file .env seed   # optional
   uv run serve
   ```
   See the [README](README.md) for Docker, Kubernetes and the full API reference.

## Working with an AI assistant

If you use an AI coding assistant (Claude Code or another), paste the block in
[docs/SESSION_PROMPT.md](docs/SESSION_PROMPT.md) at the start of each session. It asks which
language you want to talk in, checks the real state of the repo, and lists the rules that are
easy to break. [CLAUDE.md](CLAUDE.md) holds the project rules the assistant follows. For a
review, the `ponytail-review` and `ponytail-audit` skills in `.claude/skills/` are tuned for
this service.

## Making Changes

- Branch off `main` for your change; keep commits focused on one logical change each.
- Keep the layers apart: routes handle HTTP and map domain exceptions to status codes, services
  hold the business rules, repositories run the SQL. [CLAUDE.md](CLAUDE.md) lists the
  coding conventions.
- Run the checks before opening a pull request:
  ```bash
  uv run pre-commit run --all-files
  uv run pytest
  ```
  The pre-commit hooks run codespell (English spelling), Ruff (lint and format), Pyright and
  basic file hygiene on every commit. CI runs the same checks.
- Tests run against a throwaway PostgreSQL and a throwaway MySQL that testcontainers starts (Docker
  must be running; `--engine postgresql` is enough while you work). Add or update tests in `tests/` for any change to the schemas, the service or the
  repository. A change to the database schema is a new Alembic migration
  (`uv run --env-file .env alembic revision -m "..."`), never an edit of a released one.
- Before a release, run the Playwright QA suite against the live API (`uv run pytest qa`; see
  the QA section of the README).
- No database goes into the repository. Locally, start PostgreSQL with Docker Compose, then
  `uv run --env-file .env migrate` and, for dummy data, `uv run --env-file .env seed`.
- Docs are trilingual: `README.md` in English, `README.pt-BR.md` in Brazilian Portuguese and
  `README.es-419.md` in Latin American Spanish, and the same for CONTRIBUTING, CODE_OF_CONDUCT,
  SECURITY and the session prompt. Change all three versions in the same pull request.
- If you add, rename or delete a file, change its sentence in `scripts/tree.toml`, in the three languages, and write the
  [map of the project](docs/tree.md) again: `git add` the file, then `uv run python scripts/project_tree.py`.
- If you change any doc, check the text with LanguageTool in the three languages (needs Java 17+;
  the script downloads LanguageTool once into `.cache/`), and the links, the anchors and the
  structure of the translations with `check_docs.py`:
  ```bash
  scripts/languagetool.sh --background && uv run python scripts/check_text.py
  uv run python scripts/check_docs.py
  ```
  CI runs both too. If LanguageTool flags something that is not a real error, such as a product
  name, allow it in `scripts/text_check.toml` with a comment.

## Submitting a Pull Request

1. Push your branch and open a pull request against `main`.
2. Fill in the pull request template: what changed, why, and how you tested it.
3. CI (lint, format, spelling, type check, tests and the docs checks) must pass before a PR is
   merged.

## Reporting Bugs or Suggesting Features

Use the issue templates (Bug report or Feature request) when opening an issue. For security
issues, follow [SECURITY.md](SECURITY.md) instead of opening a public issue.
