<!-- Written by scripts/project_tree.py from scripts/tree.toml. Do not edit it. -->

# The map of the project

**English** · [Português (Brasil)](tree.pt-BR.md) · [Español (Latinoamérica)](tree.es-419.md)

What each folder and each file is for. First a short path, to see the layers at work. Then the whole map, with folders that open when you click.

To understand how the parts fit together, read the [architecture](architecture.md).

## Follow a login

The best way into the code is to follow one request from the door to the database. This one is `POST /auth/token`, with an email and a password. Open
one column, Python or Go, and read the functions in order. Then look at the other column: the steps are the same.

| | What happens | Python | Go |
|---|---|---|---|
| 1 | The route receives the form. It knows HTTP, and no rule | [`auth.py`](../src/dummy_user_manager/api/routes/auth.py)<br>`login` | [`auth.go`](../go/internal/api/auth.go)<br>`login` |
| 2 | The service of authentication joins two others: users and tokens | [`auth_service.py`](../src/dummy_user_manager/services/auth_service.py)<br>`login` | [`auth.go`](../go/internal/service/auth.go)<br>`Login` |
| 3 | The rules: compare the password, count a failure, refuse a blocked user | [`user_service.py`](../src/dummy_user_manager/services/user_service.py)<br>`login` | [`users.go`](../go/internal/service/users.go)<br>`Login` |
| 4 | The user is read by email. Here is the SQL | [`user_repository.py`](../src/dummy_user_manager/repositories/user_repository.py)<br>`get_by_email` | [`users.go`](../go/internal/repository/users.go)<br>`GetByEmail` |
| 5 | With the right password, a transaction starts. It may run again after a deadlock | [`database.py`](../src/dummy_user_manager/db/database.py)<br>`run` | [`database.go`](../go/internal/repository/database.go)<br>`Run` |
| 6 | The row of the user is locked, and read again | [`user_repository.py`](../src/dummy_user_manager/repositories/user_repository.py)<br>`lock` | [`users.go`](../go/internal/repository/users.go)<br>`Lock` |
| 7 | The tokens are made | [`token_service.py`](../src/dummy_user_manager/services/token_service.py)<br>`start_session` | [`tokens.go`](../go/internal/service/tokens.go)<br>`StartSession` |
| 8 | The hash of the refresh token is stored, and the transaction ends | [`token_repository.py`](../src/dummy_user_manager/repositories/token_repository.py)<br>`create` | [`refresh_tokens.go`](../go/internal/repository/refresh_tokens.go)<br>`Create` |
| 9 | Below all of it, what differs between PostgreSQL and MySQL | [`base.py`](../src/dummy_user_manager/db/engines/base.py)<br>`Engine` | [`engine.go`](../go/internal/repository/engine.go)<br>`engine` |

