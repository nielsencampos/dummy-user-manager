# 3. One owner for the schema

**English** · [Português (Brasil)](0003-one-owner-for-the-schema.pt-BR.md) · [Español (Latinoamérica)](0003-one-owner-for-the-schema.es-419.md)

**Accepted**, as a separate step since 3.0.0, for both APIs in 4.0.0 · [All decisions](README.md)

## The situation

Two APIs use the same tables, and several copies of them start at the same time. Somebody has to create the tables, and change them in the next version.

## The options

- **The API does it when it starts.** Simple, and it was like that up to 2.x. With several copies, all of them try at once, and the API needs permission to change tables forever.
- **Each API has its own migrations.** Then there are two descriptions of one thing, and one day they differ.
- **One tool, in a step of its own**, before any API.

## The decision

Alembic, in Python, is the only one that touches the tables, with either API. It runs as `migrate`: an init container in Kubernetes, a service that runs once in Compose. A lock in the
database makes simultaneous runs take turns.

A migration only adds. What it makes useless is removed in a later version, because during a deployment the old pods are still working on the new tables.

## What it costs, and what it gives

- **The API never changes a table.** In the chart and in Compose it still uses the same database user as `migrate`, which could: separating the two was left out.
- **Whoever installs the Go API also downloads the Python image**, about 480 MB, for a step of a few seconds.
- **The Go code has to know which version of the tables it expects.** A test compares that number with the migrations.
- **Going back is work.** The old version does not know the new migrations, so the tables have to go back first.
- **Each revision is written twice**, since MySQL cannot undo a change of a table and PostgreSQL can.
