"""
Check Text

Checks the grammar and spelling of the docs, in English, Brazilian Portuguese and Latin American
Spanish, with a local LanguageTool server.

Every Markdown doc at the root, in `api/` and under `docs/` goes through LanguageTool's HTTP API in
the language its name gives (`README.pt-BR.md` is pt-BR, `README.es-419.md` is es-419, `README.md`
is en-US), and any match that `scripts/text_check.toml` does not allow fails the check. Markdown
that is not prose (code, link targets, HTML, table rules, file and identifier names) is not checked.
A fenced block marked `text` is prose, such as the session prompt, and is checked. CLAUDE.md and the
4.0 plan are working notes, dense with identifiers, and are not checked.

Start the server first (`scripts/languagetool.sh`, which needs Java 17 or newer), then:

    uv run python scripts/check_text.py [--url http://127.0.0.1:8081] [files...]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tomllib
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Final

ROOT: Final[Path] = Path(__file__).resolve().parent.parent
CONFIG: Final[Path] = ROOT / "scripts" / "text_check.toml"
DEFAULT_LANGUAGE: Final[str] = "en-US"
# The language in a doc's name and in text_check.toml, and LanguageTool's code for it: it has no
# Latin American Spanish, so those docs are checked as plain Spanish.
LANGUAGES: Final[dict[str, str]] = {"en-US": "en-US", "pt-BR": "pt-BR", "es-419": "es"}
NOT_CHECKED: Final[frozenset[str]] = frozenset({"CLAUDE.md", "plan-4.0.md"})

# Markdown that is not prose, by what it stands for in a sentence: a word (inline code, URLs,
# a link whose text is a URL, snake_case, file names and paths, HTTP methods with a path), a
# paragraph break (a table cell bar and its padding) or nothing (comments, HTML, link brackets
# and targets, table rules, heading, list and emphasis marks, indentation, GitHub alert markers).
_TARGET: Final[str] = r"\]\((?:[^()\n]|\([^()\n]*\))*\)"
MARKUP: Final[re.Pattern[str]] = re.compile(
    r"(?P<word>`[^`\n]*(?:\n[^`\n]*)?`|<https?://[^>\n]+>|https?://[^\s)]+"
    rf"|\[[^\]\s]*[./][^\]\s]*{_TARGET}|\b\w+_\w+\b"
    r"|[\w.*/-]+\.(?:md|json|yml|yaml|toml|py|sh|svg|png|lock|duckdb)\b"
    r"|(?<![\w/])\.?[\w.-]+/(?:[\w.*{}-]+/?)*)"
    r"|(?P<none><!--.*?-->|<[^>\n]+>|!?\[(?=[^\]\n]*\]\()"
    rf"|{_TARGET}"
    r"|^[ \t>]*\|?(?:[ \t]*:?-+:?[ \t]*\|)+[ \t]*:?-*:?[ \t]*$"
    r"|^>[ \t]*\[![A-Z]+\]|^[ \t]*>[ \t]?"
    r"|^#{1,6} |^[ \t]*(?:[-*]|\d+\.) |^[ \t]+|\*\*?)"
    r"|(?P<cell>[ \t]*\|[ \t]*)",
    re.DOTALL | re.MULTILINE,
)
STANDS_FOR: Final[dict[str, str]] = {"word": "X", "none": "", "cell": "\n\n"}
FENCE: Final[re.Pattern[str]] = re.compile(r"^[ \t]*```(\w*)[ \t]*$")
WORD: Final[re.Pattern[str]] = re.compile(r"[\w'’-]+")

# A chunk of text: (is_markup, chunk, what LanguageTool reads in its place).
type Part = tuple[bool, str, str]


def language_of(path: Path) -> str:
    """
    Tell a doc's language from its name (`README.pt-BR.md` is pt-BR).

    Args:
        path (Path): The doc.

    Returns:
        str: The language, a key of `LANGUAGES`; en-US when the name has none.
    """
    suffix: str = path.name.split(".")[-2] if path.name.count(".") > 1 else DEFAULT_LANGUAGE

    return suffix if suffix in LANGUAGES else DEFAULT_LANGUAGE


def split_inline(text: str) -> list[Part]:
    """
    Split prose into text and inline-markup chunks.

    Args:
        text (str): Markdown with no fenced code block.

    Returns:
        list[Part]: The chunks, which join back into the text.
    """
    parts: list[Part] = []
    last: int = 0

    for match in MARKUP.finditer(text):
        if match.start() > last:
            parts.append((False, text[last : match.start()], ""))

        parts.append((True, match.group(), STANDS_FOR[match.lastgroup or "none"]))
        last = match.end()

    if last < len(text):
        parts.append((False, text[last:], ""))

    return parts


def split_markdown(text: str) -> list[Part]:
    """
    Split a Markdown file into prose and markup chunks.

    Fenced code blocks are markup and read as a paragraph break, except blocks marked `text`,
    whose fences are markup and whose content is prose.

    Args:
        text (str): The whole file.

    Returns:
        list[Part]: The chunks, which join back into the text.
    """
    parts: list[Part] = []
    prose: list[str] = []
    code: list[str] | None = None
    in_text_block: bool = False

    for line in text.splitlines(keepends=True):
        fence: re.Match[str] | None = FENCE.match(line.rstrip("\n"))

        if code is not None:
            code.append(line)

            if fence and not fence.group(1):
                parts.append((True, "".join(code), "\n\n"))
                code = None

            continue

        if fence and in_text_block and not fence.group(1):
            parts += split_inline("".join(prose))
            parts.append((True, line, "\n\n"))
            prose, in_text_block = [], False
        elif fence and fence.group(1) == "text":
            parts += split_inline("".join(prose))
            parts.append((True, line, "\n\n"))
            prose, in_text_block = [], True
        elif fence:
            parts += split_inline("".join(prose))
            prose, code = [], [line]
        else:
            prose.append(line)

    parts += split_inline("".join(prose))

    if code is not None:  # an unclosed fence: keep it as markup
        parts.append((True, "".join(code), "\n\n"))

    return parts


def check(url: str, language: str, parts: list[Part]) -> list[dict[str, Any]]:
    """
    Send a text to LanguageTool.

    Args:
        url (str): The server's base URL.
        language (str): The LanguageTool language code.
        parts (list[Part]): The text as chunks.

    Returns:
        list[dict[str, Any]]: LanguageTool's matches, with offsets in UTF-16 units.

    Raises:
        urllib.error.URLError: If the server cannot be reached.
    """
    annotation: list[dict[str, str]] = [
        {"markup": chunk, "interpretAs": reads} if is_markup else {"text": chunk}
        for is_markup, chunk, reads in parts
    ]
    body: bytes = urllib.parse.urlencode(
        {"language": language, "data": json.dumps({"annotation": annotation})}
    ).encode()

    with urllib.request.urlopen(f"{url}/v2/check", body, timeout=120) as response:
        return json.load(response)["matches"]


def allowed(
    match: dict[str, Any], flagged: str, language: str, config: dict[str, Any], words: set[str]
) -> bool:
    """
    Tell whether a match is allowed by the configuration.

    Args:
        match (dict[str, Any]): A LanguageTool match.
        flagged (str): The text it flags.
        language (str): The text's language.
        config (dict[str, Any]): The parsed `text_check.toml`.
        words (set[str]): Words that are never misspellings in this language.

    Returns:
        bool: True when the match is not an error for this project.
    """
    rule: str = match["rule"]["id"]
    disabled: dict[str, list[str]] = config.get("disabled", {})

    if rule in disabled.get("all", []) or rule in disabled.get(language, []):
        return True

    if match["rule"].get("issueType") == "misspelling" or "SPELL" in rule or "MORFOLOGIK" in rule:
        tokens: list[str] = WORD.findall(flagged)

        if tokens and all(token in words for token in tokens):
            return True

    return any(
        flagged == item["text"] and item.get("rule", rule) == rule
        for item in config.get("ignore", {}).get(language, [])
    )


def main() -> int:
    """
    Check every doc and print the errors.

    Returns:
        int: 0 when there are none, 1 otherwise.
    """
    parser: argparse.ArgumentParser = argparse.ArgumentParser(
        description=(__doc__ or "").strip().splitlines()[0]
    )
    parser.add_argument(
        "--url", default=os.environ.get("LANGUAGETOOL_URL", "http://127.0.0.1:8081")
    )
    parser.add_argument("paths", nargs="*", type=Path, help="only these files")
    args: argparse.Namespace = parser.parse_args()

    config: dict[str, Any] = tomllib.loads(CONFIG.read_text(encoding="utf-8"))
    allow: dict[str, list[str]] = config.get("allow", {})
    words: dict[str, set[str]] = {
        language: set(allow.get("all", [])) | set(allow.get(language, [])) for language in LANGUAGES
    }
    files: list[Path] = args.paths or sorted(
        path
        for pattern in ("*.md", "api/*.md", "docs/**/*.md", "site/*.md")
        for path in ROOT.glob(pattern)
        if path.name not in NOT_CHECKED
    )
    errors: int = 0

    for path in files:
        path = path.resolve()
        relative: Path = path.relative_to(ROOT)
        language: str = language_of(path)
        parts: list[Part] = split_markdown(path.read_text(encoding="utf-8"))
        whole: str = "".join(chunk for _, chunk, _ in parts)
        utf16: bytes = whole.encode("utf-16-le")  # LanguageTool counts offsets in UTF-16 units

        for match in check(args.url, LANGUAGES[language], parts):
            start: int = 2 * match["offset"]
            end: int = 2 * (match["offset"] + match["length"])
            flagged: str = utf16[start:end].decode("utf-16-le")

            if allowed(match, flagged, language, config, words[language]):
                continue

            errors += 1
            line: int = 1 + utf16[:start].decode("utf-16-le").count("\n")
            fixes: str = ", ".join(r["value"] for r in match["replacements"][:3])

            print(f"{relative}:{line}: [{language}] {match['rule']['id']} '{flagged}': ", end="")
            print(match["message"])

            if fixes:
                print(f"    suggestion: {fixes}")

    print(f"{errors} error(s) in {len(files)} file(s)" if errors else "No text errors.")

    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
