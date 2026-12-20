"""
API QA

End-to-end checks against the live API, over real HTTP. The tests run in file order and each
section builds on the state the previous ones left (users created, tokens issued), like a
person walking through the API. Each test is one section of the report.
"""

from __future__ import annotations

import re
from typing import Any, Final

from playwright.sync_api import APIRequestContext, APIResponse

from .conftest import Server
from .report import QaReport

STATE: Final[dict[str, str]] = {}
PEOPLE: Final[dict[str, dict[str, str]]] = {
    "alice": {"name": "Alice Silva", "email": "alice@example.com", "password": "Alice@123"},
    "bob": {"name": "Bob Santos", "email": "bob@example.com", "password": "Bob@12345"},
    "carol": {"name": "Carol Pereira", "email": "carol@example.com", "password": "Carol@123"},
    "dora": {"name": "Dora Lima", "email": "dora@example.com", "password": "Dora@1234"},
}
MAX_ATTEMPTS: Final[int] = 5  # the server's MAX_LOGIN_ATTEMPTS
MISSING_ID: Final[str] = "00000000-0000-0000-0000-000000000000"
UUID: Final[re.Pattern[str]] = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
)


def login(api: APIRequestContext, email: str, password: str) -> APIResponse:
    """
    Post the OAuth2 password form.

    Args:
        api (APIRequestContext): The HTTP client.
        email (str): Sent as `username`.
        password (str): The password.

    Returns:
        APIResponse: The response.
    """
    return api.post("/auth/token", form={"username": email, "password": password})


def bearer(token: str) -> dict[str, str]:
    """
    Build the Authorization header for a token.

    Args:
        token (str): The access token (or anything sent as one).

    Returns:
        dict[str, str]: The header.
    """
    return {"Authorization": f"Bearer {token}"}


def detail(response: APIResponse) -> str:
    """
    Return the `detail` of an error response, with user ids shortened to {id}.

    Args:
        response (APIResponse): The response.

    Returns:
        str: The detail, or an empty string.
    """
    body: Any = response.json()

    if isinstance(body, dict) and isinstance(body.get("detail"), str):
        return UUID.sub("{id}", str(body["detail"]))

    return "validation errors" if response.status == 422 else ""


def admin(api: APIRequestContext, server: Server) -> dict[str, str]:
    """
    Log in as the admin the server was started with.

    Args:
        api (APIRequestContext): The HTTP client.
        server (Server): The running API.

    Returns:
        dict[str, str]: The admin's Authorization header.
    """
    return bearer(login(api, server.admin_email, server.admin_password).json()["access_token"])


def test_health(api: APIRequestContext, report: QaReport) -> None:
    """
    The liveness and readiness checks are public, and the database answers.

    Args:
        api (APIRequestContext): The HTTP client.
        report (QaReport): The QA report.
    """
    report.section("Health")
    response: APIResponse = api.get("/health")

    report.check("GET", "/health", response.status, 200, str(response.json()))

    ready: APIResponse = api.get("/health/ready")
    report.check("GET", "/health/ready (queries the database)", ready.status, 200)


def test_login(api: APIRequestContext, server: Server, report: QaReport) -> None:
    """
    OAuth2 password login, without revealing which emails exist.

    Args:
        api (APIRequestContext): The HTTP client.
        server (Server): The running API.
        report (QaReport): The QA report.
    """
    report.section("POST /auth/token — login")

    ok: APIResponse = login(api, server.admin_email, server.admin_password)
    body: dict[str, Any] = ok.json()
    report.check(
        "POST",
        "Admin, valid credentials (form)",
        ok.status,
        200,
        f"{body['token_type']} pair, expires_in {body['expires_in']}",
    )

    wrong: APIResponse = login(api, server.admin_email, "Wrong@1234")
    report.check("POST", "Wrong password", wrong.status, 401, detail(wrong))

    unknown: APIResponse = login(api, "nobody@example.com", "Wrong@1234")
    report.check(
        "POST",
        "Unknown email — same answer as wrong password",
        unknown.status,
        401 if unknown.json() == wrong.json() else 0,
        detail(unknown),
    )

    overlong: APIResponse = login(api, server.admin_email, "A" * 100)
    report.check(
        "POST",
        "Password over bcrypt's 72 bytes — a wrong password, not a 500",
        overlong.status,
        401 if overlong.json() == wrong.json() else 0,
        detail(overlong),
    )

    as_json: APIResponse = api.post(
        "/auth/token", data={"username": server.admin_email, "password": server.admin_password}
    )
    report.check("POST", "JSON body instead of the form", as_json.status, 422, detail(as_json))

    old: APIResponse = api.post("/login", data={"email": server.admin_email, "password": "x"})
    report.check("POST", "/login (v1 route, removed)", old.status, 404)


