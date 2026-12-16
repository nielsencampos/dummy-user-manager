# 2. One SQL for two databases, and no ORM

**English** · [Português (Brasil)](0002-one-sql-for-two-databases.pt-BR.md) · [Español (Latinoamérica)](0002-one-sql-for-two-databases.es-419.md)

**Accepted**, without an ORM since 1.0, for two databases in 4.0.0 · [All decisions](README.md)

## The situation

The API has four tables and simple queries, and it has to behave the same on PostgreSQL and on MySQL. An ORM (a library that turns objects into rows, and writes the
SQL for you) is the usual answer to both.

## The options

- **An ORM**, such as SQLAlchemy's. Less SQL to write, and it knows both dialects. But the hard part here is the locks and what each database does while it waits, which an
  ORM does not solve and does hide.
- **One set of queries for each database.** Each one at its best, and every fix made twice.
- **One set of queries, written in what both understand**, with the rest behind an interface.

## The decision

The third one. The repositories have plain SQL with parameters. What cannot be shared is in the *engines*: connecting, the clause that locks a row, the search that ignores case, and
what each error number means. Both APIs do it in the same way.

To fit in both, the SQL gives up some comforts. There is no `RETURNING`, for example: the application makes the ID and reads the row back in the same transaction.

## What it costs, and what it gives

- **You can read what runs.** A slow query is the one in the file, not one that a library put together.
- **A new rule is written once**, and the tests run it on both databases.
- **Nothing stops you from writing SQL that only one understands**, except the tests.
- **The best of each database stays unused.** That is the price of being able to change.
- **SQLAlchemy is installed anyway**, because the migrations need it, and it lends its connection pool to MySQL. No query goes through it.
- With one database, all of this would be simpler. That is our advice for most projects.
