"""
Application Entry Point

Initializes the FastAPI app, registers routers, and manages the database lifespan.
"""

from __future__ import annotations

from asyncio import get_running_loop
from collections.abc import AsyncIterator, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager, contextmanager
from typing import Final

from anyio import fail_after
from fastapi import FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from loguru import logger
from pydantic import ValidationError

from dummy_user_manager.api.dependencies import (
    DbDep,
    get_breach_check_mode,
    get_pwned_passwords_client,
)
from dummy_user_manager.api.docs import add_docs
from dummy_user_manager.api.middleware import BodyLimitMiddleware, SecurityHeadersMiddleware
from dummy_user_manager.api.routes import (
    AUTH_ROUTER,
    INVITES_ROUTER,
    PERSONAL_TOKENS_ROUTER,
    USERS_ROUTER,
)
from dummy_user_manager.core import (
    ConfigurationError,
    EmailAlreadyExistsError,
    admin_from_env,
    load_auth_settings,
    load_breach_check_mode,
    load_database_url,
    load_log_level,
    load_max_login_attempts,
)
from dummy_user_manager.db import (
    DRIVER_ERRORS,
    UNAVAILABLE_ERRORS,
    Database,
    Pool,
    engine_for,
    explain_error,
    open_pool,
)
from dummy_user_manager.repositories import (
    InviteRepository,
    RefreshTokenRepository,
    UserRepository,
)
from dummy_user_manager.schemas import (
    ErrorResponse,
    HealthResponse,
    UserCreate,
    UserResponse,
    ValidationErrorResponse,
)
from dummy_user_manager.services import UserService
from dummy_user_manager.utils import describe_error, setup_logger

# Below the readiness probe's timeoutSeconds (3), so the probe gets the 503 and not a timeout.
READINESS_TIMEOUT_SECONDS: Final[float] = 2.0
# One thread, so one readiness query at a time: while the database hangs, its query keeps the thread
# and the checks that follow time out in the queue, taking no thread nor connection of their own. A
# CapacityLimiter would not do: anyio frees its slot at the deadline, with the thread still running.
READINESS_EXECUTOR: Final[ThreadPoolExecutor] = ThreadPoolExecutor(1, "readiness")


def bootstrap_admin(database: Database) -> None:
    """
    Create the first admin from ADMIN_NAME, ADMIN_EMAIL and ADMIN_PASSWORD when no admin exists. One
    who has yet to set a password does not count.

    Does nothing when the variables are not set or an admin already exists. The password goes
    through the breached password check like any other. Two replicas starting together may both
    try: the unique email lets one win, and the other logs it and goes on. An ADMIN_EMAIL that
    belongs to a plain user, or to a pending admin, changes nobody: it logs a warning.

    Args:
        database (Database): The application's database.

    Raises:
        ConfigurationError: If only some of the ADMIN_* variables are set, or one breaks the
            validation rules.
        BreachedPasswordError: If the password appears in a data breach (enforce mode).
    """
    values: dict[str, str] | None = admin_from_env()

    if values is None:
        return

    service: UserService = UserService(
        UserRepository(database),
        RefreshTokenRepository(database),
        InviteRepository(database),
        get_pwned_passwords_client(),
        get_breach_check_mode(),
    )

    if service.has_admin():
        logger.debug("An admin already exists; ADMIN_* variables ignored.")

        return

    try:
        payload: UserCreate = UserCreate(
            name=values["name"], email=values["email"], password=values["password"]
        )
    except ValidationError as exception:
        # Pydantic's own text quotes the rejected value, and this error ends up in the log.
        problems: list[str] = [
            f"ADMIN_{str(error['loc'][0]).upper()}: {error['msg']}" for error in exception.errors()
        ]

        raise ConfigurationError("\n".join(problems)) from None

    try:
        admin: UserResponse = service.create_admin(payload)
    except EmailAlreadyExistsError:
        if service.has_admin():
            logger.info("First admin already created by another replica; nothing to do.")
        else:
            logger.warning(
                "No admin exists, and ADMIN_EMAIL belongs to a user without the admin role or "
                "without a password: "
                "set another ADMIN_EMAIL, or run create-admin."
            )

        return

    logger.info("First admin created from the environment — id='{}'.", admin.id)