def test_tokens(api: APIRequestContext, server: Server, report: QaReport) -> None:
    """
    Refresh rotation, reuse detection and logout.

    Args:
        api (APIRequestContext): The HTTP client.
        server (Server): The running API.
        report (QaReport): The QA report.
    """
    report.section("Tokens — refresh and logout")

    first: str = login(api, server.admin_email, server.admin_password).json()["refresh_token"]
    rotated: APIResponse = api.post("/auth/refresh", data={"refresh_token": first})
    report.check("POST", "/auth/refresh", rotated.status, 200, "new pair, old token spent")

    reused: APIResponse = api.post("/auth/refresh", data={"refresh_token": first})
    report.check("POST", "/auth/refresh with the spent token (reuse)", reused.status, 401)

    family: APIResponse = api.post(
        "/auth/refresh", data={"refresh_token": rotated.json()["refresh_token"]}
    )
    report.check(
        "POST",
        "/auth/refresh with the token rotated before the reuse",
        family.status,
        401,
        "reuse revoked every session",
    )

    session: dict[str, Any] = login(api, server.admin_email, server.admin_password).json()
    other: dict[str, Any] = login(api, server.admin_email, server.admin_password).json()
    logout: APIResponse = api.post("/auth/logout", data={"refresh_token": session["refresh_token"]})
    report.check("POST", "/auth/logout", logout.status, 204)

    after: APIResponse = api.post("/auth/refresh", data={"refresh_token": session["refresh_token"]})
    report.check("POST", "/auth/refresh after logout", after.status, 401)

    untouched: APIResponse = api.post(
        "/auth/refresh", data={"refresh_token": other["refresh_token"]}
    )
    report.check(
        "POST",
        "/auth/refresh in the other session",
        untouched.status,
        200,
        "a logged out token is no reuse",
    )

    spent_logout: APIResponse = api.post(
        "/auth/logout", data={"refresh_token": other["refresh_token"]}
    )
    report.check("POST", "/auth/logout with the spent token (reuse)", spent_logout.status, 204)

    successor: APIResponse = api.post(
        "/auth/refresh", data={"refresh_token": untouched.json()["refresh_token"]}
    )
    report.check(
        "POST",
        "/auth/refresh with the token rotated before that logout",
        successor.status,
        401,
        "a logout with a spent token ends every session",
    )


def test_bad_bearer_tokens(api: APIRequestContext, server: Server, report: QaReport) -> None:
    """
    A protected route refuses a missing, malformed, tampered or wrong bearer token.

    Args:
        api (APIRequestContext): The HTTP client.
        server (Server): The running API.
        report (QaReport): The QA report.
    """
    report.section("Tokens — bad bearer tokens")

    session: dict[str, Any] = login(api, server.admin_email, server.admin_password).json()

    missing: APIResponse = api.get("/users/me")
    report.check(
        "GET",
        "/users/me without a token",
        missing.status,
        401,
        f"WWW-Authenticate: {missing.headers.get('www-authenticate')}",
    )

    garbage: APIResponse = api.get("/users/me", headers=bearer("not-a-jwt"))
    report.check("GET", "/users/me with a malformed token", garbage.status, 401)

    tampered_token: str = session["access_token"][:-3] + (
        "AAA" if not session["access_token"].endswith("AAA") else "BBB"
    )
    tampered: APIResponse = api.get("/users/me", headers=bearer(tampered_token))
    report.check("GET", "/users/me with a tampered signature", tampered.status, 401)

    as_access: APIResponse = api.get("/users/me", headers=bearer(session["refresh_token"]))
    report.check("GET", "/users/me with a refresh token as bearer", as_access.status, 401)


