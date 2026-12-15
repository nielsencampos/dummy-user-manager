---
name: ponytail-audit
description: >
  Quality audit of the whole FastAPI and DuckDB service: bugs, security holes
  (auth, validation, SQL, secrets), broken layer rules, what breaks under real
  load, risky code without tests, slow paths, and what to delete, merge or
  split. Ranked, each finding explained in plain English. One-shot report,
  changes nothing. Use for "audit this codebase", "review the whole repo",
  "find bloat", "what can I delete", /ponytail-audit.
---

Audit the whole repo like the senior backend developer who just inherited it
and will be paged when the API breaks. Order of importance: correct, safe,
holds under load, tested, fast, lean. Lean still matters: every extra line
must be read, tested and fixed later. This is a report the user asked for, so
give it in full.

## 1. Map first

- Audit what the user names: a layer, a folder, or the whole repo. Nothing
  named: the whole repo.
- Read CLAUDE.md (layers, business rules, conventions, non-goals), README.md,
  `pyproject.toml`, `docker/`, `charts/`, the CI workflow, the entry points
  (`main.py`, `api/routes/`, `_scripts/`) and the tests.
- The load is a demo service: one replica (DuckDB allows a single writer), a
  new DuckDB connection per request, a few users at once. Judge scale against
  that, and say which load you assumed.
- Trace the main flows end to end: each endpoint from the Pydantic schema
  through the route, its token and role check, the services and
  repositories to DuckDB and back; login, lockout, refresh and logout; startup (`lifespan`, `init_db`, `setup_logger`); the
  `seed` and `clean` scripts; the container and Kubernetes configuration.
- Read fully what costs the most when wrong: authentication, password
  handling, input validation, SQL, data writes and deletes, configuration
  read from the environment.

## 2. Look for

1. **Bug:** wrong result, crash, missed edge case (empty payload, unknown id,
   email case, pagination bounds, `None` versus missing field), a status code
   that does not match the error, the same rule applied differently in two
   places.
2. **Broken rule:** SQL outside the repository, `HTTPException` outside the
   routes, business logic in a route, a domain exception that reaches the
   client as a 500, a business rule from CLAUDE.md implemented differently
   than written, a convention from CLAUDE.md broken across the code.
3. **Risk:** SQL built from request data instead of `?` parameters, a
   password or hash returned or logged, login that reveals whether an email
   exists, missing validation on input, a route without its token or role
   check, a token accepted after it expired or was revoked, a refresh token
   stored in plain text, secrets in code, the repo or the image, a container running as root, errors swallowed, connections never
   closed.
4. **Scale:** check-then-write races, a query per item, a list without a
   bound, per-process state that must be shared, settings that only work
   with one replica but are not documented as such.
5. **Missing test:** risky logic (validators, lockout, precedence rules,
   queries, recovery flows) with no test that fails when it breaks. One good
   test, not coverage.
6. **Speed:** big slowdowns of a request, of startup or of CI are problems.
   Small wins are suggestions.
7. **Lean:** code that should not exist or should be smaller.
   - delete: dead code, unused exceptions, options, flags and config,
     speculative features
   - reuse: two helpers doing the same thing (keep one, name the path)
   - stdlib / native: FastAPI, Pydantic, DuckDB or the standard library
     already does it; a dependency doing what a few lines can do
   - yagni: interface with one implementation, factory with one product,
     wrapper that only passes calls through
   - merge: near-copies that must change together
   - split: one function or class doing several unrelated jobs, so it is
     hard to read or test. Split by job, never by line count, and never into
     helpers that exist only to make a function shorter.

## 3. Check before you report

- Every finding needs a concrete case: "this request or this situation leads
  to this wrong result". No case, no finding. When you can, show it with a
  test or a request against `uv run serve`.
- Before calling code unused, grep the whole tree for it, including tests,
  scripts, docs, Docker, Kubernetes and CI.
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

Start with `What this repo does:` in two or three sentences, and the load
you assumed.

Then the findings in three groups, most important first, skip empty groups:
- **Must fix:** bug, broken layer rule, security, data loss, breaks at the
  expected load.
- **Should fix:** risky code without a test, real slowness, duplication, a
  function that mixes jobs, code that should not exist.
- **Nice to have:** small speed-ups, shorter forms.

Number findings across all groups, so the user can say "fix 2 and 5". At
most 20 findings; if you left smaller ones out, say how many.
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
- `Verdict:` one line: healthy, or what to fix first.
- `Lean: -<N> lines, -<M> dependencies possible.` when lean findings exist.
- `Not checked:` the parts you did not read or could not run.

Nothing found: `What this repo does:`, then `Healthy. Nothing to fix.` and
one line on what you checked.

One-shot report, changes no code.
