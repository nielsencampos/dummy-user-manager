"""
Test Check Site

`scripts/check_site.py` finds a broken link, anchor and image of the site. CI runs it on the real
one, with the diagrams in a browser.
"""

from __future__ import annotations

from pathlib import Path

from pytest import mark
from scripts.check_site import check_links, read_pages

HOME: str = """
<link rel="canonical" href="https://owner.github.io/project/">
<h2 id="início">Start</h2>
"""


def write_site(folder: Path, body: str) -> Path:
    """
    Write a site of two pages and one image, under the base path `/project/`.

    Args:
        folder (Path): Where to write it.
        body (str): What the second page has.

    Returns:
        Path: The folder.
    """
    (folder / "docs/page").mkdir(parents=True)
    (folder / "index.html").write_text(HOME, encoding="utf-8")
    (folder / "docs/page/index.html").write_text(f'<h2 id="here"></h2>{body}', encoding="utf-8")
    (folder / "duck.svg").write_text("<svg/>", encoding="utf-8")

    return folder


@mark.parametrize(
    "body",
    [
        '<a href="/project/">home</a>',
        '<a href="/project/#in%C3%ADcio">an anchor of another page</a>',
        '<a href="#here">an anchor of this page</a>',
        '<a href="../../">relative</a>',
        '<img src="/project/duck.svg">',
        '<a href="https://example.com/nowhere">outside: not checked</a>',
    ],
)
def test_good_links_pass(tmp_path: Path, body: str) -> None:
    """
    What leads to something is no error.
    """
    site: Path = write_site(tmp_path, body)

    assert check_links(site, read_pages(site)) == []


@mark.parametrize(
    ("body", "error"),
    [
        ('<a href="/project/gone/">x</a>', "broken link: /project/gone/"),
        ('<a href="/docs/page/">without the base path</a>', "broken link: /docs/page/"),
        ('<a href="#gone">x</a>', "no such heading: #gone"),
        ('<a href="/project/#gone">x</a>', "no such heading: /project/#gone"),
        ('<img src="/project/gone.svg">', "broken link: /project/gone.svg"),
    ],
)
def test_bad_links_are_found(tmp_path: Path, body: str, error: str) -> None:
    """
    What leads nowhere is an error, with the page that has it.
    """
    site: Path = write_site(tmp_path, body)

    assert check_links(site, read_pages(site)) == [f"docs/page/index.html: {error}"]
