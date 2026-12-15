"""
Confirmation

The question a person answers before a tool changes who can get into an account. It goes through the
protocol's elicitation, as a resolver: the SDK runs it before the tool, in both the older protocol
(a request in the middle of the call) and the newer one (the host repeats the call with the answer).
The model has no argument that could stand in for the answer.
"""

from __future__ import annotations

from typing import Annotated, Final
from uuid import UUID

from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.mcpserver.resolve import (
    AcceptedElicitation,
    CancelledElicitation,
    Elicit,
    ElicitationResult,
    Resolve,
)
from mcp.types import ClientCapabilities
from pydantic import BaseModel

from dummy_user_manager.schemas import Role, UserResponse

from .api_client import ApiClient
from .tool_calls import read

# A longer name would push the email out of what a host shows.
MAX_SHOWN_NAME: Final[int] = 60


class Confirmation(BaseModel):
    """
    Accept to make the change, decline to leave everything as it is.
    """


def describe(user: UserResponse) -> str:
    """
    Describe a user to the person who decides, in two lines: who they are, then their role and
    state. Some hosts cut a question after three lines, and the first says what will happen.

    The name and the email are quoted, with line breaks and invisible characters escaped, so
    neither can add a line or pass for another part of the question. Every character of the email
    outside ASCII is escaped too, since a look-alike letter would go unnoticed.

    Args:
        user (UserResponse): The user.

    Returns:
        str: The name (cut when very long), the email, the role and the state.
    """
    cut: str = "…" if len(user.name) > MAX_SHOWN_NAME else ""
    state: list[str] = ["active" if user.is_active else "inactive"]

    if user.is_blocked:
        state.append("blocked after too many failed logins")

    if user.is_pending:
        state.append("no password set yet")

    return (
        f"Name: {user.name[:MAX_SHOWN_NAME]!r}{cut} | Email: {user.email!a}\n"
        f"Role: {user.role.value} | State: {', '.join(state)}"
    )


async def target_user(user_id: UUID, ctx: Context[ApiClient]) -> UserResponse:
    """
    Read the user a change is about, right before the question.

    Args:
        user_id (UUID): The user's id, from the tool's arguments.
        ctx (Context[ApiClient]): The call's context, which holds the API client.

    Returns:
        UserResponse: The user as they are now.
    """
    api: ApiClient = ctx.request_context.lifespan_context

    return UserResponse.model_validate(await read(api, "read before a change", f"/users/{user_id}"))


TargetUser = Annotated[UserResponse, Resolve(target_user)]


def _question(ctx: Context[ApiClient], user: UserResponse, change: str) -> Elicit[Confirmation]:
    """
    Build the question: first what will happen, in one short line of ours, then the user. The form
    has no fields, so accepting it is the yes.

    Args:
        ctx (Context[ApiClient]): The call's context, which knows what the host can do.
        user (UserResponse): The user the change is about.
        change (str): What will happen.

    Returns:
        Elicit[Confirmation]: The question, for the SDK to ask.

    Raises:
        ToolError: If the host cannot show a form.
    """
    capabilities: ClientCapabilities | None = ctx.client_capabilities

    # Only over HTTP, with the older protocol: there is no session, so no way to send a question.
    if capabilities is None:
        raise ToolError(
            "This change needs a person's confirmation, and over HTTP this server can only ask a "
            "host that speaks the MCP protocol 2026-07-28 or newer. Nothing was changed: update "
            "the host, run the server over stdio or use the API instead."
        )

    asking = capabilities.elicitation

    # A host that only says `elicitation: {}` supports forms: the modes came later.
    if asking is None or (asking.form is None and asking.url is not None):
        raise ToolError(
            "This change needs a person's confirmation, and this MCP host cannot ask for it (it "
            "does not support elicitation). Nothing was changed: use the API instead."
        )

    return Elicit(f"{change}\n{describe(user)}", Confirmation)


async def ask_inactivation(target: TargetUser, ctx: Context[ApiClient]) -> Elicit[Confirmation]:
    """
    Ask before inactivating a user.

    Args:
        target (TargetUser): The user.
        ctx (Context[ApiClient]): The call's context.

    Returns:
        Elicit[Confirmation]: The question.
    """
    return _question(
        ctx,
        target,
        "Inactivate this user? Access ends at once, and any invite is cancelled.",
    )


async def ask_reactivation(target: TargetUser, ctx: Context[ApiClient]) -> Elicit[Confirmation]:
    """
    Ask before reactivating a user, which also lifts a block.

    Args:
        target (TargetUser): The user.
        ctx (Context[ApiClient]): The call's context.

    Returns:
        Elicit[Confirmation]: The question.
    """
    return _question(
        ctx,
        target,
        "Reactivate this user? Access is restored, and any block is lifted.",
    )


async def ask_role_change(
    target: TargetUser, role: Role, ctx: Context[ApiClient]
) -> Confirmation | Elicit[Confirmation]:
    """
    Ask before changing a user's role. There is nothing to ask when they already have it.

    Args:
        target (TargetUser): The user.
        role (Role): The new role, from the tool's arguments.
        ctx (Context[ApiClient]): The call's context.

    Returns:
        Confirmation | Elicit[Confirmation]: The question, or a yes when the role stays the same.
    """
    if role == target.role:
        return Confirmation()

    effect: str = (
        "They will manage every user."
        if role == Role.ADMIN
        else "They will no longer manage other users."
    )

    return _question(ctx, target, f"Change the role from {target.role} to {role}? {effect}")


async def ask_email_change(
    target: TargetUser, email: str | None, ctx: Context[ApiClient]
) -> Confirmation | Elicit[Confirmation]:
    """
    Ask before changing the email a user logs in with. A new name alone needs no question.

    Args:
        target (TargetUser): The user.
        email (str | None): The new email, from the tool's arguments.
        ctx (Context[ApiClient]): The call's context.

    Returns:
        Confirmation | Elicit[Confirmation]: The question, or a yes when the email stays the same.
    """
    if email is None or email.strip().lower() == target.email:
        return Confirmation()

    return _question(
        ctx,
        target,
        f"Change the login email to {email.strip().lower()!a}?",
    )


def ensure_confirmed(answer: ElicitationResult[Confirmation]) -> None:
    """
    Let the change go on only after a yes.

    Args:
        answer (ElicitationResult[Confirmation]): What the person answered.

    Raises:
        ToolError: If they declined or closed the question.
    """
    if isinstance(answer, AcceptedElicitation):
        return

    reason: str = (
        "The question was closed without an answer"
        if isinstance(answer, CancelledElicitation)
        else "The person did not confirm the change"
    )

    raise ToolError(f"{reason}, so nothing was changed. Try again only if they ask for it.")


async def ensure_unchanged(api: ApiClient, target: UserResponse) -> None:
    """
    Read the user again after the answer, and stop if they are no longer what the person saw.

    This narrows the gap between the question and the change but does not close it: the API has no
    conditional update.

    Args:
        api (ApiClient): The API client.
        target (UserResponse): The user as read before the question.

    Raises:
        ToolError: If the name, the email, the role or the state changed meanwhile.
    """
    current: UserResponse = UserResponse.model_validate(
        await read(api, "read after the question", f"/users/{target.id}")
    )

    if describe(current) != describe(target):
        raise ToolError(
            "The user was changed by someone else meanwhile, so nothing was changed here. Look at "
            "them again before another try."
        )