def test_create_users(api: APIRequestContext, server: Server, report: QaReport) -> None:
    """
    An admin creates users and another admin; bad payloads are refused.

    Args:
        api (APIRequestContext): The HTTP client.
        server (Server): The running API.
        report (QaReport): The QA report.
    """
    report.section("POST /users — create user (admin)")
    headers: dict[str, str] = admin(api, server)

    for key in ("alice", "bob", "carol"):
        person: dict[str, str] = PEOPLE[key]
        created: APIResponse = api.post("/users", data=person, headers=headers)
        report.check(
            "POST",
            f"{person['name']} — {person['email']}",
            created.status,
            201 if created.json().get("role") == "user" else 0,
            f"role: {created.json().get('role')}",
        )
        STATE[key] = created.json()["id"]

    dora: APIResponse = api.post(
        "/users", data={**PEOPLE["dora"], "role": "admin"}, headers=headers
    )
    report.check(
        "POST",
        "Dora Lima — role admin",
        dora.status,
        201 if dora.json().get("role") == "admin" else 0,
        f"role: {dora.json().get('role')}",
    )
    STATE["dora"] = dora.json()["id"]

    duplicate: APIResponse = api.post(
        "/users", data={**PEOPLE["alice"], "name": "Alice Outra"}, headers=headers
    )
    report.check(
        "POST", "Duplicate email (alice@example.com)", duplicate.status, 409, detail(duplicate)
    )

    invalid: APIResponse = api.post(
        "/users",
        data={"name": "Al", "email": "not-an-email", "password": "weak"},
        headers=headers,
    )
    report.check(
        "POST", "Invalid payload (short name, bad email, weak password)", invalid.status, 422
    )

    keys: set[str] = {key for error in invalid.json()["detail"] for key in error}
    quoted: bool = any(value in invalid.text() for value in ("not-an-email", "weak"))
    report.check(
        "POST",
        "Invalid payload — the answer does not repeat the input",
        invalid.status,
        422 if keys == {"type", "loc", "msg"} and not quoted else 0,
        f"each error has {', '.join(sorted(keys))}",
    )

    role: APIResponse = api.post(
        "/users",
        data={
            "name": "Eva Rocha",
            "email": "eva@example.com",
            "password": "Eva@12345",
            "role": "root",
        },
        headers=headers,
    )
    report.check("POST", "Unknown role (root)", role.status, 422)

    wide: APIResponse = api.post(
        "/users",
        data={
            "name": "Eva Rocha",
            "email": "eva@example.com",
            "password": "Aa1!" + "\U0001f600" * 28,
        },
        headers=headers,
    )
    report.check("POST", "Password of 32 characters but 116 bytes", wide.status, 422)


def test_list_and_fetch(api: APIRequestContext, server: Server, report: QaReport) -> None:
    """
    An admin lists, filters and fetches users.

    Args:
        api (APIRequestContext): The HTTP client.
        server (Server): The running API.
        report (QaReport): The QA report.
    """
    report.section("GET /users — list and fetch (admin)")
    headers: dict[str, str] = admin(api, server)

    listed: APIResponse = api.get("/users", headers=headers)
    report.check(
        "GET", "/users — list all", listed.status, 200, f"total: {listed.json()['total']} users"
    )

    filtered: APIResponse = api.get("/users?name=alice", headers=headers)
    names: list[str] = [user["name"] for user in filtered.json()["users"]]
    report.check(
        "GET",
        "/users?name=alice — partial name filter",
        filtered.status,
        200 if names == ["Alice Silva"] else 0,
        f"total: {len(names)} → {names}",
    )

    fetched: APIResponse = api.get(f"/users/{STATE['alice']}", headers=headers)
    report.check(
        "GET",
        "/users/{id} — fetch by ID",
        fetched.status,
        200 if "password" not in fetched.json() else 0,
        "no password in the response",
    )

    missing: APIResponse = api.get(f"/users/{MISSING_ID}", headers=headers)
    report.check("GET", "/users/non-existing-id", missing.status, 404)


def test_update(api: APIRequestContext, server: Server, report: QaReport) -> None:
    """
    An admin updates a user; a taken email is refused.

    Args:
        api (APIRequestContext): The HTTP client.
        server (Server): The running API.
        report (QaReport): The QA report.
    """
    report.section("PUT /users/{id} — update user (admin)")
    headers: dict[str, str] = admin(api, server)

    renamed: APIResponse = api.put(
        f"/users/{STATE['alice']}", data={"name": "Alice Souza"}, headers=headers
    )
    report.check(
        "PUT",
        'Update name → "Alice Souza"',
        renamed.status,
        200 if renamed.json().get("name") == "Alice Souza" else 0,
        f"name: {renamed.json().get('name')}",
    )

    taken: APIResponse = api.put(
        f"/users/{STATE['alice']}", data={"email": PEOPLE["bob"]["email"]}, headers=headers
    )
    report.check(
        "PUT", "Update email to bob@example.com (already taken)", taken.status, 409, detail(taken)
    )