@contextmanager
def without_driver_errors() -> Iterator[None]:
    """
    Turn an error of the database on startup into one of ours, since the server logs it whole: the
    driver's text has the host and the user.

    Yields:
        None: Control.

    Raises:
        ConfigurationError: If the database failed.
    """
    try:
        yield
    except DRIVER_ERRORS as exception:
        message: str = f"The database failed: {describe_error(exception)}."

        if isinstance(exception, UNAVAILABLE_ERRORS):
            message = f"No connection to the database: {describe_error(exception)}."
        elif explanation := explain_error(exception):
            message = explanation

        raise ConfigurationError(message) from None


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
            invalid, or if the database cannot be reached or has no schema.
    """
    setup_logger(level=load_log_level())  # LOG_LEVEL in any case; fails fast on another value

    logger.info("Starting up Dummy User Manager...")

    load_auth_settings()  # fail fast on a missing or weak JWT_SECRET_KEY
    load_breach_check_mode()  # and on an unknown BREACHED_PASSWORD_CHECK
    load_max_login_attempts()  # and on a MAX_LOGIN_ATTEMPTS that is not a positive integer
    url: str = load_database_url()

    with without_driver_errors():
        pool: Pool = open_pool(url)

    app.state.pool = pool
    app.state.database = Database(pool.connection, engine_for(url))

    try:
        with without_driver_errors():
            bootstrap_admin(app.state.database)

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
        "Nobody needs another user manager. Until they see this one. The same API in Python or in "
        "Go, on PostgreSQL or MySQL, with the same answers. Log in at `/auth/token` (or with the "
        "**Authorize** button) to call the protected routes. A program can use a personal token "
        "instead, created at `/users/me/tokens`."
    ),
    version="4.0.1",
    lifespan=lifespan,
    docs_url=None,  # see add_docs()
    redoc_url=None,
)

app.add_middleware(BodyLimitMiddleware)
app.add_middleware(SecurityHeadersMiddleware)  # the last one added is the outermost
add_docs(app)
app.include_router(AUTH_ROUTER)
app.include_router(INVITES_ROUTER)
app.include_router(PERSONAL_TOKENS_ROUTER)
app.include_router(USERS_ROUTER)


@app.exception_handler(RequestValidationError)
async def validation_error(_: Request, exception: RequestValidationError) -> JSONResponse:
    """
    Answer 422 to an invalid request with the type, the location and the message of each error.

    FastAPI's own answer also quotes the rejected input, a password included, and fails on one
    that cannot be written as JSON (a lone surrogate such as "\\ud800", a NaN).

    Args:
        _ (Request): The request.
        exception (RequestValidationError): What is wrong with it.

    Returns:
        JSONResponse: The 422, as described by ValidationErrorResponse.
    """
    body: ValidationErrorResponse = ValidationErrorResponse.model_validate(
        {"detail": exception.errors()}
    )

    return JSONResponse(body.model_dump(), status_code=status.HTTP_422_UNPROCESSABLE_CONTENT)


@app.get(
    "/health",
    tags=["Health"],
    summary="Health check",
    description="Tell whether the API process is running. It does not check the database.",
)
async def health_check() -> HealthResponse:
    """
    Answer that the process is up (the liveness check).

    Async on purpose: a plain function would wait for one of the threads that the requests use, and
    while a frozen database holds them all, Kubernetes would restart a process that is fine.

    Returns:
        HealthResponse: Always `ok`.
    """
    return HealthResponse()


@app.get(
    "/health/ready",
    tags=["Health"],
    summary="Readiness check",
    description=(
        "Tell whether the API can serve requests: it runs a query on the database and waits up to "
        "2 seconds for the answer."
    ),
    responses={
        status.HTTP_503_SERVICE_UNAVAILABLE: {
            "model": ErrorResponse,
            "description": "The database does not answer",
        }
    },
)
async def readiness_check(db: DbDep) -> HealthResponse:
    """
    Run a query on the database (the readiness check).

    The deadline is kept here, not by the database or the driver, so it also holds for a server
    that accepts connections and never answers. The query is left behind then, the only one, until
    the database answers or the connection is given up as dead.

    Args:
        db (DbDep): The application's database.

    Returns:
        HealthResponse: `ok`, when the query succeeded.

    Raises:
        HTTPException: 503 if the query fails or takes too long.
    """
    try:
        with fail_after(READINESS_TIMEOUT_SECONDS):
            await get_running_loop().run_in_executor(READINESS_EXECUTOR, db.ping)
    except Exception as exception:
        # The class only: the driver's message may carry the host and user.
        logger.warning("Not ready — reason='{}'.", type(exception).__name__)

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Database unavailable."
        ) from exception

    return HealthResponse()
