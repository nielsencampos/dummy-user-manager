"""
Pwned Passwords Client

Gateway to the Have I Been Pwned "Pwned Passwords" range API. It uses k-anonymity: only the first
5 hex characters of the password's SHA-1 leave the process, the API answers with every known
suffix for that prefix, and the match happens here.
"""

from __future__ import annotations

from hashlib import sha1
from importlib.metadata import PackageMetadata, metadata
from typing import Final

from httpx2 import BaseTransport, Client, HTTPError, Response, Timeout

from dummy_user_manager.core import BreachCheckUnavailableError

BASE_URL: Final[str] = "https://api.pwnedpasswords.com"
PREFIX_LENGTH: Final[int] = 5
TIMEOUT_SECONDS: Final[float] = 3.0


def default_user_agent() -> str:
    """
    Build the User-Agent from the installed distribution's own name and version, so a project
    made from this template names itself (after renaming its package) and never someone else's
    repository. No URL and no personal data.

    Returns:
        str: For example `dummy-user-manager/3.0.0 (breached password check)`.
    """
    package: PackageMetadata = metadata(__name__.partition(".")[0])

    return f"{package['Name']}/{package['Version']} (breached password check)"


# Padding makes every answer about the same size, so the response length does not hint at the
# prefix; the padded entries come back with a count of 0.
HEADERS: Final[dict[str, str]] = {"Add-Padding": "true"}


class PwnedPasswordsClient:
    """
    Tell whether a password appears in a known data breach.
    """

    def __init__(
        self, transport: BaseTransport | None = None, user_agent: str | None = None
    ) -> None:
        """
        Initialize the client on the HIBP API, with the padding and User-Agent headers and a
        short timeout.

        Args:
            transport (BaseTransport | None): The transport to send requests through; tests pass
                a mocked one. By default, the network (honoring HTTPS_PROXY, for an egress proxy).
            user_agent (str | None): The User-Agent to send. By default, `default_user_agent()`.
        """
        self.client: Client = Client(
            base_url=BASE_URL,
            headers={**HEADERS, "User-Agent": user_agent or default_user_agent()},
            timeout=Timeout(TIMEOUT_SECONDS),
            transport=transport,
        )

    def is_breached(self, password: str) -> bool:
        """
        Check a password against the Pwned Passwords range API.

        Args:
            password (str): The plain-text password. Only the first 5 characters of its SHA-1
                are sent.

        Returns:
            bool: True when the password appears in at least one breach.

        Raises:
            BreachCheckUnavailableError: If the API cannot be reached, times out or does not
                answer 200.
        """
        # SHA-1 is the format the range API requires, not a way to store the password (that is
        # bcrypt, in UserService): only 5 characters leave and the digest is never stored or
        # logged. CodeQL flags it as weak password hashing; the alert is dismissed as a false
        # positive.
        # codeql[py/weak-sensitive-data-hashing]
        digest: str = sha1(password.encode(), usedforsecurity=False).hexdigest().upper()
        prefix: str = digest[:PREFIX_LENGTH]
        suffix: str = digest[PREFIX_LENGTH:]

        try:
            response: Response = self.client.get(f"/range/{prefix}")
        except HTTPError as exception:
            # The class name only: the exception's message may carry the URL, and so the prefix.
            raise BreachCheckUnavailableError(type(exception).__name__) from None

        if response.status_code != 200:
            raise BreachCheckUnavailableError(f"HTTP {response.status_code}")

        for line in response.text.splitlines():
            candidate: str
            count: str

            candidate, _, count = line.strip().partition(":")

            # A padded entry has a count of 0: it is not a breached password.
            if candidate.upper() == suffix and count.isdigit() and int(count) > 0:
                return True

        return False

    def close(self) -> None:
        """
        Close the underlying HTTP client and its connections.
        """
        self.client.close()
