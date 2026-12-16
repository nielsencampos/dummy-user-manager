"""
Loggable

Make a text that came from a request, and did not pass validation, safe to log.
"""

from __future__ import annotations

from typing import Final

# The longest valid email. An ID is shorter in every spelling that makes sense.
MAX_LOGGED_LENGTH: Final[int] = 254


def loggable(text: str) -> str:
    """
    Cut a text and escape its line breaks, so it can neither forge a log line nor fill the log.

    Args:
        text (str): The text, as it was sent.

    Returns:
        str: The text in quotes, for a placeholder without quotes of its own.
    """
    return repr(text[:MAX_LOGGED_LENGTH])
