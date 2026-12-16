"""
Check Site

Checks the site that `npm run build` left in `site/dist`, as a visitor gets it:

- every link, image and anchor between its pages leads to something, the base path of GitHub Pages
  included (what leads to the code on GitHub, `site/prepare.mjs` checks while it builds);
- every Mermaid diagram is drawn, in a real browser.

The second part needs the Chromium of Playwright, or the installed Google Chrome:

    uv run playwright install --only-shell chromium
    uv run python scripts/check_site.py
"""

from __future__ import annotations

import sys
from functools import partial
from html.parser import HTMLParser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from typing import Final
from urllib.parse import unquote, urljoin, urlsplit

from playwright.sync_api import Browser, Error, Page, Playwright, sync_playwright

DIST: Final[Path] = Path(__file__).resolve().parent.parent / "site" / "dist"
HOST: Final[str] = "http://site.invalid"
DIAGRAM: Final[str] = '<pre class="mermaid"'
DRAW_TIMEOUT: Final[int] = 30_000


class PageParser(HTMLParser):
    """
    Collects what a page links to and the anchors that it has.
    """

    def __init__(self) -> None:
        """
        Start with nothing collected.
        """
        super().__init__()
        self.links: list[str] = []
        self.anchors: set[str] = set()
        self.canonical: str = ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        """
        Keep the links and the id of a tag.

        Args:
            tag (str): The name of the tag.
            attrs (list[tuple[str, str | None]]): Its attributes.
        """
        values: dict[str, str] = {name: value or "" for name, value in attrs}

        if "id" in values:
            self.anchors.add(values["id"])

        if tag == "link" and values.get("rel") == "canonical":
            self.canonical = values["href"]
        elif tag in {"a", "link", "img", "script", "source"}:
            self.links += [values[name] for name in ("href", "src") if values.get(name)]


def read_pages(dist: Path) -> dict[str, PageParser]:
    """
    Read every page of the site.

    Args:
        dist (Path): The folder of the build.

    Returns:
        dict[str, PageParser]: Each page by its path, such as `docs/xok/index.html`.
    """
    pages: dict[str, PageParser] = {}

    for path in sorted(dist.rglob("*.html")):
        parser: PageParser = PageParser()
        parser.feed(path.read_text(encoding="utf-8"))
        pages[path.relative_to(dist).as_posix()] = parser

    return pages


def base_path(pages: dict[str, PageParser]) -> str:
    """
    Find where the site lives, from the address that its home page says it has.

    Args:
        pages (dict[str, PageParser]): The pages.

    Returns:
        str: The path, with a slash at both ends, such as `/dummy-user-manager/`.
    """
    return urlsplit(pages["index.html"].canonical).path


def check_links(dist: Path, pages: dict[str, PageParser]) -> list[str]:
    """
    Check the links between the pages.

    Args:
        dist (Path): The folder of the build.
        pages (dict[str, PageParser]): Its pages.

    Returns:
        list[str]: The errors.
    """
    base: str = base_path(pages)
    errors: list[str] = []

    for name, page in pages.items():
        here: str = f"{HOST}{base}{name.removesuffix('index.html')}"

        for link in page.links:
            target: str = urljoin(here, link)

            if not target.startswith(f"{HOST}/"):
                continue

            path: str = unquote(urlsplit(target).path)
            anchor: str = unquote(urlsplit(target).fragment)
            file: str = path.removeprefix(base) + ("index.html" if path.endswith("/") else "")

            if not path.startswith(base) or not (dist / file).is_file():
                errors.append(f"{name}: broken link: {link}")
            elif anchor and file in pages and anchor not in pages[file].anchors:
                errors.append(f"{name}: no such heading: {link}")

    return errors


def launch(playwright: Playwright) -> Browser:
    """
    Open the Chromium of Playwright, or the installed Google Chrome when it was not downloaded.

    Args:
        playwright (Playwright): The running Playwright.

    Returns:
        Browser: The browser, with no window.
    """
    try:
        return playwright.chromium.launch()
    except Error:
        return playwright.chromium.launch(channel="chrome")


def check_diagrams(dist: Path, pages: dict[str, PageParser]) -> tuple[int, list[str]]:
    """
    Open every page that has a diagram and see whether each one is drawn.

    Args:
        dist (Path): The folder of the build.
        pages (dict[str, PageParser]): Its pages.

    Returns:
        tuple[int, list[str]]: How many diagrams there are, and the errors.
    """
    expected: dict[str, int] = {
        name: count
        for name in pages
        if (count := (dist / name).read_text(encoding="utf-8").count(DIAGRAM))
    }
    errors: list[str] = []

    with TemporaryDirectory() as folder, sync_playwright() as playwright:
        # The same path as on GitHub Pages, so that a script with a wrong address is found too.
        root: Path = Path(folder) / base_path(pages).strip("/")
        root.parent.mkdir(parents=True, exist_ok=True)
        root.symlink_to(dist)
        server: ThreadingHTTPServer = ThreadingHTTPServer(
            ("127.0.0.1", 0), partial(QuietHandler, directory=folder)
        )
        Thread(target=server.serve_forever, daemon=True).start()
        browser: Browser = launch(playwright)

        for name, count in expected.items():
            page: Page = browser.new_page()
            problems: list[str] = []
            page.on("pageerror", lambda error, found=problems: found.append(str(error)))
            page.goto(f"http://127.0.0.1:{server.server_port}{base_path(pages)}{name}")

            try:
                page.wait_for_function(
                    "count => document.querySelectorAll('pre.mermaid[data-processed] > svg').length"
                    " === count",
                    arg=count,
                    timeout=DRAW_TIMEOUT if not problems else 1,
                )
            except Error:
                problems.append("a diagram was not drawn")

            if page.locator("svg[aria-roledescription=error]").count():
                problems.append("a diagram has an error")

            errors += [f"{name}: {problem}" for problem in problems]
            page.close()

        browser.close()
        server.shutdown()

    return sum(expected.values()), errors


class QuietHandler(SimpleHTTPRequestHandler):
    """
    Serves the site with no line for each request.
    """

    def log_message(self, format: str, *args: object) -> None:
        """
        Say nothing.

        Args:
            format (str): The message.
            args (object): Its values.
        """


def main() -> int:
    """
    Check the whole site and print the errors.

    Returns:
        int: 0 when there are none, 1 otherwise.
    """
    if not (DIST / "index.html").is_file():
        print("No site in site/dist: run `npm run build` in site/ first.", file=sys.stderr)

        return 1

    pages: dict[str, PageParser] = read_pages(DIST)
    errors: list[str] = check_links(DIST, pages)
    diagrams, broken = check_diagrams(DIST, pages)
    errors += broken

    if not diagrams:
        errors.append("no diagram found: did their markup change?")

    print("\n".join(errors) if errors else f"No errors in {len(pages)} pages, {diagrams} diagrams.")

    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
