"""
Write Tools

The tools that change users. They are listed only for a `read:write` token of an admin, and the API
enforces both anyway. None takes or returns a password, an invite, a token or a hash.
"""

from __future__ import annotations

from typing import Annotated, Any, Final
from uuid import UUID

from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.mcpserver.resolve import ElicitationResult, Resolve
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field

from dummy_user_manager.schemas import Role, UserResponse

from .api_client import ApiClient
from .confirmation import (
    Confirmation,
    TargetUser,
    ask_email_change,
    ask_inactivation,
    ask_reactivation,
    ask_role_change,
    ensure_confirmed,
    ensure_unchanged,
)
from .tool_calls import USER_DATA_NOTE, change

NEXT_STEP: Final[str] = (
    "The user is pending: they have no password and cannot log in yet. An admin must log in to the "
    "API to get their invite and hand it to them. This MCP server cannot get it."
)
ASKS: Final[str] = (
    "The person using the host is asked to confirm first; without their yes nothing changes. "
)

CREATES: Final[ToolAnnotations] = ToolAnnotations(
    read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=False
)
RESTORES: Final[ToolAnnotations] = ToolAnnotations(
    read_only_hint=False, destructive_hint=False, idempotent_hint=True, open_world_hint=False
)
OVERWRITES: Final[ToolAnnotations] = ToolAnnotations(
    read_only_hint=False, destructive_hint=True, idempotent_hint=True, open_world_hint=False
)

UserId = Annotated[UUID, Field(description="The user's id, a UUID")]
Name = Annotated[
    str, Field(min_length=1, max_length=255, description="Full name: first and last, letters only")
]
EmailText = Annotated[str, Field(min_length=3, max_length=320, description="Email address")]


class CreatedUser(BaseModel):
    """
    A new user, and what is left to do before they can log in.
    """

    user: UserResponse = Field(description="The user, without a password yet")
    next_step: str = Field(description="What an admin must do outside this server")


async def create_user(name: Name, email: EmailText, ctx: Context[ApiClient]) -> CreatedUser:
    """
    Create a pending user through POST /users.

    Args:
        name (Name): The full name.
        email (EmailText): The email.
        ctx (Context[ApiClient]): The call's context.

    Returns:
        CreatedUser: The user, and that their invite is still to be made.
    """
    api: ApiClient = ctx.request_context.lifespan_context
    user: UserResponse = await change(
        api, "create_user", "POST", "/users", {"name": name, "email": email}
    )

    return CreatedUser(user=user, next_step=NEXT_STEP)


async def update_user(
    user_id: UserId,
    target: TargetUser,
    answer: Annotated[ElicitationResult[Confirmation], Resolve(ask_email_change)],
    ctx: Context[ApiClient],
    name: Name | None = None,
    email: EmailText | None = None,
) -> UserResponse:
    """
    Change a user's name, email or both through PUT /users/{user_id}.

    Args:
        user_id (UserId): The user's id.
        target (TargetUser): The user before the question.
        answer (Annotated[ElicitationResult[Confirmation], Resolve]): The person's answer.
        ctx (Context[ApiClient]): The call's context.
        name (Name | None): The new name.
        email (EmailText | None): The new email.

    Returns:
        UserResponse: The user after the change.

    Raises:
        ToolError: If there is nothing to change, or no yes.
    """
    fields: dict[str, Any] = {
        key: value for key, value in (("name", name), ("email", email)) if value is not None
    }

    if not fields:
        raise ToolError("Nothing to change: send a name, an email or both.")

    return await _confirmed_change(
        ctx, "update_user", target, answer, "PUT", f"/users/{user_id}", fields
    )


async def reactivate_user(
    user_id: UserId,
    target: TargetUser,
    answer: Annotated[ElicitationResult[Confirmation], Resolve(ask_reactivation)],
    ctx: Context[ApiClient],
) -> UserResponse:
    """
    Reactivate a user through PATCH /users/{user_id}/reactivate.

    Args:
        user_id (UserId): The user's id.
        target (TargetUser): The user before the question.
        answer (Annotated[ElicitationResult[Confirmation], Resolve]): The person's answer.
        ctx (Context[ApiClient]): The call's context.

    Returns:
        UserResponse: The user after the change.
    """
    return await _confirmed_change(
        ctx, "reactivate_user", target, answer, "PATCH", f"/users/{user_id}/reactivate"
    )


