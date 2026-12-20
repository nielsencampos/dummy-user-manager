# Session prompt

**English** · [Português (Brasil)](SESSION_PROMPT.pt-BR.md) · [Español (Latinoamérica)](SESSION_PROMPT.es-419.md)

Paste the block below at the start of a new development session with an AI coding assistant, then
write your request at the end. It works for anyone: the assistant first asks which language to talk
in, while code, comments, commits and PRs stay in English. See [CONTRIBUTING.md](../CONTRIBUTING.md)
for how to contribute.

---

```text
Before writing any code, get your bearings on `dummy-user-manager`. Do not change anything yet.

1. Before anything else, ask me which language to talk to me in, and use it from then on. Code,
   comments, commits, issues and pull requests are in English whatever language we talk in.

2. Read CLAUDE.md and README.md. If they contradict the code or this prompt, or if a request is
   ambiguous, ask me instead of inventing.

3. Check the real state, and do not trust memory or this prompt over it:
   - `git status`, the current branch, and `git log origin/main -5`
   - open pull requests and their CI, Dependabot's included: `gh pr list`
   - in a sub-session (see "How we work"), whether the tests pass:
     `uv sync && uv run pytest` (Docker must run: the tests start a PostgreSQL and a MySQL container)
   - in a sub-session too, whether the API starts: PostgreSQL up
     (`docker compose --env-file .env -f docker/docker-compose.yml up -d postgres`),
     `uv run --env-file .env migrate`, `uv run serve`, then `curl localhost:8000/health`

4. Tell me in a few lines: what state the repo is in, anything unexpected, and your plan for what I
   asked. If the work is more than a small fix, wait for my approval before starting.

How we work:
- This session is the manager and the planner: it talks to me, plans, and follows the work. Each
  task and each validation runs in its own sub-session, which reports back in a few lines. Give it a
  complete brief, with the rules below that apply, instead of this prompt. If your tool has no
  sub-sessions, use subagents, or write the brief and ask me to open a new session with it.
- Discuss first when I am thinking aloud. A question like "what do you think?" is not a request to
  implement. If you are unsure which it is, ask.
- Commit, push, open a PR, merge, tag or release only when I ask. Keep `.env`, `data/*.duckdb`,
  logs and editor folders out of commits: add files by path, never everything.
- Small commits, on a new branch from an up-to-date main, one PR per piece of work.
- Do not poll CI.
- Be careful with cost: this conversation's size is what costs the most. Do not read what you do not
  need, and suggest a new session when this one gets long.
- Report honestly: what was tested, what was not, and any mistake of yours.

Testing:
- All static checks, the same as CI: `uv run pre-commit run --all-files`
  (codespell, ruff check, ruff format, pyright)
- Tests: `uv run pytest` (PostgreSQL and MySQL through testcontainers; a new warning fails the suite)
- The Go API: `scripts/go_test.sh` (needs Go and Docker; the same two databases)
- Docs, after changing any *.md (needs Java 17+):
  `scripts/languagetool.sh --background && uv run python scripts/check_text.py`, then
  `uv run python scripts/check_docs.py` (links, anchors, same structure in every language)
- A change to the API: start it with `uv run serve` and try the endpoint in Swagger UI
  (`/docs`) or with curl, the success and the error paths.

Rules that are easy to break:
- Layers: routes handle HTTP and map domain exceptions to status codes; services hold the
  business rules; repositories run parameterized SQL and return dicts. No SQL in routes or
  services, no `HTTPException` outside routes, no SQL built from user input.
- Two APIs, Python (`src/`) and Go (`go/`), with the same behavior. `api/` and `docs/contract.md` hold
  the contract, recorded from the Python one: a change in behavior goes into both, in the same PR.
- Login never reveals whether an email exists: unknown email and wrong password are the same
  401. Blocked is checked before inactive. Never log passwords, hashes, tokens or invites.
- Every `/users` route needs a token: `/users/me` for any user, the rest for admins only
  (`CurrentUser` / `AdminUser` in `api/dependencies.py`). The last usable admin (active,
  not blocked and with a password) cannot be inactivated, deleted, demoted or locked out. Secrets
  come from the environment, never from the code.
- Four tables (`users`, `refresh_tokens`, `personal_access_tokens`, `user_invites`), owned by
  Alembic: a schema change is a new migration, never an edit of a released one, and no API creates
  tables. A new column has a comment in the database and a row in `docs/data-model.md`. Several replicas share one database, PostgreSQL or MySQL, so a race is closed in the
  database (a unique index, one atomic statement or a row lock), never with a check before writing.
- The coding conventions in CLAUDE.md (type annotations on locals, docstring format, `Final`
  constants, imports through the package `__init__.py`).
- A new environment variable goes into the README (all three languages), `.env.example`,
  the Compose files in `docker/` and the Helm chart's `config` values and schema (a secret goes
  through a Secret, never a value).
- Never `latest`: images pinned by tag and digest, runners, tools and actions by exact version.
- Every change to a translated doc (those at the root, this prompt and almost every page of `docs/`)
  updates the English, Brazilian Portuguese and Latin American Spanish versions in the same PR.

For a review, use the `ponytail-review` skill (a change) or `ponytail-audit` (the whole repo).

Open work: the open issues on GitHub (`gh issue list`). Check them before relying on anything else.

My request for this session:
```