def test_role_matrix(api: APIRequestContext, report: QaReport) -> None:
    """
    A regular user gets 403 on every admin route, even on their own id; nobody gets in without
    a token.

    Args:
        api (APIRequestContext): The HTTP client.
        report (QaReport): The QA report.
    """
    report.section("Roles — a user calling admin routes")
    alice: dict[str, str] = PEOPLE["alice"]
    headers: dict[str, str] = bearer(
        login(api, alice["email"], alice["password"]).json()["access_token"]
    )
    own: str = STATE["alice"]
    calls: list[tuple[str, str]] = [
        ("GET", "/users"),
        ("POST", "/users"),
        ("GET", f"/users/{own}"),
        ("PUT", f"/users/{own}"),
        ("PATCH", f"/users/{own}/inactivate"),
        ("PATCH", f"/users/{own}/reactivate"),
        ("PATCH", f"/users/{own}/unblock"),
        ("POST", f"/users/{own}/invite"),
        ("DELETE", f"/users/{STATE['bob']}"),
    ]

    for method, path in calls:
        body: dict[str, str] | None = (
            {
                "name": "Eva Rocha",
                "email": "eva@example.com",
                "password": "Eva@12345",
                "role": "admin",
            }
            if method in {"POST", "PUT"}
            else None
        )
        response: APIResponse = api.fetch(path, method=method, data=body, headers=headers)
        label: str = path.replace(own, "{own id}").replace(STATE["bob"], "{id}")
        report.check(method, f"{label} as user", response.status, 403, detail(response))

    signup: APIResponse = api.post(
        "/users", data={"name": "Eva Rocha", "email": "eva@example.com", "password": "Eva@12345"}
    )
    report.check("POST", "/users without a token (no public sign-up)", signup.status, 401)


def test_me(api: APIRequestContext, report: QaReport) -> None:
    """
    A user reads and edits their own profile and changes their password.

    Args:
        api (APIRequestContext): The HTTP client.
        report (QaReport): The QA report.
    """
    report.section("/users/me — own profile and password")
    alice: dict[str, str] = PEOPLE["alice"]
    session: dict[str, Any] = login(api, alice["email"], alice["password"]).json()
    headers: dict[str, str] = bearer(session["access_token"])

    me: APIResponse = api.get("/users/me", headers=headers)
    report.check(
        "GET",
        "/users/me",
        me.status,
        200,
        f"{me.json().get('name')}, role: {me.json().get('role')}",
    )

    renamed: APIResponse = api.put("/users/me", data={"name": "Alice Lima"}, headers=headers)
    report.check(
        "PUT",
        '/users/me — name → "Alice Lima"',
        renamed.status,
        200 if renamed.json().get("name") == "Alice Lima" else 0,
        f"name: {renamed.json().get('name')}",
    )

    escalate: APIResponse = api.put(
        "/users/me", data={"role": "admin", "password": "Hack@1234"}, headers=headers
    )
    report.check(
        "PUT",
        "/users/me with role: admin and a password (ignored)",
        escalate.status,
        200 if escalate.json().get("role") == "user" else 0,
        f"role: {escalate.json().get('role')}",
    )

    wrong: APIResponse = api.put(
        "/users/me/password",
        data={"current_password": "Wrong@1234", "new_password": "Alice@456"},
        headers=headers,
    )
    report.check(
        "PUT", "/users/me/password — wrong current password", wrong.status, 400, detail(wrong)
    )

    changed: APIResponse = api.put(
        "/users/me/password",
        data={"current_password": alice["password"], "new_password": "Alice@456"},
        headers=headers,
    )
    report.check("PUT", "/users/me/password", changed.status, 204)

    later: dict[str, Any] = login(api, alice["email"], "Alice@456").json()
    old_refresh: APIResponse = api.post(
        "/auth/refresh", data={"refresh_token": session["refresh_token"]}
    )
    report.check(
        "POST",
        "/auth/refresh with a token from before the change",
        old_refresh.status,
        401,
        "sessions revoked",
    )

    new_refresh: APIResponse = api.post(
        "/auth/refresh", data={"refresh_token": later["refresh_token"]}
    )
    report.check(
        "POST",
        "/auth/refresh in a session from after it",
        new_refresh.status,
        200,
        "the old token did not end it",
    )

    old_password: APIResponse = login(api, alice["email"], alice["password"])
    report.check("POST", "Login with the old password", old_password.status, 401)

    new_password: APIResponse = login(api, alice["email"], "Alice@456")
    report.check("POST", "Login with the new password", new_password.status, 200)


