"""
Error Response Tests

The answer to an unhandled exception.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from fastapi.testclient import TestClient
from httpx2 import Response
from pytest import MonkeyPatch, fixture, raises

from dummy_user_manager.db import Database
from dummy_user_manager.main import app

from .conftest import USER_PASSWORD


@fixture()
def broken_client(client: TestClient, monkeypatch: MonkeyPatch) -> Iterator[TestClient]:
    """
    A client of an app whose database fails in a way no route expects, and that answers 500 as a
    server would, instead of raising in the test.

    Args:
        client (TestClient): Test client fixture, for its overrides.
        monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.

    Yields:
        TestClient: The client.
    """

    def fail(*_: Any) -> None:
        """
        Fail as a bug would.

        Args:
            *_ (Any): Ignored.

        Raises:
            RuntimeError: Always.
        """
        raise RuntimeError("secret detail")

    monkeypatch.setattr(Database, "connection", fail)

    yield TestClient(app, raise_server_exceptions=False)


def test_unhandled_error_gets_the_security_headers(
    broken_client: TestClient, client: TestClient
) -> None:
    """
    An unhandled exception is a 500 with every security header and without its message; the
    exception still reaches the server, which logs it.
    """
    form: dict[str, str] = {"username": "bia@example.com", "password": USER_PASSWORD}
    response: Response = broken_client.post("/auth/token", data=form)

    assert response.status_code == 500
    assert response.text == "Internal Server Error"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers["content-security-policy"].startswith("default-src 'none'")
    assert response.headers["cache-control"] == "no-store"

    with raises(RuntimeError, match="secret detail"):
        client.post("/auth/token", data=form)
