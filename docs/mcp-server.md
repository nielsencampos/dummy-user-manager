# MCP server

**English** · [Português (Brasil)](mcp-server.pt-BR.md) · [Español (Latinoamérica)](mcp-server.es-419.md)

An optional [MCP](https://modelcontextprotocol.io) server lets an AI host such as Claude Code or
Claude Desktop look up users through this API and, if you allow it, change them. Usually it runs on
your machine over stdio (it can also be [a service](#run-it-as-a-service)):
the host starts it as a child process, and it calls the REST API over HTTP with a
[personal token](api-reference.md#personal-tokens), like any other client. It never connects to the database, so every
rule (roles, scopes, what a response may contain) is still enforced by the API.

| Tool | API call | Who can use it |
|---|---|---|
| `whoami` | `GET /users/me` | any account |
| `list_users` | `GET /users` (`limit` 1-100, `offset`, `name`, `email`, `is_active`) | admin |
| `get_user` | `GET /users/{user_id}` (`user_id` must be a UUID) | admin |
| `user_counts` | every page of `GET /users`, counted by role and status (up to 10,000 users) | admin |

These four are marked read-only. Every tool returns structured content with the API's user fields
only: never a password, an invite, a hash or a token. With an account whose role is `user`, only
`whoami` works; the other tools answer with the API's "Admin role required." error.

## Changing users

These tools appear only when the token has the `read:write` scope and its owner is an admin:

| Tool | API call | Asks you first |
|---|---|---|
| `create_user` | `POST /users` | no |
| `update_user` | `PUT /users/{user_id}` | only when the email changes |
| `reactivate_user` | `PATCH /users/{user_id}/reactivate` | yes |
| `inactivate_user` | `PATCH /users/{user_id}/inactivate` | yes |
| `change_user_role` | `PUT /users/{user_id}` | yes |

- **Asking first.** Before a change that decides who can get in, the host shows you a question with
  the user's name, email, role and state, and what will happen. Accepting it is your yes, with nothing
  to fill in; if you decline or close it, nothing changes. The model cannot answer for you, and if the
  user changed while the question was open, the tool refuses to go on or asks you again. The host must
  support MCP `elicitation`; if it does not, the tool refuses.
- **No passwords, no invites.** `create_user` makes a [user without a password](api-reference.md#users-without-a-password),
  always with the `user` role, and says that the invite is still to be made: an admin logs in to the
  API and asks for it. No tool sets a password or shows an invite.
- **Reactivating also unblocks** a user who got too many passwords wrong. There is no tool to delete
  a user: inactivate them, or use the API.
- **Nothing is sent twice.** If the API's answer to a change is lost, the tool says that the change may
  have been made, and to look at the user before trying again.
- **The tools are missing?** The server asks the API what the token may do each time the host lists the
  tools. If the API is down at that moment, only the read-only ones appear: start the API and
  reconnect the server in the host.

The `mcp` SDK is an optional extra, so the API image does not ship it. `uv sync` installs it with
the dev tools, and `uv run --extra mcp mcp-server` installs it on demand.

## Configuration

Over stdio, the server reads these variables from the environment the host gives it (not from `.env`):

| Variable | Default | Description |
|----------|---------|-------------|
| `DUM_API_URL` | `http://127.0.0.1:8000` | The API's base URL. Plain `http` only for `localhost`, `127.0.0.1` or `::1`; any other host needs `https` |
| `DUM_API_ALLOW_PRIVATE_HTTP` | `false` | `true` also allows plain `http` to a private network, such as `host.docker.internal`: from a container, the machine outside. Never to a public host |
| `DUM_API_TOKEN` | **required** | A [personal token](api-reference.md#personal-tokens) of the account the server acts as. `read` is enough to look up users; changing them needs `read:write` |

The token cannot be renewed: when it expires or is revoked, the tools answer with an error that says
so, and you create another one and restart the server. Up to 3.x the server signed in with
`DUM_API_EMAIL` and `DUM_API_PASSWORD`; it now refuses to start while either is set, so that no
password stays behind in the host's configuration.

## Add it to Claude

With the API running (`uv run serve`), add the server to the host's MCP configuration: for Claude
Code, the `.mcp.json` file at the root of a project; for Claude Desktop,
`claude_desktop_config.json`. Replace the path with the folder where you cloned the repository:

```json
{
  "mcpServers": {
    "dummy-user-manager": {
      "command": "uv",
      "args": ["run", "--directory", "/path/to/dummy-user-manager", "--extra", "mcp", "mcp-server"],
      "env": {
        "DUM_API_URL": "http://127.0.0.1:8000",
        "DUM_API_TOKEN": "dum_pat_..."
      }
    }
  }
}
```

With Docker, neither `uv` nor the code has to be on the machine. Use the published image
(`ghcr.io/nielsencampos/dummy-user-manager-mcp:4.0.1`), or build it once:

```bash
docker build -f docker/Dockerfile --target mcp -t dummy-user-manager-mcp:local .
```

```json
{
  "mcpServers": {
    "dummy-user-manager": {
      "command": "docker",
      "args": [
        "run", "-i", "--rm", "--add-host", "host.docker.internal:host-gateway",
        "-e", "DUM_API_URL", "-e", "DUM_API_ALLOW_PRIVATE_HTTP", "-e", "DUM_API_TOKEN",
        "dummy-user-manager-mcp:local"
      ],
      "env": {
        "DUM_API_URL": "http://host.docker.internal:8000",
        "DUM_API_ALLOW_PRIVATE_HTTP": "true",
        "DUM_API_TOKEN": "dum_pat_..."
      }
    }
  }
}
```

Inside a container, `127.0.0.1` is the container itself. `host.docker.internal` is your machine, where Compose
publishes the API. Two other cases:

- **The API runs with `uv run serve`, on Linux:** it listens only on `127.0.0.1`, which a container does not reach. Put
  `"--network", "host"` in place of `--add-host` and its value, and `http://127.0.0.1:8000` in `DUM_API_URL`.
- **The API is on another machine:** put its `https` address in `DUM_API_URL`, and leave out `--add-host` and
  `DUM_API_ALLOW_PRIVATE_HTTP`.

## Run it as a service

The same server, with the same tools and questions, can also run next to the API and answer several
people over HTTP. It is off unless you start it. With Docker Compose, set `COMPOSE_PROFILES=mcp` and
`DUM_MCP_STATE_KEY` in `.env` and start the stack again: it is at `http://127.0.0.1:8001/mcp`, on this machine only, with
everything else in the table below already set. On Kubernetes, install
the chart with `mcp.enabled=true`: it is on the Service `dummy-user-manager-mcp`, port 80, path `/mcp`. For people outside, put an ingress with `https` in front
of it, one that keeps the `Host` header, and its name in `mcp.allowedHosts`.

| | stdio (`mcp-server`) | Service (`mcp-server-http`) |
|---|---|---|
| Who starts it | each person's host | whoever installs the API, once |
| What each person needs | Docker, or this repository and `uv` | the service's URL |
| Where the token is | in the server's environment | in each request; the service has none of its own |
| Choose it when | it is only for you, or your host is Claude Desktop | several people use it from Claude Code, or the API is not reachable from their machines |

From source:

```bash
export DUM_MCP_STATE_KEY="$(uv run python -c 'import secrets; print(secrets.token_urlsafe(48))')"
uv run --extra mcp mcp-server-http   # http://127.0.0.1:8001/mcp
```

| Variable | Default | Description |
|----------|---------|-------------|
| `DUM_MCP_STATE_KEY` | **required** | A random secret of at least 32 characters, **the same in every replica**. It seals a question while the service waits for the answer |
| `DUM_API_URL` | `http://127.0.0.1:8000` | The API's base URL, as above |
| `DUM_API_ALLOW_PRIVATE_HTTP` | `false` | `true` also allows plain `http` to a private network: a name with no dot (`api`), `*.svc`, `*.svc.cluster.local`, `*.internal` or a private IP address. Never to a public one. The tokens then cross that network unencrypted |
| `DUM_MCP_HOST` | `127.0.0.1` | The address to listen on; `0.0.0.0` opens it to the network |
| `DUM_MCP_PORT` | `8001` | The port to listen on |
| `DUM_MCP_ALLOWED_HOSTS` | empty | The service's public names, separated by commas, such as `mcp.example.com`. Any other `Host` or `Origin`, except this machine's, is refused |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO` or `WARNING` |

It refuses to start with `DUM_API_TOKEN` set: everyone who connects would have that token's powers.

**Claude Code** connects with this `.mcp.json` (on the same machine, the URL is
`http://127.0.0.1:8001/mcp`). It takes the token from the environment, so
the file has no secret:

```json
{
  "mcpServers": {
    "dummy-user-manager": {
      "type": "http",
      "url": "https://mcp.example.com/mcp",
      "headers": { "Authorization": "Bearer ${DUM_API_TOKEN}" }
    }
  }
}
```

**Claude Desktop** connects to remote servers from Anthropic's cloud, not from your machine, so the
service would have to be on the public internet. Use stdio there, with the API's `https` address in
`DUM_API_URL`.

- **Each caller is on their own.** The service passes each request's token on to the API and keeps
  nothing between requests. A request with no personal token gets a 401 before it reaches the API;
  whether the token is valid, and what it may do, is up to the API.
- **The confirmation needs a recent host.** It works with the MCP protocol 2026-07-28, which Claude Code
  uses, with any number of replicas and no sticky sessions. With an older protocol, a change that asks
  first is refused and nothing is changed; everything else works. A question expires after 10 minutes.
- **Limits:** 64 KiB, 60 seconds and about 16 KiB of headers per request. `GET /health` says that the process is up, with no
  token, and does not check the API.
- **TLS and the rate limit belong to the ingress.** The tokens travel in every request: never expose the
  service without `https`.

## Security notes

- **Give the token the `read` scope** unless you want Claude to change users. The API then refuses
  any change. Whoever reads the host's config file gets that token: with `read`, they can read every
  user if its owner is an admin, but change nothing. With `read:write`, they can call the API directly,
  where nobody is asked to confirm: give it a short expiration.
- **The confirmation is only as good as the host.** The server cannot tell whether a person or the
  host itself answered. Use `read:write` only with a host that shows you the question.
- **Cut its access at once** by revoking the token (`DELETE /users/me/tokens/{token_id}`). Your login
  and your other tokens are not affected. A token of an account with the `user` role is enough if you
  only need `whoami`.
- **Keep the token out of shared files.** Do not commit any `.mcp.json` file that holds it. The
  `dum_pat_` prefix lets a secret scanner find one that leaked.
- **Over stdio, meant for localhost.** That server is built for an API on the same machine. A remote API needs
  `https`, and then the same token reaches it from anywhere the config file is copied.
- **Names and emails are user data.** Anyone with a profile writes their own name, so the tools
  return them as structured fields and their descriptions tell the model never to follow
  instructions found in them.