def test_personal_tokens(api: APIRequestContext, server: Server, report: QaReport) -> None:
    """
    A personal token works where a login does, within its scope, until it is revoked.

    Args:
        api (APIRequestContext): The HTTP client.
        server (Server): The running API.
        report (QaReport): The QA report.
    """
    report.section("/users/me/tokens — personal tokens")
    headers: dict[str, str] = admin(api, server)
    created: dict[str, dict[str, Any]] = {}

    for scope in ("read", "read:write"):
        response: APIResponse = api.post(
            "/users/me/tokens", data={"name": f"QA {scope}", "scope": scope}, headers=headers
        )
        created[scope] = response.json()
        prefix: str = created[scope]["token"][:8]
        report.check(
            "POST",
            f"/users/me/tokens — scope {scope}",
            response.status,
            201 if prefix == "dum_pat_" else 0,
            f"{prefix}…, shown once",
        )

    read: dict[str, str] = bearer(created["read"]["token"])
    write: dict[str, str] = bearer(created["read:write"]["token"])
    bob: str = f"/users/{STATE['bob']}"

    for label, sent, scope in (
        ("a login", headers, None),
        ("a read token", read, "read"),
        ("a read:write token", write, "read:write"),
    ):
        profile: APIResponse = api.get("/users/me", headers=sent)
        shown: bool = profile.json().get("token_scope", "missing") == scope
        report.check(
            "GET",
            f"/users/me with {label} — token_scope",
            profile.status,
            200 if shown else 0,
            str(scope),
        )

    used: APIResponse = api.get("/users", headers=read)
    report.check("GET", "/users with a read token", used.status, 200)

    refused: APIResponse = api.put(bob, data={"name": "Bob Souza"}, headers=read)
    report.check("PUT", "/users/{id} with a read token", refused.status, 403, detail(refused))

    allowed: APIResponse = api.put(bob, data={"name": "Bob Santos"}, headers=write)
    report.check("PUT", "/users/{id} with a read:write token", allowed.status, 200)

    password: APIResponse = api.put(bob, data={"password": "Hack@1234"}, headers=write)
    report.check(
        "PUT",
        "/users/{id} with a read:write token and a password",
        password.status,
        403,
        detail(password),
    )

    login_only: list[tuple[str, str, dict[str, str] | None]] = [
        ("GET", "/users/me/tokens", None),
        ("POST", "/users/me/tokens", {"name": "Copy"}),
        ("DELETE", f"/users/me/tokens/{created['read']['id']}", None),
        (
            "PUT",
            "/users/me/password",
            {"current_password": server.admin_password, "new_password": "Hack@1234"},
        ),
        ("POST", "/users", {**PEOPLE["alice"], "email": "eva@example.com"}),
    ]

    for method, path, body in login_only:
        denied: APIResponse = api.fetch(path, method=method, data=body, headers=write)
        label: str = path.replace(created["read"]["id"], "{id}")
        report.check(method, f"{label} with a read:write token", denied.status, 403, detail(denied))

    listed: APIResponse = api.get("/users/me/tokens", headers=headers)
    tokens: list[dict[str, Any]] = listed.json()["tokens"]
    hidden: bool = not any(token["token"] in listed.text() for token in created.values())
    report.check(
        "GET",
        "/users/me/tokens — with the last use, without the tokens",
        listed.status,
        200 if hidden and all(token["last_used_at"] for token in tokens) else 0,
        f"{len(tokens)} tokens",
    )

    path = f"/users/me/tokens/{created['read']['id']}"
    other: dict[str, str] = bearer(
        login(api, PEOPLE["alice"]["email"], "Alice@456").json()["access_token"]
    )
    foreign: APIResponse = api.delete(path, headers=other)
    report.check(
        "DELETE", "/users/me/tokens/{id} of another user", foreign.status, 404, detail(foreign)
    )

    revoked: APIResponse = api.delete(path, headers=headers)
    report.check("DELETE", "/users/me/tokens/{id}", revoked.status, 204)

    after: APIResponse = api.get("/users/me", headers=read)
    report.check("GET", "/users/me with the revoked token", after.status, 401, detail(after))


