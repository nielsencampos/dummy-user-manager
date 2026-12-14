"""
Application Entry Point

Initializes the FastAPI app, registers routers, and manages the database lifespan.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from os import getenv

from duckdb import DuckDBPyConnection
from fastapi import FastAPI
from loguru import logger

from dummy_user_manager.api.dependencies import get_breach_check_mode, get_pwned_passwords_client
from dummy_user_manager.api.middleware import SecurityHeadersMiddleware
from dummy_user_manager.api.routes import AUTH_ROUTER, USERS_ROUTER
from dummy_user_manager.core import admin_from_env, load_auth_settings, load_breach_check_mode
from dummy_user_manager.db import get_connection, init_db
from dummy_user_manager.repositories import RefreshTokenRepository, UserRepository
from dummy_user_manager.schemas import UserCreate, UserResponse
from dummy_user_manager.services import UserService
from dummy_user_manager.utils import setup_logger


def bootstrap_admin() -> None:
    """
    Create the first admin from ADMIN_NAME, ADMIN_EMAIL and ADMIN_PASSWORD when no admin exists.

    Does nothing when the variables are not set or an admin already exists. The password goes
    through the breached password check like any other.

    Raises:
        ConfigurationError: If only some of the ADMIN_* variables are set.
        pydantic.ValidationError: If the name, email or password break the validation rules.
        BreachedPasswordError: If the password appears in a data breach (enforce mode).
    """
    values: dict[str, str] | None = admin_from_env()

    if values is None:
        return

    connection: DuckDBPyConnection = get_connection()

    try:
        service: UserService = UserService(
            UserRepository(connection),
            RefreshTokenRepository(connection),
            get_pwned_passwords_client(),
            get_breach_check_mode(),
        )

        if service.has_admin():
            logger.debug("An admin already exists; ADMIN_* variables ignored.")

            return

        admin: UserResponse = service.create_admin(
            UserCreate(name=values["name"], email=values["email"], password=values["password"])
        )

        logger.info("First admin created from the environment — id='{}'.", admin.id)
    finally:
        connection.close()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """
    Configure the logger, check the settings, initialize the database and the first admin on
    startup; close the Pwned Passwords client and log shutdown.

    Args:
        app (FastAPI): The FastAPI application instance.

    Raises:
        ConfigurationError: If JWT_SECRET_KEY or another setting is missing or invalid.
    """
    log_level: str = getenv("LOG_LEVEL", "INFO")

    setup_logger(level=log_level)

    logger.info("Starting up Dummy User Manager...")

    load_auth_settings()  # fail fast on a missing or weak JWT_SECRET_KEY
    load_breach_check_mode()  # and on an unknown BREACHED_PASSWORD_CHECK
    init_db()
    bootstrap_admin()

    yield

    if get_pwned_passwords_client.cache_info().currsize:
        get_pwned_passwords_client().close()
        get_pwned_passwords_client.cache_clear()

    logger.info("Shutting down Dummy User Manager.")


app: FastAPI = FastAPI(
    title="Dummy User Manager",
    description=(
        "A simple user management API built with FastAPI and DuckDB. Log in at `/auth/token` "
        "(or with the **Authorize** button) to call the protected routes."
    ),
    version="2.0.0",
    lifespan=lifespan,
)

app.add_middleware(SecurityHeadersMiddleware)
app.include_router(AUTH_ROUTER)
app.include_router(USERS_ROUTER)


@app.get("/health", tags=["Health"], summary="Health check")
def health_check() -> dict[str, str]:
    """
    Return service health status.

    Returns:
        dict[str, str]: A dictionary containing the health status of the service.
    """
    return {"status": "ok"}
