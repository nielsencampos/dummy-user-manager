# Quality

**English** · [Português (Brasil)](quality.pt-BR.md) · [Español (Latinoamérica)](quality.es-419.md)

How the project is checked, and how to run each check on your machine. CI runs all of this on every change, except the check of the network policies:
[CI/CD](xok.md#cicd) shows the path, step by step. Docker must be running for the tests and for the QA.

## The commands

```bash
# Python
uv run pytest                 # the tests, on PostgreSQL and on MySQL
uv run pytest --cov           # with branch coverage per file (fails under 97%)
uv run ruff check .           # common mistakes
uv run ruff format --check .  # format
uv run pyright                # types
uv run codespell              # English spelling

# Go (needs Go, and uv for the tables)
scripts/go_test.sh            # the tests, on both databases, with coverage (fails under 95%)
(cd go && golangci-lint run && go vet ./... && go mod tidy -diff)
```

The Helm chart has its tests too, `uv run pytest tests/test_chart.py`, which need Helm and no cluster. The network policies are tried in a real one:
see [Network policy check](infrastructure.md#network-policy-check).

## The tests

They use a real PostgreSQL and a real MySQL, never a fake one. [testcontainers](https://testcontainers.com/) starts them once per run, from pinned images, and deletes them at
the end. `--engine postgresql` or `--engine mysql` runs only one of the two. CI gives its own, in `TEST_DATABASE_URL` and `TEST_MYSQL_DATABASE_URL`.

What they look at:

- **The contract.** More than 1,400 requests with their exact answers. Both APIs have to give the same.
- **The rules:** passwords, lockout, roles, tokens, invites and the last admin. And every route, for each role and each kind of token.
- **Two requests at once:** the same refresh token twice, a login during a password change, two admins removed at the same moment. Each of these tests fails if its lock is removed.
- **The database:** each migration up and down, the copy from one database to the other, deadlocks, and a server that stops answering.
- **Random values.** [Hypothesis](https://hypothesis.readthedocs.io/) makes up names, emails and passwords, to find the ones that nobody thought of.
- **What surrounds the code:** the commands, what Compose and the chart make of each choice, and versions written in more than one place.

`uv run pytest tests/test_mcp_server.py tests/test_mcp_write_tools.py tests/test_mcp_http.py --api go` runs the MCP server's tests on the Go API.

## QA

A robot, made with [Playwright](https://playwright.dev/python/), uses the API as a person would. It starts a new database and the API, with a random key and a random
admin, goes through everything, and writes a report. It is in `qa/`, and `uv run pytest` alone does not run it.

```bash
uv run playwright install chromium   # once; without it, the suite uses an installed Google Chrome
uv run pytest qa                                     # Python on PostgreSQL, report in qa/output/
uv run pytest qa --engine mysql                      # the same on MySQL
uv run pytest qa --api go                            # the same on the Go API (needs Go)
uv run pytest qa --tls                               # with the database over TLS, checked
uv run pytest qa --api both                          # both APIs at once on one database
uv run pytest qa --image dummy-user-manager:local    # on the images; Go's and the MCP's have the same tag
uv run pytest qa --qa-report docs/qa/qa-vX.Y.Z.png   # the picture for a release
```

CI runs it for each API on each database, with and without TLS, and once more on the images. For `--image`, build the three first: the top of `docker/Dockerfile` and of
`docker/go.Dockerfile` has the commands. The `/docs` page loads its scripts from the internet, so that part needs it.

What it goes through:

- **Login:** a wrong password and an unknown email get the same answer
- **Tokens:** the renewal, a spent refresh token that ends every session, one ended by a logout or a new password that ends no other, and tokens that are missing, altered or of another kind
- **Roles:** a user gets a 403 on every admin route
- **Own profile:** a role sent there is ignored, and a new password ends the old sessions
- **Personal tokens and invites:** what each one may do, and what it may not
- **State:** an inactivation cuts access at once, even for a token from before; five wrong passwords block; the last admin cannot be removed nor blocked
- **The `/docs` page:** the **Authorize** button logs in, in a real browser

This is the report of 4.0.1, with the Python API on PostgreSQL. The other combinations go through the same. Those of [1.0.0](qa/qa-v1.0.0.png), [2.0.0](qa/qa-v2.0.0.png), [3.0.0](qa/qa-v3.0.0.png) and [4.0.0](qa/qa-v4.0.0.png) are here too.

![Report of the QA of version 4.0.1](qa/qa-v4.0.1.png)

## The docs

```bash
scripts/languagetool.sh --background && uv run python scripts/check_text.py
uv run python scripts/check_docs.py
uv run python scripts/project_tree.py --check
```

- [LanguageTool](https://languagetool.org/) reads the grammar and the spelling in the three languages. It needs Java 17 or later, and the script downloads it once into `.cache/`.
- `check_docs.py` looks for broken links, and for a translation whose headings, tables or code blocks are not those of the English page.
- `project_tree.py` fails when a file is missing in the [map of the project](tree.md).

### The site

The site shows these same texts. To build it you need the Node of `site/package.json`:

```bash
npm ci --prefix site
npm run build --prefix site
uv run python scripts/check_site.py   # every link, and every diagram in a real browser
npm run dev --prefix site             # or see it while you write (run it again to see a change)
```

## Before each commit

```bash
uv run pre-commit install           # once: from then on it runs by itself
uv run pre-commit run --all-files   # or whenever you want
```

It runs codespell, ruff, pyright and a few checks of the files, in the same versions as CI.
