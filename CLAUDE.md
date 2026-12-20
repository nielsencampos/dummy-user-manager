# CLAUDE.md

Rules for AI assistants (and humans) working on **Dummy User Manager**: a small user management
API, written twice with the same answers, in Python 3.13 (uv, FastAPI) and in Go, on PostgreSQL 19 or MySQL 9.7, meant as a clean portfolio/demo backend.
Keep it intentionally small: favor clarity over overengineering.

For the user-facing overview and deployment steps, see [README.md](README.md), and for the endpoints
[docs/api-reference.md](docs/api-reference.md). For
the contribution workflow, see [CONTRIBUTING.md](CONTRIBUTING.md). To start a session with an AI
assistant, paste [docs/SESSION_PROMPT.md](docs/SESSION_PROMPT.md).

## Commands

```bash
uv sync                          # install everything, dev tools included
docker compose --env-file .env -f docker/docker-compose.yml up -d postgres   # local PostgreSQL
docker compose --env-file .env -f docker/docker-compose.yml up --build   # everything .env chooses
scripts/switch_database.sh local   # a Compose install to the other database (or external)
uv run --env-file .env migrate   # alembic upgrade head (the API never creates the schema)
uv run serve                     # API on http://localhost:8000, Swagger UI at /docs (reads .env)
uv run --env-file .env seed      # create the 26 dummy users (skips existing ones)
uv run --env-file .env create-admin   # create an admin (ADMIN_* env vars, or asks)
uv run clean                     # remove the project's own caches and logs
uv run --extra mcp mcp-server    # MCP server over stdio (an MCP host starts it)
uv run --extra mcp mcp-server-http   # the same as a service over HTTP, on port 8001
uv run --env-file .env migrate-db   # SOURCE_DATABASE_URL into DATABASE_URL, the other engine
uv run --env-file .env --extra duckdb migrate-from-duckdb data/users.duckdb   # 2.x upgrade, once
uv run --env-file .env alembic revision -m "..."   # a new migration (see alembic.ini)

uv run pre-commit run --all-files   # codespell, ruff check, ruff format, pyright, file hygiene
uv run pytest                       # tests, on PostgreSQL and on MySQL (testcontainers; Docker must run)
uv run pytest --engine mysql        # only on one of them (postgresql or mysql)
uv run pytest --cov                 # the same, with branch coverage per file (fails under 97%)
uv run pytest qa                    # QA: Playwright against a live API, report in qa/output/
uv run pytest qa --engine mysql     # the same on MySQL (PostgreSQL is the default)
uv run pytest qa --api go           # the same on the Go API (also with --engine mysql)
uv run pytest qa --tls              # the same with the database over TLS (any --api and --engine)
uv run pytest qa --api both         # both APIs at once on one database, and nothing else
uv run pytest qa --image dummy-user-manager:local   # on the images (also -go and -mcp, same tag)
uv run pytest qa --url http://...   # on an API that already runs, such as one in a cluster
uv run pytest tests/test_mcp_server.py tests/test_mcp_write_tools.py tests/test_mcp_http.py --api go
uv run pytest tests/test_go_matches_python.py --api go   # both APIs on random broken requests
uv run python scripts/export_openapi.py   # write api/openapi.yaml and Go's copy again, after a route changes
uv run pytest tests/test_contract.py --record-cases   # write the answers in api/cases/ again
uv run pytest tests/test_chart.py   # what the chart renders for each choice (needs Helm, no cluster)
scripts/k8s_netpol_check.sh         # the chart on a throwaway kind cluster, 8 combinations (17 minutes)
scripts/k8s_netpol_check.sh --ip-family ipv6 go-mysql-local   # some of them, on another kind of cluster
helm lint charts/dummy-user-manager --set image.repository=ghcr.io/example/dummy-user-manager

scripts/go_test.sh                  # Go tests, both databases, -race and coverage (fails under 95%)
TEST_ENGINE=mysql scripts/go_test.sh -run TestContract   # one database, some tests
(cd go && go run ./cmd/api)         # the Go API; it reads the environment, never `.env`
(cd go && golangci-lint run && go vet ./... && go mod tidy -diff)
(cd go && go run golang.org/x/vuln/cmd/govulncheck@v1.11.0 ./...)

# Docs grammar and spelling, en, pt-BR and es-419 (needs Java 17+; downloads LanguageTool once)
scripts/languagetool.sh --background && uv run python scripts/check_text.py
uv run python scripts/check_docs.py # docs links, anchors and same structure per language, offline
uv run python scripts/project_tree.py   # write docs/tree.md again, after adding, renaming or deleting a file

# The site, with the Node of site/package.json
npm ci --prefix site && npm run build --prefix site && uv run python scripts/check_site.py
```

CI (`.github/workflows/ci.yml`) runs on every push and pull request, on `ubuntu-24.04`, with a
read-only token by default and every action pinned to a full commit SHA (the version in a trailing
comment; Dependabot updates both): ruff check, ruff format --check, codespell, pyright,
`terraform fmt -check` and `terraform validate` on `infra/` once (`lint`, no apply and no
credentials), the docs checks (`text`: `check_docs.py`, `project_tree.py --check`, then LanguageTool), and pytest
with branch coverage (`test`, `pytest --cov`, failing under the
`fail_under` of `[tool.coverage.report]`) on a Python matrix that a
`python-versions` job reads from the files: the floor in `requires-python` and the minor in
`docker/Dockerfile`'s `FROM python:X.Y-slim` (one entry when they match), set through
`UV_PYTHON`. So a Dependabot bump of the image is tested on the new Python with no edit to the
workflow. `test` has `postgres` and `mysql` service containers (the pinned images) and sets
`TEST_DATABASE_URL` and `TEST_MYSQL_DATABASE_URL` to them: one run covers both engines, and so does the
coverage. `go-lint` (golangci-lint, `go vet`, `go mod tidy -diff`, govulncheck, all by exact version) and
`go-test` (`scripts/go_test.sh`, with the same two service containers and uv for the migrations, then the MCP
server's tests and `tests/test_go_matches_python.py` with `--api go`) check the Go API. `qa` runs the QA for each API on each database (a matrix of four),
with and without `--tls`, and `--api both` in the Go ones; it keeps the report of a run that failed. `images`
builds the three images, never pushed, and runs the QA with `--image` on the four combinations. A `helm` job (Helm and kubeconform pinned by version and checksum)
runs `tests/test_chart.py` (`helm lint --strict` and `helm template` on every choice; the `test` job leaves it out) and
`kubeconform -strict` on each choice and on a copy between databases. `site` builds the site and runs `scripts/check_site.py`
on it (each link and anchor, and each diagram in a browser). `ci-ok` (`if: always()`) needs every other
check job and fails unless all of them succeeded: it is the one check the `main` ruleset requires,
so the required name never depends on the matrix. A new check job goes in its `needs` and in
`build-and-push`'s. CI builds and pushes the three images to GHCR (`<repo>`, `<repo>-go` and `<repo>-mcp`) only
on a push to `main` (the commit SHA) and on a push of a `v*` tag (the version, e.g. `3.0.0`, and
the commit SHA); never a `latest` tag (`flavor: latest=false`). A test compares them with the ones `images` tries. On a `v*` tag only, after the
image, whose job checks first that the chart's `version` and `appVersion` match the tag, `chart-release` sets the
packaged chart's `image.repository` to `ghcr.io/<owner>/<repo>` (lowercased, from the running
repository: no owner is written in the repo), and pushes it with `helm push` to
`oci://ghcr.io/<owner>/charts` (`packages: write` on that job only). After it, also on a `v*` tag only, `site-release` publishes the same
build of `site` on GitHub Pages (`pages: write` and `id-token: write`, on that job only). Other branches and pull
requests never publish.

**Never `latest`, anywhere** (maintainer rule): images pinned by tag and digest, runners by
version (`ubuntu-24.04`), tools and actions by exact version or SHA, and the project's own image
deployed by version. The PostgreSQL image (`postgres:19.0-alpine3.25@sha256:...`) is pinned in
`docker/docker-compose.db-postgresql.yml`, `charts/dummy-user-manager/values.yaml` (split into `repository`,
`tag` and `digest`), `ci.yml`, `tests/conftest.py`, `qa/conftest.py` and
`go/internal/dbtest/dbtest.go`; `tests/test_pins.py`
fails until all six match (Dependabot bumps only the first two). The MySQL image
(`mysql:9.7.4@sha256:...`) is pinned in the same places, with `docker/docker-compose.db-mysql.yml`, and the same test compares
them. MySQL stays on 9.7 LTS: Dependabot ignores a new major. The
version of Go is in `go/go.mod`, patch included, and `setup-go` reads it there; Dependabot bumps the `golang` image in
`docker/go.Dockerfile`, and the test fails until `go.mod` follows. uv is pinned twice, in
`docker/Dockerfile` and in `ci.yml` (`UV_VERSION`, used by every `setup-uv` step), and the same test
compares them. The pre-commit hooks run ruff, codespell and pyright from `uv.lock`, so they never
disagree with CI. The site's Node is in `site/package.json` (`engines`), which CI reads, and its packages are exact there and
locked in `package-lock.json`. `overrides` there forces `css-what` 8, which has the fix of three security alerts, since svgo still asks for 7:
it leaves when svgo asks for 8 by itself.

## Architecture

```text
HTTP request → api/routes → services → repositories → db (PostgreSQL or MySQL, through a pool)
```

Each layer talks only to its direct neighbor:

- **`api/dependencies.py`**: the FastAPI dependencies. `get_db()` returns the app's `Database`
  (`app.state.database`), not a connection; `UserServiceDep` and `AuthServiceDep` wire the services to
  it; `get_identity()` resolves the bearer token, an access or a personal one (401, or 403 for a
  blocked or inactive user), and holds a `read` token to `GET` (403). `CurrentUser` and `AdminUser`
  (which also requires the admin role) refuse every personal token (403): they are the default for
  a new route. A route that a personal token may call takes `CurrentUserOrToken` or
  `AdminUserOrToken`. Never use those two on a route that shows or sets a credential.
