"""
Swagger UI QA

Drives the interactive docs in a real browser: a protected route fails before login, the
Authorize button logs in with the OAuth2 password flow, and the same route then works.

Swagger UI loads its scripts from a CDN, so this test needs internet access.
"""

from __future__ import annotations

import re

from playwright.sync_api import Browser, Error, Locator, Page, expect

from .conftest import Server
from .report import QaReport

ME_OPERATION: str = "#operations-Users-get_me_users_me_get"
LIST_OPERATION: str = "#operations-Users-list_users_users_get"
LOADS: int = 3  # of /docs, before giving up on the CDN


def execute(page: Page, operation: str) -> int:
    """
    Open an operation in Swagger UI, run it and read the status it got.

    Args:
        page (Page): The Swagger UI page.
        operation (str): The CSS selector of the operation block.

    Returns:
        int: The HTTP status the browser got, once Swagger UI shows it.
    """
    block: Locator = page.locator(operation)

    if "is-open" not in (block.get_attribute("class") or ""):
        block.locator(".opblock-summary").first.click()

    try_out: Locator = block.locator(".try-out__btn")

    try_out.wait_for()

    if try_out.inner_text().strip() == "Try it out":
        try_out.click()

    with page.expect_response(lambda response: "/users" in response.url) as info:
        block.get_by_role("button", name="Execute").click()

    status: int = info.value.status
    shown: Locator = block.locator(".live-responses-table .response .response-col_status")

    expect(shown.first).to_have_text(re.compile(rf"^{status}\b"))

    return status


def open_docs(browser: Browser, server: Server) -> Page:
    """
    Open /docs in a new page, and wait until Swagger UI shows the routes. The page is loaded again
    when it does not: the CDN is not ours, and CI would fail for its bad minute.

    Args:
        browser (Browser): The headless browser.
        server (Server): The running API.

    Returns:
        Page: The page. Close it when done.
    """
    page: Page = browser.new_page()

    page.set_default_timeout(15_000)

    for attempt in range(1, LOADS + 1):
        try:
            page.goto(f"{server.base_url}/docs")
            page.locator(ME_OPERATION).wait_for()

            break
        except Error:
            if attempt == LOADS:
                raise

    return page


def authorize(page: Page, server: Server) -> bool:
    """
    Log the admin in through the Authorize button.

    Args:
        page (Page): The page with Swagger UI.
        server (Server): The running API.

    Returns:
        bool: Whether Swagger UI holds a token now.
    """
    page.locator(".auth-wrapper .authorize").click()
    modal: Locator = page.locator(".modal-ux")
    modal.locator("#oauth_username").fill(server.admin_email)
    modal.locator("#oauth_password").fill(server.admin_password)
    modal.locator(".auth-btn-wrapper .authorize").click()
    logout: Locator = modal.locator(".auth-btn-wrapper button", has_text="Logout")
    logout.wait_for()
    logged_in: bool = logout.is_visible()
    modal.get_by_role("button", name="Close").first.click()

    return logged_in


def test_swagger_authorize(browser: Browser, server: Server, report: QaReport) -> None:
    """
    Log in through the Authorize button.

    Args:
        browser (Browser): The headless browser.
        server (Server): The running API.
        report (QaReport): The QA report.
    """
    report.section("Swagger UI — Authorize button (browser)")
    page: Page = open_docs(browser, server)

    report.check(
        "UI",
        "/docs loads, with the Authorize button",
        200 if page.locator(".auth-wrapper .authorize").is_visible() else 0,
        200,
    )
    report.check(
        "UI",
        "Authorize with the admin's email and password",
        200 if authorize(page, server) else 0,
        200,
        "Swagger holds the bearer token",
    )

    page.close()


def test_swagger_calls(browser: Browser, server: Server, report: QaReport) -> None:
    """
    Call protected routes from Swagger UI, before and after the login.

    Args:
        browser (Browser): The headless browser.
        server (Server): The running API.
        report (QaReport): The QA report.
    """
    report.section("Swagger UI — protected routes (browser)")
    page: Page = open_docs(browser, server)

    report.check("UI", "GET /users/me before Authorize", execute(page, ME_OPERATION), 401)

    assert authorize(page, server)

    report.check("UI", "GET /users/me after Authorize", execute(page, ME_OPERATION), 200)
    report.check(
        "UI", "GET /users after Authorize (admin route)", execute(page, LIST_OPERATION), 200
    )

    page.close()
