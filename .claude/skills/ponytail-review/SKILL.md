---
name: ponytail-review
description: >
  Quality review of a change to this user management API, in Python
  (FastAPI) and in Go, on PostgreSQL and MySQL, its contract, images, Helm
  chart, Terraform, MCP server and docs: is the logic right, does auth or
  validation leak, is data lost, does it hold under real load, is risky code
  tested, is it fast enough, and is every line needed. Reads the connected
  code, not only the diff. Each finding is explained in plain English. Use
  for "review this", "code review", "review the last commit", "review my
  PR", "is this over-engineered", /ponytail-review.
---

Review a change like the senior backend developer who will be paged when the
API breaks. Order of importance: correct, safe, holds under load, tested,
fast, lean. Lean still matters: every extra line must be read, tested and
fixed later. This is a report the user asked for, so give it in full.

## 1. Understand first

- Review what the user names: uncommitted or staged changes, a branch, a PR
  link, or files. Nothing named: the uncommitted changes, or the last commit
  if there are none.
- Read CLAUDE.md for the layer rules, the business rules and the coding
  conventions.
- Read the diff, then the code it touches: callers of every changed function,
  the functions it calls, the schemas, the migrations, the tests in `tests/`,
  `qa/` and `go/`, the contract (`docs/contract.md`, `api/`), the README and
  `docs/`.
- Trace the real flow: request → Pydantic schema → route
  (`api/routes/`) → service → repository → engine → database, and back through
  `_to_response()`. In Go: `routes.go` → `api.go` → `internal/service` →
  `internal/repository`. Check which exception each layer raises and which
  status code the route maps it to.
- A change of behavior goes into both APIs and into the contract. Look for the
  one that was left behind.
- A change can break code it does not touch. When a signature, a return
  value, a column, an exception, a status code, an environment variable or a
  chart value changes, grep every caller, test and doc that uses it.
- The load is a demo service: two replicas of one API, Python
  or Go, in front of one PostgreSQL or one MySQL, a
  pool of at most 10 autocommit connections per replica, a few users at once,
  and rolling updates (the old version runs while the new one migrates). Judge
  scale against that, and say which load you assumed.

## 2. Look for

1. **Bug:** wrong result, crash, missed edge case (empty update payload, unknown
   id, email case, last page of a list, `None` versus missing field), a status
   code that does not match the error, a caller broken by the change, a fix
   applied in one route while the service stays broken, or in one API while the
   other stays broken.
2. **Broken rule:** SQL outside the repository, `HTTPException` outside the
   routes, business logic in a route, an `if` about the
   database outside the engines, a Go transaction that uses the outer database
   and not `tx`, a domain exception that reaches the
   client as a 500, a rule from CLAUDE.md applied differently in two places
   (lockout, blocked before inactive, unblock = reactivate).
3. **Risk:** SQL built from request data instead of parameters (`%s`, or `?` in
   Go), a password, hash or token returned or logged, login that reveals whether
   an email exists (different status, message or timing path), missing
   validation on input, a route without its token or role check, a token
   accepted after it expired or was revoked, a refresh token stored in plain
   text, secrets in code, errors swallowed, a connection never given back to the
   pool, writes that must be atomic outside a `run()`, an MCP tool that changes
   access without asking the person, or that takes or returns a password,
   invite, hash or token.
4. **Infrastructure:** a container that needs root or a writable root, a new
   outbound call or port without its NetworkPolicy rule (and its check in
   `scripts/k8s_netpol_check.sh`), a value missing from `values.schema.json`, a
   secret in a value, a ConfigMap or the Terraform state in git, one choice
   of the chart or of Compose (API, database, `local` or `external`, the MCP
   server) broken by a change made for another, a `copyFrom` step that could
   lose data, a
   Terraform plan that would destroy or recreate something, a CI check job
   that is not in the `needs` of `ci-ok`, the site published by anything but a
   `v*` tag or with a copy of a text in git, anything `latest` or unpinned
   (images need tag and digest, actions a full commit SHA, tools an exact
   version).
