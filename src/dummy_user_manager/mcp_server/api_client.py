"""
API Client

The MCP server's only way to the data: an HTTP client of the REST API, signed in with the
configured account. It never imports the services or the repositories and never connects to the
database, so every rule (roles, lockout, what a response may contain) stays enforced by the API.
"""

from __future__ import annotations

from typing import Any, Final

from anyio import Lock
from httpx2 import AsyncBaseTransport, AsyncClient, HTTPError, Response
from loguru import logger

from dummy_user_manager.schemas import TokenResponse

from .config import McpSettings

TIMEOUT_SECONDS: Final[float] = 10.0
UNREACHABLE: Final[int] = 0


class ApiError(Exception):
    """
    Raised when the API cannot be reached or answers with an error.
    """

    def __init__(self, status_code: int, message: str) -> None:
        """
        Initialize ApiError with the HTTP status and a message safe to show to the model.

        Args:
            status_code (int): The HTTP status, or 0 when the API could not be reached.
            message (str): What went wrong, without tokens or internals.
        """
        self.status_code: int = status_code

        super().__init__(message)


def _error_from(response: Response) -> ApiError:
    """
    Build an ApiError from an error response, keeping only the API's public `detail`.

    Args:
        response (Response): A response with a 4xx or 5xx status.

    Returns:
        ApiError: The error, with the API's detail when it is a plain string.
    """
    status_code: int = response.status_code

    if status_code >= 500:
        return ApiError(status_code, f"The API failed with status {status_code}.")

    detail: object = None

    try:
        detail = response.json().get("detail")
    except (ValueError, AttributeError):
        pass

    if not isinstance(detail, str):
        detail = f"The API rejected the request with status {status_code}."

    return ApiError(status_code, detail)


class ApiClient:
    """
    Signs in to the REST API and sends authenticated GET requests.

    The tokens live in memory only. On a 401 the client refreshes the pair once and retries; if
    the refresh fails it signs in again. A sign-in that the API rejects is never retried until
    the process restarts, so a wrong password cannot lock the account by itself.
    """

    def __init__(self, settings: McpSettings, transport: AsyncBaseTransport | None = None) -> None:
        """
        Initialize the client. Nothing is sent until the first request.

        Args:
            settings (McpSettings): The API URL and the account to sign in with.
            transport (AsyncBaseTransport | None): A custom transport, for tests.
        """
        self._settings: McpSettings = settings
        self._http: AsyncClient = AsyncClient(
            base_url=settings.api_url, transport=transport, timeout=TIMEOUT_SECONDS
        )
        self._access_token: str | None = None
        self._refresh_token: str | None = None
        self._sign_in_refused: bool = False
        self._lock: Lock = Lock()

    async def get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        """
        Send an authenticated GET request and return the JSON body.

        Args:
            path (str): The API path, such as /users/me.
            params (dict[str, Any] | None): Query parameters; None values are dropped.

        Returns:
            Any: The decoded JSON body.

        Raises:
            ApiError: If the API cannot be reached, refuses the account or answers an error.
        """
        query: dict[str, Any] = {k: v for k, v in (params or {}).items() if v is not None}
        token: str = await self._current_token()
        response: Response = await self._send("GET", path, token, params=query)

        if response.status_code == 401:
            token = await self._renew(token)
            response = await self._send("GET", path, token, params=query)

        if response.is_error:
            raise _error_from(response)

        return response.json()

    async def aclose(self) -> None:
        """
        Revoke the refresh token (best effort) and close the HTTP client.
        """
        if self._refresh_token is not None:
            try:
                await self._http.post("/auth/logout", json={"refresh_token": self._refresh_token})
            except HTTPError:
                pass

        self._access_token = None
        self._refresh_token = None

        await self._http.aclose()

    async def _send(
        self, method: str, path: str, token: str | None = None, **kwargs: Any
    ) -> Response:
        """
        Send a request, turning a network failure into an ApiError.

        Args:
            method (str): The HTTP method.
            path (str): The API path.
            token (str | None): The access token to send as a bearer, if any.
            **kwargs (Any): Passed on to httpx (params, data, json).

        Returns:
            Response: The response, whatever its status.

        Raises:
            ApiError: If the API cannot be reached.
        """
        headers: dict[str, str] = {"Authorization": f"Bearer {token}"} if token else {}

        try:
            return await self._http.request(method, path, headers=headers, **kwargs)
        except HTTPError as exception:
            raise ApiError(
                UNREACHABLE, f"Cannot reach the API at {self._settings.api_url}."
            ) from exception

    async def _current_token(self) -> str:
        """
        Return the access token, signing in first when there is none.

        Returns:
            str: The access token.
        """
        async with self._lock:
            if self._access_token is None:
                await self._sign_in()

            assert self._access_token is not None

            return self._access_token

    async def _renew(self, stale_token: str) -> str:
        """
        Replace an access token the API refused: refresh, or sign in again if that fails.

        Args:
            stale_token (str): The token the API just answered 401 to.

        Returns:
            str: A new access token.
        """
        async with self._lock:
            if self._access_token is not None and self._access_token != stale_token:
                return self._access_token  # another call already renewed it

            if not await self._refresh():
                await self._sign_in()

            assert self._access_token is not None

            return self._access_token

    async def _sign_in(self) -> None:
        """
        Sign in with the configured email and password and keep the token pair.

        Raises:
            ApiError: If the API refuses the account, now or in an earlier attempt.
        """
        if self._sign_in_refused:
            raise ApiError(
                401,
                "The API refused the MCP server's account. Fix DUM_API_EMAIL or "
                "DUM_API_PASSWORD (or the account) and restart the MCP server.",
            )

        response: Response = await self._send(
            "POST",
            "/auth/token",
            data={"username": self._settings.email, "password": self._settings.password},
        )

        if response.status_code in {401, 403}:
            self._sign_in_refused = True
            logger.warning(
                "MCP server sign-in refused — email='{}', status={}.",
                self._settings.email,
                response.status_code,
            )

        if response.is_error:
            raise _error_from(response)

        self._keep(response)
        logger.info("MCP server signed in to the API.")

    async def _refresh(self) -> bool:
        """
        Exchange the refresh token for a new pair.

        Returns:
            bool: True if the pair was renewed, False if there was no usable refresh token.
        """
        refresh_token: str | None = self._refresh_token

        self._access_token = None
        self._refresh_token = None

        if refresh_token is None:
            return False

        response: Response = await self._send(
            "POST", "/auth/refresh", json={"refresh_token": refresh_token}
        )

        if response.is_error:
            return False

        self._keep(response)

        return True

    def _keep(self, response: Response) -> None:
        """
        Keep the token pair of a login or refresh response, in memory only.

        Args:
            response (Response): A successful /auth/token or /auth/refresh response.
        """
        tokens: TokenResponse = TokenResponse.model_validate(response.json())

        self._access_token = tokens.access_token
        self._refresh_token = tokens.refresh_token