- **`api/middleware.py`**: `SecurityHeadersMiddleware`, a pure ASGI middleware that adds
  `X-Content-Type-Options`, `X-Frame-Options` and `Referrer-Policy` to every response, a
  `Content-Security-Policy: default-src 'none'` to non-HTML responses (Swagger UI and ReDoc load
  their assets from a CDN, so HTML gets none), and `Cache-Control: no-store` under `/auth/` and
  `/users`. It also turns an exception nobody expected into the 500, and logs only its class and where it was
  (`describe_error()` and `where()` in `utils/`): the server would log the whole text. The `Location` of a 307 loses
  its scheme and host there. `BodyLimitMiddleware` answers 413 to a body over 16 KB (`MAX_BODY_BYTES`), before the
  route runs: a body is read before its token is checked. HSTS and rate limiting belong at the ingress, not in the app.
- **`api/docs.py`** and `api/pages/`: Swagger UI and ReDoc, by exact version and hash, since people type their
  password there. The Go API has a copy, written by the exporter.
- **`api/responses.py`**: the error responses for OpenAPI. Every route has an explicit `description`
  (never its docstring) and `responses=error_responses({...})` with each error status it may answer;
  `tests/test_errors.py` lists them per route.
- **`api/routes/`** (`users.py`, `auth.py`, `personal_tokens.py`, `invites.py`): HTTP only. Declare the route,
  require `CurrentUser`, `AdminUser` or their `OrToken` version, inject the service, call one
  service method, and map domain exceptions to `HTTPException` with the right status code. No
  business logic, no SQL. `/users/me` routes are declared before `/users/{user_id}`.
- **`services/`**: business rules.
  - `UserService`: password hashing (bcrypt), the breached password check, login and lockout,
    roles, the last admin protection, refresh token revocation when a user changes password or is
    inactivated (in the same transaction; a delete cascades to the tokens), users without a
    password (`create_user()`), and conversion of repository dicts into response schemas through the
    module-level `_to_response()` helper.
  - `TokenService`: signs and checks the JWT access tokens (HS256) and issues, rotates and
    revokes refresh tokens. `rotate_refresh_token()` consumes the old token and stores the next
    one in one transaction (see Concurrency). Its clock is injectable (aware UTC), so tests move
    time instead of waiting.
  - `PersonalTokenService`: creates, lists, revokes and checks personal tokens. `check()` finds one
    by its hash; `record_use()` stores the last use at most every 5 minutes (`LAST_USE_INTERVAL`).
    Every new password goes through `hash_new_password()` (breach check and bcrypt, outside any
    transaction) and then `store_password()` (inside one: ends the pending state, cancels the
    invite, revokes the refresh tokens).
  - `InviteService`: creates an invite for a pending user and accepts one (`INVITE_LIFETIME`, 24
    hours, a constant).
  - `AuthService`: login, refresh, logout, and `authenticate()`, which reads the user again on
    every request and returns an `Identity`: the user, and the scope of a personal token (`None`
    for an access token). The `dum_pat_` prefix tells the two kinds apart.
- **`clients/`** (`PwnedPasswordsClient`): the API's one outbound call. It SHA-1s a password, sends
  only the first 5 hex characters to the HIBP range API (`Add-Padding: true`, a User-Agent
  derived from the installed distribution's name and version by `default_user_agent()`, with no
  URL and no personal data, so a project made from the template names itself; the constructor
  takes a `user_agent` override, a 3-second timeout, httpx2), matches the suffix locally (a padded
  entry has a count of 0) and raises `BreachCheckUnavailableError` on a network error, timeout or non-200.
  Its transport is injectable, so tests pass a mocked one. `api/dependencies.py` builds one shared
  instance (`get_pwned_passwords_client()`) and hands it, with `get_breach_check_mode()`, to
  `UserService`; the lifespan closes it on shutdown. No business rule lives there.
