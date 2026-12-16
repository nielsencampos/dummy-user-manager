# Move to the other database

**English** · [Português (Brasil)](switch-database.pt-BR.md) · [Español (Latinoamérica)](switch-database.es-419.md)

`migrate-db` copies all the data from PostgreSQL to MySQL, or from MySQL to PostgreSQL: users, refresh
tokens, personal tokens and invites, with the same IDs, password hashes, states and times. Nobody
has to log in again or ask for a new token, as long as `JWT_SECRET_KEY` stays the same.

On Kubernetes, the chart does it: [these are the steps](switch-database-kubernetes.md).

## With Docker Compose

With the API running, one script does the whole move:

```bash
scripts/switch_database.sh local      # to the other database, in a container here
scripts/switch_database.sh external   # to one that runs somewhere else: it asks for the URL
```

- **What it does:** it starts the new database, creates its tables and makes every check with the API still up.
  Then it says how long the API will be down and asks once. If you say yes, it stops the API, copies the data,
  compares every row, points `.env` to the new database and starts the API on it.
- **If anything fails**, or you press Ctrl-C, `.env` goes back to what it was, and the API starts on the old database.
  The one exception: if somebody already wrote to the new database, it stays there, because going back would
  lose that.
- **The old database is only read and never deleted.** The script stops its container at the end and says where
  its data is.
- **The URL** is typed and not shown, or comes from a file with `--url-file`. It is never an argument: other users
  of the machine could see it. If the new server's certificate is to be checked, set the CA in `.env` first, as in
  [An external database, with Docker](../README.md#an-external-database-with-docker).
- **Moving back later:** the old database still has the old data, and rows are never merged, so the script refuses it and
  shows the command that deletes it.
- **How long it takes:** with few users, about 10 seconds without the API. The copy itself took 22 to 40 seconds with
  100,000 users and 360,000 tokens and invites.

## By hand

1. Stop the API, every replica of it. What it writes after the copy starts is left behind.
2. In `.env`, rename the `DATABASE_URL` line to `SOURCE_DATABASE_URL` and write a new `DATABASE_URL` for the
   new, empty database. If the old line was never changed, it uses `POSTGRES_PASSWORD`: keep that one too.
3. Create the schema, check and copy:

   ```bash
   uv run --env-file .env migrate              # the schema, on the new database
   uv run --env-file .env migrate-db --check   # every check, and nothing written
   uv run --env-file .env migrate-db           # the copy
   ```

4. Start the API, see that it works, and remove `SOURCE_DATABASE_URL` from `.env`: it still has the old
   database's password.

- **All or nothing:** the copy is one transaction, and before it commits every row is read back and
  compared. The old database is only read, so going back is a matter of the old URL, without what was
  written to the new one since.
- **Running it again:** if the new database already has exactly the same rows, there is nothing to do and the
  exit code is 0. If it has anything else, the copy is refused: rows are never merged. One login on the
  new database is enough for that, since it stores a token.
- **Started the API too early?** With the `ADMIN_*` variables set, it creates an admin, and the new database is
  no longer empty. Drop it, create it again and go back to step 3.
- **Same version:** both databases need the schema of the version you are running. If the old one is
  behind, run `migrate` on it first.
- **What does not fit:** PostgreSQL has no limit for a text and MySQL does. A value that is too long is
  refused before anything is written, and the error has the column and the ID of the row, never the value. Nothing
  that the API accepts is too long.
- **Exit codes**, with `--check` too: 0 when the rows were copied, could be, or were already there; 1 when the
  copy was refused or failed; 2 for an option that does not exist.
- **Two databases of the same kind:** use `pg_dump` or `mysqldump`.
