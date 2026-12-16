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

Smaller ones, such as why uv or why two health checks, are in the README's [Design Decisions](../../README.md#design-decisions).

A decision can change. Then the old page stays, says which one replaced it, and the new one gets the next number.
