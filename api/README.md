# The contract

This folder is not an API. It is the contract that both APIs of this project follow, the Python one and the Go one:
the same requests get the same answers from either, on PostgreSQL and on MySQL.

| What | Says |
|---|---|
| [openapi.yaml](openapi.yaml) | Routes, bodies, statuses and descriptions |
| [cases/](cases/) | The exact answer to more than 1,400 requests |
| [cases/setup.json](cases/setup.json) | The users, tokens and settings that every case starts from |

[docs/contract.md](../docs/contract.md) has the rest: how to run the cases, and what they cannot show, such as the order of the
checks and what is stored.

Two things here are written by hand: `cases/setup.json` and the request of each case. Commands write the rest, the schema
and the answers, from the Python API, which defines the contract; CI fails when they differ. [CLAUDE.md](../CLAUDE.md#the-contract) has the steps of a change.

The routes themselves are somewhere else:

- Python: [src/dummy_user_manager/api/routes/](../src/dummy_user_manager/api/routes/)
- Go: [go/internal/api/routes.go](../go/internal/api/routes.go)