- **`repositories/`** (`UserRepository`, `RefreshTokenRepository`, `PersonalTokenRepository`,
  `InviteRepository`): raw
  parameterized SQL through `Database` (`fetch_one()`, `fetch_all()`, `execute()`, which gives the number
  of rows matched); rows come back as plain `dict[str, Any]`, ids as text. No driver, no HTTP, no hashing,
  no ORM. **One SQL for both engines:** no `RETURNING` (the id is made with `uuid4()`, and a write is read
  back in the same transaction), `CURRENT_TIMESTAMP(6)` and not `now()`, `FOR UPDATE` or
  `engine.lock_row`, ids as `UUID` and times as aware datetimes in the parameters. What cannot be shared
  goes in `db/engines/`, never in an `if` here. Never build SQL from user input: queries are
  `LiteralString` (pyright checks it), values go through `%s` parameters, and `update()` takes each
  assignment from `UPDATABLE_COLUMNS`. The unique index on the email is the check (inside a savepoint), and
  its violation becomes `EmailAlreadyExistsError`; a user id is parsed as a `UUID`, and a malformed one is
  "not found", never sent to the database. The list filters are literal: `%`, `_` and `\` are escaped,
  and the text is put in lowercase in Python (`_lower()`), since each engine knows its own letters. No name or
  email has a NUL character, so an email or filter with one matches nobody, without a query. Each
  repository with writes that must be atomic has `run()` (see Concurrency).
- **`db/`**: `database.py` has `Database`, the seam between the repositories and the pool: it lends a
  connection per unit of work (`connection()` for a statement, `run()` for an atomic unit of work)
  and takes it back right after. Inside a block, every repository on the same `Database` uses the
  same connection (kept per thread), so a transaction of one covers the others. `Database(pool.connection,
  engine_for(url))` in the app, `script_database()` in the CLI scripts. `connection.py` has `open_pool()`,
  `get_connection()` and `wait_for_database()`, for whatever `DATABASE_URL` points to. `migrate.py` runs
  Alembic (`upgrade()`, `downgrade()`, `alembic_config()`, built in code: the URL goes through
  `config.attributes`, never the ini).
  - `engines/` is everything the two databases do differently, behind the `Engine` class of `base.py`:
    connecting, the pool, dict rows, the row lock, the filter's condition and what each error means.
    `engine_for()` picks one by the scheme of the URL. Both pools: up to 10 connections, autocommit, UTC, `READ COMMITTED`,
    checked on checkout, a vanished server given up in about 10 seconds and a slow query never cut.
  - `postgresql.py`: psycopg 3 and `psycopg_pool`. `mysql.py`: PyMySQL, with SQLAlchemy's `QueuePool` only
    as a pool. A MySQL connection sets by itself what the app counts on: `READ COMMITTED`, a strict
    `sql_mode`, the time zone, `utf8mb4_0900_bin` and `FOUND_ROWS`. It opens its own socket, since PyMySQL
    has no setting for the options that find a dead server. TLS is always required, and
    `MYSQL_SSL_CA` turns on the check of the certificate and the name.
  - `migrations/` holds `env.py` and `versions/` (raw SQL DDL through `op.execute`, for each engine).
    PostgreSQL runs in one transaction under an advisory lock. MySQL commits each DDL statement, so it runs
    under `GET_LOCK`, and `mysql_ddl.py` skips what an interrupted run already did. A table is taken for a
    leftover only by its comment: `dummy-user-manager`, alone or with `: ` and a text after it.
  - `copy.py` has `copy_database()`, what `migrate-db` runs. The source is read in `Database.snapshot()`, a
    transaction the server keeps read-only, and the destination gets everything in one `run()`, under a
    lock (`Engine.lock_copy`), and is read back and compared before the commit. Rows go in batches of
    `BATCH_SIZE`, by primary key. `TABLES` names every column: a migration that adds one adds it there, and a
    test fails until it does. Rows are compared by key, never side by side: each engine sorts text its way.
- **`schemas/`**: Pydantic v2 request/response models and their validators.
- **`core/exceptions.py`**: domain exceptions.
- **`main.py`**: the app, its lifespan (checks the settings, opens the pool, creates the first admin),
  the two health checks and the 422 handler, whose body has only `type`, `loc` and `msg` per error
  (`ValidationErrorResponse`), never the input. No `msg` quotes the input either: a library message
  that does gets replaced, as `check_email()` does for `EmailStr`.
- **`core/config.py`**: every environment setting, each raising `ConfigurationError` when wrong:
  `load_database_url()` (`DATABASE_URL`, `postgresql://` or `postgres://`, parsed by libpq on startup, or
  `mysql://`, parsed by `parse_mysql_url()`, which takes no options; never logged nor quoted in the error),
  `load_mysql_ca()` (`MYSQL_SSL_CA`), `load_host()` (`HOST`; `::` is every address of both families, which uvicorn alone would take as IPv6 only) and
  `load_port()` (`PORT`, 1 to 65535; both also for the MCP service's `DUM_MCP_HOST` and `DUM_MCP_PORT`),
  `load_max_login_attempts()` (`MAX_LOGIN_ATTEMPTS`, checked on startup), `load_auth_settings()` (the JWT key and token lifetimes,
  checked on startup), `load_breach_check_mode()` (`BreachCheckMode`, from `BREACHED_PASSWORD_CHECK`, checked
  on startup), `load_log_level()` (`LOG_LEVEL`, any case, normalized by `check_log_level()`) and
  `admin_from_env()` (the optional first admin).
- **`utils/setup_logger.py`**: loguru setup (stdout plus a rotating file in `LOGS_PATH`).
- **`_scripts/`**: the `serve`, `migrate`, `seed`, `create-admin`, `clean`, `mcp-server`,
  `mcp-server-http`, `migrate-db` and
  `migrate-from-duckdb` entry points from `[project.scripts]`. `serve` loads `.env` into the
  environment (which wins over it) before it reads its own settings. `migrate` waits up to 60s for the
  database, then runs `alembic upgrade head`; `seed` and `create-admin` need the schema and say so.
  A missing `DATABASE_URL`, a database that does not answer or any other expected error is one
  line on stderr (never the URL nor the driver's message) and exit code 1, not a traceback.
  `migrate-db` copies every row from `SOURCE_DATABASE_URL` to `DATABASE_URL`, in either direction between the
  two engines: an empty destination gets everything, one with exactly the same rows is a no-op (exit code 0),
  and anything else is refused with nothing written (other rows, two databases of one engine, a schema
  that is not at head, a value that does not fit). Errors name a row by its id, never by a value or a hash.
  `--check` makes the checks only. The URLs come from the environment, never from an argument.
  `migrate-from-duckdb` (extra `duckdb`) copies a 2.x DuckDB file's users and refresh tokens into
  a migrated PostgreSQL database (it refuses a MySQL URL): one transaction, `ON CONFLICT DO NOTHING` (idempotent), ids and hashes kept,
  naive DuckDB timestamps read as UTC, orphan tokens skipped, 1.x files (no `role`, no tokens)
  accepted.
- **`mcp_server/`**: the optional MCP server (stdio, or a service over HTTP), outside the request path above. It
  is an HTTP client of the REST API (`ApiClient`, httpx2), never a layer of it: it must not import
  `api`, `services`, `repositories` or `db`, nor connect to the database. `config.py` reads
  `DUM_API_*`, `api_client.py` sends the personal token and turns a 401 into an error that names
  `DUM_API_TOKEN`, with no retry (it cannot be renewed), `tool_calls.py` has `read()` and `change()`,
  the only ways a tool calls the API, and `server.py` registers the read-only tools (`whoami`,
  `list_users`, `get_user`, `user_counts`). Arguments are validated and outputs are built from the
  API's schemas, so no password, invite, hash or token can reach the model. An API error becomes a
  `ToolError` with the API's public `detail` only (a 422's list as `field: msg`; a generic message for
  5xx and network errors).
  - `write_tools.py` has `create_user` (no password and no role: always a pending `user`),
    `update_user` (name and email), `reactivate_user` (which also unblocks), `inactivate_user` and
    `change_user_role`. No tool unblocks by itself, deletes, sets a password or reads an invite.
  - `UserManagerServer.list_tools()` shows them only when `GET /users/me` says `token_scope`
    `read:write` and role `admin`, asked on every listing; any doubt (the API down included) hides
    them. Hiding is not the protection: a hidden tool can be called, and the API's 403 is.
  - `confirmation.py` asks the person, through the SDK's `Resolve`/`Elicit`, never `ctx.elicit()`, which
    does not work in the 2026-07-28 protocol; the tests run both protocols. Every change of role, state
    or email asks. No tool takes an argument that could stand in for the answer. The form has no fields:
    accepting is the yes. The question has three lines and no blank one, since Claude Code cuts the
    rest: what will happen, then the user, through `describe()`, which quotes and escapes what users
    typed and shortens a very long name. After a yes the user is read again and compared: that narrows the race but does not close
    it, since the API has no conditional update. No elicitation in the host: the tool refuses.
  - A change is sent once. When it may have been made in spite of the error (an answer lost, a 5xx, a
    body that is not a user), the error says so (`MAYBE_CHANGED`).
  - `http_service.py` is the same server for several callers (`mcp-server-http`), over Streamable HTTP.
    It has no token: each request brings its caller's, and `CallerApiClient.token()` reads it from the
    request (the SDK's context variable), with no fallback. **Nothing about a caller may outlive their
    request**: no session (`stateless_http`), no cookie from the API, no cache of a listing. A new
    attribute on a shared object is how that breaks. No personal token is a 401 before the API; the API
    judges the rest. A question travels sealed with `DUM_MCP_STATE_KEY`, bound to the caller, the tool and
    the arguments, so any replica can take the answer. Only the 2026-07-28 protocol can ask: the older one
    needs a session, so `_question()` refuses. Answers are plain JSON, not streams, which the SDK cuts
    when the process stops.
    Two things were accepted: the same yes sent twice within its 10 minutes counts again if the user is word for word
    as the person saw them (the caller has the token, and could call the API with no question), and a host that looks private is not
    resolved, so a name that points to a public address passes: the NetworkPolicy is the real limit.

  The `mcp` SDK is the optional extra `mcp` (also pulled into the dev group), so `uv sync
  --no-dev` in the image never installs it. Logs go to stderr: stdout is the protocol.

### The Go API

`go/` is the same API in Go, with every route. It has an image, and
Compose and the chart start it. `docs/contract.md` and `api/cases/` say what it must do, and the Python code is
right when they disagree. The layers and most names are the Python ones:

```text
cmd/api → internal/api → internal/service → internal/repository → PostgreSQL or MySQL
```

- **`cmd/api`**: settings, pool, schema check, first admin, server, and a stop that waits for the requests in
  progress. The version comes from `-ldflags "-X main.version=..."`. `/api healthcheck` asks `/health` of the same container,
  for Docker: the image has no shell nor curl.
- **`internal/api`**: `routes.go` is the table of routes (method, path, who may call, fields of the body and of
  the query, handler). **The zero value of `access` is the safe one**: a login is needed and a personal token is
  refused. `api.go` runs the checks in the contract's order, and refuses a `password` sent with a personal token on
  any route. `onUser()` (`users.go`) makes the handler of a route about the user in its path. `router.go` gives
  Starlette's 404, 405, `Allow` and 307 over `http.ServeMux`; `json.go` is a scanner of our own and `validation.go` has Pydantic's errors, both compared
  with Python on random input. `multipart.go` is python-multipart's parser, ported, since Go's refuses what it takes and the other way round;
  `tests/test_go_matches_python.py` sends random broken requests to both APIs. `openapi.json` and `pages/` are written by `scripts/export_openapi.py`, never by hand.
- **`internal/service`**: business rules. No HTTP, no SQL. A refusal is a typed error, and any other error is a 500.
- **`internal/repository`**: the SQL, once for both databases, with `?` as the placeholder. What differs is behind
  the `engine` interface (`postgresql.go`, `mysql.go`). It never creates nor changes a table: `SchemaRevision`
  (`schema.go`) is the newest Alembic revision it knows, and a new revision updates it.
- **`internal/client`** (Pwned Passwords) and **`internal/config`** (settings, with the messages of `core/config.py`).
- **`internal/dbtest`**: the real databases of the tests. Each package makes its own, migrated by the Python code.

Rules:

- **Every write that needs more than one statement is a function given to `Database.Run()`**, which repeats it
  after a deadlock. Inside it use only `tx`, never the outer database: that one would take a second connection and
  see nothing of the transaction. No bcrypt and no HTTP inside.
- A request goes on when its client leaves (`finishWhatStarted`), or a client could stop the count of its wrong
  passwords. Never hand `r.Context()` of net/http to a service without it.
- Never print a driver's error: `repository.Error` keeps only its code or kind. Settings that are secret are a
  `config.Secret`, which prints `[hidden]`.
- No framework, no assertion on an error's text in the code, and a comment that says why, not what. Exported names
  have a doc comment. `//nolint` names the rule and the reason.
- **A write of a user** gets its line in `TestColumnsThatEachWriteChanges`, compared with the Python repository column
  by column, `updated_at` included: no case of the contract sees a wrong one.
- **Tests:** `dbtest.Each` runs a test on both databases. `TestContract` runs every case. Never change a case for Go.
  The race tests are in `service/races_test.go` (login, refresh and logout) and `changes_races_test.go` (the rest), and follow
  the rule of the Python ones: each fails when its lock is removed. `crossover_test.go` crosses passwords, tokens and
  invites with the Python services.

### The contract

`api/openapi.yaml` and `api/cases/` freeze what the API answers, for the Go API of 4.0 to copy, and
[docs/contract.md](docs/contract.md) says what they cannot (order of the checks, tokens, locks, log
events, settings). `tests/test_contract.py` fails when the app differs from the files, whether our
code or a dependency changed. When a route, a schema, a message or a header changes on purpose:

1. `uv run python scripts/export_openapi.py`, which writes the YAML, and the JSON and the pages that the Go API embeds.
2. Add cases to the file in `api/cases/` that fits: only `name` and `request`. Every declared status
   and a 422 for every field need one, or a test fails.
3. `uv run pytest tests/test_contract.py --record-cases` writes the answers. Never write one by hand.
4. Read the whole diff of `api/`: the recorder accepts whatever the app answers. A line you did not
   mean to change is a bug.
5. Update `docs/contract.md` when what changed is something it describes.

A dependency bump that changes an answer is a change of the contract: decide it with the maintainer,
never just record it. CI runs the cases on both Python versions, so an answer that depends on the
version cannot be a case.

### Concurrency

The API runs several replicas against one database, so every race is closed in the database.

**Every transaction is a function passed to `run()`**, in the services and in the repositories. A deadlock
runs it again from the start (3 attempts), so it must read again whatever it decides on and do nothing
outside the database: no bcrypt, no HTTP, no log of something done. A nested `run()` is a savepoint and
is not repeated alone. `transaction()` is for staging races in the tests.

**On MySQL** the same locks hold, with three differences. `FOR UPDATE` also holds back the insert of a child
row (the foreign key locks the parent), so insert a token or an invite only under its owner's lock. A locking
read locks every row it reads, not only the ones it returns: `lock_active_admins()` has a hint for the index on
`role`, which exists on MySQL only. And it waits for an uncommitted row that would match, where PostgreSQL does
not see it: a removal of the other admin waits for an invite being accepted.

**No connection is held during slow work** (bcrypt, Pwned Passwords): never call either inside
`connection()`, `transaction()` or `run()`. So what was read before the slow step may be stale after it, and
whoever writes locks the row and compares first.

- **Email uniqueness:** the unique index on `lower(email)`, not a check before the insert.
- **Failed logins** (and wrong current passwords): `increment_failed_attempts()` is an `UPDATE`, which locks the row, and a read of the
  new count in the same transaction. The block that may
  follow is its own transaction: `_lock_user()`, then the state and the count read again, so a user
  unblocked meanwhile stays unblocked.
- **Login and password change:** the hash is checked with no connection; then, in one transaction,
  `UserRepository.lock()` (`FOR NO KEY UPDATE`, or `FOR UPDATE` on MySQL), the stored hash and the state compared with what was
  checked, and only then the tokens or the new hash written. `UserService.login()` takes a
  `start_session` callback that runs under that lock.
- **Refresh rotation:** `RefreshTokenRepository.consume()` locks the owner's row in `users`
  in the same way, then revokes the token with a conditional `UPDATE`, whose row count says who won.
  `TokenService.rotate_refresh_token()` runs it and stores the successor in one transaction, so the
  lock covers the whole rotation. `delete_all_for_user()` takes the same lock, so a reuse (or a
  password change) that lands during a rotation waits for it and then deletes the successor too. A reuse
  is decided on what `get_locked()` reads after the wait, in the transaction that deletes: a password change that
  came first took the token with it, and the sessions after it are not touched. A logout takes the lock too,
  and decides in the same way: a token that was exchanged is a reuse, and a rotation in progress ends first.
  When the user is refused (blocked, inactive, gone) the transaction still commits (the old token
  is deleted: it was exchanged for nothing) and the error is raised after it.
- **Personal token limit:** `PersonalTokenService.create()` locks the owner's row
  (`UserRepository.lock()`), deletes their expired and revoked tokens, counts and inserts, in one
  transaction. Using a token takes no lock on that row: the last use is a conditional `UPDATE` of
  the token's own row, on its own.
- **Invites:** `InviteService.accept()` looks the invite up before the slow work (an unknown one costs
  no hash and no outbound call), then, in one transaction, locks the user's row, checks their state,
  deletes the invite if it is still there and not expired, and stores the password. `create()` takes
  the same lock, and so does whoever cancels an invite, always before touching `user_invites`.
- **Last admin:** `UserService` deletes, inactivates, demotes or blocks a user inside
  `repository.run()`, after `_lock_user()`: `lock_active_admins()` (`SELECT ... FOR UPDATE` of
  the usable admins, in id order), then the user's row, read after both locks. So two at once
  serialize and the second sees one admin left. It compares ids, not a count: a pending admin who
  accepts an invite while being removed is usable when their row is read, but was not when the admins
  were locked. Accepting takes no admins' lock, since it only adds a usable one. **Lock order:** the admins first, then the user's row;
  a transaction that already holds a user's row never asks for the admins.
- **Migrations:** `env.py` takes `pg_advisory_xact_lock`, or `GET_LOCK` on MySQL, before running them. After it, each
  statement waits at most `LOCK_WAIT_SECONDS` (10) for a table that another transaction uses, on both: every request of the
  API waits behind it, so it is below the pool's 30. Then `migrate` ends with one line that says what to look for.

Connections are autocommit: each statement outside a transaction commits on its own.

### Exceptions

- Domain errors are plain `Exception` subclasses in `core/exceptions.py`, one per situation
  (`UserNotFoundError`, `EmailAlreadyExistsError`, `InvalidCredentialsError`, `UserBlockedError`,
  `UserInactiveError`, `UserEmailNotFoundError`, `InvalidTokenError`, `IncorrectPasswordError`,
  `LastAdminError`, `BreachedPasswordError`, `BreachCheckUnavailableError`,
  `PersonalTokenLimitError`, `PersonalTokenNotFoundError`, `InvalidInviteError`,
  `UserNotPendingError`, `ConfigurationError`). Each takes the
  identifying value (`user_id`, `token_id`, `email` or, for `InvalidTokenError`, `InvalidInviteError` and
  `BreachCheckUnavailableError`, a `reason` for the log), keeps it as an attribute and builds its
  own message.
- `BreachCheckUnavailableError` never reaches HTTP: `UserService` catches it, logs a warning and
  lets the password through (fail-open). Its `reason` is the exception class or the status code,
  never the exception's message, which may carry the URL and so the prefix.
- Repositories and services raise them; only routes translate them, with
  `raise HTTPException(status_code=..., detail=str(exception)) from exception`.
- Status codes: 400 wrong current password or an invite that does not work, 401 invalid credentials or token (with
  `WWW-Authenticate: Bearer`; also a current user deleted during their own request), 403 blocked,
  inactive (at login, only after the right password), not an admin, or a personal token that does
  not allow the request, 404 not found, 409 duplicated email, last admin, too many personal
  tokens or an invite for a user who is not pending, blocked or inactive, 422 invalid payload (Pydantic) or a breached password (`BreachedPasswordError`), 503 only
  on `/health/ready`.
- `InvalidTokenError` and `InvalidInviteError` always have the same message ("Invalid or expired
  token.", "Invalid or expired invite."); the reason goes only to the log.
- `UserEmailNotFoundError` never reaches HTTP: login turns it into `InvalidCredentialsError` so
  the API does not reveal which emails exist.
- `UserBlockedError` and `UserInactiveError` keep the `user_id` for the log, but their messages
  ("User is blocked.", "User is inactive.") leave it out, so a login 403 does not reveal it.

### Logging

- Use loguru's `logger` with `{}` placeholders, never f-strings: `logger.info("User created —
  id='{}', email='{}'.", user_id, email)`.
- Levels: `debug` for reads (list, get), `info` for successful writes and logins, `warning` for
  expected client errors logged in routes (not found, duplicate email, failed login), for a
  lockout, for the last usable admin not blocked and for a failed readiness check (the exception's
  class only: the driver's message may carry the host).
- Never log the text of an exception from a library: it may quote what a client sent (PyJWT quotes the header of a
  token, which anybody can write) or a row of the database. Log its class, or `describe_error()`. There is no access
  log: it would have the query, and so the filters of `GET /users`.
- Never log passwords, hashes, tokens (personal ones included: log their `id`), invites, or the SHA-1 prefix
  sent to Pwned Passwords. Identify users by `id`; log the email only where it is the subject of the
  error (duplicate email, failed login).
- A value that did not pass validation (the login `username`) is logged through `repr()` and
  truncated, so a line break in it cannot forge a log line.
- `setup_logger()` is called once, in the app lifespan, with `LOG_LEVEL` (`DEBUG`, `INFO` or
  `WARNING`, in any case; another value is a `ConfigurationError`). `serve` reads it the same way
  and hands it to uvicorn in lowercase.

## Data Model

The schema belongs to Alembic (`src/dummy_user_manager/db/migrations/versions/`); the API never
creates or changes it. Four tables, the same on both engines. These are PostgreSQL's types; on MySQL, `UUID`
is `BINARY(16)` with no default, `TEXT` a `VARCHAR` sized by the schemas (`name` 255, `email` 320, a hash 64,
a token's `name` 100), `TIMESTAMPTZ` a `DATETIME(6)` in UTC and `BOOLEAN` a `TINYINT(1)`; the engine gives
the same Python values back. `users`:

| Column | Type | Notes |
|---|---|---|
| `id` | UUID PRIMARY KEY DEFAULT gen_random_uuid() | text outside the repository |
| `name` | TEXT NOT NULL | |
| `email` | TEXT NOT NULL | lowercase; unique index `users_email_key` on `lower(email)` |
| `password` | TEXT NOT NULL | bcrypt hash |
| `role` | TEXT NOT NULL DEFAULT 'user' | check: `admin` or `user` |
| `is_active` | BOOLEAN NOT NULL DEFAULT TRUE | |
| `is_blocked` | BOOLEAN NOT NULL DEFAULT FALSE | |
| `is_pending` | BOOLEAN NOT NULL DEFAULT FALSE | no password set yet (revision 0003) |
| `failed_login_attempts` | INTEGER NOT NULL DEFAULT 0 | check: `>= 0` |
| `created_at` | TIMESTAMPTZ NOT NULL DEFAULT now() | |
| `updated_at` | TIMESTAMPTZ NOT NULL DEFAULT now() | set by the repository on every update |

`refresh_tokens`:

| Column | Type | Notes |
|---|---|---|
| `token_hash` | TEXT PRIMARY KEY | SHA-256 hex of the token; the token itself is never stored |
| `user_id` | UUID NOT NULL REFERENCES users (id) ON DELETE CASCADE | indexed |
| `expires_at` | TIMESTAMPTZ NOT NULL | |
| `revoked_at` | TIMESTAMPTZ | when a refresh exchanged it; a token that ended in another way is deleted |
| `created_at` | TIMESTAMPTZ NOT NULL DEFAULT now() | |

`personal_access_tokens` (revision 0002):

| Column | Type | Notes |
|---|---|---|
| `id` | UUID PRIMARY KEY DEFAULT gen_random_uuid() | text outside the repository |
| `user_id` | UUID NOT NULL REFERENCES users (id) ON DELETE CASCADE | indexed |
| `name` | TEXT NOT NULL | not unique |
| `token_hash` | TEXT NOT NULL UNIQUE | SHA-256 hex of the whole token, prefix included |
| `scope` | TEXT NOT NULL | check: `read` or `read:write` |
| `expires_at` | TIMESTAMPTZ NOT NULL | |
| `last_used_at` | TIMESTAMPTZ | `NULL` until the first use |
| `revoked_at` | TIMESTAMPTZ | `NULL` while not revoked |
| `created_at` | TIMESTAMPTZ NOT NULL DEFAULT now() | |

`user_invites` (revision 0003):

| Column | Type | Notes |
|---|---|---|
| `user_id` | UUID PRIMARY KEY REFERENCES users (id) ON DELETE CASCADE | one invite per user |
| `invite_hash` | TEXT NOT NULL UNIQUE | SHA-256 hex of the whole invite, prefix included |
| `expires_at` | TIMESTAMPTZ NOT NULL | |
| `created_at` | TIMESTAMPTZ NOT NULL DEFAULT now() | |

An invite that was used, replaced or cancelled is deleted.

Every table and column has a comment in the database, the same on both engines (revision 0004 has the texts), and the
complete dictionary is `docs/data-model.md`, whose English descriptions start with those comments. A revision that
adds a column writes its comment, on both engines, and the three languages of that page get its row. On MySQL a comment changes only with the column's
whole definition (`MODIFY COLUMN`): whatever is left out is lost, so ask for `ALGORITHM = INSTANT`, which refuses another type.
A comment never has a real value, nor more about a secret than that page says.

Times are aware and come back in UTC (the pool sets `TimeZone=UTC`); the code uses aware UTC
datetimes too (`utc_now()`). Deleting a user deletes their tokens and invite through the foreign keys.

A schema change is a new Alembic revision (`uv run alembic revision -m "..."`, raw SQL in
`op.execute`, with a working `downgrade()`), never an edit of a released one. The Go API's `SchemaRevision` follows it. It has a branch for each
engine (`mysql_ddl.is_mysql()`), the MySQL one safe to run again after it stopped halfway. With a rolling update
the previous version still runs while the new pods migrate, so a revision must not break it: add
first, remove in a later release. `tests/test_migrations.py` round-trips every revision and checks
the schema the repositories expect.

There is no `data/` in the repository. A 2.x checkout has its DuckDB file there, so it is still the default
path of `migrate-from-duckdb`; git ignores `*.duckdb`, and the image's build ignores `data/`.

## Endpoints

Public:

- `GET /health`: liveness, the process is up; never touches the database, nor waits for a thread (`async`, as `get_db()` is)
- `GET /health/ready`: readiness, a query with a 2-second deadline kept by the app (it also holds for
  a database that accepts connections and never answers); 503 when it fails. One query at a time, on
  its own thread: the route is public, so a hung query must not cost one thread per check
- `POST /auth/token`: OAuth2 password form (`username` is the email); returns an access and a
  refresh token
- `POST /auth/refresh`: exchange a refresh token for a new pair (rotation)
- `POST /auth/logout`: delete a refresh token, or all of the user's when it was already exchanged (a
  reuse); always 204
- `POST /auth/accept-invite`: set a password with an invite; 204, with no login. Every invite that
  does not work is the same 400

Any authenticated user:

- `GET /users/me` (`ProfileResponse`: the user and `token_scope`, the scope of the personal token in the
  request or `null`; no other route has it), `PUT /users/me` (name and email only), `PUT /users/me/password` (needs the
  current password)
- `GET` and `POST /users/me/tokens`, `DELETE /users/me/tokens/{token_id}`: their own personal
  tokens

Admin only:

- `GET /users`: list users (pagination with `limit`/`offset`, filters on `name`, `email`,
  `is_active`)
- `GET /users/{user_id}`: get a user by id
- `POST /users`: create a user, with a role (there is no public sign-up). Without a password (missing
  or `null`) the user is pending
- `POST /users/{user_id}/invite`: create an invite for a pending user, shown this one time; it
  replaces the previous one
- `PUT /users/{user_id}`: update a user (partial: only the fields sent), role and password
  included
- `PATCH /users/{user_id}/inactivate`: set `is_active` to `false`
- `PATCH /users/{user_id}/reactivate`: set `is_active` to `true`, clear `is_blocked`, reset the
  counter
- `PATCH /users/{user_id}/unblock`: same behavior as reactivate
- `DELETE /users/{user_id}`: delete a user

A personal token gets 403 on `PUT /users/me/password`, `POST /users/{user_id}/invite` and every
`/users/me/tokens` route, and on `POST /users` and `PUT /users/{user_id}` with a `password`. A `read` one also on anything but a `GET`.

## Business Rules

- `email` must be unique and is normalized to lowercase on input.
- `name` must contain at least first and last name, letters only (accents supported).
- `password` must be 8-32 characters, at most 72 bytes in UTF-8 (the bcrypt limit; an accented
  letter takes 2 bytes, an emoji 4), with at least one uppercase letter, one lowercase letter,
  one digit and one special character, and no line feed, not even at the end (`\Z`, since `$` allows
  one). A password stored before that rule still logs in. It is stored as a bcrypt hash and never returned. A login
  or current password over 72 bytes is a wrong password, not an error. A wrong current password on
  `PUT /users/me/password` counts toward the lockout exactly as a wrong login does
  (`_count_failed_login()`, `countFailedLogin()`): the one that blocks still gets 400, the next
  request 403, and a change that succeeds clears the count. A block keeps the refresh tokens, as at
  login.
- `is_active` defaults to `true`, `is_blocked` to `false`.
- `created_at` and `updated_at` are managed by the database (`DEFAULT now()`; the repository sets
  `updated_at = now()` on every update).
- Deleting a user removes the record. Inactivating only sets `is_active` to `false`.
- Reactivating or unblocking sets `is_active` to `true`, `is_blocked` to `false` and
  `failed_login_attempts` to `0`. They are semantically distinct but share the same recovery
  state: `unblock` delegates to `reactivate` internally by design.
- Login finds the user by the email as typed (trimmed, lowercase), then by the form a creation would
  store (`stored_email()`), so the spelling a user was registered with works. As typed comes first:
  normalizing a stored email again changes a few with Greek accents.
- Login checks the password first. An unknown email or a wrong password raises
  `InvalidCredentialsError` (401), for a blocked or inactive user too: no email enumeration, and
  only someone who knows the password learns the account's state. An unknown email is still
  checked against a dummy bcrypt hash, so every 401 takes as long as a wrong password.
- After `MAX_LOGIN_ATTEMPTS` (default 5, env var) consecutive wrong passwords, the user is
  blocked; the attempt that blocks still gets 401. A wrong password on a user that is already
  blocked or inactive changes nothing (no count, no state). A successful login resets the counter.
- An admin is usable when active, not blocked and not pending. The last usable admin is never blocked: the failed
  login still counts and gets the same 401, and a warning is logged. Guessing on that account is
  slowed by bcrypt and by the rate limit at the ingress.
- A login deletes the user's expired refresh tokens, revoked or not.
- With the right password, a blocked user gets `UserBlockedError` (403) and an inactive user
  `UserInactiveError` (403). `is_blocked` is checked before `is_active`, so a user that is both
  gets `UserBlockedError`. This precedence is intentional.
- Roles: `admin` manages every user; `user` only reads and edits their own profile and changes
  their own password. `role` defaults to `user`, and `uv run seed` only creates users.
- The last usable admin cannot be inactivated, deleted or demoted (`LastAdminError`, 409). A blocked
  or pending admin does not count, and can be removed.
- The first admin comes from `uv run create-admin` or from `ADMIN_NAME`, `ADMIN_EMAIL` and
  `ADMIN_PASSWORD` on startup (only when no admin exists; a pending one does not count). Never a
  password in the code. An `ADMIN_EMAIL` that belongs to a plain user, or to the pending admin, changes
  nobody: startup logs a warning. An invalid value stops startup with a
  `ConfigurationError` that names the variable and never quotes the value.
- Access tokens are JWT (HS256) with `sub`, `role`, `type="access"`, `jti`, `iat` and `exp`,
  valid for `ACCESS_TOKEN_EXPIRE_MINUTES` (default 15). The user is read again on every request,
  so blocking, inactivating or deleting a user cuts access at once.
- Refresh tokens are random (`secrets.token_urlsafe`), stored as SHA-256 hashes, valid for
  `REFRESH_TOKEN_EXPIRE_DAYS` (default 7), and work once: refresh revokes the old one and issues
  a new pair. Sending an exchanged refresh token again, to a refresh or to a logout, is a reuse: it
  ends every session of that user.
- Only an exchanged token stays, marked as revoked. Every other way a token ends deletes it: a logout,
  a refresh refused because the user is blocked or inactive, a new password, an inactivation and a
  reuse (the last three also delete the exchanged ones). So an old token sent later is unknown: a
  401, and the newer sessions go on.
- A logout with an exchanged token is a reuse and not a no-op, or a thief who exchanged a copy first
  would keep the new token. The price: a client that refreshes and then logs out with the old token
  ends every session of its user. `docs/contract.md` has the reasons.
- Personal tokens (GitHub style, for programs): `dum_pat_` and `secrets.token_urlsafe(32)`, shown
  once and stored as a SHA-256 hash. Scope `read` (default) or `read:write`, `expires_in_days` 1 to
  365 (default 90), a `name` of 1 to 100 characters without control characters, at most 20 usable
  ones per user (409). These are constants, not settings.
- A personal token acts as its owner, whatever the role. It never manages tokens, reads an invite nor
  sets a password (so it only creates pending users): a leaked one could otherwise get a login and outlive its
  revocation. An unknown, expired or revoked one gets the 401 of a bad access token.
- A password change does not revoke personal tokens, nor does inactivating or blocking: the owner's
  state gives 403 meanwhile, and they work again after a reactivation. Only the owner lists and
  revokes them; someone else's token id is a 404 like an unknown one.
- The list has the expired tokens but not the revoked ones; creating one deletes both kinds.
- Pending users: created without a password, `is_pending` true, with the bcrypt hash of a random secret
  that is thrown away, so a login is a wrong password like any other. Those do not count and never
  block them. Any new password ends the state.
- Invites: `dum_inv_` and `secrets.token_urlsafe(32)`, single use, 24 hours, stored as a SHA-256 hash.
  The creation of the user never makes nor mentions one: an admin who logged in asks for it, and it is
  shown once. Never put it in a URL or a log. Setting a password and inactivating cancel it. A blocked
  or inactive user cannot accept one nor get one, and an invite never lifts either state. A refused
  password does not spend it.
- Changing a password (own or by an admin), inactivating and deleting a user revoke their
  refresh tokens, in the same transaction as the change.
- Breached passwords: every new password (admin create, admin update with a password, own
  password change, an accepted invite, `create-admin` and the first admin from the environment) is checked against
  HIBP Pwned Passwords with k-anonymity. `BREACHED_PASSWORD_CHECK`: `enforce` (default) refuses a
  breached password with `BreachedPasswordError` (422), `warn` logs a warning and accepts it, `off`
  sends nothing. On a network error, timeout or non-200 the password is accepted with a warning
  (fail-open). Own password change checks the current password first, so a wrong one sends
  nothing. Login never checks. `uv run seed` writes through the repository and never checks; the
  QA server runs with `off`. `UserService` defaults to no check (`pwned=None`, `OFF`), so only
  callers wired to the setting reach the network.

## Configuration

All configuration comes from environment variables: `LOGS_PATH`, `LOG_LEVEL`, `HOST`, `PORT`,
`RELOAD`, `MAX_LOGIN_ATTEMPTS`, `ACCESS_TOKEN_EXPIRE_MINUTES`, `REFRESH_TOKEN_EXPIRE_DAYS`,
`BREACHED_PASSWORD_CHECK` (defaults in the README), and the secrets `DATABASE_URL` and
`JWT_SECRET_KEY` (both required: the app does not start without them; the key has at least 32
characters), `MYSQL_SSL_CA` (optional, MySQL only), `SOURCE_DATABASE_URL` (only for
`migrate-db`) and the optional `ADMIN_NAME`, `ADMIN_EMAIL`, `ADMIN_PASSWORD`. The pool sizes are
constants in `db/engines/base.py`, not settings. Docker Compose also reads `DUM_API`, `DUM_DATABASE`,
`COMPOSE_PROFILES` and `MYSQL_PASSWORD`. The README has a table with the chart's value for each one.

- Locally, `uv run serve` reads a `.env` file when there is one, its own `HOST`, `PORT`,
  `LOG_LEVEL` and `RELOAD` included (a variable already set wins); the other scripts read it through
  `uv run --env-file .env`. `.env.example` lists every variable. `.env` is never committed.
- The database's password is written once: `POSTGRES_PASSWORD` or `MYSQL_PASSWORD` in `.env`. Its `DATABASE_URL`
  expands the variable, which has to come before it (uv and python-dotenv both do), and Docker Compose builds the
  containers' URL from it once, through the `x-database-url` YAML anchor.
- Docker Compose sets `HOST` and `PORT` in its files, whatever `.env` says, and takes `LOG_LEVEL` and
  `BREACHED_PASSWORD_CHECK` from it (3.x ignored both). It reads the secrets from
  `../.env`, and needs `--env-file .env` to put the password into `DATABASE_URL`. **A `.env` of 3.x must keep giving the
  3.x stack**: `tests/test_compose.py` checks it, and every choice.
- Kubernetes (the Helm chart): plain settings in the `config` values (the chart's ConfigMap; the
  chart sets `HOST`, in the pod and not in the ConfigMap, and `LOGS_PATH`). `JWT_SECRET_KEY` (and the optional `ADMIN_*`) in
  `auth.existingSecret`, or a Secret the chart generates once. `DATABASE_URL`: in local mode the
  chart builds it from `POSTGRES_PASSWORD` or `MYSQL_PASSWORD` (a `$(POSTGRES_PASSWORD)` dependent env var, the password
  from `postgresql.auth.existingSecret` or `mysql.auth.existingSecret`, or generated once); in external mode it comes from
  `externalDatabase.existingSecret`. The password goes into a URL unencoded, so it is
  letters and digits only. No secret is ever a value.
- `HOST` defaults to `127.0.0.1`, so `uv run serve` is reachable only from the machine; the
  Docker images (`ENV HOST=0.0.0.0`) and the compose files set `0.0.0.0`, and the chart `::`.
- When you add a variable, update the README (all three languages), `.env.example`, the Compose
  files and the chart (`config` in `values.yaml` and `values.schema.json`; a secret goes through a
  Secret, never a value).
- The MCP server reads its own variables, `DUM_API_URL` (default `http://127.0.0.1:8000`; plain
  `http` only to a loopback host), `DUM_API_ALLOW_PRIVATE_HTTP` (plain `http` also to a private network, never to a
  public host nor a cloud's metadata service: how the stdio image reaches `host.docker.internal`)
  and `DUM_API_TOKEN` (a personal token), from the environment its
  MCP host passes, not from `.env`. The service (`load_service_settings()`) reads the first two,
  `DUM_MCP_STATE_KEY` (required), `DUM_MCP_HOST`, `DUM_MCP_PORT`, `DUM_MCP_ALLOWED_HOSTS` and
  `LOG_LEVEL`, and refuses `DUM_API_TOKEN`. The 3.x `DUM_API_EMAIL` and `DUM_API_PASSWORD` stop it with an
  error that names the new variable, even when the token is set too. Compose and the chart set the
  service's; `.env.example` lists them commented out, and the
  `docs/mcp-server.md` documents them.

## Docker and Kubernetes

- Three images, never tagged `latest`:
  `docker build -f docker/Dockerfile -t dummy-user-manager:local .`,
  the same with `--target mcp` for `dummy-user-manager-mcp:local`, and, with `go/` as the context,
  `docker build -f docker/go.Dockerfile -t dummy-user-manager-go:local go`. All run as UID/GID 1000 with a read-only root.
- `docker/Dockerfile`: `python:X.Y-slim@sha256:...` and the uv image, both pinned by tag and
  digest (Dependabot bumps both; the uv image is a `FROM ... AS uv` stage so Dependabot sees it,
  and CI reads the Python minor from the `FROM python:X.Y-slim` line, so keep that shape). The `api` stage is the last
  one, what a build with no target gives:
  `uv sync --frozen --no-dev`, non-root `appuser` with UID/GID 1000, and `CMD ["serve"]` from
  `/app/.venv/bin` (no `uv run` at runtime, so a read-only root works). It also has `migrate` and `migrate-db`, for both
  APIs. The `mcp` stage adds the `mcp` extra, with uv only mounted: `CMD ["mcp-server"]`, or `mcp-server-http`.
- `docker/go.Dockerfile`: a static binary on `scratch`, with the CA certificates. `VERSION` is a build argument; CI gives it
  the version in `pyproject.toml`.
- **Compose** (2.24 or later): `docker/docker-compose.yml` is the entry and only includes, merged in this order,
  `docker-compose.base.yml`, `docker-compose.api-${DUM_API}.yml` and `docker-compose.db-${DUM_DATABASE}.yml`. Dependabot only
  sees files named `docker-compose.<word>.yml`. `docker/examples/` has a `.env` per combination, with no secret.
  - The database (a healthcheck, a named volume, published on `127.0.0.1` only): `postgres` with `pgdata`, 256M, or `mysql`
    with `mysqldata`, 1G (it takes 450 MB at rest). MySQL's root has the same password and only logs in from inside:
    `MYSQL_RANDOM_ROOT_PASSWORD` would print it in the log. `external` starts none, and mounts the CA whose path is in `.env`.
  - `migrate` (the Python image, once the database is healthy), then `api` (a healthcheck,
    resource limits CPU 0.5 and memory 256M, started once `migrate` completed; `GOMEMLIMIT` for Go). Images are tagged
    `<name>:local`, never compose's default `<project>-<service>:latest`. The Python API has hot reload, with bind mounts for
    `src/` and `logs/` only, and runs the image's `serve` from its own `.venv`; never mount the
    whole repo or use `uv run` there: uv would sync the dev dependencies into the mounted `.venv` and
    exceed the memory limit. A dependency change needs `up --build`.
  - `mcp`: the service, with the profile `mcp` only, on `127.0.0.1:8001`.
- `scripts/switch_database.sh` moves a Compose install to the other engine. Every failure goes back to the old database,
  which is only read, unless somebody already wrote to the new one. No password in an argument: in `docker run`, `-e NAME` with
  no value. One run at a time: `.env.switch.pid`, a link to the process, is the lock. `tests/test_switch_database.py` makes each call to `docker` fail, with one that pretends; a new step that calls
  it moves the numbers there. After changing the script, also run it for real, both ways.
- `charts/dummy-user-manager/` is the Helm chart and the only Kubernetes source (`k8s/` is gone).
  - **The choices:** `api.implementation` (`python`, `go`), `database.engine` (`postgresql`, `mysql`), `database.mode` (`local`,
    `external`), `mcp.enabled`, and `copyFrom.mode` during a move. **The values of 3.x, untouched, give what 3.x gave**: selectors,
    `serviceName` and the claim templates never change (`tests/test_chart.py` has them written down).
  - **`values.yaml`** is fully commented and `values.schema.json` validates it (`additionalProperties: false`). What two values say
    together is next to the object that needs it (`required`, `fail`), or in `templates/checks.yaml`, which renders nothing: the scheme of
    an external URL against the engine, an engine that changes without `copyFrom`, and, while the API
    is stopped, a copy that did not end or that went to another engine than the one it would start on (`copies-to`, on the Job). Those read the cluster
    with `lookup`, which finds nothing under `helm template` and Argo CD.
  - **`_helpers.tpl`:** `dum.database` and `dum.sourceDatabase` describe a database in the same way, and `dum.databaseEnv`,
    `dum.databaseEgress` and `dum.databaseCaVolume` take one. So an engine's port, variables and labels are in one place. `dum.imageOf` builds the three
    images from `image` (`-go` and `-mcp` after the name), which is all that `chart-release` sets. `dum.generatedOnce` is the only
    way to generate a secret.
  - **The API** (`deployment.yaml`): `replicaCount: 2`, `RollingUpdate` with `maxSurge: 1` and `maxUnavailable: 0`, a soft spread over nodes, a
    `migrate` init container that is always the Python image, liveness on `/health` and readiness on `/health/ready`, a PodDisruptionBudget.
    The Go image has no `command`, no volume for logs nor `/tmp`, and gets `GOMEMLIMIT`. `preStop` sleeps 5 seconds, so that a pod that leaves
    refuses nobody (measured: without it, requests were lost in every rollout).
  - **The databases** (`postgresql.yaml`, `mysql.yaml`): a headless Service (`<fullname>-postgres` or `-mysql`), a one-replica StatefulSet of the
    official image, a 1Gi claim. The pod template has only the selector's labels: the chart's version there would restart the
    database on every upgrade. PostgreSQL's `component` is `database`, from when it was the only one. MySQL keeps its data in a subdirectory of the
    volume (a new disk has a `lost+found`), and its first boot has 10 minutes before liveness counts. CloudNativePG
    is the documented production path for an in-cluster PostgreSQL, through external mode; it is not in the chart.
  - **External mode** renders no database. With `externalDatabase.tls.existingSecret`, the CA is mounted read-only and
    `PGSSLMODE=verify-full` and `PGSSLROOTCERT`, or `MYSQL_SSL_CA`, are set. `externalDatabase.port` is empty for the engine's.
  - **The generated passwords** are kept on uninstall (`helm.sh/resource-policy: keep`), since the volume outlives the release.
  - **`dum.placement`:** `nodeSelector` and `tolerations`, for every pod of this project and never a database.
  - **`mcp.yaml`:** a Deployment of two replicas, its Service (80 to 8001), its Secret. **`copy.yaml`:** a Job per revision with
    `migrate` and `migrate-db`, only with the API at zero replicas. `docs/switch-database-kubernetes.md` has the steps.
  - **NetworkPolicies:** one for each pod, always both directions, and each rule with its ports. The API: in on 8000; out to DNS, its database and
    HTTPS on public addresses (`0.0.0.0/0` except `httpsExcept`, `::/0` except `httpsExceptIPv6`; two lists, since 3.x installs may
    have changed the first). A database: in from the API and, during a copy, its Job; nothing out. The MCP server: in on 8001, out to DNS and
    the API, on the pod's port and on the Service's, which Amazon EKS asks for. A vanilla NetworkPolicy cannot filter by FQDN; `docs/infrastructure.md` has a
    Cilium example. A new outbound call needs its own egress rule.
  - The chart never creates the namespace: its Pod Security labels are the installer's (README, `infra/local/app`).
- `infra/` is the Terraform (HashiCorp, not OpenTofu), one directory per environment.
  `infra/github/` manages the repository itself (`integrations/github` pinned): settings, topics,
  features, merge methods, Dependabot alerts and security updates, secret scanning and push
  protection, the workflows' read-only default token, and the `protect-main` ruleset on the default
  branch (a PR, the `ci-ok` check from GitHub Actions, no force push, no deletion, and nobody bypasses it: ADR 13), and
  GitHub Pages, whose environment takes a `v*` tag. Everything that existed is brought in with `import` blocks
  (`main_ruleset_id` and `import_pages` only when the ruleset and Pages exist), the repository has `prevent_destroy`, and the
  values (owner included: no owner in the resources) are in `terraform.tfvars`. A setting changed
  there must match GitHub first: the plan after a change shows only what is meant to change.
  Private vulnerability reporting is not supported by the provider and stays in the UI. The token
  comes only from the environment (`GITHUB_TOKEN`, or the GitHub CLI's for a plan); the state is
  local and ignored. `infra/local/` is a throwaway kind cluster
  in two stacks: `cluster/` (the kind CLI through `terraform_data`, plus `kind load docker-image`;
  kindnet enforces NetworkPolicy) and `app/`, which installs the chart with `helm_release`
  (`hashicorp/helm` pinned, like the other providers) after creating the namespace (with the Pod Security
  labels) and the Secrets: a generated test `JWT_SECRET_KEY` and test admin, and, by
  `database_mode` (`local` or `external`), a generated password or the sensitive
  `external_database_url` (with `external_database_ca` and `external_database_cidrs`). The images are the
  local ones (`pullPolicy: Never`). `ip_family` chooses the cluster's addresses. Providers are pinned and `.terraform.lock.hcl` is committed;
  state, `.terraform/` and the kubeconfig are ignored. A new outbound call or port needs the
  NetworkPolicy and `scripts/k8s_netpol_check.sh` updated together.
- `scripts/k8s_netpol_check.sh [--ip-family ipv4|ipv6|dual] [API-ENGINE-MODE ...]` (the 8 combinations by default) builds the three
  images, creates the cluster in its own Terraform workspace and starts, on kind's Docker network, a PostgreSQL and a MySQL that only
  take TLS, and a server on the same ports that nothing may reach. For each combination it installs the chart with the MCP server and checks
  what each policy allows and blocks, the breached password flow and six changes through the MCP server, then deletes the
  NetworkPolicies as a negative control. `scripts/k8s_probe.py` is what runs inside: an ephemeral container in the pod itself, with its network, since the
  Go image and the databases' have nothing to probe with. A trap always deletes the cluster, the workspace, the containers and the images. It
  needs the internet, so CI runs it only on demand (`.github/workflows/netpol.yml`,
  `workflow_dispatch`, tools pinned by version and checksum); GitHub's runners have no IPv6, so `ipv6` is run by hand.
- Every pod follows the Pod Security "restricted" profile, through `dum.podSecurity` and `dum.containerSecurityContext`:
  UID/GID 1000 (this project's images), `allowPrivilegeEscalation: false`, `capabilities.drop: [ALL]`, `seccompProfile:
  RuntimeDefault`, `readOnlyRootFilesystem: true` with the logs and `/tmp` `emptyDir`s as the only
  writable paths, and `automountServiceAccountToken: false`. A new path the app writes to needs a volume.
  The databases too, with no exception: UID/GID 70 for PostgreSQL and 999 for MySQL (each image's own
  user, whose entrypoint then needs no root), the same `fsGroup`, read-only root, and
  `emptyDir`s on the socket's directory and `/tmp`.
  The chart's `version` and `appVersion` follow the app's version (`tests/test_pins.py` checks
  `appVersion`), and `appVersion` is the default image tag: each release bumps both.
- The API runs `replicas: 2`: it keeps no state (users and tokens in the database, access tokens
  checked with the shared key), so the second pod buys a zero-downtime rolling update and survives
  one pod's loss. The database stays a single instance; replicas, failover and backups belong to a
  managed service or an operator, out of scope here.

## Tests

- A test that uses a database runs twice, on a real PostgreSQL and on a real MySQL: whatever reaches the
  session fixture `engine` is parametrized with both, or with the one in `--engine`.
  `@mark.only_on("mysql")` is for what only one of them has, never for a test that fails on the other. The
  SQL in a test has to run on both too. `tests/conftest.py` provides `database_url` (session:
  `TEST_DATABASE_URL` or `TEST_MYSQL_DATABASE_URL` when set, CI's service containers, otherwise a
  testcontainers one from the pinned image; migrated with Alembic once), `cheap_passwords` (bcrypt at its
  lowest cost, except in the test of the cost),
  `empty_database_url` (a new database with no schema, dropped after the test), `open_connection()`
  (a connection set up like the pool's), `database_on()` (a `Database` on one connection), `same` (a
  `start_session` that returns the user), `db` (one connection per test; every row deleted
  afterwards), the repositories and services on it, a movable `clock` (aware UTC) for the token
  service, `admin` and `user` fixtures, and `client`: a `TestClient` whose `get_db` and
  `get_auth_settings` are overridden to use the same connection and a test key, and whose breached
  password check is enforced through `pwned`, a `PwnedPasswordsClient` on a `MockTransport` to
  `pwned_range` (a fake range API that records requests, pads its answers and can fail on demand;
  `BREACHED_PASSWORD` is its breached password). The lifespan does not run there. Tests never touch
  the network (Docker pulls the image once).
- `test_schemas.py` covers validators, `test_repository.py` the SQL layer (and the row locks, with a
  second connection), `test_service.py` the business rules (lockout, precedence, recovery),
  `test_service_roles.py` roles, the last admin (and two removed at once), token revocation and the
  lockout by wrong current passwords,
  `test_tokens.py` the token and auth services (with threads racing the same refresh token, and a
  reuse landing mid-rotation), `test_personal_tokens.py` personal tokens and what each scope may do
  on every route (a new route fails it until it is classified there), `test_invites.py` pending users,
  invites, the last usable admin next to a pending one, and the races between them, `test_api.py` the HTTP layer:
  login, refresh, logout, bad tokens, and every route for each role, `test_middleware.py` the
  security headers, `test_breached_passwords.py` the Pwned Passwords client, the check's modes and
  the 422 on each route that sets a password, `test_concurrency.py` the races between a password
  check and a change of the user, the last usable admin under attack, and that no connection is held
  during slow work (a pool of one), `test_errors.py` the 422 and 500 bodies, readiness and the
  OpenAPI responses, `test_mcp_server.py` the MCP server through the SDK's in-process client, its
  HTTP calls sent to the app with an ASGI transport (no network), `test_mcp_write_tools.py` its tools
  that change users, with a client that answers the confirmation, in both protocols, `test_mcp_http.py` the
  MCP service (callers at the same time, an answer used for something else, two replicas, the checks at the
  door and the real process; these three also run against the Go API, with `--api go`), `test_go_matches_python.py` both
  APIs at once on random broken requests (half a character in every JSON text, filters that are not UTF-8, broken login forms; only
  with `--api go`), `test_database.py` `DATABASE_URL`
  and the lifespan on a real pool, `test_engines.py` what each engine needs its own code for (filters,
  sizes, deadlocks and their retry on every write of the API, dead and slow servers) and what is only
  MySQL's (its URL, its session, TLS on a server of its own, migrations that stop halfway), `test_migrations.py` the Alembic round trip, concurrent `migrate`
  processes, the schema, its comments (and that they change nothing else) and the `migrate` command,
  `test_data_dictionary.py` the pages of `docs/data-model.md` against the real database, in the three languages, `test_migrate_db.py` the copy between the engines (the
  source is the engine of the test, so both directions run; it always needs both servers),
  `test_migrate_from_duckdb.py` the 2.x copy,
  `test_scripts.py` the other `_scripts/` entry points (called as functions: uvicorn and the MCP
  stdio loop replaced, `seed` and `create-admin` on the test database, prompts through monkeypatched
  `input`/`getpass`), `test_config.py` the settings and `setup_logger()`, `test_contract.py` the frozen contract (every case runs on the rows of `api/cases/setup.json`, in a
  transaction that is rolled back), `test_properties.py` the
  Hypothesis properties of the validators and `_to_response()`, `test_compose.py` what Compose makes
  of each `.env` (only `config`: nothing starts), `test_switch_database.py` the script that moves an install,
  `test_project_tree.py` the map of the project, `test_chart.py` what the Helm chart renders for each choice, the fields of 3.x that cannot change and the messages for wrong values, and
  `test_pins.py` the database image and uv pins, the chart's version and the jobs the image waits for.
- Hypothesis profiles live in `tests/conftest.py`: `dev` (50 examples) locally, `ci` (200) when
  `CI` is set, both without a deadline. A strategy that must cross a boundary (the 72-byte cap)
  draws its way there on purpose; check that both sides come up.
- Coverage: `[tool.coverage]` in `pyproject.toml` (source `dummy_user_manager`, branch on,
  `fail_under = 97`); CI runs `pytest --cov` and prints the per-file report. Raise the threshold
  when coverage grows; never lower it to make a change pass.
- A known bug a test reveals, not fixed in the same change, is recorded as
  `@mark.xfail(strict=True, reason="Known bug, reported: ...")`, so the fix turns it into a
  failure that asks for the marker to go.
- A concurrency test proves its lock: it must fail when the lock (or the transaction) is removed, on each
  engine. MySQL's own locks can hide the missing one: stage the race so that only our lock holds it back.
- Any change to schemas, a service, a repository or a route's access comes with a test that
  fails without it. A schema change comes with a migration and `test_migrations.py` updated.
- `pytest` runs with `-W error`: a new warning fails the suite.
- `qa/` is the release QA, outside `testpaths`; CI runs it in the `qa` job. `qa/conftest.py` starts a throwaway
  PostgreSQL, or MySQL with `--engine mysql` (testcontainers, the pinned image), runs `migrate` on it in a subprocess, then starts
  the API (or the Go one with `--api go`) in a subprocess (random `JWT_SECRET_KEY` and admin password), and the
  tests walk the flows in file order, each section building on the previous one, through
  Playwright's request context and, for Swagger UI's Authorize flow, a headless browser (its
  own Chromium, or the installed Google Chrome). Every check goes through `report.check()`, which
  records it and then asserts; the run writes an HTML report and a PNG
  (`--qa-report docs/qa/qa-vX.Y.Z.png` for a release). A change to an endpoint, its access or a
  flow updates the QA suite too.
  - `--tls`: the database takes nothing but TLS, with a certificate that `tests/tls.py` makes on the spot (never
    one in the repository), and the API checks it. `test_tls_qa.py` runs only then: a wrong CA and a wrong name stop
    the startup, and what is printed has no secret.
  - `--image NAME:TAG` runs the images (that one, and `-go` and `-mcp` with the same tag), with a read-only root and no
    capability. `test_image_qa.py` runs only then: no root, and the MCP image over stdio and as a service.
  - `--url http://...` tests an API that already runs, such as the chart in a cluster, with its admin in `QA_ADMIN_EMAIL` and
    `QA_ADMIN_PASSWORD`. It must be a throwaway one, with `BREACHED_PASSWORD_CHECK=off`.
  - `--api both` runs only `test_both_qa.py`: the Python and the Go API on one database, as in a deploy that changes
    from one to the other. What one makes works in the other, and each race runs with each API arriving late. The
    trigger that makes the first write slow is what proves the locks: the Go API is faster, so without it the Go side
    would never wait for the Python one.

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
- The docs are **trilingual**, English, Brazilian Portuguese and Latin American Spanish, side by
  side: `README.md`, `README.pt-BR.md` and `README.es-419.md`, and the same for `CONTRIBUTING`,
  `CODE_OF_CONDUCT`, `SECURITY`, `docs/SESSION_PROMPT`, `docs/switch-database`, `docs/switch-database-kubernetes`, `docs/eks-rds`, `docs/upgrading`, `docs/mcp-server`, `docs/infrastructure`, `docs/template`, `docs/architecture`, `docs/api-reference`, `docs/data-model`, `docs/quality`, `docs/xok`,
  `docs/tree` and every page of `docs/adr/`. Each file links to the other two
  languages at the top, and its other links go to docs in its own language and to its own heading
  anchors. The release notes of v2.0.0 stay in the two languages they were written in.
- **Every change to a translated doc updates all three versions in the same PR.** The translations
  are written for their readers, not machine-translated: natural phrasing, the dev jargon they use
  in English (commit, branch, deploy, endpoint), jokes adapted instead of translated word by word,
  and the same structure as the English file (headings, tables, code blocks).
- Spanish style (`es-419`): neutral Latin American Spanish. Address the reader as "tú" (never
  "vos"), and several people as "ustedes" (never "vosotros"); no words used only in Spain
  ("archivo" and "computadora", not "fichero" or "ordenador"). Jargon kept in English is mostly
  masculine ("el branch", "el release", "el deploy"), but "la API", "la URL", "la tool".
- **The README is for who is going to use the project**: light, and straight to the point. What is looked up once in a while, or explains how it is made, has its page in
  `docs/`, and the README only has a short version and the link. Security is the exception: what is left to whoever installs stays in the README. `docs/template.md` lists what names this project.
- **Names in `docs/`** are lowercase, with a hyphen between words, and `check_docs.py` checks it. Uppercase is for the files at the root. Two
  exceptions: the `README` of a folder, which GitHub shows, and `SESSION_PROMPT`, a tool more than a page. The images of the QA go in `docs/qa/`.
- **`docs/tree.md` is written by `scripts/project_tree.py`**, never by hand, from `git ls-files` and the sentences in `scripts/tree.toml`. A
  new, renamed or deleted file changes its sentence there, in the three languages, in the same PR: CI and
  `tests/test_project_tree.py` fail without it. When what a file does changes, read its sentence again: no check knows if it is true.
- **`docs/adr/`** has one page per decision that somebody could have made in another way, with its price. A decision that changes gets a
  new page with the next number, and the old one says which one replaced it. `docs/architecture.md` links to them and does not repeat them,
  and the small questions that need no page are at the end of its `README.md`.
- Every Mermaid diagram has to render on GitHub too. CI draws each one with the site's Mermaid, and GitHub's version may differ.
- **`site/` shows the texts where they are** (ADR 14). `prepare.mjs` makes the pages while it builds, ignored by git: the title from
  the `#` heading, the folder of each language, the links, the images and the diagrams. A doc never gets front matter nor a tag for the
  site: what does not work there is fixed in `prepare.mjs`. A new page in `docs/` shows up by itself, in the menu too, under "How it is made": a guide for who uses the project also goes in `guides`, in `astro.config.mjs`. The home page
  (`site/home.md`, in the three languages) is the only text of its own: its first paragraph goes below the title, and its first list
  becomes the buttons. Keep it small: the default look, no plugin, as little code as possible.
- In code blocks, both translations translate the comments, the placeholders and the session
  prompt's `text` block; commands, names and output stay as in English.
- This file (`CLAUDE.md`), `api/README.md` and `docs/contract.md` are English only.
- After changing any doc, run `scripts/check_docs.py` (links, anchors, and the same headings, code
  blocks and tables in every language) and the LanguageTool check. When LanguageTool flags
  something that is not a real error (a product name, accepted jargon), allow it in
  `scripts/text_check.toml` with a comment; never allow a real error.
- codespell checks English text and code; `*.pt-BR.*` and `*.es-419.*` files are skipped there and
  checked by LanguageTool instead.

## Reviews

Two project skills live in `.claude/skills/`: `ponytail-review` reviews a change and
`ponytail-audit` audits the whole repo. Both are tuned for this stack (the API in
Python and in Go, PostgreSQL and MySQL, the contract, the images, the chart, the Terraform, the MCP server and the docs) and only report; they never change
code. When the stack changes, update them too.

## Workflow

- One branch and one PR per piece of work, from an up-to-date `main`.
- Commit, push, open a PR, merge, tag or release only when the maintainer asks.
- `terraform apply` in `infra/github/` (or any GitHub setting change) is the maintainer's action:
  an assistant may run `terraform plan` and show it, never apply. A ruleset that requires a check
  is applied only after the job that reports it is on `main`.
- If something contradicts the code or is ambiguous, ask instead of guessing.
- Release checklist, in this order:
  1. Bump the version (next item) and write the notes, `docs/releases/vX.Y.Z.*`, in the three languages, naming who contributed.
  2. All passing, after the last change: `uv run pre-commit run --all-files`, `uv run pytest --cov`, `scripts/go_test.sh` and the Go checks, the docs
     checks, the site, `tests/test_chart.py` and `kubeconform -strict`, the Playwright QA
     (`uv run pytest qa --qa-report docs/qa/qa-vX.Y.Z.png`, then the four combinations, `--tls`, `--api both` and `--image`), and the network check
     (`scripts/k8s_netpol_check.sh`, the 8 combinations, or the **Network policy check** workflow).
  3. An upgrade for real from the last version, with Compose and with Helm, and the way back in `docs/upgrading.md`.
  4. A person tries it by hand, on throwaway data: the MCP tools that change users in a real host, one change declined and one accepted, and an invite from its
     creation to the first login.
  5. The PR is merged and `main` is green: nothing else goes in. The maintainer creates the tag `vX.Y.Z`, which publishes the images, then the chart, then the
     site. If `site-release` fails, run only that job again. The GitHub release is written by hand, after it.
  6. Install the published chart, with each API and the MCP server, and open the site.
- Versions follow SemVer and live in four places: `pyproject.toml`, the `version=` of the FastAPI
  app in `main.py`, and the chart's `version` and `appVersion` in
  `charts/dummy-user-manager/Chart.yaml` (`appVersion` is the default image tag; `build-and-push`
  refuses a tag that does not match both). Run `uv lock` after changing the first. The commands in the docs name the version too, so that they can be pasted: change it in
  the README and in `docs/`. `tests/test_pins.py` fails, and lists the pages, until all of them are the version in `pyproject.toml`.

## Non-Goals

- frontend
- complex domain modeling: `users`, two tables of tokens and one of invites are enough
- sending email: an admin passes an invite on
- microservices
- an ORM for queries: SQLAlchemy is there because Alembic runs on it, and as the MySQL pool
- MariaDB: neither tested nor promised
- database replicas, failover or backups in the chart: one database pod; use a managed service
  or an operator (CloudNativePG) with `database.mode: external` for more
- a Bitnami (or any) database subchart: the chart's own StatefulSets on the official images
- public sign-up: only an admin creates users
- an access token denylist: logout revokes the refresh token, and access tokens are short-lived
- a manual block endpoint (`POST /users/{id}/block`): blocking only happens through login
  lockout; `/unblock` is the recovery path
- `_to_response()` as a class or schema method: it is a module-level helper by design