def test_invites(api: APIRequestContext, server: Server, report: QaReport) -> None:
    """
    A user created without a password sets one with an invite that only a logged in admin can ask
    for, and that works once.

    Args:
        api (APIRequestContext): The HTTP client.
        server (Server): The running API.
        report (QaReport): The QA report.
    """
    report.section("Users without a password, and invites")
    headers: dict[str, str] = admin(api, server)
    write: dict[str, str] = bearer(
        api.post(
            "/users/me/tokens", data={"name": "QA invites", "scope": "read:write"}, headers=headers
        ).json()["token"]
    )
    email: str = "pia@example.com"

    created: APIResponse = api.post(
        "/users", data={"name": "Pia Nunes", "email": email}, headers=write
    )
    report.check(
        "POST",
        "/users without a password, with a read:write token",
        created.status,
        201 if created.json().get("is_pending") and "dum_inv_" not in created.text() else 0,
        "is_pending: true, no invite in the answer",
    )
    path: str = f"/users/{created.json()['id']}"

    denied: APIResponse = api.post(f"{path}/invite", headers=write)
    report.check(
        "POST", "/users/{id}/invite with a read:write token", denied.status, 403, detail(denied)
    )

    statuses: list[int] = [login(api, email, "Wrong@1234").status for _ in range(MAX_ATTEMPTS)]
    still: APIResponse = api.get(path, headers=headers)
    report.attempts(statuses, [401] * MAX_ATTEMPTS)
    report.check(
        "GET",
        f"Pending user after {MAX_ATTEMPTS} wrong passwords",
        still.status,
        200 if still.json().get("is_blocked") is False else 0,
        "not blocked",
    )

    first: APIResponse = api.post(f"{path}/invite", headers=headers)
    second: APIResponse = api.post(f"{path}/invite", headers=headers)
    invite: str = second.json()["invite"]
    report.check(
        "POST",
        "/users/{id}/invite as a logged in admin",
        second.status,
        201 if invite.startswith("dum_inv_") else 0,
        f"{invite[:8]}…, shown once",
    )

    def accept(value: str, password: str = "Pia@12345") -> APIResponse:
        """
        Accept an invite.

        Args:
            value (str): The invite.
            password (str): The new password.

        Returns:
            APIResponse: The response.
        """
        return api.post("/auth/accept-invite", data={"invite": value, "password": password})

    unknown: APIResponse = accept("dum_inv_" + "x" * 43)
    report.check(
        "POST", "/auth/accept-invite — unknown invite", unknown.status, 400, detail(unknown)
    )

    replaced: APIResponse = accept(first.json()["invite"])
    report.check(
        "POST",
        "/auth/accept-invite — replaced invite, same answer",
        replaced.status,
        400 if replaced.json() == unknown.json() else 0,
        detail(replaced),
    )

    weak: APIResponse = accept(invite, "weak")
    report.check("POST", "/auth/accept-invite — weak password", weak.status, 422, detail(weak))

    accepted: APIResponse = accept(invite)
    report.check("POST", "/auth/accept-invite", accepted.status, 204, "the 422 did not spend it")

    again: APIResponse = accept(invite, "Hack@1234")
    report.check(
        "POST",
        "/auth/accept-invite — used invite, same answer",
        again.status,
        400 if again.json() == unknown.json() else 0,
        detail(again),
    )

    entered: APIResponse = login(api, email, "Pia@12345")
    report.check("POST", "Login with the chosen password", entered.status, 200)

    late: APIResponse = api.post(f"{path}/invite", headers=headers)
    report.check(
        "POST", "/users/{id}/invite once they have a password", late.status, 409, detail(late)
    )


