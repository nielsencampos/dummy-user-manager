# 5. The last admin is never blocked

**English** · [Português (Brasil)](0005-the-last-admin-is-never-blocked.pt-BR.md) · [Español (Latinoamérica)](0005-the-last-admin-is-never-blocked.es-419.md)

**Accepted**, for 4.0.0 · [All decisions](README.md)

## The situation

Five wrong passwords in a row block an account, until an admin unblocks it. But what if it is the only admin? Anybody who knew their email could close the system in a few seconds, with no password at all.

## The options

| | Never block the last admin | Block for a few minutes |
|---|---|---|
| The rule | A failed login counts, and never blocks the last admin who can log in | Every block ends by itself |
| Does it close the hole? | Yes: one admin can always get in | Partly: five wrong passwords every few minutes keep them out |
| The cost | No new column or setting | A date, a setting, and "blocked" gets a new meaning in both APIs |
| The weak side | That account can be attacked by guessing, without a limit | Every account can, slowly |

## The decision

Never block the last one. "Last" counts only those who can really get in: active, not blocked and with a password. The same rule refuses to delete, inactivate or demote them.

## What it costs, and what it gives

- **There is always a way in.** No restore, no change by hand in the database.
- **Guessing on that account has no limit in the API.** bcrypt makes each try slow, the password rules make it long, and a warning goes to the log. The real limit belongs to the ingress, and whoever installs has to set it.
- **Counting needs a lock on every admin**, so that two under attack are not blocked at the same moment.
- With two or more admins, all but one can still be blocked. The last one unblocks them.
