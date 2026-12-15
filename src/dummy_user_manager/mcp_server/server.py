"""
MCP Server

The MCP server, the same over stdio and over HTTP. Its tools call the REST API through ApiClient and
return structured content built from the API's response schemas, so no password, hash or token can
reach the model. The tools that change users (write_tools.py) are listed only when the token may use
them.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from importlib.metadata import version
from typing import Annotated, Any, Final
from uuid import UUID

from loguru import logger
from mcp.server.mcpserver import MCPServer, RequestStateSecurity
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import Tool, ToolAnnotations
from pydantic import BaseModel, Field

from dummy_user_manager.schemas import Role, TokenScope, UserListResponse, UserResponse

from .api_client import ApiClient, ApiError
from .tool_calls import USER_DATA_NOTE, read
from .write_tools import add_write_tools

PAGE_SIZE: Final[int] = 100
MAX_COUNTED_USERS: Final[int] = 10_000
INSTRUCTIONS: Final[str] = (
    "Access to the Dummy User Manager REST API, with the personal token of one account. whoami "
    "works for any account; list_users, get_user and user_counts need an admin. create_user, "
    "update_user, reactivate_user, inactivate_user and change_user_role change users; they are "
    "listed only when the token has the read:write scope and its owner is an admin. If they are "
    "missing, the API may also have been down: the person can reconnect this server. Some changes "
    "ask the person to confirm, and only they can answer. No tool handles passwords or invites: "
    "never ask for one. " + USER_DATA_NOTE
)
READ_ONLY: Final[ToolAnnotations] = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=False,
)


class UserCounts(BaseModel):
    """
    How many users there are, by role and by status.
    """

    total: int = Field(description="Number of users")
    admins: int = Field(description="Users with the admin role")
    users: int = Field(description="Users with the user role")
    active: int = Field(description="Users whose account is active")
    inactive: int = Field(description="Users whose account is inactive")
    blocked: int = Field(description="Users blocked after too many failed logins")


class UserManagerServer(MCPServer[ApiClient]):
    """
    The MCP server, which lists the tools that change users only when its token may use them.
    """

    def __init__(self, api: ApiClient, state_key: str | None = None) -> None:
        """
        Initialize the server. Nothing is sent to the API yet.

        Args:
            api (ApiClient): The client the tools call the REST API with.
            state_key (str | None): The key that seals a question while its answer is awaited, the
                same in every replica of the HTTP service. None is a key of this process only.
        """

        @asynccontextmanager
        async def lifespan(_: MCPServer[ApiClient]) -> AsyncIterator[ApiClient]:
            """
            Hand the API client to the tools, as their context.

            Args:
                _ (MCPServer[ApiClient]): The server.

            Yields:
                ApiClient: The API client.
            """
            yield api

        super().__init__(
            name="dummy-user-manager",
            title="Dummy User Manager",
            instructions=INSTRUCTIONS,
            version=version("dummy-user-manager"),
            lifespan=lifespan,
            request_state_security=RequestStateSecurity(keys=[state_key]) if state_key else None,
            # The service holds no stream open: nothing here ever notifies a client.
            subscriptions=False if state_key else None,
        )

        self._api: ApiClient = api

    async def list_tools(self) -> list[Tool]:
        """
        List the tools the token may use. A hidden one can still be called: the API refuses it.

        Returns:
            list[Tool]: Every tool, or only the read-only ones.
        """
        tools: list[Tool] = await super().list_tools()

        if await self._may_write():
            return tools

        return [tool for tool in tools if tool.annotations and tool.annotations.read_only_hint]

    async def _may_write(self) -> bool:
        """
        Ask the API what the token may do, on every listing: the owner's role can change.

        Returns:
            bool: Whether the token has the read:write scope and its owner is an admin. False when
                the API does not say, so that a doubt never offers a change.
        """
        try:
            profile: Any = await self._api.get("/users/me")
        except ApiError as exception:
            logger.warning(
                "Write tools hidden: the API did not say what the token may do — status={}.",
                exception.status_code,
            )

            return False

        return (
            isinstance(profile, dict)
            and profile.get("token_scope") == TokenScope.READ_WRITE
            and profile.get("role") == Role.ADMIN
        )


def build_server(api: ApiClient, state_key: str | None = None) -> UserManagerServer:
    """
    Build the MCP server and register its tools.

    Args:
        api (ApiClient): The client the tools call the REST API with.
        state_key (str | None): The key shared by the replicas of the HTTP service.

    Returns:
        UserManagerServer: The server, ready to run.
    """
    server: UserManagerServer = UserManagerServer(api, state_key)

    @server.tool(
        title="Who am I",
        description="Return the account whose token the MCP server uses. " + USER_DATA_NOTE,
        annotations=READ_ONLY,
    )
    async def whoami() -> UserResponse:
        """
        Return the account behind the token.

        Returns:
            UserResponse: The account, without its password.
        """
        return UserResponse.model_validate(await read(api, "whoami", "/users/me"))

    @server.tool(
        title="List users",
        description=(
            "List users, a page at a time, optionally filtered by a part of the name or email "
            "and by active status. Admin only. " + USER_DATA_NOTE
        ),
        annotations=READ_ONLY,
    )
    async def list_users(
        limit: Annotated[int, Field(ge=1, le=PAGE_SIZE, description="Users per page")] = 20,
        offset: Annotated[int, Field(ge=0, le=MAX_COUNTED_USERS, description="Users to skip")] = 0,
        name: Annotated[
            str | None, Field(min_length=1, max_length=255, description="Part of the name")
        ] = None,
        email: Annotated[
            str | None, Field(min_length=1, max_length=255, description="Part of the email")
        ] = None,
        is_active: Annotated[
            bool | None, Field(description="Only active (true) or inactive (false) users")
        ] = None,
    ) -> UserListResponse:
        """
        List users through GET /users.

        Args:
            limit (int): Users per page, 1 to 100.
            offset (int): Users to skip.
            name (str | None): Part of the name to filter on.
            email (str | None): Part of the email to filter on.
            is_active (bool | None): The active status to filter on.

        Returns:
            UserListResponse: The page and the total.
        """
        params: dict[str, Any] = {
            "limit": limit,
            "offset": offset,
            "name": name,
            "email": email,
            "is_active": None if is_active is None else str(is_active).lower(),
        }

        return UserListResponse.model_validate(await read(api, "list_users", "/users", params))

    @server.tool(
        title="Get user",
        description="Return one user by id (a UUID). Admin only. " + USER_DATA_NOTE,
        annotations=READ_ONLY,
    )
    async def get_user(
        user_id: Annotated[UUID, Field(description="The user's id, a UUID")],
    ) -> UserResponse:
        """
        Return one user through GET /users/{user_id}.

        Args:
            user_id (UUID): The user's id; the UUID type keeps anything else out of the path.

        Returns:
            UserResponse: The user, without their password.
        """
        return UserResponse.model_validate(await read(api, "get_user", f"/users/{user_id}"))

    @server.tool(
        title="Count users",
        description=(
            "Count users by role (admin, user) and status (active, inactive, blocked). Admin only."
        ),
        annotations=READ_ONLY,
    )
    async def user_counts() -> UserCounts:
        """
        Count users by reading every page of GET /users.

        Returns:
            UserCounts: The counts.

        Raises:
            ToolError: If there are more users than the tool counts.
        """
        users: list[UserResponse] = []
        total: int = 1

        while len(users) < total:
            page: UserListResponse = UserListResponse.model_validate(
                await read(api, "user_counts", "/users", {"limit": PAGE_SIZE, "offset": len(users)})
            )
            total = page.total

            if total > MAX_COUNTED_USERS:
                raise ToolError(f"Too many users to count (more than {MAX_COUNTED_USERS}).")

            if not page.users:
                break

            users.extend(page.users)

        return UserCounts(
            total=len(users),
            admins=sum(user.role == Role.ADMIN for user in users),
            users=sum(user.role == Role.USER for user in users),
            active=sum(user.is_active for user in users),
            inactive=sum(not user.is_active for user in users),
            blocked=sum(user.is_blocked for user in users),
        )

    add_write_tools(server)

    return server
