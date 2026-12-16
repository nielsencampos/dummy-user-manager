"""
Check Docs

Checks what holds the docs together in their three languages, with no network and no server:

- every relative link, image and anchor in a Markdown doc points to something that exists;
- every English doc has its translations (`README.pt-BR.md`, `README.es-419.md`), and each one
  has the same headings, code blocks and tables, in the same order;
- every doc links to its other languages, and otherwise only to docs in its own language;
- the name of a page in `docs/` is lowercase, with hyphens.

The release notes under `docs/releases/` belong to their time: a language they were not written
in is not missing. CLAUDE.md, the contract's two pages and the 4.0 plan are in English only, so only
their links are checked.
Grammar and spelling are the job of `scripts/check_text.py`.

    uv run python scripts/check_docs.py
"""

from __future__ import annotations

import re
import sys
from itertools import zip_longest
from pathlib import Path
from typing import Final
from urllib.parse import unquote

ROOT: Final[Path] = Path(__file__).resolve().parent.parent
TRANSLATIONS: Final[tuple[str, ...]] = ("pt-BR", "es-419")
ENGLISH_ONLY: Final[frozenset[Path]] = frozenset(
    ROOT / name for name in ("CLAUDE.md", "api/README.md", "docs/contract.md", "docs/plan-4.0.md")
)
# Uppercase is for the files at the root. GitHub shows a README when somebody opens its folder, and
# the session prompt is a tool more than a page.
PAGE_NAME: Final[re.Pattern[str]] = re.compile(r"[a-z0-9.]+(?:-[a-z0-9.]+)*|README|SESSION_PROMPT")
OPTIONAL_TRANSLATIONS: Final[Path] = ROOT / "docs" / "releases"

FENCE: Final[re.Pattern[str]] = re.compile(r"^[ \t]*```[ \t]*(\w*)[ \t]*$")
HEADING: Final[re.Pattern[str]] = re.compile(r"^(#{1,6})[ \t]+(.+?)[ \t]*$")
TABLE_RULE: Final[re.Pattern[str]] = re.compile(r"^[ \t]*\|(?:[ \t]*:?-+:?[ \t]*\|)+[ \t]*$")
CODE_SPAN: Final[re.Pattern[str]] = re.compile(r"`[^`]*`")
LINK: Final[re.Pattern[str]] = re.compile(r"\]\(([^)\s]+)\)|\b(?:src|href)=\"([^\"]+)\"")
# A page of the repository on GitHub, from a file at the root and with no owner in it: GitHub shows
# the file at <owner>/<repo>/blob/<branch>/, so two folders up is the repository.
GITHUB_PAGE: Final[re.Pattern[str]] = re.compile(r"^\.\./\.\./(?:security|issues)(?:/|$)")
EXTERNAL: Final[re.Pattern[str]] = re.compile(r"^(?:[a-z][a-z0-9+.-]*:|//)", re.IGNORECASE)

# A piece of a doc's structure: (line number, what it is).
type Block = tuple[int, str]


def split_language(path: Path) -> tuple[Path, str | None]:
    """
    Split a doc's path into its English version and its language.

    Args:
        path (Path): The doc, such as `README.pt-BR.md`.

    Returns:
        tuple[Path, str | None]: The English doc (`README.md`) and the language; None for English.
    """
    for language in TRANSLATIONS:
        if path.name.endswith(f".{language}.md"):
            return path.with_name(path.name.removesuffix(f".{language}.md") + ".md"), language

    return path, None


def translate(english: Path, language: str | None) -> Path:
    """
    Give the path of a doc in a language.

    Args:
        english (Path): The English doc.
        language (str | None): The language; None for English.

    Returns:
        Path: The path, whether the file exists or not.
    """
    return english if language is None else english.with_name(f"{english.stem}.{language}.md")


def prose_lines(text: str) -> list[str]:
    """
    Blank the fenced code blocks of a doc, keeping its line numbers.

    Args:
        text (str): The whole file.

    Returns:
        list[str]: The lines, empty where there was code.
    """
    lines: list[str] = []
    in_code: bool = False

    for line in text.splitlines():
        if FENCE.match(line):
            in_code = not in_code
            lines.append("")
        else:
            lines.append("" if in_code else line)

    return lines


def structure(text: str) -> list[Block]:
    """
    List the headings, code blocks and tables of a doc.

    Args:
        text (str): The whole file.

    Returns:
        list[Block]: A heading by its level, a code block by its language and a table by its
            columns and rows, in order.
    """
    blocks: list[Block] = []
    in_code: bool = False

    for number, line in enumerate(text.splitlines(), start=1):
        if fence := FENCE.match(line):
            if not in_code:
                blocks.append((number, f"code block ({fence.group(1) or 'no language'})"))

            in_code = not in_code

    lines: list[str] = prose_lines(text)

    for index, line in enumerate(lines):
        if heading := HEADING.match(line):
            blocks.append((index + 1, f"level {len(heading.group(1))} heading"))
        elif TABLE_RULE.match(line):
            end: int = index + 1

            while end < len(lines) and lines[end].lstrip().startswith("|"):
                end += 1

            columns: int = line.count("|") - 1
            blocks.append((index + 1, f"table ({columns} columns, {end - index - 1} rows)"))

    return sorted(blocks)


