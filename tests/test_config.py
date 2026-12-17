"""
Configuration Tests

Tests for the settings read from the environment (token key and lifetimes, the first admin) and
for the logger setup. DATABASE_URL is tested in test_database.py and BREACHED_PASSWORD_CHECK in
test_breached_passwords.py.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from sys import stderr
from typing import Any

from loguru import logger
from pytest import MonkeyPatch, fixture, mark, raises

from dummy_user_manager.core import (
    AuthSettings,
    ConfigurationError,
    admin_from_env,
    load_auth_settings,
    load_log_level,
    load_max_login_attempts,
)
from dummy_user_manager.services import utc_now
from dummy_user_manager.utils import setup_logger

KEY_32: str = "k" * 32


@fixture()
def auth_env(monkeypatch: MonkeyPatch) -> MonkeyPatch:
    """
    A valid JWT_SECRET_KEY and no lifetime variables.

    Args:
        monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.

    Returns:
        MonkeyPatch: The same fixture, to change the environment further.
    """
    monkeypatch.setenv("JWT_SECRET_KEY", KEY_32)
    monkeypatch.delenv("ACCESS_TOKEN_EXPIRE_MINUTES", raising=False)
    monkeypatch.delenv("REFRESH_TOKEN_EXPIRE_DAYS", raising=False)

    return monkeypatch


class TestAuthSettings:
    """
    Tests for load_auth_settings.
    """

    def test_defaults(self, auth_env: MonkeyPatch) -> None:
        """
        A 32-character key is enough; the lifetimes default to 15 minutes and 7 days.

        Args:
            auth_env (MonkeyPatch): The environment fixture.
        """
        assert load_auth_settings() == AuthSettings(
            secret_key=KEY_32, access_token_minutes=15, refresh_token_days=7
        )

    @mark.parametrize("key", [None, "", "k" * 31])
    def test_missing_or_short_key(self, auth_env: MonkeyPatch, key: str | None) -> None:
        """
        A missing, empty or 31-character key is refused, with how to generate one, and the
        message never echoes the key.

        Args:
            auth_env (MonkeyPatch): The environment fixture.
            key (str | None): The key, or None to unset it.
        """
        if key is None:
            auth_env.delenv("JWT_SECRET_KEY")
        else:
            auth_env.setenv("JWT_SECRET_KEY", key)

        with raises(ConfigurationError, match="at least 32 characters") as caught:
            load_auth_settings()

        assert "token_urlsafe" in str(caught.value)

        if key:
            assert key not in str(caught.value)

    def test_lifetimes_are_read(self, auth_env: MonkeyPatch) -> None:
        """
        The lifetimes come from ACCESS_TOKEN_EXPIRE_MINUTES and REFRESH_TOKEN_EXPIRE_DAYS.

        Args:
            auth_env (MonkeyPatch): The environment fixture.
        """
        auth_env.setenv("ACCESS_TOKEN_EXPIRE_MINUTES", "5")
        auth_env.setenv("REFRESH_TOKEN_EXPIRE_DAYS", "30")

        settings: AuthSettings = load_auth_settings()

        assert (settings.access_token_minutes, settings.refresh_token_days) == (5, 30)

    @mark.parametrize("variable", ["ACCESS_TOKEN_EXPIRE_MINUTES", "REFRESH_TOKEN_EXPIRE_DAYS"])
    @mark.parametrize("raw", ["0", "-5", "abc", "1.5", " 15", "", "²", "١٥"])
    def test_bad_lifetimes(self, auth_env: MonkeyPatch, variable: str, raw: str) -> None:
        """
        Zero, negative, non-numeric, decimal, padded and empty values, and digits other than
        ASCII ones (a superscript, Arabic-Indic), are refused as a configuration error, naming
        the variable and the value.

        Args:
            auth_env (MonkeyPatch): The environment fixture.
            variable (str): The lifetime variable.
            raw (str): Its invalid value.
        """
        auth_env.setenv(variable, raw)

        with raises(ConfigurationError, match=f"{variable} must be a positive integer"):
            load_auth_settings()

    @mark.parametrize(
        ("variable", "maximum"),
        [("ACCESS_TOKEN_EXPIRE_MINUTES", 52_560_000), ("REFRESH_TOKEN_EXPIRE_DAYS", 36_500)],
    )
    def test_lifetimes_have_a_maximum(
        self, auth_env: MonkeyPatch, variable: str, maximum: int
    ) -> None:
        """
        The longest lifetime still gives a date that exists, and one more is refused on startup: it
        used to start, and then every login was a 500.

        Args:
            auth_env (MonkeyPatch): The environment fixture.
            variable (str): The lifetime variable.
            maximum (int): Its maximum.
        """
        auth_env.setenv(variable, str(maximum))

        settings: AuthSettings = load_auth_settings()

        assert utc_now() + timedelta(
            days=settings.refresh_token_days, minutes=settings.access_token_minutes
        )

        auth_env.setenv(variable, str(maximum + 1))

        with raises(ConfigurationError, match=f"{variable} must be at most {maximum}, got"):
            load_auth_settings()

    @mark.parametrize("raw", ["2147483648", "9" * 20, "9" * 5000])
    def test_login_attempts_have_a_maximum(self, monkeypatch: MonkeyPatch, raw: str) -> None:
        """
        A limit over what the column of the count holds is refused, as in the Go API, also with more
        digits than int() reads.

        Args:
            monkeypatch (MonkeyPatch): pytest's monkeypatch fixture.
            raw (str): The limit.
        """
        monkeypatch.setenv("MAX_LOGIN_ATTEMPTS", raw)

        with raises(ConfigurationError, match="MAX_LOGIN_ATTEMPTS must be at most 2147483647"):
            load_max_login_attempts()

    def test_zeros_before_a_number_change_nothing(self, monkeypatch: MonkeyPatch) -> None:
        """
        However many there are, as in the Go API.

        Args:
            monkeypatch (MonkeyPatch): pytest's monkeypatch fixture.
        """
        monkeypatch.setenv("MAX_LOGIN_ATTEMPTS", "0" * 5000 + "7")

        assert load_max_login_attempts() == 7


class TestLogLevel:
    """
    Tests for load_log_level, the one place LOG_LEVEL is read and normalized.
    """

    def test_default(self, monkeypatch: MonkeyPatch) -> None:
        """
        Without LOG_LEVEL the level is INFO.

        Args:
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.
        """
        monkeypatch.delenv("LOG_LEVEL", raising=False)

        assert load_log_level() == "INFO"

    @mark.parametrize(
        ("raw", "level"),
        [("debug", "DEBUG"), ("Info", "INFO"), (" WARNING ", "WARNING"), ("wArNiNg", "WARNING")],
    )
    def test_any_case(self, monkeypatch: MonkeyPatch, raw: str, level: str) -> None:
        """
        Any case is accepted, surrounding spaces ignored, and comes back in uppercase.

        Args:
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.
            raw (str): The variable's value.
            level (str): The normalized level.
        """
        monkeypatch.setenv("LOG_LEVEL", raw)

        assert load_log_level() == level

    @mark.parametrize("raw", ["ERROR", "critical", "trace", "", "INFO2"])
    def test_invalid(self, monkeypatch: MonkeyPatch, raw: str) -> None:
        """
        Any other value is a configuration error that names the variable and the value.

        Args:
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.
            raw (str): The variable's value.
        """
        monkeypatch.setenv("LOG_LEVEL", raw)

        with raises(ConfigurationError, match=f"LOG_LEVEL must be one of .* got '{raw}'"):
            load_log_level()


class TestAdminFromEnv:
    """
    Tests for admin_from_env, the optional first admin.
    """

    @fixture()
    def admin_env(self, monkeypatch: MonkeyPatch) -> MonkeyPatch:
        """
        No ADMIN_* variable set.

        Args:
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.

        Returns:
            MonkeyPatch: The same fixture, to set them.
        """
        for name in ("ADMIN_NAME", "ADMIN_EMAIL", "ADMIN_PASSWORD"):
            monkeypatch.delenv(name, raising=False)

        return monkeypatch

    def test_none_set(self, admin_env: MonkeyPatch) -> None:
        """
        Without the variables there is no first admin to create.

        Args:
            admin_env (MonkeyPatch): The environment fixture.
        """
        assert admin_from_env() is None

    def test_all_set(self, admin_env: MonkeyPatch) -> None:
        """
        With the three set, their values come back as they are (validation comes later).

        Args:
            admin_env (MonkeyPatch): The environment fixture.
        """
        admin_env.setenv("ADMIN_NAME", "Ana Admin")
        admin_env.setenv("ADMIN_EMAIL", "Admin@Example.com")
        admin_env.setenv("ADMIN_PASSWORD", "Admin@1234")

        assert admin_from_env() == {
            "name": "Ana Admin",
            "email": "Admin@Example.com",
            "password": "Admin@1234",
        }

    @mark.parametrize(
        ("present", "missing"),
        [
            (("ADMIN_NAME",), "ADMIN_EMAIL, ADMIN_PASSWORD"),
            (("ADMIN_NAME", "ADMIN_EMAIL"), "ADMIN_PASSWORD"),
            (("ADMIN_PASSWORD",), "ADMIN_NAME, ADMIN_EMAIL"),
        ],
    )
    def test_some_set(self, admin_env: MonkeyPatch, present: tuple[str, ...], missing: str) -> None:
        """
        Only some of them is an error that names the missing ones, never the values.

        Args:
            admin_env (MonkeyPatch): The environment fixture.
            present (tuple[str, ...]): The variables set.
            missing (str): The ones the message must name.
        """
        for name in present:
            admin_env.setenv(name, "value-that-must-not-leak")

        with raises(ConfigurationError, match=f"missing: {missing}\\.") as caught:
            admin_from_env()

        assert "value-that-must-not-leak" not in str(caught.value)

    def test_empty_counts_as_missing(self, admin_env: MonkeyPatch) -> None:
        """
        A variable set to an empty string counts as not set.

        Args:
            admin_env (MonkeyPatch): The environment fixture.
        """
        admin_env.setenv("ADMIN_NAME", "")
        admin_env.setenv("ADMIN_EMAIL", "")
        admin_env.setenv("ADMIN_PASSWORD", "")

        assert admin_from_env() is None


class TestSetupLogger:
    """
    Tests for setup_logger: stdout plus a rotating file in LOGS_PATH.
    """

    @fixture(autouse=True)
    def restore_logger(self) -> Iterator[None]:
        """
        Put loguru back to its default (one stderr handler) after each test, which also closes
        the log files.

        Yields:
            None: Control, during the test.
        """
        yield

        logger.remove()
        logger.add(stderr)

    @mark.parametrize("level", ["DEBUG", "info", " Warning "])
    def test_writes_to_logs_path(
        self, tmp_path: Path, monkeypatch: MonkeyPatch, level: str
    ) -> None:
        """
        Each valid level, in any case, writes a timestamped file in LOGS_PATH, filtered by the
        level.

        Args:
            tmp_path (Path): Pytest's per-test temporary directory.
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.
            level (str): The level.
        """
        monkeypatch.setenv("LOGS_PATH", str(tmp_path))

        setup_logger(level=level)
        logger.debug("debug line")
        logger.info("info line")
        logger.warning("warning line")
        logger.remove()

        files: list[Path] = list(tmp_path.glob("*.log"))

        assert len(files) == 1
        assert files[0].stem.isdigit() and len(files[0].stem) == 14

        text: str = files[0].read_text()

        assert "warning line" in text
        assert ("info line" in text) == (level.strip().upper() in {"DEBUG", "INFO"})
        assert ("debug line" in text) == (level == "DEBUG")

    @mark.parametrize("level", ["ERROR", "trace", "verbose", ""])
    def test_invalid_level(self, level: str) -> None:
        """
        Any other level is a configuration error, raised before the handlers change.

        Args:
            level (str): The invalid level.
        """
        handlers: int = len(logger._core.handlers)  # type: ignore[attr-defined]

        with raises(ConfigurationError, match="LOG_LEVEL must be one of DEBUG, INFO, WARNING"):
            setup_logger(level=level)

        assert len(logger._core.handlers) == handlers  # type: ignore[attr-defined]

    def test_default_logs_path(self, monkeypatch: MonkeyPatch) -> None:
        """
        Without LOGS_PATH the file goes to logs/ at the project root.

        Args:
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.
        """
        sinks: list[Any] = []

        monkeypatch.delenv("LOGS_PATH", raising=False)
        monkeypatch.setattr(logger, "add", lambda sink, **_: sinks.append(sink))

        setup_logger()

        project_root: Path = Path(__file__).parents[1]

        assert Path(sinks[1]).parent == project_root / "logs"