Look at step 6 again: the user was read in step 4, so why read them once more? Because between the two somebody may have changed the password. The
[architecture](architecture.md#a-login) tells the rest, with a drawing, and there is a test that fails without that lock, in
[Python](../tests/test_concurrency.py) and in [Go](../go/internal/service/races_test.go).

## The whole map

Click on a folder to open it. A doc in three languages appears once, and the link goes to yours.

- [`.dockerignore`](../.dockerignore): What stays out of the Docker images.
- [`.env.example`](../.env.example): Every setting, with a comment. Copy it to `.env` and fill it in.
- [`.gitattributes`](../.gitattributes): Tells git and GitHub how to treat some files.
- [`.gitignore`](../.gitignore): What never goes into the repository, such as `.env`.
- [`.pre-commit-config.yaml`](../.pre-commit-config.yaml): The checks that run on your machine before each commit.
- [`.python-version`](../.python-version): The version of Python for development.
- [`CLAUDE.md`](../CLAUDE.md): The rules of the project, for assistants and for people. English only.
- [`CODE_OF_CONDUCT.md`](../CODE_OF_CONDUCT.md): How we treat each other here.
- [`CONTRIBUTING.md`](../CONTRIBUTING.md): How to change something and send it.
- [`LICENSE`](../LICENSE): MIT: use it, change it, share it.
- [`README.md`](../README.md): The front door: what this is, how to install and configure it, and where to read the rest.
- [`SECURITY.md`](../SECURITY.md): How to report a vulnerability in private.
- [`alembic.ini`](../alembic.ini): Only for creating a new migration from the command line.
- [`pyproject.toml`](../pyproject.toml): The Python package: version, dependencies, commands, and the settings of its tools.
- [`uv.lock`](../uv.lock): The exact version of every Python dependency. Written by uv, never by hand.

<details>
<summary><b>.claude/</b>: Instructions for the AI assistant that works on the code.</summary>
<blockquote>


<details>
<summary><b>skills/</b>: Recipes that the assistant follows when asked by name.</summary>
<blockquote>


<details>
<summary><b>ponytail-audit/</b>: A review of the whole repository.</summary>
<blockquote>

- [`SKILL.md`](../.claude/skills/ponytail-audit/SKILL.md): What to look for in the whole repository. It reports, and changes nothing.

</blockquote>
</details>

<details>
<summary><b>ponytail-review/</b>: A review of one change.</summary>
<blockquote>

- [`SKILL.md`](../.claude/skills/ponytail-review/SKILL.md): What to look for in one change. It reports, and changes nothing.

</blockquote>
</details>

</blockquote>
</details>

</blockquote>
</details>

<details>
<summary><b>.github/</b>: What GitHub reads: the automation and the forms.</summary>
<blockquote>

- [`FUNDING.yml`](../.github/FUNDING.yml): The button to sponsor the project.
- [`dependabot.yml`](../.github/dependabot.yml): What the robot that proposes updates may touch, and when.
- [`pull_request_template.md`](../.github/pull_request_template.md): The text that a new pull request starts with.

<details>
<summary><b>ISSUE_TEMPLATE/</b>: The forms of a new issue.</summary>
<blockquote>

- [`bug_report.md`](../.github/ISSUE_TEMPLATE/bug_report.md): The form to report a bug.
- [`feature_request.md`](../.github/ISSUE_TEMPLATE/feature_request.md): The form to suggest an idea.

</blockquote>
</details>

<details>
<summary><b>workflows/</b>: What runs by itself on GitHub.</summary>
<blockquote>

- [`ci.yml`](../.github/workflows/ci.yml): The checks of every change, and the publishing of the images, the chart and the site.
- [`netpol.yml`](../.github/workflows/netpol.yml): The check of the network policies in a real cluster. It starts by hand.

</blockquote>
</details>

</blockquote>
</details>

<details>
<summary><b>api/</b>: Not an API: the contract that both follow. The routes are in <code>src/dummy_user_manager/api/</code> and in <code>go/internal/api/</code>.</summary>
<blockquote>

- [`README.md`](../api/README.md): What is in this folder. English only.
- [`openapi.yaml`](../api/openapi.yaml): The routes, what each one takes and what it may answer. Exported from the Python code.

<details>
<summary><b>cases/</b>: More than 1,400 requests and their exact answers. The answers are recorded, never written by hand.</summary>
<blockquote>

- [`access.json`](../api/cases/access.json), [`bodies.json`](../api/cases/bodies.json), [`emails.json`](../api/cases/emails.json), [`http.json`](../api/cases/http.json), [`ids.json`](../api/cases/ids.json), [`json.json`](../api/cases/json.json), [`login.json`](../api/cases/login.json), [`names.json`](../api/cases/names.json), [`passwords.json`](../api/cases/passwords.json), [`query.json`](../api/cases/query.json), [`routes.json`](../api/cases/routes.json), [`values.json`](../api/cases/values.json): The requests of one subject, as its name says, with their answers.
- [`setup.json`](../api/cases/setup.json): The starting point of every request: users, tokens and settings, all made up.

</blockquote>
</details>

</blockquote>
</details>

<details>
<summary><b>assets/</b>: Images that the docs show.</summary>
<blockquote>

- [`duck.svg`](../assets/duck.svg): Only the duck, for the site.
- [`logo.png`](../assets/logo.png), [`logo.svg`](../assets/logo.svg): The duck in a tie.
- [`xok.png`](../assets/xok.png), [`xok.svg`](../assets/xok.svg): The same duck, struck by lightning: the [XOK](xok.md) badge.

</blockquote>
</details>

<details>
<summary><b>charts/</b>: Installing in Kubernetes, with Helm. There are no other manifests.</summary>
<blockquote>


<details>
<summary><b>dummy-user-manager/</b>: The Helm chart: what it asks (<code>values.yaml</code>) and what it creates (<code>templates/</code>).</summary>
<blockquote>

- [`.helmignore`](../charts/dummy-user-manager/.helmignore): What stays out of the packaged chart.
- [`Chart.yaml`](../charts/dummy-user-manager/Chart.yaml): The name and the version of the chart.
- [`values.schema.json`](../charts/dummy-user-manager/values.schema.json): Refuses a value that does not exist or has the wrong type.
- [`values.yaml`](../charts/dummy-user-manager/values.yaml): Every choice of an installation, with its default and a comment. Never a secret.

<details>
<summary><b>templates/</b>: The Kubernetes objects. Each reads the values, and none has a fixed secret.</summary>
<blockquote>

- [`NOTES.txt`](../charts/dummy-user-manager/templates/NOTES.txt): What Helm prints after an installation: the next steps.
- [`_helpers.tpl`](../charts/dummy-user-manager/templates/_helpers.tpl): The pieces that the other templates share, such as names, labels and how to describe a database.
- [`checks.yaml`](../charts/dummy-user-manager/templates/checks.yaml): Creates nothing: it stops an installation whose values contradict each other.
- [`configmap.yaml`](../charts/dummy-user-manager/templates/configmap.yaml): The settings of the API that are not secret.
- [`copy.yaml`](../charts/dummy-user-manager/templates/copy.yaml): The Job that moves the data to the other database, only while you ask for it.
- [`deployment.yaml`](../charts/dummy-user-manager/templates/deployment.yaml): The pods of the API, with the migrations before them.
- [`mcp.yaml`](../charts/dummy-user-manager/templates/mcp.yaml): The MCP server as a service, when it is on.
- [`mysql-secret.yaml`](../charts/dummy-user-manager/templates/mysql-secret.yaml): The password of MySQL, generated once.
- [`mysql.yaml`](../charts/dummy-user-manager/templates/mysql.yaml): MySQL in the cluster: one pod and its volume.
- [`networkpolicy.yaml`](../charts/dummy-user-manager/templates/networkpolicy.yaml): What the API may reach, and who may reach it.
- [`pdb.yaml`](../charts/dummy-user-manager/templates/pdb.yaml): Keeps one pod of the API up while a machine is emptied.
- [`postgresql-secret.yaml`](../charts/dummy-user-manager/templates/postgresql-secret.yaml): The password of PostgreSQL, generated once.
- [`postgresql.yaml`](../charts/dummy-user-manager/templates/postgresql.yaml): PostgreSQL in the cluster: one pod and its volume.
- [`secret.yaml`](../charts/dummy-user-manager/templates/secret.yaml): The key that signs the tokens, generated once if you do not bring yours.
- [`service.yaml`](../charts/dummy-user-manager/templates/service.yaml): The address of the API inside the cluster.
- [`serviceaccount.yaml`](../charts/dummy-user-manager/templates/serviceaccount.yaml): An account for the pods, for clusters that ask for one.

</blockquote>
</details>

</blockquote>
</details>

</blockquote>
</details>

<details>
<summary><b>docker/</b>: The images, and running everything on one machine with Compose.</summary>
<blockquote>

- [`Dockerfile`](../docker/Dockerfile): The two Python images: the API with the migrations, and the MCP server.
- [`docker-compose.api-go.yml`](../docker/docker-compose.api-go.yml), [`docker-compose.api-python.yml`](../docker/docker-compose.api-python.yml): What changes with the API that you choose.
- [`docker-compose.base.yml`](../docker/docker-compose.base.yml): What every combination has.
- [`docker-compose.db-external.yml`](../docker/docker-compose.db-external.yml), [`docker-compose.db-mysql.yml`](../docker/docker-compose.db-mysql.yml), [`docker-compose.db-postgresql.yml`](../docker/docker-compose.db-postgresql.yml): What changes with the database that you choose.
- [`docker-compose.yml`](../docker/docker-compose.yml): The one you start. It joins the others, by what `.env` chooses.
- [`go.Dockerfile`](../docker/go.Dockerfile): The image of the Go API: the program and nothing else.

<details>
<summary><b>examples/</b>: A ready <code>.env</code> for each combination, with no secret in it.</summary>
<blockquote>

- [`go-mysql.env`](../docker/examples/go-mysql.env), [`go-postgresql.env`](../docker/examples/go-postgresql.env), [`python-mysql.env`](../docker/examples/python-mysql.env), [`python-postgresql.env`](../docker/examples/python-postgresql.env): The combination in its name. Copy it to `.env` and fill in the passwords.

</blockquote>
</details>

</blockquote>
</details>

<details>
<summary><b>docs/</b>: What explains the project. Each text in three languages, with few exceptions.</summary>
<blockquote>

- [`SESSION_PROMPT.md`](../docs/SESSION_PROMPT.md): What to paste at the start of a session with an AI assistant.
- [`api-reference.md`](../docs/api-reference.md): Every route of the API, with examples, the validation rules and the errors.
- [`architecture.md`](../docs/architecture.md): How it all fits together, why, and what its limits are.
- [`contract.md`](../docs/contract.md): What both APIs must do, and an answer does not show. English only.
- [`data-model.md`](../docs/data-model.md): Every table and column of the database, with its type, its rules and its reason.
- [`eks-rds.md`](../docs/eks-rds.md): How to install on Amazon EKS with the database on RDS.
- [`infrastructure.md`](../docs/infrastructure.md): The test cluster, the check of the network rules, how to tighten them, and GitHub's settings in Terraform.
- [`mcp-server.md`](../docs/mcp-server.md): The MCP server: its tools, its settings, how to run it, and its security notes.
- [`quality.md`](../docs/quality.md): The tests, the QA and the other checks, and how to run each one.
- [`switch-database-kubernetes.md`](../docs/switch-database-kubernetes.md): How to move to the other database in a cluster.
- [`switch-database.md`](../docs/switch-database.md): How to move to the other database with Docker Compose, or by hand.
- [`template.md`](../docs/template.md): What to change in a repository made from this template.
- [`tree.md`](../docs/tree.md): This map. Written by `scripts/project_tree.py`.
- [`upgrading.md`](../docs/upgrading.md): How to upgrade from 3.x and from 2.x, with the data, and how to go back.
- [`xok.md`](../docs/xok.md): XGH, CI/CD and XOK, what is enough for most projects, the stories and the manifesto.

<details>
<summary><b>adr/</b>: The decisions that could have been others, one per page: the options, the choice and its price.</summary>
<blockquote>

- [`0001-two-apis-one-recorded-contract.md`](../docs/adr/0001-two-apis-one-recorded-contract.md), [`0002-one-sql-for-two-databases.md`](../docs/adr/0002-one-sql-for-two-databases.md), [`0003-one-owner-for-the-schema.md`](../docs/adr/0003-one-owner-for-the-schema.md), [`0004-races-are-settled-in-the-database.md`](../docs/adr/0004-races-are-settled-in-the-database.md), [`0005-the-last-admin-is-never-blocked.md`](../docs/adr/0005-the-last-admin-is-never-blocked.md), [`0006-short-access-tokens-and-stored-refresh-tokens.md`](../docs/adr/0006-short-access-tokens-and-stored-refresh-tokens.md), [`0007-a-program-never-holds-a-login.md`](../docs/adr/0007-a-program-never-holds-a-login.md), [`0008-mcp-server-is-a-client.md`](../docs/adr/0008-mcp-server-is-a-client.md), [`0009-go-with-the-standard-library.md`](../docs/adr/0009-go-with-the-standard-library.md), [`0010-the-breach-check-fails-open.md`](../docs/adr/0010-the-breach-check-fails-open.md), [`0011-changing-databases-stops-the-api.md`](../docs/adr/0011-changing-databases-stops-the-api.md), [`0012-one-database-pod-and-tested-policies.md`](../docs/adr/0012-one-database-pod-and-tested-policies.md), [`0013-nobody-bypasses-the-main-branch.md`](../docs/adr/0013-nobody-bypasses-the-main-branch.md), [`0014-a-site-that-reads-the-texts-where-they-are.md`](../docs/adr/0014-a-site-that-reads-the-texts-where-they-are.md): One decision each, as its name says.
- [`README.md`](../docs/adr/README.md): The list of the decisions.

</blockquote>
</details>

<details>
<summary><b>qa/</b>: What the QA found in each version, as a picture.</summary>
<blockquote>

- [`qa-v1.0.0.png`](../docs/qa/qa-v1.0.0.png), [`qa-v2.0.0.png`](../docs/qa/qa-v2.0.0.png), [`qa-v3.0.0.png`](../docs/qa/qa-v3.0.0.png), [`qa-v4.0.0.png`](../docs/qa/qa-v4.0.0.png), [`qa-v4.0.1.png`](../docs/qa/qa-v4.0.1.png): The report of the QA of a past version.

</blockquote>
</details>

<details>
<summary><b>releases/</b>: What changed in each version.</summary>
<blockquote>

- [`v2.0.0.md`](../docs/releases/v2.0.0.md), [`v3.0.0.md`](../docs/releases/v3.0.0.md), [`v4.0.0.md`](../docs/releases/v4.0.0.md), [`v4.0.1.md`](../docs/releases/v4.0.1.md): The notes of that version.

</blockquote>
</details>

</blockquote>
</details>

<details>
<summary><b>go/</b>: The API in Go: the same answers, from another kitchen.</summary>
<blockquote>

- [`.golangci.yml`](../go/.golangci.yml): The rules of the Go linter.
- [`go.mod`](../go/go.mod): The version of Go, and the dependencies.
- [`go.sum`](../go/go.sum): The fingerprint of each dependency. Written by Go, never by hand.

<details>
<summary><b>cmd/</b>: The programs. There is one.</summary>
<blockquote>


<details>
<summary><b>api/</b>: The program of the API. Only what puts the parts together.</summary>
<blockquote>

- [`main.go`](../go/cmd/api/main.go): Start reading here: settings, database, services, server, and a clean stop.
- [`main_test.go`](../go/cmd/api/main_test.go): Starts and stops the whole program.

</blockquote>
</details>

</blockquote>
</details>

<details>
<summary><b>internal/</b>: The layers, each in its folder. The name <code>internal</code> means that no other project can import them.</summary>
<blockquote>


<details>
<summary><b>api/</b>: The HTTP layer. No business rule and no SQL here.</summary>
<blockquote>

- [`api.go`](../go/internal/api/api.go): The checks that every request passes, in order, before its handler.
- [`api_test.go`](../go/internal/api/api_test.go), [`json_test.go`](../go/internal/api/json_test.go), [`multipart_test.go`](../go/internal/api/multipart_test.go), [`users_test.go`](../go/internal/api/users_test.go): Tests of the file with the same name.
- [`auth.go`](../go/internal/api/auth.go): Login, refresh and logout.
- [`body.go`](../go/internal/api/body.go): Reads the body, with its limit of size, and the form of the login.
- [`contract_test.go`](../go/internal/api/contract_test.go): Sends every recorded request and compares the whole answer.
- [`docs.go`](../go/internal/api/docs.go): Serves the contract and the pages that show it.
- [`first_admin.go`](../go/internal/api/first_admin.go): Creates the first admin when the API starts.
- [`health.go`](../go/internal/api/health.go): The two health checks.
- [`invites.go`](../go/internal/api/invites.go): The routes of invites.
- [`json.go`](../go/internal/api/json.go): A JSON reader that gives the same errors as Python's. [Why](adr/0009-go-with-the-standard-library.md).
- [`middleware.go`](../go/internal/api/middleware.go): What goes around every request: headers, errors, and finishing what was started.
- [`multipart.go`](../go/internal/api/multipart.go): The login in `multipart`, read as `python-multipart` reads it in the Python API, broken bodies included.
- [`openapi.json`](../go/internal/api/openapi.json): A copy of the contract, inside the program. Written by a script.
- [`personal_tokens.go`](../go/internal/api/personal_tokens.go): The routes of personal tokens.
- [`responses.go`](../go/internal/api/responses.go): Writes the answers, and turns errors into them.
- [`router.go`](../go/internal/api/router.go): Finds the route of a request, with the 404 and the 405 of the contract.
- [`routes.go`](../go/internal/api/routes.go): The table of routes, and who may call each one.
- [`schemas.go`](../go/internal/api/schemas.go): The fields that each route takes.
- [`users.go`](../go/internal/api/users.go): The routes of users.
- [`validation.go`](../go/internal/api/validation.go): Checks each field, with the messages of the contract.

<details>
<summary><b>pages/</b>: The pages of <code>/docs</code> and <code>/redoc</code>. Copies, written by a script.</summary>
<blockquote>

- [`docs.html`](../go/internal/api/pages/docs.html), [`oauth2-redirect.html`](../go/internal/api/pages/oauth2-redirect.html), [`redoc.html`](../go/internal/api/pages/redoc.html): The same pages that the Python API serves.

</blockquote>
</details>

</blockquote>
</details>

<details>
<summary><b>client/</b>: Calls to other services.</summary>
<blockquote>

- [`pwned_passwords.go`](../go/internal/client/pwned_passwords.go): Asks Pwned Passwords whether a password leaked, without telling it which.
- [`pwned_passwords_test.go`](../go/internal/client/pwned_passwords_test.go): Tests of that call, with no network.

</blockquote>
</details>

<details>
<summary><b>config/</b>: The settings, read once when it starts. Nobody else reads the environment.</summary>
<blockquote>

- [`config.go`](../go/internal/config/config.go): Each setting, its default and its error.
- [`config_test.go`](../go/internal/config/config_test.go): Tests of the settings.
- [`database.go`](../go/internal/config/database.go): Reads `DATABASE_URL`, which chooses the database.
- [`secret.go`](../go/internal/config/secret.go): A text that never shows itself in a log.

</blockquote>
</details>

<details>
<summary><b>dbtest/</b>: Only for tests.</summary>
<blockquote>

- [`dbtest.go`](../go/internal/dbtest/dbtest.go): Gives each test a real PostgreSQL and a real MySQL.

</blockquote>
</details>

<details>
<summary><b>repository/</b>: The only place with SQL. No rule about who may do what.</summary>
<blockquote>

- [`database.go`](../go/internal/repository/database.go): Lends connections, and runs a transaction again after a deadlock.
- [`database_test.go`](../go/internal/repository/database_test.go): Tests of the transactions and of what each write changes.
- [`dial.go`](../go/internal/repository/dial.go), [`dial_linux.go`](../go/internal/repository/dial_linux.go), [`dial_other.go`](../go/internal/repository/dial_other.go): Opens the connection so that a server that vanished is noticed in seconds; one part is only for Linux.
- [`dial_linux_test.go`](../go/internal/repository/dial_linux_test.go), [`dial_test.go`](../go/internal/repository/dial_test.go): Tests of that.
- [`engine.go`](../go/internal/repository/engine.go): The list of what differs between the two databases.
- [`errors.go`](../go/internal/repository/errors.go): Errors of the database, with nothing secret in their text.
- [`invites.go`](../go/internal/repository/invites.go): The SQL of invites.
- [`mysql.go`](../go/internal/repository/mysql.go): What is only MySQL's.
- [`personal_tokens.go`](../go/internal/repository/personal_tokens.go): The SQL of personal tokens.
- [`postgresql.go`](../go/internal/repository/postgresql.go): What is only PostgreSQL's.
- [`refresh_tokens.go`](../go/internal/repository/refresh_tokens.go): The SQL of refresh tokens.
- [`schema.go`](../go/internal/repository/schema.go): Refuses a database whose tables are missing or old.
- [`tls_test.go`](../go/internal/repository/tls_test.go): Tests of the certificate of the database: right, of another CA, for another name.
- [`users.go`](../go/internal/repository/users.go): The SQL of users, with the locks.

</blockquote>
</details>

<details>
<summary><b>service/</b>: The business rules. No HTTP and no SQL here.</summary>
<blockquote>

- [`auth.go`](../go/internal/service/auth.go): Login, refresh, logout, and who is behind a token.
- [`changes_races_test.go`](../go/internal/service/changes_races_test.go): The same for the last admin, passwords, invites and personal tokens.
- [`crossover_test.go`](../go/internal/service/crossover_test.go): What one API makes is used in the other: passwords, tokens and invites.
- [`email.go`](../go/internal/service/email.go): Which emails are valid, and in which form they are stored.
- [`email_test.go`](../go/internal/service/email_test.go), [`invites_test.go`](../go/internal/service/invites_test.go), [`personal_tokens_test.go`](../go/internal/service/personal_tokens_test.go), [`tokens_test.go`](../go/internal/service/tokens_test.go), [`user_changes_test.go`](../go/internal/service/user_changes_test.go), [`users_test.go`](../go/internal/service/users_test.go): Tests of the file with the same name.
- [`errors.go`](../go/internal/service/errors.go): What a service may refuse, and with which words.
- [`ids.go`](../go/internal/service/ids.go): Reads an ID as Python does.
- [`invites.go`](../go/internal/service/invites.go): The rules of invites.
- [`names.go`](../go/internal/service/names.go): Which names are valid.
- [`passwords.go`](../go/internal/service/passwords.go): Hashes and compares passwords.
- [`personal_tokens.go`](../go/internal/service/personal_tokens.go): The rules of personal tokens.
- [`races_test.go`](../go/internal/service/races_test.go): Two requests at once on one user: login and refresh. Each test fails without its lock.
- [`service_test.go`](../go/internal/service/service_test.go): What the other tests of this folder share, such as a clock that moves.
- [`tokens.go`](../go/internal/service/tokens.go): Signs access tokens, and exchanges refresh tokens.
- [`user_changes.go`](../go/internal/service/user_changes.go): What is done with a user who already exists.
- [`users.go`](../go/internal/service/users.go): Creating a user, the login, the lockout and the last admin.

<details>
<summary><b>testdata/</b>: What the tests of this folder use.</summary>
<blockquote>

- [`python_api.py`](../go/internal/service/testdata/python_api.py): The Python side of the exchange between the two APIs.

</blockquote>
</details>

</blockquote>
</details>

</blockquote>
</details>

</blockquote>
</details>

<details>
<summary><b>infra/</b>: Infrastructure as code, with Terraform.</summary>
<blockquote>


<details>
<summary><b>github/</b>: The settings of this repository on GitHub. Only the maintainer applies it.</summary>
<blockquote>

- [`.terraform.lock.hcl`](../infra/github/.terraform.lock.hcl): The exact version of the providers.
- [`imports.tf`](../infra/github/imports.tf): Brings in what already existed, instead of creating it again.
- [`main.tf`](../infra/github/main.tf): The settings, the security options, where the site is published and the protection of the main branch.
- [`outputs.tf`](../infra/github/outputs.tf): What it tells you at the end.
- [`terraform.tfvars`](../infra/github/terraform.tfvars): The values: the name, the description and the topics.
- [`variables.tf`](../infra/github/variables.tf): What you may choose.
- [`versions.tf`](../infra/github/versions.tf): The versions of Terraform and of the providers.

</blockquote>
</details>

<details>
<summary><b>local/</b>: A throwaway cluster on your machine, to try the chart.</summary>
<blockquote>


<details>
<summary><b>app/</b>: Then the chart, installed on it.</summary>
<blockquote>

- [`.terraform.lock.hcl`](../infra/local/app/.terraform.lock.hcl): The exact version of the providers.
- [`main.tf`](../infra/local/app/main.tf): The namespace, the test secrets and the installation.
- [`outputs.tf`](../infra/local/app/outputs.tf): What it tells you at the end.
- [`variables.tf`](../infra/local/app/variables.tf): What you may choose.
- [`versions.tf`](../infra/local/app/versions.tf): The versions of Terraform and of the providers.

</blockquote>
</details>

<details>
<summary><b>cluster/</b>: First the cluster, with kind.</summary>
<blockquote>

- [`.terraform.lock.hcl`](../infra/local/cluster/.terraform.lock.hcl): The exact version of the providers.
- [`main.tf`](../infra/local/cluster/main.tf): Creates the cluster and loads the images.
- [`outputs.tf`](../infra/local/cluster/outputs.tf): What it tells you at the end.
- [`variables.tf`](../infra/local/cluster/variables.tf): What you may choose.
- [`versions.tf`](../infra/local/cluster/versions.tf): The versions of Terraform and of the providers.

</blockquote>
</details>

</blockquote>
</details>

</blockquote>
</details>

<details>
<summary><b>logs/</b>: Where the Python API writes its logs. They never go into the repository.</summary>
<blockquote>

- [`.gitkeep`](../logs/.gitkeep): Empty: it only makes the folder exist.

</blockquote>
</details>

<details>
<summary><b>qa/</b>: A robot that uses the API as a person would, and writes a report.</summary>
<blockquote>

- [`__init__.py`](../qa/__init__.py): Makes the folder a Python package.
- [`conftest.py`](../qa/conftest.py): Starts a database and the API that you ask for, and writes the report at the end.
- [`report.py`](../qa/report.py): Collects each check and draws the report.
- [`test_api_qa.py`](../qa/test_api_qa.py): The whole walk through the API, each step on top of the previous one.
- [`test_both_qa.py`](../qa/test_both_qa.py): Both APIs at the same time, on one database.
- [`test_image_qa.py`](../qa/test_image_qa.py): The final images: no root, and the MCP server answers.
- [`test_swagger_qa.py`](../qa/test_swagger_qa.py): Logs in on the `/docs` page, in a real browser.
- [`test_tls_qa.py`](../qa/test_tls_qa.py): The API refuses to start with the wrong certificate.

</blockquote>
</details>

<details>
<summary><b>scripts/</b>: Tools for whoever works on the project. Nothing here runs in production.</summary>
<blockquote>

- [`check_docs.py`](../scripts/check_docs.py): Checks the links of the docs, and that the three languages have the same structure.
- [`check_site.py`](../scripts/check_site.py): Follows every link of the site, and draws every diagram in a browser.
- [`check_text.py`](../scripts/check_text.py): Checks grammar and spelling, with LanguageTool.
- [`export_openapi.py`](../scripts/export_openapi.py): Writes the contract from the Python code, and Go's copies.
- [`go_test.sh`](../scripts/go_test.sh): Runs the Go tests on both databases, with the minimum of coverage.
- [`k8s_netpol_check.sh`](../scripts/k8s_netpol_check.sh): Proves the network policies in a throwaway cluster.
- [`k8s_probe.py`](../scripts/k8s_probe.py): What that check runs inside the cluster.
- [`languagetool.sh`](../scripts/languagetool.sh): Downloads and starts LanguageTool.
- [`project_tree.py`](../scripts/project_tree.py): Writes this map, and fails when a file has no sentence.
- [`switch_database.sh`](../scripts/switch_database.sh): Moves a Compose installation to the other database, with a way back.
- [`text_check.toml`](../scripts/text_check.toml): The words that LanguageTool gets wrong, each with its reason.
- [`tree.toml`](../scripts/tree.toml): The sentences of this map, in the three languages.

</blockquote>
</details>

<details>
<summary><b>site/</b>: The site, made from the texts of <code>docs/</code>. No text of the docs is copied here.</summary>
<blockquote>

- [`.gitignore`](../site/.gitignore): What the build makes, pages included.
- [`astro.config.mjs`](../site/astro.config.mjs): The menu and the look.
- [`home.md`](../site/home.md): The home page: the only text that is only on the site.
- [`package-lock.json`](../site/package-lock.json), [`package.json`](../site/package.json): The packages, in exact versions, and the Node that builds it.
- [`prepare.mjs`](../site/prepare.mjs): Makes the pages from the texts: the title, the folder of each language and the links.
- [`settings.mjs`](../site/settings.mjs): Its address, its languages, and which version the links to the code lead to.

<details>
<summary><b>src/</b>: What Starlight, the site generator, reads.</summary>
<blockquote>

- [`content.config.ts`](../site/src/content.config.ts): Tells Starlight where the pages are.
- [`site.css`](../site/src/site.css): Our colors, and how badges and diagrams fit.

<details>
<summary><b>components/</b>: The parts of Starlight that we change: one.</summary>
<blockquote>

- [`MarkdownContent.astro`](../site/src/components/MarkdownContent.astro): Draws the Mermaid diagrams.

</blockquote>
</details>

</blockquote>
</details>

</blockquote>
</details>

<details>
<summary><b>src/</b>: The Python code.</summary>
<blockquote>


<details>
<summary><b>dummy_user_manager/</b>: The package: the API, the migrations, the MCP server and the commands.</summary>
<blockquote>

- [`__init__.py`](../src/dummy_user_manager/__init__.py): What the package shows to the others.
- [`main.py`](../src/dummy_user_manager/main.py): Start reading here: the application, what happens when it starts and stops, and the health checks.

<details>
<summary><b>_scripts/</b>: The commands, such as <code>uv run serve</code>. Each has the name of its file, with hyphens.</summary>
<blockquote>

- [`__init__.py`](../src/dummy_user_manager/_scripts/__init__.py): What the package shows to the others.
- [`clean.py`](../src/dummy_user_manager/_scripts/clean.py): Deletes the project's own caches and logs.
- [`create_admin.py`](../src/dummy_user_manager/_scripts/create_admin.py): Creates an admin.
- [`mcp_server.py`](../src/dummy_user_manager/_scripts/mcp_server.py): Starts the MCP server for one person, over stdio.
- [`mcp_server_http.py`](../src/dummy_user_manager/_scripts/mcp_server_http.py): Starts the MCP server as a service.
- [`migrate.py`](../src/dummy_user_manager/_scripts/migrate.py): Waits for the database and brings the tables up to date.
- [`migrate_db.py`](../src/dummy_user_manager/_scripts/migrate_db.py): Copies everything to the other database.
- [`migrate_from_duckdb.py`](../src/dummy_user_manager/_scripts/migrate_from_duckdb.py): Brings the data of a 2.x installation, once.
- [`seed.py`](../src/dummy_user_manager/_scripts/seed.py): Creates the 26 made-up users.
- [`serve.py`](../src/dummy_user_manager/_scripts/serve.py): Starts the API.

</blockquote>
</details>

<details>
<summary><b>api/</b>: The HTTP layer. No business rule and no SQL here.</summary>
<blockquote>

- [`__init__.py`](../src/dummy_user_manager/api/__init__.py): What the package shows to the others.
- [`dependencies.py`](../src/dummy_user_manager/api/dependencies.py): Puts the parts together, and decides who is behind a token and what they may call.
- [`docs.py`](../src/dummy_user_manager/api/docs.py): Serves `/docs` and `/redoc`.
- [`middleware.py`](../src/dummy_user_manager/api/middleware.py): What goes around every request: headers, the limit of size, unexpected errors.
- [`responses.py`](../src/dummy_user_manager/api/responses.py): The errors that each route says it may give.

<details>
<summary><b>pages/</b>: The pages of <code>/docs</code> and <code>/redoc</code>.</summary>
<blockquote>

- [`docs.html`](../src/dummy_user_manager/api/pages/docs.html), [`oauth2-redirect.html`](../src/dummy_user_manager/api/pages/oauth2-redirect.html), [`redoc.html`](../src/dummy_user_manager/api/pages/redoc.html): A small page that loads Swagger UI or ReDoc, by exact version.

</blockquote>
</details>

<details>
<summary><b>routes/</b>: One file for each subject. A route calls one service and translates its errors.</summary>
<blockquote>

- [`__init__.py`](../src/dummy_user_manager/api/routes/__init__.py): What the package shows to the others.
- [`auth.py`](../src/dummy_user_manager/api/routes/auth.py): Login, refresh and logout.
- [`invites.py`](../src/dummy_user_manager/api/routes/invites.py): The routes of invites.
- [`personal_tokens.py`](../src/dummy_user_manager/api/routes/personal_tokens.py): The routes of personal tokens.
- [`users.py`](../src/dummy_user_manager/api/routes/users.py): The routes of users.

</blockquote>
</details>

</blockquote>
</details>

<details>
<summary><b>clients/</b>: Calls to other services.</summary>
<blockquote>

- [`__init__.py`](../src/dummy_user_manager/clients/__init__.py): What the package shows to the others.
- [`pwned_passwords.py`](../src/dummy_user_manager/clients/pwned_passwords.py): Asks Pwned Passwords whether a password leaked, without telling it which.

</blockquote>
</details>

<details>
<summary><b>core/</b>: What every layer may use.</summary>
<blockquote>

- [`__init__.py`](../src/dummy_user_manager/core/__init__.py): What the package shows to the others.
- [`config.py`](../src/dummy_user_manager/core/config.py): Each setting, its default and its error.
- [`exceptions.py`](../src/dummy_user_manager/core/exceptions.py): The errors of the domain, such as "this is the last admin".

</blockquote>
</details>

<details>
<summary><b>db/</b>: Connections, transactions and migrations. The queries are in <code>repositories/</code>.</summary>
<blockquote>

- [`__init__.py`](../src/dummy_user_manager/db/__init__.py): What the package shows to the others.
- [`connection.py`](../src/dummy_user_manager/db/connection.py): Opens the connections to whatever `DATABASE_URL` says.
- [`copy.py`](../src/dummy_user_manager/db/copy.py): Copies one database to the other, and compares every row.
- [`database.py`](../src/dummy_user_manager/db/database.py): Lends connections, and runs a transaction again after a deadlock.
- [`migrate.py`](../src/dummy_user_manager/db/migrate.py): Runs the migrations, up and down.
- [`mysql_ddl.py`](../src/dummy_user_manager/db/mysql_ddl.py): Lets a migration that stopped halfway on MySQL run again.

<details>
<summary><b>engines/</b>: What differs between the two databases, and nothing that they share.</summary>
<blockquote>

- [`__init__.py`](../src/dummy_user_manager/db/engines/__init__.py): What the package shows to the others.
- [`base.py`](../src/dummy_user_manager/db/engines/base.py): The list of what differs.
- [`mysql.py`](../src/dummy_user_manager/db/engines/mysql.py): What is only MySQL's.
- [`postgresql.py`](../src/dummy_user_manager/db/engines/postgresql.py): What is only PostgreSQL's.

</blockquote>
</details>

<details>
<summary><b>migrations/</b>: How the tables were made, step by step.</summary>
<blockquote>

- [`env.py`](../src/dummy_user_manager/db/migrations/env.py): How Alembic connects, and the lock that makes runs take turns.
- [`script.py.mako`](../src/dummy_user_manager/db/migrations/script.py.mako): The model of a new migration.

<details>
<summary><b>versions/</b>: One file for each step. A released one never changes.</summary>
<blockquote>

- [`0001_initial_schema.py`](../src/dummy_user_manager/db/migrations/versions/0001_initial_schema.py), [`0002_personal_access_tokens.py`](../src/dummy_user_manager/db/migrations/versions/0002_personal_access_tokens.py), [`0003_pending_users_and_invites.py`](../src/dummy_user_manager/db/migrations/versions/0003_pending_users_and_invites.py), [`0004_comments.py`](../src/dummy_user_manager/db/migrations/versions/0004_comments.py): The change in its name, for both databases, with the way back.

</blockquote>
</details>

</blockquote>
</details>

</blockquote>
</details>

<details>
<summary><b>mcp_server/</b>: The MCP server. A client of the API: it never opens the database.</summary>
<blockquote>

- [`__init__.py`](../src/dummy_user_manager/mcp_server/__init__.py): What the package shows to the others.
- [`api_client.py`](../src/dummy_user_manager/mcp_server/api_client.py): Calls the API with the personal token.
- [`config.py`](../src/dummy_user_manager/mcp_server/config.py): Its settings.
- [`confirmation.py`](../src/dummy_user_manager/mcp_server/confirmation.py): The question that a person answers before a change.
- [`http_service.py`](../src/dummy_user_manager/mcp_server/http_service.py): The same server for several people, over HTTP.
- [`server.py`](../src/dummy_user_manager/mcp_server/server.py): The server and its tools that only read.
- [`tool_calls.py`](../src/dummy_user_manager/mcp_server/tool_calls.py): How a tool calls the API, and what may come back.
- [`write_tools.py`](../src/dummy_user_manager/mcp_server/write_tools.py): The tools that change users.

</blockquote>
</details>

<details>
<summary><b>repositories/</b>: The only place with the queries. No rule about who may do what.</summary>
<blockquote>

- [`__init__.py`](../src/dummy_user_manager/repositories/__init__.py): What the package shows to the others.
- [`invite_repository.py`](../src/dummy_user_manager/repositories/invite_repository.py): The SQL of invites.
- [`personal_token_repository.py`](../src/dummy_user_manager/repositories/personal_token_repository.py): The SQL of personal tokens.
- [`token_repository.py`](../src/dummy_user_manager/repositories/token_repository.py): The SQL of refresh tokens.
- [`user_repository.py`](../src/dummy_user_manager/repositories/user_repository.py): The SQL of users, with the locks.

</blockquote>
</details>

<details>
<summary><b>schemas/</b>: The shape of what comes in and goes out, and the rules of each field.</summary>
<blockquote>

- [`__init__.py`](../src/dummy_user_manager/schemas/__init__.py): What the package shows to the others.
- [`common.py`](../src/dummy_user_manager/schemas/common.py): Health and errors.
- [`invite.py`](../src/dummy_user_manager/schemas/invite.py): Invites.
- [`personal_token.py`](../src/dummy_user_manager/schemas/personal_token.py): Personal tokens, and their scopes.
- [`user.py`](../src/dummy_user_manager/schemas/user.py): Users, and which names, emails and passwords are valid.

</blockquote>
</details>

<details>
<summary><b>services/</b>: The business rules. No HTTP and no SQL here.</summary>
<blockquote>

- [`__init__.py`](../src/dummy_user_manager/services/__init__.py): What the package shows to the others.
- [`auth_service.py`](../src/dummy_user_manager/services/auth_service.py): Login, refresh, logout, and who is behind a token.
- [`invite_service.py`](../src/dummy_user_manager/services/invite_service.py): The rules of invites.
- [`personal_token_service.py`](../src/dummy_user_manager/services/personal_token_service.py): The rules of personal tokens.
- [`token_service.py`](../src/dummy_user_manager/services/token_service.py): Signs access tokens, and exchanges refresh tokens.
- [`user_service.py`](../src/dummy_user_manager/services/user_service.py): Users, passwords, the lockout and the last admin.

</blockquote>
</details>

<details>
<summary><b>utils/</b>: Small helpers for the log.</summary>
<blockquote>

- [`__init__.py`](../src/dummy_user_manager/utils/__init__.py): What the package shows to the others.
- [`describe_error.py`](../src/dummy_user_manager/utils/describe_error.py): Says what an error is, without its text, which may have a secret.
- [`loggable.py`](../src/dummy_user_manager/utils/loggable.py): Makes a text that came from outside safe for the log.
- [`setup_logger.py`](../src/dummy_user_manager/utils/setup_logger.py): Sets up the log.

</blockquote>
</details>

</blockquote>
</details>

</blockquote>
</details>

<details>
<summary><b>tests/</b>: The Python tests, on a real PostgreSQL and a real MySQL. One file for each subject.</summary>
<blockquote>

- [`__init__.py`](../tests/__init__.py): Makes the folder a Python package.
- [`conftest.py`](../tests/conftest.py): What the tests share: the databases, the users and a fake Pwned Passwords.
- [`test_api.py`](../tests/test_api.py): Who may call each route.
- [`test_breached_passwords.py`](../tests/test_breached_passwords.py): Leaked passwords, and when the check does not answer.
- [`test_chart.py`](../tests/test_chart.py): What the chart creates for each choice.
- [`test_check_site.py`](../tests/test_check_site.py): A broken link of the site is found.
- [`test_compose.py`](../tests/test_compose.py): What Compose makes of each `.env`.
- [`test_concurrency.py`](../tests/test_concurrency.py): Two requests at once. Each test fails without its lock.
- [`test_config.py`](../tests/test_config.py): The settings and the log.
- [`test_contract.py`](../tests/test_contract.py): Every recorded request, and how to record them again.
- [`test_data_dictionary.py`](../tests/test_data_dictionary.py): The data model page against the real database.
- [`test_database.py`](../tests/test_database.py): `DATABASE_URL`, and starting with a real database.
- [`test_engines.py`](../tests/test_engines.py): What each database does in its own way, with deadlocks and dead servers.
- [`test_errors.py`](../tests/test_errors.py): The bodies of the errors, and the readiness check.
- [`test_go_matches_python.py`](../tests/test_go_matches_python.py): The Go API against the Python one, on random broken requests that no case could list. Only with `--api go`.
- [`test_invites.py`](../tests/test_invites.py): Users without a password, and invites.
- [`test_mcp_http.py`](../tests/test_mcp_http.py): The MCP server as a service, with several people at once.
- [`test_mcp_server.py`](../tests/test_mcp_server.py): The MCP tools that read.
- [`test_mcp_write_tools.py`](../tests/test_mcp_write_tools.py): The MCP tools that change users, and the question before each change.
- [`test_middleware.py`](../tests/test_middleware.py): The security headers and the limit of size.
- [`test_migrate_db.py`](../tests/test_migrate_db.py): The copy between the databases, in both directions.
- [`test_migrate_from_duckdb.py`](../tests/test_migrate_from_duckdb.py): The copy from a 2.x installation.
- [`test_migrations.py`](../tests/test_migrations.py): Each migration, up and down, and several at once.
- [`test_personal_tokens.py`](../tests/test_personal_tokens.py): Personal tokens, and what each one may do on every route.
- [`test_pins.py`](../tests/test_pins.py): [Jethro, the doorman](xok.md#the-doorman): a version written in two places is the same in both.
- [`test_project_tree.py`](../tests/test_project_tree.py): This map fails when it should.
- [`test_properties.py`](../tests/test_properties.py): The rules of each field, with random values.
- [`test_repository.py`](../tests/test_repository.py): The SQL and the row locks.
- [`test_schemas.py`](../tests/test_schemas.py): Which names, emails and passwords are accepted.
- [`test_scripts.py`](../tests/test_scripts.py): The commands.
- [`test_service.py`](../tests/test_service.py): The rules of users, and the lockout.
- [`test_service_roles.py`](../tests/test_service_roles.py): Roles, and the last admin.
- [`test_switch_database.py`](../tests/test_switch_database.py): The script that changes databases, failing at each step.
- [`test_tokens.py`](../tests/test_tokens.py): Access and refresh tokens, and the stolen one.
- [`tls.py`](../tests/tls.py): Makes certificates on the spot, so that none is in the repository.

</blockquote>
</details>