def anchors(text: str) -> set[str]:
    """
    Build the anchors GitHub gives to the headings of a doc.

    Args:
        text (str): The whole file.

    Returns:
        set[str]: The anchors, with `-1`, `-2`... on repeated ones.
    """
    found: set[str] = set()
    seen: dict[str, int] = {}

    for line in prose_lines(text):
        heading: re.Match[str] | None = HEADING.match(line)

        if heading is None:
            continue

        title: str = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", heading.group(2))
        slug: str = re.sub(r"[^\w\- ]", "", title.lower()).replace(" ", "-")
        repeated: int = seen.get(slug, 0)
        seen[slug] = repeated + 1
        found.add(f"{slug}-{repeated}" if repeated else slug)

    return found


def links(text: str) -> list[tuple[int, str]]:
    """
    List the relative links, images and anchors of a doc, code left out.

    Args:
        text (str): The whole file.

    Returns:
        list[tuple[int, str]]: The line number and the target of each one.
    """
    # A code span may cross a line break: blank it in the whole text, keeping the breaks.
    prose: str = CODE_SPAN.sub(
        lambda span: "\n" * span.group().count("\n"), "\n".join(prose_lines(text))
    )

    return [
        (prose.count("\n", 0, match.start()) + 1, match.group(1) or match.group(2))
        for match in LINK.finditer(prose)
        if not EXTERNAL.match(match.group(1) or match.group(2))
    ]


def check_links(path: Path, text: str) -> list[str]:
    """
    Check the relative links of a doc and the language they lead to.

    Args:
        path (Path): The doc.
        text (str): Its content.

    Returns:
        list[str]: The errors.
    """
    errors: list[str] = []
    relative: Path = path.relative_to(ROOT)
    english, language = split_language(path)
    others: set[Path] = {
        version
        for other in (None, *TRANSLATIONS)
        if other != language and (version := translate(english, other)).exists()
    }
    linked: set[Path] = set()

    for line, link in links(text):
        if path.parent == ROOT and GITHUB_PAGE.match(link):
            continue

        file, _, anchor = unquote(link).partition("#")
        target: Path = (path.parent / file).resolve() if file else path

        if not target.is_relative_to(ROOT) or not target.exists():
            errors.append(f"{relative}:{line}: broken link: {link}")
            continue

        linked.add(target)

        if anchor and anchor not in anchors(target.read_text(encoding="utf-8")):
            errors.append(f"{relative}:{line}: no such heading: {link}")

        own: Path = translate(split_language(target)[0], language)

        if target.suffix == ".md" and target not in others and target != own and own.exists():
            errors.append(f"{relative}:{line}: links to {link} instead of {own.name}")

    errors += [
        f"{relative}:1: no link to {version.name}, the same doc in another language"
        for version in sorted(others - linked)
    ]

    return errors


def check_structure(english: Path, translated: Path) -> list[str]:
    """
    Compare the structure of a translation with the English doc.

    Args:
        english (Path): The English doc.
        translated (Path): Its translation.

    Returns:
        list[str]: The first difference, or nothing: what follows one is out of step anyway.
    """
    pairs = zip_longest(
        structure(english.read_text(encoding="utf-8")),
        structure(translated.read_text(encoding="utf-8")),
        fillvalue=(0, "nothing"),
    )

    for (english_line, expected), (line, actual) in pairs:
        if expected != actual:
            return [
                f"{translated.relative_to(ROOT)}:{line}: {actual}, but {english.name}"
                f":{english_line} has {expected}"
            ]

    return []


def main() -> int:
    """
    Check every doc and print the errors.

    Returns:
        int: 0 when there are none, 1 otherwise.
    """
    docs: list[Path] = sorted(
        {
            *ROOT.glob("*.md"),
            *ROOT.glob("api/*.md"),
            *ROOT.glob("docs/**/*.md"),
            *ROOT.glob("site/*.md"),
        }
    )
    errors: list[str] = []

    for path in docs:
        errors += check_links(path, path.read_text(encoding="utf-8"))
        english, language = split_language(path)

        if ROOT / "docs" in path.parents and not PAGE_NAME.fullmatch(english.stem):
            errors.append(f"{path.relative_to(ROOT)}:1: use lowercase and hyphens in its name")

        if language is not None:
            if english.exists():
                errors += check_structure(english, path)
            else:
                errors.append(f"{path.relative_to(ROOT)}:1: no English version, {english.name}")
        elif path not in ENGLISH_ONLY and path.parent != OPTIONAL_TRANSLATIONS:
            errors += [
                f"{path.relative_to(ROOT)}:1: no {wanted} version"
                for wanted in TRANSLATIONS
                if not translate(path, wanted).exists()
            ]

    print("\n".join(errors) if errors else f"No errors in {len(docs)} docs.")

    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