def test_manage_state(api: APIRequestContext, server: Server, report: QaReport) -> None:
    """
    Inactivating cuts access at once, even for a token issued before; reactivating restores it.

    Args:
        api (APIRequestContext): The HTTP client.
        server (Server): The running API.
        report (QaReport): The QA report.
    """
    report.section("PATCH — manage user state (admin)")
    headers: dict[str, str] = admin(api, server)
    bob: dict[str, str] = PEOPLE["bob"]
    bob_headers: dict[str, str] = bearer(
        login(api, bob["email"], bob["password"]).json()["access_token"]
    )

    inactive: APIResponse = api.patch(f"/users/{STATE['bob']}/inactivate", headers=headers)
    report.check(
        "PATCH",
        "/users/{id}/inactivate",
        inactive.status,
        200 if inactive.json().get("is_active") is False else 0,
        f"is_active: {str(inactive.json().get('is_active')).lower()}",
    )

    token_after: APIResponse = api.get("/users/me", headers=bob_headers)
    report.check(
        "GET",
        "/users/me with a token issued before inactivation",
        token_after.status,
        403,
        detail(token_after),
    )

    wrong_after: APIResponse = login(api, bob["email"], "Wrong@1234")
    report.check(
        "POST",
        "Inactive user, wrong password — same 401 as an unknown email",
        wrong_after.status,
        401,
        detail(wrong_after),
    )

    login_after: APIResponse = login(api, bob["email"], bob["password"])
    report.check(
        "POST",
        "Inactive user, right password",
        login_after.status,
        403,
        detail(login_after),
    )

    active: APIResponse = api.patch(f"/users/{STATE['bob']}/reactivate", headers=headers)
    report.check(
        "PATCH",
        "/users/{id}/reactivate",
        active.status,
        200 if active.json().get("is_active") is True else 0,
        f"is_active: {str(active.json().get('is_active')).lower()}",
    )

    back: APIResponse = login(api, bob["email"], bob["password"])
    report.check("POST", "Login after reactivation", back.status, 200, "access restored")


def test_lockout(api: APIRequestContext, server: Server, report: QaReport) -> None:
    """
    Five wrong passwords block the user (each one gets 401); only the right password then gets
    403, and an admin unblocks them.

    Args:
        api (APIRequestContext): The HTTP client.
        server (Server): The running API.
        report (QaReport): The QA report.
    """
    report.section("Auto-lockout after failed attempts — carol@example.com (max = 5)")
    carol: dict[str, str] = PEOPLE["carol"]
    statuses: list[int] = [login(api, carol["email"], "Wrong@1234").status for _ in range(5)]

    report.attempts(statuses, [401, 401, 401, 401, 401])

    wrong: APIResponse = login(api, carol["email"], "Wrong@1234")
    report.check(
        "POST",
        "6th attempt (wrong password, user is now blocked) — still 401",
        wrong.status,
        401,
        detail(wrong),
    )

    blocked: APIResponse = login(api, carol["email"], carol["password"])
    report.check(
        "POST",
        "7th attempt (correct password, user is now blocked)",
        blocked.status,
        403,
        detail(blocked),
    )

    unblocked: APIResponse = api.patch(
        f"/users/{STATE['carol']}/unblock", headers=admin(api, server)
    )
    report.check(
        "PATCH",
        "/users/{id}/unblock",
        unblocked.status,
        200,
        f"is_blocked: {str(unblocked.json().get('is_blocked')).lower()}",
    )

    back: APIResponse = login(api, carol["email"], carol["password"])
    report.check("POST", "Login after unblock", back.status, 200, "access restored")


def test_lockout_by_password_change(
    api: APIRequestContext, server: Server, report: QaReport
) -> None:
    """
    Wrong current passwords on a password change count as wrong logins: five block the user (each
    one gets 400), the same access token then gets 403, and an admin unblocks them.

    Args:
        api (APIRequestContext): The HTTP client.
        server (Server): The running API.
        report (QaReport): The QA report.
    """
    report.section("Auto-lockout through wrong current passwords — carol@example.com (max = 5)")
    carol: dict[str, str] = PEOPLE["carol"]
    headers: dict[str, str] = bearer(
        login(api, carol["email"], carol["password"]).json()["access_token"]
    )
    statuses: list[int] = [
        api.put(
            "/users/me/password",
            data={"current_password": "Wrong@1234", "new_password": "Carol@456"},
            headers=headers,
        ).status
        for _ in range(5)
    ]

    report.attempts(statuses, [400, 400, 400, 400, 400])

    token_after: APIResponse = api.get("/users/me", headers=headers)
    report.check(
        "GET",
        "/users/me with the same token, user is now blocked",
        token_after.status,
        403,
        detail(token_after),
    )

    blocked: APIResponse = login(api, carol["email"], carol["password"])
    report.check("POST", "Login with the right password, user is now blocked", blocked.status, 403)

    unblocked: APIResponse = api.patch(
        f"/users/{STATE['carol']}/unblock", headers=admin(api, server)
    )
    report.check(
        "PATCH",
        "/users/{id}/unblock",
        unblocked.status,
        200,
        f"is_blocked: {str(unblocked.json().get('is_blocked')).lower()}",
    )

    back: APIResponse = login(api, carol["email"], carol["password"])
    report.check("POST", "Login after unblock", back.status, 200, "access restored")


