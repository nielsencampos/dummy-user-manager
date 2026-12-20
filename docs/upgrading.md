# Upgrading

**English** · [Português (Brasil)](upgrading.pt-BR.md) · [Español (Latinoamérica)](upgrading.es-419.md)

How to bring an old installation to 4.0.1, with its data, and how to go back. Back up the database first, as before any upgrade.

- [From 4.0.0](#from-400): the same command, and nothing to undo to go back
- [From 3.x, with Docker](#from-3x-with-docker) · [From 3.x, with Helm](#from-3x-with-helm): one command, and nothing changes in your settings
- [From 2.x](#from-2x) · [From the raw manifests (`k8s/`)](#from-the-raw-manifests-k8s): a few more steps

## From 4.0.0

Nothing changes in your settings, your values or the schema: there is no migration. With Docker, the same command as
[from 3.x](#from-3x-with-docker), and the API is down for about 10 seconds. With Helm, the API's pods are replaced one at a time and
nobody notices:

```bash
helm upgrade dummy-user-manager oci://ghcr.io/nielsencampos/charts/dummy-user-manager \
  --version 4.0.1 --namespace dummy-user-manager --reset-then-reuse-values --wait
```

- **Some users may have to log in again, once.** 4.0.0 marked a refresh token that a logout, a new password, an inactivation
  or a refused refresh ended in the same way as one that a refresh exchanged, and nothing tells them apart. So when an old device
  sends one of those, to a refresh or to a logout, 4.0.1 takes it for a stolen copy and deletes every refresh token of that user.
  It happens once per user, since nothing is left to repeat it, and only while such rows exist: a new password, or their
  expiration and the next login, deletes them. During a rolling update the pods of 4.0.0 still mark some.
- **A client that sends wrong current passwords can now block the account.** A wrong current password on a change of
  password counts toward the lockout, with the wrong passwords at login.
- **Going back to 4.0.0:** there is nothing to undo in the database. With Docker, `git checkout v4.0.0` and the same
  command; with Helm, `helm rollback` to the revision with 4.0.0. A number of 1,000,000 or more in `config`, given with `-f`,
  stops the API of the 4.0.0 chart: write it in quotes.

## From 3.x, with Docker

Nothing changes in `.env`: with none of the new variables, it is still the Python API on PostgreSQL, with the same
volume. Get the new code and run the same command:

```bash
git pull
docker compose --env-file .env -f docker/docker-compose.yml up --build
```

The users, the passwords and the sessions go on as they were. The API is down for about 10 seconds. After that you can
choose the Go API or MySQL, as in [Choose your combination](../README.md#choose-your-combination).

- **Check `BREACHED_PASSWORD_CHECK` and `LOG_LEVEL` in your `.env`.** Compose ignored both in 3.x, and now it obeys. If yours says `off` or `warn`, the check of leaked passwords
  turns off, or only warns: make sure that this is what you want. Without the line, it stays on.
- **If `migrate` stops** because a table is in use, end the transaction that somebody left open on the database and run
  the command again. Nothing was changed.
- **What is new for whoever calls the API:** a body over 16 KiB is refused with a 413, and headers over about 16 KiB
  with a 400. The log no longer has a line for each request. A wrong current password on a change of password counts toward the lockout.
- **The MCP server** no longer logs in with an email and a password: create a [personal token](api-reference.md#personal-tokens) and
  set `DUM_API_TOKEN` in the host's configuration.
- **Some users may have to log in again, once:** 3.x marked the refresh tokens that it ended, as
  [4.0.0 did](#from-400).
- **Going back to 3.x:** if you moved to MySQL, move back to PostgreSQL first. The old version does not know the new tables, so
  undo them while the new code is still there. This deletes the personal tokens and the invites. A user without a password keeps one that nobody
  knows, until an admin sets another:

  ```bash
  docker compose --env-file .env -f docker/docker-compose.yml stop api
  docker compose --env-file .env -f docker/docker-compose.yml run --rm migrate \
    python -c "from dummy_user_manager.db import downgrade; downgrade(revision='0001')"
  git checkout v3.0.0
  docker compose --env-file .env -f docker/docker-compose.yml up --build
  ```

## From 3.x, with Helm

Your values stay as they are: with none of the new ones, it is still the Python API on PostgreSQL. Needs Helm
3.14 or later:

```bash
helm upgrade dummy-user-manager oci://ghcr.io/nielsencampos/charts/dummy-user-manager \
  --version 4.0.1 --namespace dummy-user-manager --reset-then-reuse-values --wait
```

The users, the passwords, the sessions, the generated Secrets and the PostgreSQL volume go on as they were. After
that you can choose the Go API, MySQL or the MCP server, as in
[The choices on Kubernetes](../README.md#the-choices-on-kubernetes).

- **How long:** about 35 seconds in a test cluster. With PostgreSQL in the cluster, its pod restarts once, and for
  about 7 of them nobody can log in nor be looked up. Besides that, the pods of 3.x refuse a few requests as they leave. Later
  upgrades do neither: the database restarts only for a new image of its own.
- **Not with `--reuse-values`:** it leaves out the values that 3.x did not have, and the chart says so and stops.
- **If a pod stays in `Init:Error`**, a table is probably in use: end the transaction that somebody left open on the
  database, and the pod tries again by itself. The log of its `migrate` container has the reason, and the old pods
  go on answering.
- **Until every pod is new**, create no user without a password: a pod of 3.x does not know what that is.
- **What is new for whoever calls the API, and for the MCP server**, is the same as
  [with Docker](#from-3x-with-docker).
- **Going back to 3.x** takes a step before `helm rollback`, which alone never finishes: the old version does not know the new
  tables, its pods stay in `Init:Error`, and the new ones go on answering. (Already ran it? The steps below still work, on a pod that is `Running`.) If you moved to MySQL, move back first, and if
  you chose Go, go back to Python. Then undo the tables, which deletes the personal tokens and the invites, and roll
  back at once. The API is down for about 20 seconds:

  ```bash
  kubectl -n dummy-user-manager exec deploy/dummy-user-manager -c api -- /app/.venv/bin/python \
    -c "from dummy_user_manager.db import downgrade; downgrade(revision='0001')"
  helm history dummy-user-manager --namespace dummy-user-manager    # the last revision with 3.x
  helm rollback dummy-user-manager <revision> --namespace dummy-user-manager --wait
  ```

## From 2.x

3.0.0 replaces DuckDB with PostgreSQL. Nothing moves by itself:

1. **Configuration:** `DB_PATH` is gone; set `DATABASE_URL`
   (`postgresql://user:password@host:5432/database`). On Kubernetes, the Helm chart builds it
   (in-cluster database) or reads it from a Secret (external database): see
   [Run on Kubernetes](../README.md#run-on-kubernetes).
2. **Schema:** the API no longer creates tables on startup. Run `uv run --env-file .env migrate` (Alembic) before
   starting it, and after every upgrade; compose and the Kubernetes init container do it for you.
3. **Data:** copy the users and refresh tokens of your DuckDB file, once, into the migrated
   database. Ids, password hashes and sessions are kept, and running it again copies nothing twice:

   ```bash
   uv run --env-file .env --extra duckdb migrate-from-duckdb data/users.duckdb
   ```

   On Kubernetes, 2.0.0 kept the DuckDB file in the node's `hostPath` directory
   (`<LOCAL_PATH>/data`): copy it from there, or with `kubectl cp` from the old pod, before you
   delete the old deployment. Then run the command from your machine, with a port-forward to
   PostgreSQL.
4. **Network:** 2.0.0 had no NetworkPolicy; the chart adds one to the API and one to PostgreSQL. Only
   port 8000 of the API accepts traffic, and it can reach only the database, DNS and public HTTPS
   (the breached password check).
5. **Image tags:** CI no longer publishes `latest`; pin a version (`:4.0.1`).
6. **Kubernetes:** the `k8s/` manifests became a Helm chart; see
   [From the raw manifests](#from-the-raw-manifests-k8s).

## From the raw manifests (`k8s/`)

`helm install` does not adopt objects that `kubectl apply` created, and the label selectors
changed (to the standard `app.kubernetes.io/*` labels), so the old objects go first. The data and
the secrets stay: the chart's StatefulSet, with the release named `dummy-user-manager`, claims the
same `data-dummy-user-manager-postgres-0` volume.

```bash
# Everything but the Secrets and the PostgreSQL volume (a StatefulSet leaves its claims behind)
kubectl -n dummy-user-manager delete --ignore-not-found deployment/dummy-user-manager \
  statefulset/dummy-user-manager-postgres service/dummy-user-manager \
  service/dummy-user-manager-postgres configmap/dummy-user-manager-config \
  networkpolicy/dummy-user-manager networkpolicy/dummy-user-manager-postgres

# The same release name, and the old Secrets: same password, same JWT key (nobody is signed out).
# The chart builds DATABASE_URL itself; the old Secret's one is overridden.
helm install dummy-user-manager charts/dummy-user-manager --namespace dummy-user-manager \
  --set image.repository=ghcr.io/nielsencampos/dummy-user-manager \
  --set postgresql.auth.existingSecret=dummy-user-manager-postgres \
  --set postgresql.auth.existingSecretKey=POSTGRES_PASSWORD \
  --set auth.existingSecret=dummy-user-manager-secrets
```

The API is down between the delete and the rollout. The namespace keeps its labels; add the Pod
Security ones if they are missing (see [Run on Kubernetes](../README.md#run-on-kubernetes)).

Coming straight from 2.0.0, there is no PostgreSQL Secret yet: leave the two `postgresql.auth` lines
out, and the chart generates the password. Copy the DuckDB file out first, as in
[From 2.x](#from-2x).
