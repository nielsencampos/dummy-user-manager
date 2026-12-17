# Decisions

**English** · [Português (Brasil)](README.pt-BR.md) · [Español (Latinoamérica)](README.es-419.md)

An ADR (architecture decision record) is a short note about one decision: what the situation was, which options there were, which one
was chosen, and what it costs. The code shows *what* was done. These pages keep the *why*, which is the first thing to be forgotten.

Here are only the decisions that somebody could reasonably have made in another way. Each one tells its bad side too.

| | Decision | In one sentence |
|---|---|---|
| 1 | [Two APIs, one recorded contract](0001-two-apis-one-recorded-contract.md) | The exact answers of one API are the test of the other |
| 2 | [One SQL for two databases, and no ORM](0002-one-sql-for-two-databases.md) | The queries are written once; what differs is behind a small interface |
| 3 | [One owner for the schema](0003-one-owner-for-the-schema.md) | Only `migrate` touches the tables, before the API starts |
| 4 | [Races are settled in the database](0004-races-are-settled-in-the-database.md) | Row locks, in a fixed order, in transactions that may run again |
| 5 | [The last admin is never blocked](0005-the-last-admin-is-never-blocked.md) | Better to let somebody guess, slowly, than to let them close the system |
| 6 | [Short access tokens, stored refresh tokens](0006-short-access-tokens-and-stored-refresh-tokens.md) | A session that can be ended, and a copy that gives itself away |
| 7 | [A program never holds a login](0007-a-program-never-holds-a-login.md) | A personal token cannot create another, set a password or read an invite |
| 8 | [The MCP server is a client of the API](0008-mcp-server-is-a-client.md) | It has no way around the rules, and it asks a person first |
| 9 | [Go with the standard library](0009-go-with-the-standard-library.md) | No framework, and the price of matching another language's details |
| 10 | [The breach check fails open](0010-the-breach-check-fails-open.md) | An outage somewhere else does not stop the admins here |
| 11 | [Changing databases stops the API](0011-changing-databases-stops-the-api.md) | A minute offline, instead of two databases that may disagree |
| 12 | [One database pod, and policies that are tested](0012-one-database-pod-and-tested-policies.md) | The chart does little for the database, and proves what it says about the network |
| 13 | [Nobody bypasses the main branch](0013-nobody-bypasses-the-main-branch.md) | The owner waits for the CI too |
| 14 | [A site that reads the texts where they are](0014-a-site-that-reads-the-texts-where-they-are.md) | One text, shown on GitHub and on the site, with no copy |

Smaller ones, such as why uv or why two health checks, are [at the end](#the-small-questions).

A decision can change. Then the old page stays, says which one replaced it, and the new one gets the next number.

## The small questions

These need no page of their own, and they hold for both APIs and both databases.

**Why a connection pool, in autocommit?**
Opening a connection costs a round trip and work on the database's server, so each copy of the API keeps a pool with 10 connections at most, and the repositories borrow one for each statement or transaction. In autocommit, a statement outside a transaction is saved at once: a failed login still counts after the request ends with a 401. What must be all or nothing opens a transaction, in plain sight.

**Why does `unblock` do the same as `reactivate`?**
Both leave the user active, not blocked and with the count of failed logins at zero. The difference is what they are for: `reactivate` is for users that an admin inactivated, and `unblock` for those who got the password wrong too many times. Since the result is the same, `unblock` calls `reactivate`.

**Why is there no route to block a user?**
Blocking is not something that an admin does. It happens by itself, after `MAX_LOGIN_ATTEMPTS` wrong passwords in a row. To take somebody's access away, an admin inactivates them.

**Why is there no public sign-up?**
This API is run by admins, so only they create users. The first admin comes from `uv run create-admin` or from the `ADMIN_*` variables, never from a password in the code.

**Why two health checks?**
`/health` only says that the process is up, and Kubernetes restarts a pod that fails it: a restart does not fix a database that is down. `/health/ready` queries the database, and a pod that fails it just gets no traffic until it passes again.

**Why uv?**
It installs the dependencies from `uv.lock`, so everybody gets the same versions, creates the virtual environment and runs the commands: one fast tool instead of three or four.

**Why loguru, and what does Go use?**
In Python, loguru writes to the screen and to a file that rotates, with one call for each, where the standard `logging` asks for more. Go already has `log/slog` in its standard library, and writes only to the screen, where containers expect a log.

**Why PyMySQL, and not Oracle's driver?**
PyMySQL is the most used one, its license is MIT as ours, and it accepts a connection that we open. That is how the API notices in about 10 seconds that a server is gone, with no limit on a slow query. Oracle's driver and `mysqlclient` are GPL.

**Why does the Python image have 480 MB?**
It has Python, uv, and the packages twice, since giving the files to another user stores a second copy. It could be smaller. We left it as it is, because its recipe is simple to read, and it also runs the migrations and the other commands for both APIs. Whoever wants a small image already has one, in Go, with 18 MB.
