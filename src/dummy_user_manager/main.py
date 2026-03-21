"""
Application Entry Point

Initializes the FastAPI app, registers routers, and manages the database lifespan.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from os import getenv

from fastapi import FastAPI
from loguru import logger

from dummy_user_manager.api.routes import AUTH_ROUTER, USERS_ROUTER
from dummy_user_manager.db.connection import init_db
from dummy_user_manager.utils import setup_logger


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """
    Configure the logger, initialize the database on startup, and log shutdown.

    Args:
        app (FastAPI): The FastAPI application instance.
    """
    log_level: str = getenv("LOG_LEVEL", "INFO")

    setup_logger(level=log_level)

    logger.info("Starting up Dummy User Manager...")

    init_db()

    yield

    logger.info("Shutting down Dummy User Manager.")


app: FastAPI = FastAPI(
    title="Dummy User Manager",
    description="A simple CRUD backend for managing users, built with FastAPI and DuckDB.",
    version="0.9.0",
    lifespan=lifespan,
)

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