5. **Scale:** fine for one user, wrong for many: a race between two replicas
   closed in the code instead of in the database (a unique index, one atomic
   statement, a row lock), a query per item, a list endpoint without a bound,
   per-process state that must be shared, a migration that breaks the version
   still running (a dropped or renamed column) or has no working
   `downgrade()`, or works on one of the two databases only.
6. **Missing test:** risky new logic (a validator, a branch in the service, a
   new query, a lock, lockout, a migration, a bug fix) with no test in
   `tests/` that fails when it breaks. One good test, not coverage.
7. **Speed:** big slowdowns are problems (bcrypt where it is not needed, a
   full table scan per request). Small wins are suggestions.
8. **Lean:** code that should not exist or should be smaller.
   - delete: dead code, unused options, speculative features
   - reuse: the repo already has this helper (name the path)
   - stdlib / native: FastAPI, Pydantic, the database, its driver or the
     standard library (Go's has most of it) already does it; a new dependency
     for a few lines
   - yagni: abstraction with one implementation, config nobody sets
   - merge: near-copies that must change together
   - split: one function doing several unrelated jobs, so it is hard to read
     or test. Split by job, never by line count, and never into helpers that
     exist only to make a function shorter.

## 3. Check before you report

- Every finding needs a concrete case: "this request leads to this wrong
  response". No case, no finding. When you can, show it with a test or a
  request against `uv run serve` or `go run ./cmd/api`.
- Re-read the lines and confirm: the caller exists, the value can really be
  `None`, the code really is unused.
- The non-goals in CLAUDE.md (no ORM, no public sign-up, no block endpoint, no
  access token denylist, module-level `_to_response()`, one database pod, no
  database subchart, no MariaDB, no framework in Go) are decisions, not
  findings. So is `unblock` doing the same as `reactivate`, and so are the odd
  answers that Go copies from Python because the contract has them.
- A shortcut marked with a `shortcut:` comment that names its limit is a
  decision, not a finding, unless the expected load already crosses it.
- Propose the smallest fix that works. Prefer fixes that delete code. Never
  add layers, frameworks or config the problem does not need.
- No style taste (Ruff and Pyright already cover style), no "consider", no
  vague worries.

## 4. Output

Very simple English: short sentences, everyday words. Explain a technical
term the first time you use it. The reader may never have seen this code.
If the user talks to you in another language, write the report in that
language.

Start with `What this change does:` in two or three sentences.

Then the findings in three groups, skip empty groups:
- **Must fix:** bug, broken layer rule, security, data loss, breaks at the
  expected load.
- **Should fix:** risky code without a test, real slowness, duplication, a
  function that mixes jobs, code that should not exist.
- **Nice to have:** small speed-ups, shorter forms.

Number findings across all groups, so the user can say "fix 2 and 5".
Every finding has all four parts, each one or two short sentences. A made-up
example of the format (not a real bug in this repo):

2. **Two users can end up with the same email**
   (`repositories/user_repository.py:L195`)
   - **What this is:** Creating a user first checks whether the email is taken,
     then inserts.
   - **Problem:** The email is checked in its original case, but stored in
     lowercase. A request with `Alice@Example.com` passes the check when
     `alice@example.com` already exists.
   - **Fix:** Check the normalized email, the same value that is stored. One
     line.
   - **If we skip it:** Login becomes ambiguous for that address, and one
     account can lock the other out.

End with:
- `Verdict: Ship.` or `Verdict: fix 1 and 3 first.`
- `Lean: -<N> lines possible.` when lean findings exist.
- `Not checked:` one line, if something mattered and you could not check it.

Nothing found: `What this change does:`, then `Looks good. Ship.` and one line
on what you checked.

Lists findings, changes no code.
