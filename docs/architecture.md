# Architecture

**English** · [Português (Brasil)](architecture.pt-BR.md) · [Español (Latinoamérica)](architecture.es-419.md)

How the project is put together, and above all why. It is for whoever is about to change the code, to copy an idea from
it, or to decide that they do not need one.

New here? [Follow a login](tree.md#follow-a-login) through the files first: it takes ten minutes, and the rest of this page reads better after it.

The docs are read here and on a site with a search, made from these same files ([decision 14](adr/0014-a-site-that-reads-the-texts-where-they-are.md)).

- [Goals and limits](#goals-and-limits) · [The big picture](#the-big-picture) · [The layers](#the-layers)
- [What happens in a request](#what-happens-in-a-request): login, refresh, password change, an MCP tool call
- [Two databases](#two-databases) · [Two requests at once](#two-requests-at-once) · [Migrations](#migrations)
- [Security](#security) · [Where it runs](#where-it-runs) · [The way to the database](#the-way-to-the-database)
- [How we know that both APIs are the same](#how-we-know-that-both-apis-are-the-same) · [Known limits](#known-limits)

## Goals and limits

The domain is small on purpose: people, their passwords, and two roles. What the project shows is everything around it. So
the goals are about behavior, not about features:

1. **The same answers, whatever you install.** You pick the API (Python or Go), the database (PostgreSQL or MySQL) and where the
   database runs. A client cannot tell one combination from another.
2. **Right when two requests arrive at once.** The API runs several copies of itself (replicas), so no rule may depend on the memory of one.
3. **Safe by default.** Whoever forgets to configure something gets the closed version of it, not the open one.
4. **Easy to read.** One way to do each thing, few layers, SQL in plain sight.

It is not a framework, nor a product with support. It has no frontend, no public sign-up, no email, and no microservices. The
reasons are in the [decisions](adr/README.md), and whether you need any of this is the subject of [XOK](xok.md).

## The big picture

These diagrams follow the [C4 model](https://c4model.com/), which draws a system as a map does: from far away first, then closer. From
far away, there are people and programs on one side, and one outside service on the other.

```mermaid
flowchart LR
    admin(["Admin<br/>manages every user"])
    user(["User<br/>edits their own profile"])
    host["AI host, such as Claude Code<br/>acts for a person"]
    dum["<b>Dummy User Manager</b><br/>users, passwords, roles and tokens"]
    hibp["Pwned Passwords<br/>knows which passwords leaked"]

    admin -->|"HTTPS"| dum
    user -->|"HTTPS"| dum
    host -->|"MCP, with a personal token"| dum
    dum -->|"5 characters of a SHA-1 hash"| hibp
```

One step closer are the parts that run. Only one API runs at a time, except for the minute in which a deployment replaces one with the other.

```mermaid
flowchart LR
    client(["Browser, curl or a program"])
    host["AI host"]

    subgraph dum ["Dummy User Manager"]
        mcp["MCP server, optional<br/>Python"]
        subgraph api ["The API: pick one"]
            python["Python<br/>FastAPI"]
            go["Go<br/>net/http"]
        end
        migrate["migrate<br/>runs once and ends<br/>Python, Alembic"]
        db[("PostgreSQL or MySQL<br/>4 tables")]
    end

    hibp["Pwned Passwords"]

    client -->|"JSON over HTTP"| api
    host -->|"MCP"| mcp
    mcp -->|"JSON over HTTP"| api
    api -->|"SQL"| db
    migrate -->|"creates and changes the tables"| db
    api -->|"HTTPS"| hibp
```

- **The API** has all the rules. It is the only part that answers for them.
- **The MCP server** lets an AI assistant use the API ([MCP](https://modelcontextprotocol.io) is the protocol for that). It is a client like any
  other: it never touches the database, so it cannot skip a rule ([decision 8](adr/0008-mcp-server-is-a-client.md)).
- **`migrate`** is the only one that creates or changes tables, whichever API you pick ([decision 3](adr/0003-one-owner-for-the-schema.md)).

## The layers

Inside, both APIs have the same layers, and each one talks only to its neighbor:

```mermaid
flowchart TB
    request(["HTTP request"]) --> middleware["<b>Middleware</b><br/>security headers, size of the body, unexpected errors"]
    middleware --> routes["<b>Routes</b><br/>who may call, what came in, which status goes out"]
    routes --> services["<b>Services</b><br/>the business rules"]
    services --> repositories["<b>Repositories</b><br/>the SQL"]
    services --> clients["<b>Clients</b><br/>calls to other services"]
    repositories --> engines["<b>Engines</b><br/>what differs between the databases"]
    engines --> db[("Database")]
```

| Layer | Python, in `src/dummy_user_manager/` | Go, in `go/internal/` | What never goes there |
|---|---|---|---|
| Middleware | [`api/middleware.py`](../src/dummy_user_manager/api/middleware.py) | [`api/middleware.go`](../go/internal/api/middleware.go) | Anything about users |
| Routes | [`api/routes/`](../src/dummy_user_manager/api/routes), [`api/dependencies.py`](../src/dummy_user_manager/api/dependencies.py) | [`api/routes.go`](../go/internal/api/routes.go), [`api/api.go`](../go/internal/api/api.go) | SQL and business rules |
| What comes in | [`schemas/`](../src/dummy_user_manager/schemas) | [`api/schemas.go`](../go/internal/api/schemas.go), [`api/validation.go`](../go/internal/api/validation.go) | Anything that needs the database |
| Services | [`services/`](../src/dummy_user_manager/services) | [`service/`](../go/internal/service) | HTTP status codes and SQL |
| Clients | [`clients/`](../src/dummy_user_manager/clients) | [`client/`](../go/internal/client) | Business rules |
| Repositories | [`repositories/`](../src/dummy_user_manager/repositories) | [`repository/`](../go/internal/repository) | HTTP, password hashing, rules |
| Engines | [`db/engines/`](../src/dummy_user_manager/db/engines) | [`repository/engine.go`](../go/internal/repository/engine.go) and one file for each database | Queries that both share |

Why bother, in something this small? Because each layer answers one question, so you know where to look. A wrong status code is in the
routes. A user who could be deleted and was not is in the services. And a test of a rule needs no HTTP.

The two APIs differ where their languages do:

- **Who may call a route.** In Python, it is in the type of the parameter (`CurrentUser`, `AdminUser`). In Go, it is a column of the table of routes. In both,
  **a route that says nothing is closed to personal tokens**: to open it, somebody has to write so.
- **The transaction.** In Python, the current connection is kept by the `Database` object, for each thread. In Go, the transaction is a value (`tx`) that the
  function receives, so you can see in the code what takes part in it.
- **Errors.** Python raises exceptions and the routes turn them into status codes. Go returns them as values, and the routes do the same.

The only call that the API makes to the internet, to Pwned Passwords, is isolated in `clients/`, so the tests put a fake one in its place and need no network.

What the tables and columns are is in the [data model](data-model.md), which a test compares with the real database.

## What happens in a request

Before the route, every request passes the same checks in the same order, which is in the [contract](contract.md#order-of-the-checks).

### A login

The password is kept as a [bcrypt](https://en.wikipedia.org/wiki/Bcrypt) hash: a calculation that is slow on purpose, about 200 milliseconds, so that guessing is expensive. That slow
step shapes everything else.

```mermaid
sequenceDiagram
    autonumber
    actor C as Client
    participant S as API
    participant D as Database

    C->>S: POST /auth/token (email, password)
    S->>D: read the user by email
    Note over S: compare with bcrypt<br/>no database connection in use
    alt wrong password, or no such user
        S->>D: count the failure
        opt the count reached the limit
            S->>D: lock the admins, then the user, and block the user<br/>unless they are the last admin who can log in
        end
        S-->>C: 401, always the same
    else right password
        S->>D: begin, and lock the user's row
        Note over S: still the same hash?<br/>not blocked, not inactive?
        S->>D: clear the count, store the hash<br/>of the refresh token, commit
        S-->>C: 200, an access token and a refresh token
    end
```

- **An unknown email also runs bcrypt**, against a hash that belongs to nobody. Otherwise, a quick answer would say: nobody here has this email.
- **No connection waits for bcrypt.** Each copy of the API has 10 connections. Held for 200 milliseconds each, they would be gone with 50 logins a second.
- **So the user is read twice.** Between the first read and the lock, somebody may have changed the password or blocked the user. The second look, with
  the row locked, decides.
- **The state is told only to whoever knows the password.** "User is blocked" to anybody else would confirm that the account exists.

### A refresh

The login gives two tokens. The **access token** goes in every request and lasts 15 minutes. The **refresh token** lasts 7 days (you can change both) and
does one thing: it is exchanged for a new pair, once. If it shows up a second time, somebody has a copy.

```mermaid
sequenceDiagram
    autonumber
    actor C as Client
    participant S as API
    participant D as Database
    actor T as Thief, with a copy

    C->>S: POST /auth/refresh (token 1)
    S->>D: begin, lock the owner's row, revoke token 1
    T->>S: POST /auth/refresh (token 1)
    Note over S,D: the second request waits for the lock
    S->>D: store token 2, commit
    S-->>C: 200, token 2
    S->>D: token 1 was already used:<br/>delete every token of this user
    S-->>T: 401
    Note over C,T: token 2 stopped working too. Both have to log in,<br/>and only one of them knows the password
```

The lock lasts until token 2 is stored. Without it, the thief's request could delete everything a moment *before* token 2 existed, and
token 2 would survive. See [decision 6](adr/0006-short-access-tokens-and-stored-refresh-tokens.md).

A logout with token 1, once it was exchanged, is a reuse too, under the same lock. Otherwise, the thief would exchange the copy first, the
client would log out with token 1 and forget it, and token 2 would go on for good, with nobody noticing.

### A password change

```mermaid
sequenceDiagram
    autonumber
    actor C as Client
    participant S as API
    participant P as Pwned Passwords
    participant D as Database

    C->>S: PUT /users/me/password (current, new)
    S->>D: who is behind the access token?
    Note over S: compare the current<br/>password with bcrypt
    alt wrong current password
        S->>D: count the failure, and block at the limit, as at a login
        S-->>C: 400, always the same
    else right current password
        S->>P: first 5 characters<br/>of the new one's SHA-1
        P-->>S: every leaked hash that starts like that
        Note over S: look for the rest here,<br/>then hash the new password
        S->>D: begin, and lock the user's row
        Note over S: still the same old hash?<br/>not blocked, not inactive?
        S->>D: clear the count, store the hash,<br/>delete the refresh tokens, commit
        S-->>C: 204
    end
```

- **A wrong current password counts as a wrong login.** Otherwise, whoever stole an access token could guess the password until the token expired. The
  request that blocks still gets the `400`, and the next one, with the same token, gets `403`.

- **The password never leaves.** Only 5 characters of its SHA-1 do, which many thousands of passwords share.
- **All or nothing.** The new hash and the end of the old sessions are one transaction. A new password with the old sessions still alive would be a false sense of security.
- **Deleted, not marked as used.** A phone that comes back with a token from before the change is only refused. If that looked like a copy, it would end the new session too.
- **If Pwned Passwords does not answer**, the password is accepted, with a warning in the log ([decision 10](adr/0010-the-breach-check-fails-open.md)).

### An MCP tool call

A person asks their AI assistant to inactivate a user. The model decides to call a tool, but **the model does not decide whether it happens**.

```mermaid
sequenceDiagram
    autonumber
    actor P as Person
    participant H as AI host (the model)
    participant M as MCP server
    participant A as API

    P->>H: "Inactivate Maria"
    H->>M: inactivate_user (the user's id)
    M->>A: GET /users/{id}, with the personal token
    A-->>M: Maria, active
    M-->>H: a question for the person
    H->>P: Inactivate this user?<br/>Name, email, role and state
    P->>H: Accept
    H->>M: the answer
    M->>A: GET /users/{id} again
    Note over M: still as the person saw her?
    M->>A: PATCH /users/{id}/inactivate
    A-->>M: done: the API checked the token,<br/>the role and the last admin
    M-->>H: Maria, inactive
```

No tool has an argument that means "they already said yes". If the host cannot show the question, the tool refuses. And no tool shows a password,
an invite or a token, so the model never holds one ([decision 7](adr/0007-a-program-never-holds-a-login.md)).

## Two databases

The scheme of `DATABASE_URL` (`postgresql://` or `mysql://`) picks the database. There is no second setting that could disagree with it.

The queries are written once, for both. What cannot be shared is behind one interface with a small file for each database: the **engines**
([decision 2](adr/0002-one-sql-for-two-databases.md)). The differences that cost the most work are not in the syntax:

| | PostgreSQL | MySQL | What we do |
|---|---|---|---|
| Reading after waiting for a lock | Sees the new row | By default, may still see the old one | `READ COMMITTED` on every connection of both, whatever the server's default |
| Locking a user's row | `FOR NO KEY UPDATE` | `FOR UPDATE` | Both stop two writers. MySQL's also holds back a new token of that user |
| Searching for the admins to lock | Locks the rows it returns | Locks every row that it reads | An index on `role`, on MySQL only. Without it, locking the admins would wait for any login |
| Changing a table | Can be undone | Is final at once | On MySQL, each migration can run again after it stopped halfway |
| `José` and `jose` | Different | The same, by default | A collation that tells them apart, as in PostgreSQL |
| Lowercase | Depends on the locale | Has its own rules | The API puts a search in lowercase, not the database |
| A text too long | No limit | A limit for each column | The columns fit whatever the API accepts |

Being able to choose has a price, and these rows are part of it. Most projects should pick one database and be happy.

To change later, with the data: [the script for Compose](../README.md#with-docker-compose) and
[the steps for Kubernetes](switch-database-kubernetes.md). Why the API stops meanwhile is in [decision 11](adr/0011-changing-databases-stops-the-api.md).

## Two requests at once

With several copies of the API, two requests about the same user may run on two machines. A check in the code ("is there another admin? Yes, go on") is
worthless: both may check before either writes. So **every race is settled by the database**, the one place that all copies share
([decision 4](adr/0004-races-are-settled-in-the-database.md)).

| What could go wrong | What prevents it |
|---|---|
| Two users with one email | A unique index. The code does not check first: it tries, and the index says no |
| Two admins remove each other, and nobody is left | Both lock every admin who can log in, always in the same order. The second one waits, looks again and gets a 409 |
| A login with the old password, while it is being changed | Both lock the user's row, and the login compares the hash again |
| One refresh token used twice | The lock of the owner's row, and an `UPDATE` that only works on a token still usable |
| Wrong passwords at the same time, to count as one | The count is made in the `UPDATE` itself |
| Two people use the same invite | The lock of the user's row. The first one deletes the invite |
| More than 20 personal tokens | The lock of the owner's row, before counting |

Three rules keep it working:

1. **Locks have an order:** the admins who can log in, by ID, and then the user's row. Two requests that lock the same things in opposite orders
   wait for each other forever, which is called a deadlock.
2. **A transaction is a function that may run again.** If the database ends one because of a deadlock, it starts over, up to 3 attempts. So it
   does nothing outside the database: no email, no HTTP, no log of something done.
3. **Nothing slow inside.** bcrypt and the call to Pwned Passwords come before the transaction.

And each lock has a test that **fails when the lock is removed**. We removed them one by one to be sure: on MySQL, some tests went on passing,
because the database's own locks hid the missing one. Those tests were rewritten.

## Migrations

A migration is a small program that changes the tables from one version to the next. Alembic runs them, in SQL that we write.

- **Before the API, and never by it.** In Kubernetes, `migrate` runs in an init container, one that has to finish before the pod's main one starts. In Compose, it is a
  service that runs once. The API only looks at the tables, and the Go one refuses to start if they are missing or old.
- **One at a time.** Two copies that start together take turns, through a lock in the database.
- **Only adding.** During a deployment the old version still runs on the new tables. So a column is created in one release, and only a later one may remove what it replaced.
- **At most 10 seconds behind a table in use.** While a migration waits, every request waits behind it. After that, it stops with a message that says what to look for.

Going back to an old version needs the tables to go back first, with the new version's image: the old one does not know the new migrations. The
page about upgrading has the steps, [with Docker](upgrading.md#from-3x-with-docker) and [with Helm](upgrading.md#from-3x-with-helm).

## Security

The README lists [what is done](../README.md#security) and what belongs to the ingress, the door of the cluster. The ideas behind that list:

- **Assume that something leaks.** Tokens and invites are stored as hashes, so a copy of the database opens no session. An access token dies in 15 minutes. A personal token
  can be revoked, and cannot create another or set a password.
- **Say little.** One answer for every wrong login, and one for every bad token. The reason goes to the log, and no secret does.
- **Check again.** The user is read on every request, so a block or an inactivation holds at once, and not when the token expires.
- **Never lock the owner out.** Five wrong passwords block an account, except for the last admin who can log in. Otherwise, anybody who knew their email could
  close the system ([decision 5](adr/0005-the-last-admin-is-never-blocked.md)).
- **The network is closed too.** Each pod reaches only what it needs, and a script proves it by trying what should fail, then by deleting the policies and seeing it
  work ([decision 12](adr/0012-one-database-pod-and-tested-policies.md)).
- **Nothing changes by itself.** Images by digest, actions by commit, tools by exact version.
- **Nobody goes around the checks.** Not even the owner of the repository can merge while one is red ([decision 13](adr/0013-nobody-bypasses-the-main-branch.md)).

## Where it runs

### One machine, with Compose

```mermaid
flowchart LR
    you(["You"])
    subgraph machine ["Your machine"]
        subgraph compose ["Docker Compose"]
            api["api<br/>Python or Go<br/>port 8000"]
            migrate["migrate<br/>runs first, then ends"]
            mcp["mcp, optional<br/>port 8001, this machine only"]
            db[("postgres or mysql<br/>this machine only")]
            volume[/"volume with the data"/]
        end
    end
    external[("or a database<br/>somewhere else")]

    you --> api
    you --> mcp
    mcp --> api
    migrate --> db
    api --> db
    db --- volume
    api -.-> external
```

Three lines in `.env` choose the parts, and one command starts them: see [Run with Docker](../README.md#run-with-docker). The order is fixed:
the database answers, `migrate` ends well, and only then the API starts.

### A cluster, with the database inside

```mermaid
flowchart TB
    people(["People and programs"])
    ingress["Ingress, yours<br/>HTTPS and the limit of requests"]

    subgraph ns ["Namespace, with Pod Security: restricted"]
        service["Service"]
        subgraph pods ["Two pods of the API"]
            init["init container: migrate"]
            api["API, Python or Go"]
            init -.->|"then"| api
        end
        mcp["MCP server, optional<br/>two pods"]
        db[("PostgreSQL or MySQL<br/>one pod, one volume")]
        secrets[/"Secrets: the signing key,<br/>the database's password"/]
    end
    hibp["Pwned Passwords"]

    people --> ingress
    ingress --> service --> api
    ingress --> mcp --> service
    api --> db
    init --> db
    api -->|"only 443"| hibp
    secrets -.-> pods
```

- **Two pods of the API**, so that a deployment or the loss of one is not noticed. A new pod has to be ready before an old one leaves, and the one that leaves goes on
  answering for 5 seconds: without that, some requests were lost in every deployment.
- **One pod of the database.** Two would need replication, failover and backups, which is the work of a managed service or of an operator. If this pod stops, so does the
  system. For a demo that is fine, and for anything serious there is the next view.
- **Two health checks.** `/health` says that the process is alive, and Kubernetes restarts a pod that fails it. `/health/ready` asks the database, and a pod that
  fails it just gets no traffic: a restart would not bring a database back.

### A managed cloud: EKS with RDS, as a reference

> This view was **never installed on AWS**. The chart was tested on a local cluster, with databases outside it, over TLS. The [guide for EKS and RDS](eks-rds.md) has the steps and says what came
> from AWS's documentation.

```mermaid
flowchart TB
    people(["People and programs"])
    subgraph vpc ["VPC"]
        alb["Load balancer<br/>HTTPS, certificate, limit of requests"]
        subgraph eks ["EKS"]
            subgraph pod ["Pods of the API, 2 or more"]
                init["init container: migrate"]
                api["API, Python or Go"]
                init -.->|"then"| api
            end
            secrets[/"Secrets: the URL with the password,<br/>the CA of RDS, the signing key"/]
            policy{{"NetworkPolicy<br/>in: 8000<br/>out: DNS, database, HTTPS"}}
        end
        sg{{"Security group of RDS<br/>in: 5432 or 3306, from the cluster"}}
        rds[("RDS, one primary<br/>PostgreSQL or MySQL")]
        nat["NAT gateway"]
    end
    hibp["Pwned Passwords"]

    people --> alb --> api
    secrets -.-> pod
    pod --> policy
    policy -->|"TLS, name checked"| sg --> rds
    policy -->|"443"| nat --> hibp
```

**What grows by adding pods:** whatever the API does by itself. Most of it is bcrypt, so more pods take more logins at once.

**What does not:**

- **The database.** Every read and every write go to the one primary. More pods only bring more work to it.
- **The connections.** Each pod opens up to 10. Ten pods are 100, which is PostgreSQL's whole default, before anybody else connects.
- **The search by part of a name.** `%ana%` reads the whole table, since an index only helps when the beginning is known. With many thousands of users it needs another kind of index.

**Its place in something larger:** one service that keeps accounts for people who manage them. Other systems would call it with a personal token each. It is not a login for other
applications ("log in with..."): for that there are OpenID Connect providers, ready and better at it.

## The way to the database

With an external database, the most common problem is not in the code: it is the way there. A connection works only when **every** door
opens, and most of them fail in the same way: in silence.

```mermaid
flowchart TB
    pod["Pod of the API"] --> dns["1. The name resolves"]
    dns --> route["2. There is a route, there and back"]
    route --> policy["3. The NetworkPolicy lets it out"]
    policy --> firewall["4. The firewall lets it in"]
    firewall --> tls["5. The certificate is trusted"]
    tls --> login["6. The user may log in"]
    login --> db[("Database")]
```

**Start here.** This one command checks the first four, from inside the pod's own network. It works while the pod is stuck in `Init`:

```bash
pod=$(kubectl -n dummy-user-manager get pod -o name \
  --selector app.kubernetes.io/component=api | head -n 1)
kubectl -n dummy-user-manager debug --quiet "$pod" --container=way-1 --profile=restricted \
  --image=ghcr.io/nielsencampos/dummy-user-manager:4.0.1 -- python -c "
import socket
host, port = 'db.example.com', 5432
for address in {found[4][0] for found in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)}:
    try:
        socket.create_connection((address, port), 5)
        print(address, 'open')
    except OSError as error:
        print(address, type(error).__name__)"
sleep 10
kubectl -n dummy-user-manager logs "$pod" --container=way-1   # run it again with another name
```

| It says | It means | Go to |
|---|---|---|
| `gaierror` | The name does not resolve | Step 1 |
| `TimeoutError` | Nobody answered: something on the way drops the packets | Steps 2, 3 and 4 |
| `OSError`, next to an IPv6 address | The pod has no IPv6 | Nothing to do, if an IPv4 one is there too |
| `ConnectionRefusedError` | A machine answered, and nothing listens on that port | The address and the port |
| `open` | The network is fine | Steps 5 and 6 |

### The checklist

Steps 2 to 4 look the same from the API, a connection that hangs. So check them in order, each with its own command.

1. **The name and its address.** The command above prints the address. Is it the private one? A cloud may give a public address outside its network, and a private
   one inside. Is it IPv4 or IPv6, and does the pod's network have that one?
2. **The route.** The two networks have to be the same, or be joined by a peering, a transit gateway, a VPN or a private endpoint, with a route **on both sides**: the answer also
   has to find its way back. On the node, `ip route get <address>` says where a packet would go.

   Then look for **two networks with the same addresses**. If Docker or the cluster uses a range that also exists on the other side of the VPN, the packets stay inside and never leave. Docker takes
   `172.17.0.0/16` and the ranges after it, and Kubernetes tools often take theirs from `10.0.0.0/8`. To see the ones in use:

   ```bash
   ip route                                                      # what this machine knows
   docker network inspect $(docker network ls -q) \
     -f '{{.Name}} {{range .IPAM.Config}}{{.Subnet}} {{end}}'    # Docker's networks
   kubectl get nodes -o jsonpath='{.items[*].spec.podCIDR}'      # the pods, in many clusters
   ```

   To choose others: `default-address-pools` in Docker's `daemon.json`, `networks` in a Compose file, and the ranges of pods and services **when the cluster is created**. Later is too late.

   > A true story: somebody started a Compose stack on a server, its new network took the same range through which people reached that server, and the server dropped off the
   > network. It was up and healthy, and nobody could get in to fix it.
3. **The NetworkPolicy, which lets the pod out.** `externalDatabase.cidrs` has to contain the address of step 1, and `externalDatabase.port` is 5432 or 3306 unless you say otherwise.
   `kubectl -n dummy-user-manager get networkpolicy dummy-user-manager -o yaml` shows what holds now.
4. **The firewall of the database, or its security group, which lets the pod in.** From which address? The database may see the pod's, the node's or the one of a NAT. The log of the firewall
   tells, or a try from the node itself.
5. **TLS.** The certificate has to come from the CA in the Secret, and its name has to be the one in the URL. From a machine that gets there (for MySQL, `-starttls mysql` and 3306):

   ```bash
   openssl s_client -starttls postgres -connect db.example.com:5432 \
     -CAfile ca.pem -verify_hostname db.example.com -brief </dev/null
   ```

   `Verification: OK` is what you want. If the port is open and this hangs, suspect the size of the packets in a VPN or a tunnel (the MTU): the certificate is the first large thing to pass.
6. **The user.** The right password is not enough: MySQL ties a user to the place they connect from (`'dum'@'10.0.%'`), and PostgreSQL has a list of who may come from where, `pg_hba.conf`.

**Whose job is each?** The chart does step 3, and hands over the CA of step 5. The others belong to whoever runs the network and the database. The log of `migrate` helps: `Database not ready yet`
every 6 seconds is nobody answering (steps 2 to 4), and every second is a server that refuses (5 or 6).

Two shortcuts that are never worth it: a database with a public address, and a door open to `0.0.0.0/0` or to its IPv6 twin, `::/0`. They make the problem go away, and the database with it.

## How we know that both APIs are the same

Think of two kitchens and one menu. The Python and the Go API are the kitchens. The menu is [`api/openapi.yaml`](../api/openapi.yaml): what can be ordered. But a menu
does not say how the dish tastes, so there is also a tasting: [more than 1,400 requests](../api/cases), each with the exact answer.

1. **The answers were recorded from the Python API**, never written by hand. If it changes, a test fails.
2. **The Go API has to give the same ones**, on both databases: status, headers and body, down to the message for a comma out of place in the JSON.
3. **What an answer does not show** is in the [contract](contract.md) and in tests of its own: what is stored, what is logged, which locks are taken. Passwords, tokens and invites made by one API are used in the other.
4. **The QA suite walks through both as a person would**, in a browser too, on the four combinations, over TLS, and on the final images.
5. **And once with both running at the same time on one database**, as in a deployment that changes from one to the other.

Was all this worth it? Recording the answers found two bugs in the Python API before any Go was written. The story is in [XOK](xok.md#what-each-excess-found).

## Known limits

No solution is free of bugs. This project does what it can to prevent each one, to find early those that slip through, and to limit the damage. The ones we know about are written here.

| | With what |
|---|---|
| **Prevent** | Locks in the database, the contract, pinned versions |
| **Find early** | Tests on both databases, the readiness check, a review of each change before the merge |
| **Limit the damage** | Network policies, short tokens, an admin who can always log in, no secret in a log |

What we know, and left as it is:

- **One database, with no failover and no backup of ours.** In the cluster it is one pod. Use a managed service for anything that matters.
- **A logout does not kill the access token**, which works until it expires, 15 minutes at most. Blocking or inactivating the user does cut it at once.
- **The last admin can be attacked by guessing**, since they are never blocked. What slows it down is bcrypt and the limit of requests at the ingress, which the API does not have and you have to set.
- **Many requests at once can exhaust the memory** of a small pod, even small ones and with no login. The limit for that is also at the ingress.
- **The Python API waits forever for a client that never finishes its request.** The Go one gives up after a minute. The proxy in front has to.
- **A leaked password gets through when Pwned Passwords does not answer.**
- **The network policies filter by address and not by name.** "HTTPS to the internet" is wider than "HTTPS to Pwned Passwords". It can be [narrowed](infrastructure.md#tighten-what-the-api-can-reach).
- **The MCP server cannot know who clicked.** If a host answers the question by itself, the server cannot tell. And whoever has a token with `read:write` can call the API with no question at all.
- **Moving to the other database stops the API**, for seconds or minutes, depending on the size.
- **There are logs, and nothing else to watch it with:** no metrics, no traces, and no table of who changed what.
- **Never tried:** AWS and any other cloud, MariaDB, MySQL 8.4 and older. PostgreSQL 18 passed the tests once, and only 19 is tested on every change.

If you find another, [tell us](../SECURITY.md) in private when it is about security, and in an issue when it is not.
