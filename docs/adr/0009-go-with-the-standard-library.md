# 9. Go with the standard library

**English** · [Português (Brasil)](0009-go-with-the-standard-library.pt-BR.md) · [Español (Latinoamérica)](0009-go-with-the-standard-library.es-419.md)

**Accepted**, for 4.0.0 · [All decisions](README.md)

## The situation

The second API had to be natural for whoever writes Go, and equal to the first down to the messages. The two wishes pull in different directions.

## The options

- **A framework** (Gin, Echo, Fiber) with a validation library. Quick to start. But their messages, and the order of the errors, are theirs, and the contract asks for Pydantic's.
- **The standard library**, with a package only for what it does not have.

## The decision

`net/http` for the routes, `database/sql` for both databases, `log/slog` for the log. From outside come the two database drivers, the JWT, and the packages that the Go team makes for bcrypt and for international domain names.

We wrote what the contract demands and no library gives: a JSON reader that counts the position of an error as Python does, the validation with the same texts, and the rules for emails. Each was compared with the Python version on random input.

## What it costs, and what it gives

- **An image of 18 MB**, with the program, the certificates and nothing else. At rest, it uses a few megabytes of memory, where the Python one uses about a hundred.
- **Few dependencies** to update and to trust.
- **A JSON reader of our own is something nobody should want.** It exists only because the contract includes the position of a comma. Without that demand, `encoding/json` is the right answer.
- **What a framework gives for free is ours to keep**: the redirect of a trailing slash, the 405, the limits of size and time.
- **The table of routes is safe by default.** A line that says nothing needs a login and refuses personal tokens, which was easy to do in a table of our own.
