"""
Application Entry Point

Initializes the FastAPI app, registers routers, and manages the database lifespan.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from loguru import logger
from psycopg_pool import ConnectionPool

from dummy_user_manager.api.dependencies import get_breach_check_mode, get_pwned_passwords_client
from dummy_user_manager.api.middleware import SecurityHeadersMiddleware
from dummy_user_manager.api.routes import AUTH_ROUTER, USERS_ROUTER
from dummy_user_manager.core import (
    EmailAlreadyExistsError,
    admin_from_env,
    load_auth_settings,
    load_breach_check_mode,
    load_log_level,
)
from dummy_user_manager.db import open_pool
from dummy_user_manager.repositories import RefreshTokenRepository, UserRepository
from dummy_user_manager.schemas import UserCreate, UserResponse
from dummy_user_manager.services import UserService
from dummy_user_manager.utils import setup_logger


def bootstrap_admin(pool: ConnectionPool) -> None:
    """
    Create the first admin from ADMIN_NAME, ADMIN_EMAIL and ADMIN_PASSWORD when no admin exists.

    Does nothing when the variables are not set or an admin already exists. The password goes
    through the breached password check like any other. Two replicas starting together may both
    try: the unique email lets one win, and the other logs it and goes on.

    Args:
        pool (ConnectionPool): The application's pool.

    Raises:
        ConfigurationError: If only some of the ADMIN_* variables are set.
        pydantic.ValidationError: If the name, email or password break the validation rules.
        BreachedPasswordError: If the password appears in a data breach (enforce mode).
    """
    values: dict[str, str] | None = admin_from_env()

    if values is None:
        return

    with pool.connection() as connection:
        service: UserService = UserService(
            UserRepository(connection),
            RefreshTokenRepository(connection),
            get_pwned_passwords_client(),
            get_breach_check_mode(),
        )

        if service.has_admin():
            logger.debug("An admin already exists; ADMIN_* variables ignored.")

            return

        try:
            admin: UserResponse = service.create_admin(
                UserCreate(name=values["name"], email=values["email"], password=values["password"])
            )
        except EmailAlreadyExistsError:
            logger.info("First admin already created by another replica; nothing to do.")

            return

        logger.info("First admin created from the environment — id='{}'.", admin.id)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """
    Configure the logger, check the settings, open the database pool and create the first admin
    on startup; close the pool and the Pwned Passwords client on shutdown.

    The schema is not created here: `uv run migrate` (an init container in Kubernetes) runs the
    Alembic migrations before the API starts.

    Args:
        app (FastAPI): The FastAPI application instance.

    Raises:
        ConfigurationError: If DATABASE_URL, JWT_SECRET_KEY or another setting is missing or
            invalid.
        psycopg_pool.PoolTimeout: If the database cannot be reached.
    """
    setup_logger(level=load_log_level())  # LOG_LEVEL in any case; fails fast on another value

    logger.info("Starting up Dummy User Manager...")

    load_auth_settings()  # fail fast on a missing or weak JWT_SECRET_KEY
    load_breach_check_mode()  # and on an unknown BREACHED_PASSWORD_CHECK
    pool: ConnectionPool = open_pool()
    app.state.pool = pool

    try:
        bootstrap_admin(pool)

        yield
    finally:
        pool.close()

    if get_pwned_passwords_client.cache_info().currsize:
        get_pwned_passwords_client().close()
        get_pwned_passwords_client.cache_clear()

    logger.info("Shutting down Dummy User Manager.")


app: FastAPI = FastAPI(
    title="Dummy User Manager",
    description=(
        "A simple user management API built with FastAPI and PostgreSQL. Log in at `/auth/token` "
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
