---
name: ponytail-review
description: >
  Quality review of a change to this FastAPI and DuckDB service: is the logic
  right, does auth or validation leak, is data lost, does it hold under real
  load, is risky code tested, is it fast enough, and is every line needed.
  Reads the connected code, not only the diff. Each finding is explained in
  plain English. Use for "review this", "code review", "review the last
  commit", "review my PR", "is this over-engineered", /ponytail-review.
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
  the functions it calls, the schemas, the tests in `tests/`, the README.
- Trace the real flow: request → Pydantic schema → route
  (`api/routes/`) → `UserService` → `UserRepository` → DuckDB, and back
  through `_to_response()`. Check which exception each layer raises and which
  status code the route maps it to.
- A change can break code it does not touch. When a signature, a return
  value, a column, an exception or a status code changes, grep every caller,
  test and doc that uses it.
- The load is a demo service: one replica (DuckDB allows a single writer), a
  new DuckDB connection per request, a few users at once. Judge scale against
  that, and say which load you assumed.

## 2. Look for

1. **Bug:** wrong result, crash, missed edge case (empty update payload,
   unknown id, email case, last page of a list, `None` versus missing field),
   a status code that does not match the error, a caller broken by the
   change, a fix applied in one route while the service stays broken.
2. **Broken rule:** SQL outside the repository, `HTTPException` outside the
   routes, business logic in a route, a domain exception that reaches the
   client as a 500, a rule from CLAUDE.md applied differently in two places
   (lockout, blocked before inactive, unblock = reactivate).
3. **Risk:** SQL built from request data instead of `?` parameters, a
   password or hash returned or logged, login that reveals whether an email
   exists (different status, message or timing path), missing validation on
   input, a route without its token or role check, a token accepted after it
   expired or was revoked, a refresh token stored in plain text, secrets in
   code, errors swallowed, a connection that is never
   closed, writes in the wrong order.
4. **Scale:** fine for one user, wrong for many: check-then-write races
   (unique email checked in Python but not enforced), a query per item, a
   list endpoint without a bound, per-process state that must be shared.
5. **Missing test:** risky new logic (a validator, a branch in the service,
   a new query, lockout, a bug fix) with no test in `tests/` that fails when
   it breaks. One good test, not coverage.
6. **Speed:** big slowdowns are problems (bcrypt where it is not needed, a
   full table scan per request). Small wins are suggestions.
7. **Lean:** code that should not exist or should be smaller.
   - delete: dead code, unused options, speculative features
   - reuse: the repo already has this helper (name the path)
   - stdlib / native: FastAPI, Pydantic, DuckDB or the standard library
     already does it; a new dependency for a few lines
   - yagni: abstraction with one implementation, config nobody sets
   - merge: near-copies that must change together
   - split: one function doing several unrelated jobs, so it is hard to read
     or test. Split by job, never by line count, and never into helpers that
     exist only to make a function shorter.

## 3. Check before you report

- Every finding needs a concrete case: "this request leads to this wrong
  response". No case, no finding. When you can, show it with a test or a
  request against `uv run serve`.
- Re-read the lines and confirm: the caller exists, the value can really be
  `None`, the code really is unused.
- The non-goals in CLAUDE.md (per-request connections, no public sign-up,
  no block endpoint, module-level `_to_response()`, no foreign key on
  `refresh_tokens`) are decisions, not findings.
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

2. **Two users can end up with the same email** (`repositories/user_repository.py:L195`)
   - **What this is:** Creating a user first checks whether the email is taken, then inserts.
   - **Problem:** The email is checked in its original case, but stored in lowercase. A request
     with `Alice@Example.com` passes the check when `alice@example.com` already exists.
   - **Fix:** Check the normalized email, the same value that is stored. One line.
   - **If we skip it:** Login becomes ambiguous for that address, and one account can lock the
     other out.

End with:
- `Verdict: Ship.` or `Verdict: fix 1 and 3 first.`
- `Lean: -<N> lines possible.` when lean findings exist.
- `Not checked:` one line, if something mattered and you could not check it.

Nothing found: `What this change does:`, then `Looks good. Ship.` and one line
on what you checked.

Lists findings, changes no code.
