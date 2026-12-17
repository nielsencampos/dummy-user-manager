# 11. Changing databases stops the API

**English** · [Português (Brasil)](0011-changing-databases-stops-the-api.pt-BR.md) · [Español (Latinoamérica)](0011-changing-databases-stops-the-api.es-419.md)

**Accepted**, for 4.0.0 · [All decisions](README.md)

## The situation

Whoever can choose a database may also want to change it later, from PostgreSQL to MySQL or back, with the users, the sessions and the tokens.

## The options

- **Write to both for a while**, and then turn the old one off. Nobody notices the change. It is also the hardest path: every write may work in one and fail in the other, and somebody has to find and fix the differences.
- **A replication tool** that follows the changes of one and repeats them in the other. Right for a large base, and one more system to learn and to run for one night.
- **Stop, copy, start.**

## The decision

Stop. `migrate-db` reads the old database as it was at one instant, writes everything in one transaction, reads it back and compares each row, and only then commits. It writes to an empty database only: rows are never merged. The old one is only
read, and stays there.

Around it, a script does the whole move with Compose, and the chart does it in a cluster, refusing each step taken too early.

## What it costs, and what it gives

- **There is never a doubt about which one is right**, and going back is easy until somebody writes to the new one.
- **The API is offline:** about a minute in a cluster with few users. The copy of 100,000 users took less than 40 seconds on one machine.
- **The time grows with the data.** For millions of users, or for those who cannot stop, this is the wrong tool.
- **The new tables have to be known by the copy.** A test fails when a migration adds a column that it does not copy.
