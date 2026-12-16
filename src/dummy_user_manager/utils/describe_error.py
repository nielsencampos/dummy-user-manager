"""
Utils package: Describe error module
"""

from __future__ import annotations

from pathlib import Path
from traceback import extract_tb
from typing import Final

PACKAGE: Final[str] = str(Path(__file__).parents[1])
# What the drivers say when they cannot connect. Only these words are logged, never the rest of the
# message. The order matters: PostgreSQL's message about a name has the word "certificate" too.
CONNECTION_PROBLEMS: Final[tuple[tuple[str, str], ...]] = (
    ("does not match host", "the server's certificate is for another name"),
    ("hostname mismatch", "the server's certificate is for another name"),
    ("ip address mismatch", "the server's certificate is for another name"),
    ("certificate", "the server's certificate is not trusted"),
    ("password authentication failed", "wrong user or password"),
    ("access denied", "wrong user or password"),
    ("no pg_hba.conf entry", "the server does not accept this user, database or host"),
    ("refused", "connection refused"),
    ("translate host name", "unknown host"),
    ("name or service not known", "unknown host"),
    ("name resolution", "unknown host"),
    ("timeout", "timeout"),
    ("timed out", "timeout"),
)


def describe_error(exception: BaseException) -> str:
    """
    Say what an error is, with none of its text: a driver's may carry the host, the user, or a whole
    row with its password hash.

    Args:
        exception (BaseException): The error.

    Returns:
        str: The known problem of a connection, or the class, with the number that MySQL and the
            system give.
    """
    text: str = str(exception).lower()

    for words, problem in CONNECTION_PROBLEMS:
        if words in text:
            return problem

    number: object = exception.args[0] if exception.args else None
    name: str = type(exception).__name__

    return f"{name} {number}" if isinstance(number, int) else name


def where(exception: BaseException) -> str:
    """
    Say where in this package an error went through: what a traceback has, without its message.

    Args:
        exception (BaseException): The error.

    Returns:
        str: The places, the last one where it was raised, such as `services/user_service.py:120`.
    """
    return " > ".join(
        f"{Path(frame.filename).relative_to(PACKAGE)}:{frame.lineno}"
        for frame in extract_tb(exception.__traceback__)
        if frame.filename.startswith(PACKAGE)
    )