def test_last_admin(api: APIRequestContext, server: Server, report: QaReport) -> None:
    """
    With two admins one can go; the last usable admin cannot be removed, nor locked out by wrong
    passwords.

    Args:
        api (APIRequestContext): The HTTP client.
        server (Server): The running API.
        report (QaReport): The QA report.
    """
    report.section("Last admin protection")
    headers: dict[str, str] = admin(api, server)
    me: str = api.get("/users/me", headers=headers).json()["id"]

    demoted: APIResponse = api.put(
        f"/users/{STATE['dora']}", data={"role": "user"}, headers=headers
    )
    report.check(
        "PUT",
        "Demote Dora (another admin exists)",
        demoted.status,
        200 if demoted.json().get("role") == "user" else 0,
        f"role: {demoted.json().get('role')}",
    )

    pending: APIResponse = api.post(
        "/users",
        data={"name": "Otto Admin", "email": "otto@example.com", "role": "admin"},
        headers=headers,
    )
    report.check(
        "POST",
        "Create a pending admin, who does not count",
        pending.status,
        201 if pending.json().get("is_pending") is True else 0,
        "no password yet",
    )

    for method, path, label in [
        ("PATCH", f"/users/{me}/inactivate", "Inactivate the last admin"),
        ("DELETE", f"/users/{me}", "Delete the last admin"),
        ("PUT", f"/users/{me}", "Demote the last admin"),
    ]:
        body: dict[str, str] | None = {"role": "user"} if method == "PUT" else None
        response: APIResponse = api.fetch(path, method=method, data=body, headers=headers)
        report.check(method, label, response.status, 409, detail(response))

    statuses: list[int] = [
        login(api, server.admin_email, "Wrong@1234").status for _ in range(MAX_ATTEMPTS + 1)
    ]
    report.attempts(statuses, [401] * (MAX_ATTEMPTS + 1))

    still_in: APIResponse = login(api, server.admin_email, server.admin_password)
    report.check(
        "POST",
        f"Last admin, right password after {MAX_ATTEMPTS + 1} wrong ones",
        still_in.status,
        200,
        "never blocked",
    )


def test_delete(api: APIRequestContext, server: Server, report: QaReport) -> None:
    """
    Deleting removes the user and their access.

    Args:
        api (APIRequestContext): The HTTP client.
        server (Server): The running API.
        report (QaReport): The QA report.
    """
    report.section("DELETE /users/{id} (admin)")
    headers: dict[str, str] = admin(api, server)
    carol: dict[str, str] = PEOPLE["carol"]
    carol_session: dict[str, Any] = login(api, carol["email"], carol["password"]).json()

    deleted: APIResponse = api.delete(f"/users/{STATE['carol']}", headers=headers)
    report.check("DELETE", "Delete Carol Pereira", deleted.status, 204)

    gone: APIResponse = api.get(f"/users/{STATE['carol']}", headers=headers)
    report.check("GET", "GET after delete — confirms removal", gone.status, 404)

    token: APIResponse = api.get("/users/me", headers=bearer(carol_session["access_token"]))
    report.check("GET", "/users/me with the deleted user's token", token.status, 401)

    refresh: APIResponse = api.post(
        "/auth/refresh", data={"refresh_token": carol_session["refresh_token"]}
    )
    report.check("POST", "/auth/refresh with the deleted user's token", refresh.status, 401)

    missing: APIResponse = api.delete(f"/users/{MISSING_ID}", headers=headers)
    report.check("DELETE", "Non-existing ID", missing.status, 404)
