"""
API Docs

The pages of Swagger UI and ReDoc, which load their scripts from a CDN, by exact version and with
the hash of each file. FastAPI's own pages ask for whatever version 5 is today, with no hash, on a
page where people type their password. The Go API serves the same files, copied by
scripts/export_openapi.py.
"""

from __future__ import annotations

from pathlib import Path
from typing import Final

from fastapi import FastAPI
from starlette.requests import Request
from starlette.responses import HTMLResponse, Response

PAGES: Final[Path] = Path(__file__).parent / "pages"
ROUTES: Final[dict[str, str]] = {
    "/docs": "docs.html",
    "/docs/oauth2-redirect": "oauth2-redirect.html",
    "/redoc": "redoc.html",
}


def add_docs(app: FastAPI) -> None:
    """
    Add the routes of the pages to the app, outside its OpenAPI schema.

    Args:
        app (FastAPI): The app, made with no docs of its own.
    """
    contents: dict[str, str] = {
        path: (PAGES / name).read_text(encoding="utf-8") for path, name in ROUTES.items()
    }

    async def page(request: Request) -> Response:
        """
        Answer with a page.

        Args:
            request (Request): The request.

        Returns:
            Response: The page of this path.
        """
        return HTMLResponse(contents[request.scope["path"].rstrip("\n")])

    for path in ROUTES:
        app.router.add_route(path, page, methods=["GET"], include_in_schema=False)
