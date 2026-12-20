<p align="center">
  <img src="assets/logo.svg" alt="Dummy User Manager logo: a yellow rubber duck in a tie, next to the choice: Python or Go, PostgreSQL or MySQL" width="640">
</p>

# Dummy User Manager

**English** · [Português (Brasil)](README.pt-BR.md) · [Español (Latinoamérica)](README.es-419.md)

> **Nobody needs another user manager. Until they see this one.**

Pick the API: Python or Go. Pick the database: PostgreSQL or MySQL, local or external. Every combination gives the same answers, and more than 1,400 recorded requests check it.
Ready for Docker Compose and Kubernetes, with Helm and Terraform. Overkill on purpose.

[![CI](https://github.com/nielsencampos/dummy-user-manager/actions/workflows/ci.yml/badge.svg)](https://github.com/nielsencampos/dummy-user-manager/actions/workflows/ci.yml)
[![Version](https://img.shields.io/github/v/release/nielsencampos/dummy-user-manager?label=version)](https://github.com/nielsencampos/dummy-user-manager/releases)
[![MIT license](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

[Start here](#quick-start) · [Read it on the site, with search](https://nielsencampos.github.io/dummy-user-manager/) · [Why so much?](docs/xok.md)

*The most polyglot duck on GitHub: he speaks Python and Go, PostgreSQL and MySQL, and quacks in three languages (quack, quá, cuac). He is also a perfectionist: he reviewed this sentence in all three, and still thinks the comma could be better.*

## What is this?

A small REST API for user management: people, passwords and two roles, admin and user. It has four tables and 21 endpoints. What makes the difference is everything around them:

- **A login ready for the real world:** short-lived JWT tokens that renew themselves, a lockout after five wrong passwords, and no password that has already leaked.
- **Personal tokens** for programs, and **invites** so that people choose their own password.
- **One contract for both APIs**, the one in Python (FastAPI) and the one in Go (nothing but the standard library for HTTP): an [OpenAPI](api/openapi.yaml) file and the [recorded requests](docs/architecture.md#how-we-know-that-both-apis-are-the-same), each with its exact answer.
- **Network rules on Kubernetes** (NetworkPolicies) that are [really tested](#infrastructure), and [tests with pytest and Go](docs/quality.md) on both databases.
- **An MCP server**, so that Claude Code or another assistant can look up users and, if you let it, change them.

**Who is it for?** For whoever wants to learn from a complete example that can be read, needs a starting point (the repository is a [template](#using-it-as-a-template)), or wants a real API to test something against.

**Did it need all this?** No. For a handful of users, one table and one afternoon would do. [Here is why](docs/xok.md), with what is enough for most projects.

### Contents

- **Install:** [Quick start](#quick-start) · [Choose your combination](#choose-your-combination) · [With Docker](#run-with-docker) · [From source](#run-from-source) · [On Kubernetes](#run-on-kubernetes)
- **Use:** [Configuration](#configuration) · [Upgrading](#upgrading) · [Move to the other database](#move-to-the-other-database) · [MCP server](#mcp-server)
- **Before you open it to the world:** [Security](#security)
- **Go further:** [Infrastructure](#infrastructure) · [Using it as a template](#using-it-as-a-template) · [Documentation](#documentation)

## Quick start

All you need is Git and Docker, with Compose 2.24 or later.

```bash
git clone https://github.com/nielsencampos/dummy-user-manager.git && cd dummy-user-manager
cp docker/examples/python-postgresql.env .env   # now fill in its five empty lines
docker compose --env-file .env -f docker/docker-compose.yml up --build
```

The five lines of `.env`:

- **`JWT_SECRET_KEY` and `POSTGRES_PASSWORD`:** run `openssl rand -hex 32` twice, once for each.
- **`ADMIN_NAME`, `ADMIN_EMAIL` and `ADMIN_PASSWORD`:** you log in with these. The name needs a first and a last one. The password has 8 to 32 characters, with an uppercase letter,
  a lowercase one, a number and a symbol. Write it between single quotes: without them, Compose reads `$` as the start of a variable.

Open <http://localhost:8000/docs>, click **Authorize** and log in with the email (in the `username` field) and the password. That is it, the API is yours.

Want some company? In another terminal, this command creates 26 made-up users, one for each letter of the alphabet. Their passwords are public, so it is only for playing on your own machine:

```bash
docker compose --env-file .env -f docker/docker-compose.yml run --rm migrate seed
```

## Choose your combination

They all do the same, and you can change your mind later.

| API | Database | With Docker, copy to `.env` | On Kubernetes, add to `helm install` |
|---|---|---|---|
| Python | PostgreSQL | [`python-postgresql.env`](docker/examples/python-postgresql.env) | nothing, it is the default |
| Python | MySQL | [`python-mysql.env`](docker/examples/python-mysql.env) | `--set database.engine=mysql` |
| Go | PostgreSQL | [`go-postgresql.env`](docker/examples/go-postgresql.env) | `--set api.implementation=go` |
| Go | MySQL | [`go-mysql.env`](docker/examples/go-mysql.env) | `--set api.implementation=go --set database.engine=mysql` |
| either | one that already runs somewhere else | `DUM_DATABASE=external` and the [`DATABASE_URL`](#an-external-database-with-docker) | `--set database.mode=external` and [a Secret with the URL](#external-database-databasemodeexternal) |

- **Not sure?** Take the first row.
- **Python or Go?** Python is the one to read and to change: with Docker, it reloads by itself when you edit the code. Go is for a small machine.
- **PostgreSQL or MySQL?** The one you already know. With no preference, PostgreSQL, which takes much less memory. They are always PostgreSQL 19 and MySQL 9.7 LTS. MariaDB is not supported.

At rest, each one takes about this much:

| | Memory | Image |
|---|---|---|
| API in Python | 100 MB (150 with Docker Compose, because of the automatic reload) | 480 MB |
| API in Go | under 20 MB | 18 MB |
| PostgreSQL | 35 to 60 MB | the official one |
| MySQL | 450 to 500 MB | the official one |
| MCP server, optional | 75 MB | 345 MB |

## Run with Docker

`.env` decides what starts:

| In `.env` | Values | What it decides |
|---|---|---|
| `DUM_API` | `python` (default), `go` | The API |
| `DUM_DATABASE` | `postgresql` (default), `mysql`, `external` | The database: a container here, or one that already runs somewhere else |
| `COMPOSE_PROFILES` | empty (default), `mcp` | Whether the [MCP server](#mcp-server) also starts. It needs `DUM_MCP_STATE_KEY` too, a random secret |

- **To change the API**, change `DUM_API` and run the same command. The users, the passwords and the sessions are in the database.
- **To change the database**, do not just edit `.env`: the other one would start empty. [A script takes the data along](#move-to-the-other-database).
- **The data** stays in a volume, `pgdata` or `mysqldata`. `down` keeps it. `down -v` deletes everything.
- **`--env-file .env` is always needed:** the passwords are written only there.
- **Port 8000 is open to your network**, with no HTTPS. Read [what is up to you](#what-is-up-to-you) before you run it on a machine that other people can reach.
- **After the first login**, remove the three `ADMIN_*` lines from `.env`.

### An external database, with Docker

Set `DUM_DATABASE=external` and the whole URL. How it starts already says which database it is:

```bash
DATABASE_URL=postgresql://user:password@db.example.com:5432/dummy_user_manager
DATABASE_URL=mysql://user:password@db.example.com:3306/dummy_user_manager
```

- **Keep the password to letters and digits**, or URL-encode it.
- **`127.0.0.1` does not work here:** inside a container it is the container itself, not your machine.
- **Check the server's certificate:** `PGSSLMODE=verify-full` and `PGSSLROOTCERT` on PostgreSQL, or `MYSQL_SSL_CA` on MySQL, with the absolute path of the CA's file. Without
  this, nothing proves that the server is the right one. The MySQL URL takes no options, and a MySQL without TLS is refused.

## Run from source

For working on the Python API. Needs [uv](https://docs.astral.sh/uv/getting-started/installation/), Python 3.13 or later, and Docker for the database.

```bash
uv sync
cp .env.example .env            # fill in JWT_SECRET_KEY and POSTGRES_PASSWORD

docker compose --env-file .env -f docker/docker-compose.yml up -d postgres
uv run --env-file .env migrate        # creates the tables; run it again after every upgrade
uv run --env-file .env create-admin   # asks for the name, the email and the password
uv run serve                          # http://localhost:8000
```

- **On MySQL:** in `.env`, set `DUM_DATABASE=mysql` and `MYSQL_PASSWORD`, and use the MySQL `DATABASE_URL` line in place of the PostgreSQL one: it is already there, commented out. Then `up -d mysql` instead of
  `up -d postgres`.
- **The Go API** is in [`go/`](go). Once the tables exist, `(cd go && go run ./cmd/api)` starts it. It reads the variables of the environment, never `.env`.
- **If `migrate` stops**, run it again: it finishes what is missing. If the message is about a table in use, first end the transaction that somebody left open on the database.

The other commands: `uv run --env-file .env seed` creates the 26 made-up users, and `uv run clean` deletes the project's caches and logs. The tests are in [Quality](docs/quality.md).

## Run on Kubernetes

Needs Helm 3.14 and Kubernetes 1.29, or later.

```bash
# The namespace, which only takes restricted pods
kubectl create namespace dummy-user-manager
kubectl label namespace dummy-user-manager \
  pod-security.kubernetes.io/enforce=restricted pod-security.kubernetes.io/warn=restricted

# The API's key and the first admin, in a file, so that no secret is in a command
umask 077
cat > api.env <<EOF
JWT_SECRET_KEY=$(openssl rand -hex 32)
ADMIN_NAME=Ana Admin
ADMIN_EMAIL=ana@example.com
ADMIN_PASSWORD=$(openssl rand -hex 12)Aa!1
EOF
grep ADMIN_PASSWORD api.env   # keep it: you log in with it
kubectl -n dummy-user-manager create secret generic dum-api --from-env-file=api.env && rm api.env

helm install dummy-user-manager oci://ghcr.io/nielsencampos/charts/dummy-user-manager \
  --version 4.0.1 --namespace dummy-user-manager --set auth.existingSecret=dum-api --wait

# Open http://127.0.0.1:8000/docs and log in
kubectl -n dummy-user-manager port-forward svc/dummy-user-manager 8000:80
```

- **Once the admin exists**, remove the `ADMIN_*` keys from the Secret. If it was not there, the notes that Helm prints at the end say how to create it.
- **If a pod stays in `Init:Error`**, the reason is in `kubectl -n dummy-user-manager logs deploy/dummy-user-manager -c migrate`.
- **The API runs two replicas**, and is upgraded without going down. Each pod creates or upgrades the tables before it starts, one at a time.
- **The network rules** are already on: each pod reaches only what it needs. They depend on a network plugin that enforces them.

### The choices on Kubernetes

| Value | The same with Docker | Values |
|---|---|---|
| `api.implementation` | `DUM_API` | `python` (default), `go` |
| `database.engine` | `DUM_DATABASE` | `postgresql` (default), `mysql`. For an external database, what its URL says |
| `database.mode` | `DUM_DATABASE=external` | `local` (default), in the cluster; `external`, one that already runs somewhere else |
| `mcp.enabled` | `COMPOSE_PROFILES=mcp` | `false` (default), `true`: also runs the [MCP server](docs/mcp-server.md#run-it-as-a-service) |
| `auth.existingSecret` | `JWT_SECRET_KEY` and `ADMIN_*` | The Secret made above. Empty: the chart generates the key |
| `postgresql.auth.existingSecret`, `mysql.auth.existingSecret` | `POSTGRES_PASSWORD`, `MYSQL_PASSWORD` | A Secret with the password. Empty: the chart generates it |
| `externalDatabase.existingSecret` | `DATABASE_URL` | A Secret with the whole URL |
| `externalDatabase.tls.existingSecret` | `PGSSLROOTCERT`, `MYSQL_SSL_CA` | A Secret with the CA of the server |
| `mcp.allowedHosts` | `DUM_MCP_ALLOWED_HOSTS` | The public names of the MCP server |
| `config` | the variables of the same name | `LOG_LEVEL`, `MAX_LOGIN_ATTEMPTS` and the others in [Configuration](#configuration) |

Every value is explained in [`values.yaml`](charts/dummy-user-manager/values.yaml), the memory and the CPU of each pod included. A typo, or two choices that do not fit,
stops the installation with a message.

**To change a choice later**, upgrade with only that one. The rest stays as it was, and from one API to the other no request is lost:

```bash
helm upgrade dummy-user-manager oci://ghcr.io/nielsencampos/charts/dummy-user-manager \
  --version 4.0.1 --namespace dummy-user-manager --wait \
  --reset-then-reuse-values --set api.implementation=go
```

Changing the database is different, because the other one starts empty: [these are the steps](docs/switch-database-kubernetes.md).

### Database in the cluster (`database.mode=local`, the default)

One pod, with a 1 GiB volume on the cluster's default StorageClass (without one, the volume stays `Pending`). It is fine for a demo: there is no replica, no failover and no backup. For the real thing, use a managed database or an operator such as
[CloudNativePG](https://cloudnative-pg.io/), in external mode.

- **The data and the password survive `helm uninstall`.** Deleting the namespace deletes everything.
- **With Argo CD or `helm template`, create every Secret yourself.** They render without looking at the cluster, so each time would generate new secrets:

  ```bash
  umask 077
  echo "postgres-password=$(openssl rand -hex 24)" > database.env   # or mysql-password=
  kubectl -n dummy-user-manager create secret generic dum-password --from-env-file=database.env
  echo "DUM_MCP_STATE_KEY=$(openssl rand -hex 32)" > mcp.env        # only with mcp.enabled
  kubectl -n dummy-user-manager create secret generic dum-mcp --from-env-file=mcp.env
  rm database.env mcp.env

  # and then, next to auth.existingSecret=dum-api:
  #   --set postgresql.auth.existingSecret=dum-password   (or mysql.auth.existingSecret)
  #   --set mcp.existingSecret=dum-mcp
  ```

  The database's password goes into a URL as it is: keep it to letters and digits.

### External database (`database.mode=external`)

For a managed database, an operator or any other that already exists. On AWS, follow [EKS and RDS](docs/eks-rds.md).

```bash
# url.env has a single line, with the whole URL (or mysql:// and port 3306):
#   database-url=postgresql://dum:<password>@db.example.com:5432/dummy_user_manager
kubectl -n dummy-user-manager create secret generic dum-database --from-env-file=url.env && rm url.env
# The CA that signed the server's certificate
kubectl -n dummy-user-manager create secret generic dum-database-ca --from-file=ca.crt=./ca.pem

helm install dummy-user-manager oci://ghcr.io/nielsencampos/charts/dummy-user-manager \
  --version 4.0.1 --namespace dummy-user-manager --set auth.existingSecret=dum-api --wait \
  --set database.mode=external \
  --set database.engine=postgresql \
  --set externalDatabase.existingSecret=dum-database \
  --set externalDatabase.tls.existingSecret=dum-database-ca \
  --set 'externalDatabase.cidrs={10.20.0.5/32}'
```

- **Certificate:** with the CA, the API and the migrations check the server's certificate and name. Without it, nothing proves that the server is the right one: fine for a test, not for production. Leave
  `sslmode` out of a PostgreSQL URL, where it would take precedence.
- **Network:** the API only reaches the database at the addresses in `externalDatabase.cidrs`, which are required. They are IPs, never names: if your database's address changes, give its subnets.
  For another port, `externalDatabase.port`.

## Configuration

Everything comes from environment variables. Docker Compose and `uv run serve` read `.env`, which has a [commented example](.env.example). On Kubernetes they go in `config`, and the secrets in Secrets.

| Variable | Default | What it is for |
|----------|--------|-----------|
| `DATABASE_URL` | **required** | The database: `postgresql://user:password@host:5432/database` or `mysql://user:password@host:3306/database`. Only letters and digits in the password, or URL-encode it. With a database in a container, Compose builds it by itself. `options` in a PostgreSQL URL is ignored, with a warning in the log |
| `JWT_SECRET_KEY` | **required** | The key that signs the tokens, at least 32 characters. If it changes, the access tokens stop working |
| `ADMIN_NAME`, `ADMIN_EMAIL`, `ADMIN_PASSWORD` | empty | Create this admin when the API starts and there is none yet |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `15` | How long an access token lives, in minutes. At most a hundred years (52,560,000) |
| `REFRESH_TOKEN_EXPIRE_DAYS` | `7` | How long a refresh token lives, in days. At most a hundred years (36,500) |
| `MAX_LOGIN_ATTEMPTS` | `5` | Wrong passwords in a row until the user is blocked. The last admin who can log in never is |
| `BREACHED_PASSWORD_CHECK` | `enforce` | Refuses a new password that has already leaked. `warn` only says so in the log, and `off` turns it off. Needs outbound HTTPS to `api.pwnedpasswords.com`; without it the password is accepted, with a warning in the log |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO` or `WARNING` |
| `LOGS_PATH` | the project's `logs/` folder | Where the Python API writes its log files. The Go one only writes to the standard output |
| `HOST` | `127.0.0.1` | Where the API listens: only on this machine. Docker uses `0.0.0.0`, and the chart `::`, which is every address, IPv4 and IPv6 |
| `PORT` | `8000` | The port, from 1 to 65535 |
| `RELOAD` | `false` | Reloads the Python API when the code changes. Only for development |
| `MYSQL_SSL_CA` | empty | The CA of an external MySQL. With it, the server's certificate and name are checked. On PostgreSQL, they are `PGSSLMODE` and `PGSSLROOTCERT` |
| `POSTGRES_PASSWORD`, `MYSQL_PASSWORD` | empty | Only with Docker: the password of the database in the container. Letters and digits only |
| `DUM_API`, `DUM_DATABASE`, `COMPOSE_PROFILES` | `python`, `postgresql`, empty | Only with Docker: [what it starts](#run-with-docker) |
| `SOURCE_DATABASE_URL` | empty | Only to [copy the data by hand](docs/switch-database.md#by-hand): the database to copy from |

Those of the MCP server are [on its page](docs/mcp-server.md#configuration).

## Upgrading

From 3.x to 4.0.1, your settings stay as they are: with none of the new ones, it is still the Python API on PostgreSQL, with the same users, passwords and sessions.

With Docker, the API is down for about 10 seconds:

```bash
git pull
docker compose --env-file .env -f docker/docker-compose.yml up --build
```

With Helm, it takes about 35 seconds. It needs Helm 3.14, and never use `--reuse-values`:

```bash
helm upgrade dummy-user-manager oci://ghcr.io/nielsencampos/charts/dummy-user-manager \
  --version 4.0.1 --namespace dummy-user-manager --reset-then-reuse-values --wait
```

- **Coming from 4.0.0?** The same command, and nothing else changes. Some users may have to log in again, once.
- **Do you use the MCP server?** It no longer logs in with an email and a password. Create a [personal token](docs/api-reference.md#personal-tokens) and set `DUM_API_TOKEN`.
- **Going back to 3.x?** There is a step before it, to undo the new tables. Without it, the old version does not start.
- **Coming from 2.x, or from the manifests in `k8s/`?** Those take more steps, and the data comes along.

**Read [Upgrading](docs/upgrading.md) before you start:** it has the way back, what to do if something stops halfway, and what changes for whoever calls the API.

## Move to the other database

From PostgreSQL to MySQL, or back, with everything: users, passwords, sessions, tokens and invites. Nobody has to log in again.

### With Docker Compose

With the API running:

```bash
scripts/switch_database.sh local      # to the other database, in a container here
scripts/switch_database.sh external   # to one that runs somewhere else: it asks for the URL
```

- **It asks once**, after checking everything with the API still up. With few users, the API stops for about 10 seconds (the script says 30, to be safe).
- **If something fails, everything goes back by itself to the old database**, which is only read and never deleted.

[Move to the other database](docs/switch-database.md) has the details, and the steps by hand for whoever does not use Compose. [On Kubernetes](docs/switch-database-kubernetes.md), the chart does the move.

## MCP server

With it, an AI assistant looks up the users and, if you let it, changes them. It is a client of the API like any other: every rule applies to it, and no password goes through the model.

1. Log in to the API and create a [personal token](docs/api-reference.md#personal-tokens). The `read` scope is enough to look up users.
2. Put this in the `.mcp.json` of your project, for Claude Code, or in `claude_desktop_config.json`, for Claude Desktop:

   ```json
   {
     "mcpServers": {
       "dummy-user-manager": {
         "command": "docker",
         "args": [
           "run", "-i", "--rm", "--add-host", "host.docker.internal:host-gateway",
           "-e", "DUM_API_URL", "-e", "DUM_API_ALLOW_PRIVATE_HTTP", "-e", "DUM_API_TOKEN",
           "ghcr.io/nielsencampos/dummy-user-manager-mcp:4.0.1"
         ],
         "env": {
           "DUM_API_URL": "http://host.docker.internal:8000",
           "DUM_API_ALLOW_PRIVATE_HTTP": "true",
           "DUM_API_TOKEN": "dum_pat_..."
         }
       }
     }
   }
   ```

3. Ask: "how many users are blocked?"

- **With an admin's `read:write` token**, it also creates, edits, inactivates and reactivates users, and changes roles. Before changing who can get in, it asks you, and the model cannot answer in your place.
- **Never commit that file:** whoever has the token can use the API as you.

[MCP server](docs/mcp-server.md) has every tool, how to run it without Docker or as a service for several people, and the [security notes](docs/mcp-server.md#security-notes).

## Security

No solution is free of bugs. This project does what it can to prevent each one, to find early those that slip through, and to limit the damage. The ones we know about are written in the
[known limits](docs/architecture.md#known-limits). Found another? [Tell us in private](SECURITY.md).

### What is up to you

The API does none of this. Take care of each item before you open it to the internet, at the ingress, the gateway or the proxy in front of it:

- **HTTPS, with HSTS.** The API only speaks plain HTTP: without this, the passwords and the tokens cross the network in the open.
- **A limit of requests per IP**, above all on `/auth/token` and `/auth/refresh`. Without it:
  - somebody can lock accounts in bulk, with wrong passwords on purpose;
  - the account of the last admin who can log in, which is never blocked, can be attacked by guessing. Watch the log for `Last usable admin not blocked`;
  - thousands of requests at once can fill the memory, even with no login.
- **A time limit for slow clients.** The Python API waits forever for a request that never ends. A proxy such as nginx gives up after 60 seconds.
- **A new password before you unblock somebody**, after an attack. The block stops the login, not the guessing: whoever gets a blocked user's password right is told that the user is blocked.
- **Backups of the database**, if the data matters.
- **Never run `seed` on a public server:** the passwords of the 26 users are in the code.

### What the project already does

- **Passwords:** stored only as a bcrypt hash. Each new one is compared with those that have leaked, sending only 5 characters of a hash. None of this goes to the log.
- **Login:** an unknown email and a wrong password get the same answer, so nobody finds out there who has an account.
- **Tokens and invites:** only the hash is in the database. The user is read again on every request, so blocking or inactivating somebody cuts their access at once.
- **Answers:** all of them carry `X-Content-Type-Options`, `X-Frame-Options` and `Referrer-Policy`. The JSON ones add `Content-Security-Policy`, and it allows nothing, and those under `/auth` and `/users`, `no-store`. A body over 16 KiB is refused, and so are headers over about 16 KiB.
- **Database:** every value goes as a parameter, never in the text of the SQL. `DATABASE_URL` is never in the log nor in an error.
- **Containers:** our images run without root. On Kubernetes every pod, the databases included, follows the `restricted` profile: no extra privileges, and a read-only disk.
- **Network on Kubernetes:** nothing but the API reaches the database, and the database reaches nothing. The API only goes out to DNS, its database and the internet's HTTPS. To leave only `api.pwnedpasswords.com`, see
  [how to tighten it](docs/infrastructure.md#tighten-what-the-api-can-reach).
- **Versions:** images pinned by digest and actions by commit. Nothing changes by itself.

## Infrastructure

- **A throwaway cluster on your machine**, with kind and Terraform, to test the chart.
- **A check of the network rules**, which installs the 8 combinations, tries what should fail, then deletes the rules and watches it work.
- **The settings of this repository on GitHub**, in Terraform too.

[Infrastructure](docs/infrastructure.md) shows how to use each one. For the cloud, there is a guide to [EKS and RDS](docs/eks-rds.md).

## Using it as a template

Click **Use this template**, at the top of the page on GitHub, and you get a repository with all the files and none of the history. Some of them still name this project and who looks after it:
[the list of what to change](docs/template.md) takes you through each one. And feel free to remove what you do not use.

## Documentation

Read it all here or [on the site](https://nielsencampos.github.io/dummy-user-manager/), which has a search.

**To use it**

- [API reference](docs/api-reference.md): every route, with examples, the rules and the errors
- [Upgrading](docs/upgrading.md): from 3.x, from 2.x, and how to go back
- [Move to the other database](docs/switch-database.md), and [on Kubernetes](docs/switch-database-kubernetes.md)
- [MCP server](docs/mcp-server.md): the tools, the settings and the service
- [EKS and RDS](docs/eks-rds.md): the chart on AWS, with a managed database
- [Infrastructure](docs/infrastructure.md): the test cluster, the network rules and GitHub in Terraform
- [Using it as a template](docs/template.md): what to change in your copy

**To understand it**

- [Architecture](docs/architecture.md): how it all fits together, with diagrams, and the known limits
- [Decisions](docs/adr/README.md): why it is like this, and what each choice cost
- [Data model](docs/data-model.md): every table and column of the database
- [Map of the project](docs/tree.md): what each file is for. New to the code? [Follow a login](docs/tree.md#follow-a-login)
- [Quality](docs/quality.md): the tests, the QA and how to run each check
- [The contract](docs/contract.md): what both APIs must answer

**Why so much?**

<a href="docs/xok.md"><img src="assets/xok.svg" alt="XOK badge: lightning strikes a yellow rubber duck, who keeps his tie on, inside a seal that says eXtreme OverKill engineering" width="150"></a>

[XGH, CI/CD and XOK](docs/xok.md): XGH, *eXtreme Go Horse*, is a Brazilian joke about coding in a hurry and with no care. XOK, *eXtreme OverKill engineering*, is our answer: doing too much, on purpose. The page has the manifesto, the stories and the part that
is for everybody: **what is enough for most projects**. Take the patterns, skip the excess.

## Support and license

The project is free, under the [MIT](LICENSE) license. If it helped you, you can [sponsor it on GitHub](https://github.com/sponsors/nielsencampos). Built with [Claude Code](https://claude.com/claude-code).

## Think we overdid it? It can get worse.

This project already has two APIs, two databases and a duck in a tie. If you know how to make it even more **OverKill**, open an [issue](../../issues) or send a pull request: the next version may carry your name.

And it does not have to be anything grand. Fixing a comma, pointing at a confusing sentence or asking a question is contributing too. For a big idea, start with an issue, and we talk before you
spend your weekend on it. [CONTRIBUTING](CONTRIBUTING.md) shows the way.

*Just no deploys on a Friday night.* 🦆
