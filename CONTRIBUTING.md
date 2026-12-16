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
   See the [README](README.md) for Docker, Kubernetes and the choices, and the [API reference](docs/api-reference.md).

## Working with an AI assistant

If you use an AI coding assistant (Claude Code or another), paste the block in
[docs/SESSION_PROMPT.md](docs/SESSION_PROMPT.md) at the start of each session. It asks which
language you want to talk in, checks the real state of the repo, and lists the rules that are
easy to break. [CLAUDE.md](CLAUDE.md) holds the project rules the assistant follows. For a
review, the `ponytail-review` and `ponytail-audit` skills in `.claude/skills/` are tuned for
this service.

## Making Changes

- Branch off `main` for your change; keep commits focused on one logical change each.
- **There are two APIs, in Python and in Go, and they give the same answers.** A change of behavior goes into both and into
  the contract, in the same pull request. "The contract", in [CLAUDE.md](CLAUDE.md#the-contract), has the steps. If you only know one of the two languages, say so: we can
  do the other part together.
- Keep the layers apart, in both: routes handle HTTP and status codes, services
  hold the business rules, repositories run the SQL. [CLAUDE.md](CLAUDE.md) lists the
  coding conventions.
- Run the checks before opening a pull request:
  ```bash
  uv run pre-commit run --all-files
  uv run pytest

  # if you changed the Go API
  scripts/go_test.sh
  (cd go && golangci-lint run && go vet ./... && go mod tidy -diff)
  ```
  The pre-commit hooks run codespell (English spelling), Ruff (lint and format), Pyright and
  basic file hygiene on every commit. CI runs the same checks.
- Tests run against a throwaway PostgreSQL and a throwaway MySQL that testcontainers starts (Docker
  must be running; `--engine postgresql` is enough while you work). Add or update tests for any change of a rule, of the SQL or of who may call a route. A change to the database schema is a new Alembic migration
  (`uv run --env-file .env alembic revision -m "..."`), never an edit of a released one.
- Before a release, run the Playwright QA suite against the live API (`uv run pytest qa`; see
  [Quality](docs/quality.md#qa), which has every check).
- No database goes into the repository. Locally, start PostgreSQL with Docker Compose, then
  `uv run --env-file .env migrate` and, for dummy data, `uv run --env-file .env seed`.
- The docs are in three languages: English, Brazilian Portuguese (`.pt-BR.md`) and Latin American Spanish (`.es-419.md`). That is every doc at the root and
  every page of `docs/`, except the few that are in English only. Change the three versions in the same pull request. If you do not speak one of them, say so.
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

Use the issue templates (Bug report or Feature request) when opening an issue. A security
flaw never goes in an issue, which everybody can read: [SECURITY.md](SECURITY.md) shows how to send it in private.

## What stays out

Before you spend your time, these are the ideas that we would refuse, however good the code:

- a frontend, sending email, and a public sign-up: only an admin creates users
- microservices, or more tables than users, tokens and invites need
- an ORM for the queries
- MariaDB, or any other database
- replicas, failover or backups of the database in the chart, or somebody else's database chart: for that there is the external mode
- a list of revoked access tokens: they live for 15 minutes
- a route to block a user by hand: only wrong passwords block, and inactivating already cuts the access

The [decisions](docs/adr/README.md) say why. If you think that one of them is wrong, open an issue before the code.

## Think we overdid it? It can get worse.

This project already has two APIs, two databases and a duck in a tie. If you know how to make it even more **OverKill**, open an [issue](../../issues) or send a pull request: the next version may carry your name.

And it does not have to be anything grand. Fixing a comma, pointing at a confusing sentence or asking a question is contributing too. For a big idea, start with an issue, and we talk before you
spend your weekend on it.

*Just no deploys on a Friday night.* 🦆
