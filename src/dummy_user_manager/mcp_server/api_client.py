"""
API Client

The MCP server's only way to the data: an HTTP client of the REST API, with the configured
personal token. It never imports the services or the repositories and never connects to the
database, so every rule (roles, scopes, what a response may contain) stays enforced by the API.
"""

from __future__ import annotations

from typing import Any, Final

from httpx2 import (
    AsyncBaseTransport,
    AsyncClient,
    ConnectError,
    ConnectTimeout,
    HTTPError,
    PoolTimeout,
    Response,
)

from .config import McpSettings

TIMEOUT_SECONDS: Final[float] = 10.0
UNREACHABLE: Final[int] = 0
TOKEN_REFUSED: Final[str] = (
    "The API refused the MCP server's token: it is unknown, expired or revoked. Create another "
    "one, set it in DUM_API_TOKEN and restart the MCP server."
)
# A change is never sent twice: whoever reads this must look before another try.
MAYBE_CHANGED: Final[str] = (
    "The change may have been made all the same: look at the user before trying again."
)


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


def _validation_text(detail: object) -> str | None:
    """
    Turn the `detail` of a 422, a list of errors, into one line. The API's messages never quote
    the input.

    Args:
        detail (object): The `detail` of an error response.

    Returns:
        str | None: Each field with its message, or None if this is not such a list.
    """
    if not isinstance(detail, list):
        return None

    try:
        return "; ".join(f"{error['loc'][-1]}: {error['msg']}" for error in detail) or None
    except (KeyError, IndexError, TypeError):
        return None


def _error_from(response: Response) -> ApiError:
    """
    Build an ApiError from an error response, keeping only the API's public `detail`.

    Args:
        response (Response): A response with a 4xx or 5xx status.

    Returns:
        ApiError: The error, with the API's detail when it is a plain string or a 422's list.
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
        detail = _validation_text(detail)

    if detail is None:
        detail = f"The API rejected the request with status {status_code}."

    return ApiError(status_code, detail)


class ApiClient:
    """
    Sends requests to the REST API with the configured personal token.

    The token cannot be renewed from here: when the API refuses it, the call fails and says so, and
    nothing is retried. `token()`, `token_refused` and `unreachable` are what the HTTP service
    changes, since there each request brings its own token (see http_service.py).
    """

    token_refused: str = TOKEN_REFUSED

    def __init__(self, settings: McpSettings, transport: AsyncBaseTransport | None = None) -> None:
        """
        Initialize the client. Nothing is sent until the first request.

        Args:
            settings (McpSettings): The API URL and the personal token.
            transport (AsyncBaseTransport | None): A custom transport, for tests.
        """
        self._settings: McpSettings = settings
        self._http: AsyncClient = AsyncClient(
            base_url=settings.api_url,
            transport=transport,
            timeout=TIMEOUT_SECONDS,
        )

    def token(self) -> str:
        """
        Return the personal token to send.

        Returns:
            str: The token.
        """
        return self._settings.token

    def unreachable(self) -> str:
        """
        Say that the API did not answer.

        Returns:
            str: The message, which names the configured URL only.
        """
        return f"Cannot reach the API at {self._settings.api_url}."

    def _headers(self) -> dict[str, str]:
        """
        Build the headers of one request.

        Returns:
            dict[str, str]: The authorization header.
        """
        return {"Authorization": f"Bearer {self.token()}"}

    async def get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        """
        Send an authenticated GET request and return the JSON body.

        Args:
            path (str): The API path, such as /users/me.
            params (dict[str, Any] | None): Query parameters; None values are dropped.

        Returns:
            Any: The decoded JSON body.

        Raises:
            ApiError: If the API cannot be reached, refuses the token or answers an error.
        """
        query: dict[str, Any] = {k: v for k, v in (params or {}).items() if v is not None}

        try:
            response: Response = await self._http.get(path, params=query, headers=self._headers())
        except HTTPError as exception:
            raise self._unreachable() from exception

        return self._body(response)

    async def write(self, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
        """
        Send an authenticated change, once, and return the JSON body.

        Args:
            method (str): The HTTP method.
            path (str): The API path, such as /users.
            body (dict[str, Any] | None): The JSON body, if any.

        Returns:
            Any: The decoded JSON body.

        Raises:
            ApiError: If the API cannot be reached, refuses the token or answers an error. When the
                change may have been made in spite of it (the answer was lost, or is a 5xx), the
                message says so.
        """
        try:
            response: Response = await self._http.request(
                method, path, json=body, headers=self._headers()
            )
        except (ConnectError, ConnectTimeout, PoolTimeout) as exception:  # nothing was sent
            raise self._unreachable() from exception
        except HTTPError as exception:
            raise ApiError(
                UNREACHABLE, f"The API's answer was lost. {MAYBE_CHANGED}"
            ) from exception

        try:
            return self._body(response)
        except ApiError as exception:
            if 400 <= exception.status_code < 500:
                raise

            raise ApiError(exception.status_code, f"{exception} {MAYBE_CHANGED}") from exception

    def _unreachable(self) -> ApiError:
        """
        Build the error of a request that got no answer.

        Returns:
            ApiError: The error.
        """
        return ApiError(UNREACHABLE, self.unreachable())

    def _body(self, response: Response) -> Any:
        """
        Return the JSON body of a successful response.

        Args:
            response (Response): The response.

        Returns:
            Any: The decoded JSON body.

        Raises:
            ApiError: If the API refused the token, answered an error or sent no JSON.
        """
        status_code: int = response.status_code

        if status_code == 401:
            raise ApiError(401, self.token_refused)

        if response.is_error:
            raise _error_from(response)

        try:
            return response.json()
        except ValueError as exception:
            raise ApiError(
                status_code, f"The API gave an unexpected answer, with status {status_code}."
            ) from exception

    async def aclose(self) -> None:
        """
        Close the HTTP client.
        """
        await self._http.aclose()
