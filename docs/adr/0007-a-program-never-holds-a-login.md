# 7. A program never holds a login

**English** · [Português (Brasil)](0007-a-program-never-holds-a-login.pt-BR.md) · [Español (Latinoamérica)](0007-a-program-never-holds-a-login.es-419.md)

**Accepted**, for 4.0.0 · [All decisions](README.md)

## The situation

A program that uses the API, such as the MCP server, needs a credential that works with nobody there. Up to 3.x it had the email and the password of an admin in a configuration file. Whoever read that file became
the admin, and could change the password.

There is a second half. A program may create a user, and that user needs a first password. If the program sees it, it can log in as them. With an AI model, it would also be in a conversation.

## The options

For the credential: go on with the password, have a separate kind of account for programs, or let each person create **personal tokens**, as on GitHub.

For the first password: the program makes one up, the API sends an **email** with a link, the API returns an **invite** to the program, or an admin fetches the invite **outside** the program.

## The decision

Personal tokens, which a person creates after logging in. Each has a name, an expiration date and a scope: only reading, or reading and writing. It can do what its owner can, except for anything that touches a credential: no
creating tokens, no setting a password, no reading an invite.

A user created without a password is *pending*. The answer says only that. An admin who logged in asks for the invite, which is shown once, works once and lasts 24 hours.

## What it costs, and what it gives

- **You end a leaked token by revoking it.** It cannot leave another door open behind it.
- **Each request looks the token up in the database**, so that a revocation holds at once. Its last use is written at most every 5 minutes, so that reading does not turn into writing.
- **A new route is closed to these tokens** until somebody opens it in writing.
- **There is a step by hand:** the admin has to log in, get the invite and pass it on safely, which is up to them.
- **No email also means no "I forgot my password".** An admin has to set another. Email would bring a server, one more secret and one more way out of the network.
- **A token with writing powers is still powerful.** It can inactivate people. Give it a short life.
