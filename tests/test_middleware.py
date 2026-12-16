"""
Middleware Tests

The security headers on JSON responses, on token responses, on errors, and on the Swagger UI
pages, which must still load their assets from the CDN. And the limit on the size of a body, whose
other cases are in api/cases/http.json.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Final

from fastapi.testclient import TestClient
from httpx2 import Response
from pytest import mark

from dummy_user_manager.api.middleware import API_CONTENT_SECURITY_POLICY, MAX_BODY_BYTES
from dummy_user_manager.repositories import UserRepository
from dummy_user_manager.schemas import UserResponse
from dummy_user_manager.services import TokenService

from .conftest import TEST_SETTINGS, USER_PASSWORD

COMMON_HEADERS: Final[dict[str, str]] = {
    "x-content-type-options": "nosniff",
    "x-frame-options": "DENY",
    "referrer-policy": "no-referrer",
}


def assert_common_headers(response: Response) -> None:
    """
    Assert the headers every response must carry.

    Args:
        response (Response): The HTTP response.
    """
    for name, value in COMMON_HEADERS.items():
        assert response.headers[name] == value


def test_health_gets_headers_and_csp_but_may_be_cached(client: TestClient) -> None:
    """
    A public JSON response gets the common headers and the strict CSP, and no `no-store`.
    """
    response: Response = client.get("/health")

    assert response.status_code == 200
    assert_common_headers(response)
    assert response.headers["content-security-policy"] == API_CONTENT_SECURITY_POLICY
    assert "cache-control" not in response.headers


def test_token_response_is_not_stored(client: TestClient, user: UserResponse) -> None:
    """
    The login response carries tokens, so it gets `Cache-Control: no-store`.
    """
    response: Response = client.post(
        "/auth/token", data={"username": user.email, "password": USER_PASSWORD}
    )

    assert response.status_code == 200
    assert_common_headers(response)
    assert response.headers["cache-control"] == "no-store"


@mark.parametrize("path", ["/users", "/users/me", "/auth/refresh"])
def test_errors_get_headers_too(client: TestClient, path: str) -> None:
    """
    Error responses (401 and 422 here) under /users and /auth get every header as well.
    """
    response: Response = (
        client.post(path, json={}) if path.startswith("/auth/") else client.get(path)
    )

    assert response.status_code in (401, 422)
    assert_common_headers(response)
    assert response.headers["content-security-policy"] == API_CONTENT_SECURITY_POLICY
    assert response.headers["cache-control"] == "no-store"


def test_redirect_keeps_the_address_of_the_client(client: TestClient) -> None:
    """
    A slash too many goes to a path only. A host sent by the client does not come back in it, and
    neither does the scheme, which is wrong behind a proxy.
    """
    response: Response = client.post(
        "/auth/token/?a=1&b=%2F", headers={"Host": "evil.example.com"}, follow_redirects=False
    )

    assert response.status_code == 307
    assert response.headers["location"] == "/auth/token?a=1&b=%2F"


@mark.parametrize("path", ["/docs", "/redoc", "/docs/oauth2-redirect"])
def test_html_docs_have_no_csp(client: TestClient, path: str) -> None:
    """
    Swagger UI and ReDoc load JS and CSS from a CDN: they get no CSP, but the other headers.
    """
    response: Response = client.get(path)

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert_common_headers(response)
    assert "content-security-policy" not in response.headers


def test_openapi_schema_gets_headers(client: TestClient) -> None:
    """
    The OpenAPI schema is JSON, so the strict CSP does not affect Swagger UI fetching it.
    """
    response: Response = client.get("/openapi.json")

    assert response.status_code == 200
    assert_common_headers(response)
    assert response.headers["content-security-policy"] == API_CONTENT_SECURITY_POLICY


@mark.parametrize(
    ("path", "content_type"),
    [
        ("/auth/refresh", "application/json"),
        ("/auth/token", "application/x-www-form-urlencoded"),
        ("/auth/token", "multipart/form-data; boundary=XX"),
    ],
)
def test_body_that_does_not_say_its_size(client: TestClient, path: str, content_type: str) -> None:
    """
    A chunked body is counted as it is read, in JSON and in both forms.
    """

    def parts() -> Iterator[bytes]:
        """
        Give the body in parts, so that the client cannot say its size.

        Yields:
            bytes: The limit, and then one byte more.
        """
        yield b"x" * MAX_BODY_BYTES
        yield b"x"

    response: Response = client.post(path, content=parts(), headers={"Content-Type": content_type})

    assert response.status_code == 413
    assert response.json() == {"detail": "The request body is over 16 KB."}
    assert_common_headers(response)


def test_refused_body_changes_nothing(
    client: TestClient,
    repository: UserRepository,
    token_service: TokenService,
    admin: UserResponse,
    user: UserResponse,
) -> None:
    """
    A route that reads no body is not run when one is too large: a 413 means that nothing was done.
    """
    token: str = (
        TokenService(TEST_SETTINGS, token_service.repository).issue_pair(admin).access_token
    )
    response: Response = client.patch(
        f"/users/{user.id}/inactivate",
        content=b"x" * (MAX_BODY_BYTES + 1),
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 413
    assert repository.get_by_id(user.id)["is_active"]
