# 6. Short access tokens, stored refresh tokens

**English** · [Português (Brasil)](0006-short-access-tokens-and-stored-refresh-tokens.pt-BR.md) · [Español (Latinoamérica)](0006-short-access-tokens-and-stored-refresh-tokens.es-419.md)

**Accepted**, since 2.0.0 · [All decisions](README.md)

## The situation

After the login, each request has to prove who sent it. Whatever proves it can be copied, so the question is for how long a copy works, and whether anybody notices.

## The options

- **A session stored in the database, and a cookie.** Simple, and easy to end. It is the best choice for most sites with a browser. Here the clients are also programs, and a cookie brings its own care with requests forged by other sites.
- **One long token that proves itself** (a JWT, which carries a signature). No query to check it, and no way to end it before its time.
- **Two tokens:** a short one that proves itself, and a long one that is stored and works once.

## The decision

Two. The access token is a JWT and lasts 15 minutes. The refresh token is a random text that lasts 7 days, of which we store only a hash. Using it gives a new pair and spends the old one. If a spent one shows up, every
session of that user ends: somebody has a copy, and we cannot tell who.

The API still reads the user on every request, so the JWT saves the search for a session and not the trip to the database. We prefer that a block holds at once.

## What it costs, and what it gives

- **A stolen refresh token gives itself away** the second time it is used.
- **Only an exchange leaves a spent token behind.** A logout, a new password, an inactivation and a refresh by a blocked or inactive user delete theirs, and so does the end of every session after a copy. An old device that comes back is refused, and the sessions opened since then go on.
- **A logout ends the refresh token**, and the access token goes on for up to 15 minutes. A list of refused tokens would fix it, and would be the stored session that we avoided.
- **A logout with a spent token is a copy too**, and ends every session. Otherwise, whoever exchanged the copy first would keep the new token, and the client that logged out would never send the old one again. A client that logs out with the token it has just exchanged pays the same price.
- **A client that loses the answer to a refresh has to log in again.** Trying with the same token looks like a theft.
- **One signing key for every copy of the API.** Whoever has it can be anybody. Changing it ends the access tokens, but the sessions survive, through the refresh tokens.
