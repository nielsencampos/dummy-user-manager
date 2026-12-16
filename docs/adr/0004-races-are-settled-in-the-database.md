# 4. Races are settled in the database

**English** · [Português (Brasil)](0004-races-are-settled-in-the-database.pt-BR.md) · [Español (Latinoamérica)](0004-races-are-settled-in-the-database.es-419.md)

**Accepted**, in 3.0.0 for some races, for all of them in 4.0.0 · [All decisions](README.md)

## The situation

A race is when the result depends on which of two requests arrives first. Two admins remove each other at the same second, each one sees that the other is still there, and
the system is left with nobody. With several copies of the API, a lock in the memory of one does not help.

Up to 2.x this did not come up: the database was DuckDB, a single file that takes one writer at a time, so only one copy of the API could run.

## The options

- **The strictest isolation level** (`SERIALIZABLE`). The database refuses whatever could not have happened one at a time. The rules get simpler, any transaction may fail, and the two
  databases do it in very different ways.
- **A version number in each row**, checked when writing. Good when the conflict is about one row. "There must be one admin left" is about many.
- **A lock service outside**, such as Redis. One more thing to run, and one more thing that stops.
- **Locks on the rows**, in the database that is there anyway.

## The decision

Row locks, with three rules: always in the same order (first the admins who can log in, then the user), never with slow work inside, and always in a function that can run again if the
database ends it because of a deadlock. For one email per user, a unique index.

Each lock has a test that fails without it, on both databases. When both APIs run at the same time, each one waits for the locks of the other, and that has a test too.

## What it costs, and what it gives

- **It holds for any number of copies**, and for both APIs at once.
- **The code reads a user twice**: before the slow work, and again under the lock.
- **The order is a convention.** Nothing in the language stops somebody from locking backwards. The deadlock that follows is retried, not prevented.
- **A race test is hard to write well.** On MySQL, some passed without our lock, because the database had locks of its own. You have to remove the lock and see the test fail.