async def inactivate_user(
    user_id: UserId,
    target: TargetUser,
    answer: Annotated[ElicitationResult[Confirmation], Resolve(ask_inactivation)],
    ctx: Context[ApiClient],
) -> UserResponse:
    """
    Inactivate a user through PATCH /users/{user_id}/inactivate.

    Args:
        user_id (UserId): The user's id.
        target (TargetUser): The user before the question.
        answer (Annotated[ElicitationResult[Confirmation], Resolve]): The person's answer.
        ctx (Context[ApiClient]): The call's context.

    Returns:
        UserResponse: The user after the change.
    """
    return await _confirmed_change(
        ctx, "inactivate_user", target, answer, "PATCH", f"/users/{user_id}/inactivate"
    )


async def change_user_role(
    user_id: UserId,
    role: Annotated[Role, Field(description="The new role")],
    target: TargetUser,
    answer: Annotated[ElicitationResult[Confirmation], Resolve(ask_role_change)],
    ctx: Context[ApiClient],
) -> UserResponse:
    """
    Change a user's role through PUT /users/{user_id}.

    Args:
        user_id (UserId): The user's id.
        role (Annotated[Role, Field]): The new role.
        target (TargetUser): The user before the question.
        answer (Annotated[ElicitationResult[Confirmation], Resolve]): The person's answer.
        ctx (Context[ApiClient]): The call's context.

    Returns:
        UserResponse: The user after the change.
    """
    return await _confirmed_change(
        ctx, "change_user_role", target, answer, "PUT", f"/users/{user_id}", {"role": role.value}
    )


async def _confirmed_change(
    ctx: Context[ApiClient],
    tool: str,
    target: UserResponse,
    answer: ElicitationResult[Confirmation],
    method: str,
    path: str,
    body: dict[str, Any] | None = None,
) -> UserResponse:
    """
    Make a change the person said yes to, if the user is still the one they were shown.

    Args:
        ctx (Context[ApiClient]): The call's context.
        tool (str): The tool's name, for the log.
        target (UserResponse): The user before the question.
        answer (ElicitationResult[Confirmation]): The person's answer.
        method (str): The HTTP method.
        path (str): The API path.
        body (dict[str, Any] | None): The JSON body, if any.

    Returns:
        UserResponse: The user after the change.
    """
    api: ApiClient = ctx.request_context.lifespan_context

    ensure_confirmed(answer)
    await ensure_unchanged(api, target)

    return await change(api, tool, method, path, body)


def add_write_tools(server: MCPServer[ApiClient]) -> None:
    """
    Register the tools that change users.

    Args:
        server (MCPServer[ApiClient]): The server to add them to.
    """
    server.add_tool(
        create_user,
        title="Create user",
        description=(
            "Create a user with the `user` role and no password. They cannot log in until an "
            "admin, outside this server, gets them an invite. To make them an admin, use "
            "change_user_role afterwards. Admin only. " + USER_DATA_NOTE
        ),
        annotations=CREATES,
    )
    server.add_tool(
        update_user,
        title="Update user",
        description=(
            "Change a user's name, email or both; only what is sent changes. It cannot change a "
            "password or a role. A new email is what they log in with, so the person using the "
            "host is asked to confirm it first. Admin only. " + USER_DATA_NOTE
        ),
        annotations=OVERWRITES,
    )
    server.add_tool(
        reactivate_user,
        title="Reactivate user",
        description=(
            "Let an inactive user in again. It also lifts the block that too many failed logins "
            "put on a user. " + ASKS + "Admin only. " + USER_DATA_NOTE
        ),
        annotations=RESTORES,
    )
    server.add_tool(
        inactivate_user,
        title="Inactivate user",
        description=(
            "Cut a user's access at once, without deleting them: their sessions end and their "
            "invite is cancelled. reactivate_user undoes it. The last admin who can log in cannot "
            "be inactivated. " + ASKS + "Admin only. " + USER_DATA_NOTE
        ),
        annotations=OVERWRITES,
    )
    server.add_tool(
        change_user_role,
        title="Change user role",
        description=(
            "Make a user an admin, who manages every user, or a plain user again. The last admin "
            "who can log in cannot be demoted. " + ASKS + "Admin only. " + USER_DATA_NOTE
        ),
        annotations=OVERWRITES,
    )
