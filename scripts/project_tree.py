"""
Project Tree

Writes docs/tree.md, the map of the project, in its three languages. The files come from
`git ls-files` and the sentences from scripts/tree.toml, so the map cannot get old in silence: with
a file that has no sentence, or a sentence that has no file, it stops and says which one.

To add, rename or delete a file: change its sentence in scripts/tree.toml, `git add` both, and run
this. A new folder needs a sentence too, with a `/` at the end of its path.

    uv run python scripts/project_tree.py           write the three files
    uv run python scripts/project_tree.py --check   write nothing, fail when one is old (CI)
"""

from __future__ import annotations

import re
import subprocess
import sys
import tomllib
from collections import defaultdict
from fnmatch import fnmatchcase
from html import escape
from pathlib import Path, PurePosixPath
from typing import Any, Final

ROOT: Final[Path] = Path(__file__).resolve().parent.parent
SENTENCES: Final[str] = "scripts/tree.toml"
LANGUAGES: Final[dict[str, str]] = {
    "en": "English",
    "pt-BR": "Português (Brasil)",
    "es-419": "Español (Latinoamérica)",
}

# What scripts/tree.toml has under [files]: for each path, the sentence in each language.
type Sentences = dict[str, dict[str, Any]]


def in_language(path: str, language: str) -> str:
    """
    Give the name that a doc has in a language.

    Args:
        path (str): The doc in English, such as `README.md`.
        language (str): The language, a key of LANGUAGES.

    Returns:
        str: The path, such as `README.pt-BR.md`, whether the file exists or not.
    """
    return path if language == "en" else f"{path.removesuffix('.md')}.{language}.md"


def without_translations(files: set[str]) -> set[str]:
    """
    Leave out the docs that are a translation of another: they share its sentence.

    Args:
        files (set[str]): Every file.

    Returns:
        set[str]: The files that need a sentence.
    """
    translations: set[str] = {
        in_language(path, language)
        for path in files
        if path.endswith(".md")
        for language in LANGUAGES
        if language != "en"
    }

    return files - translations


def folders_of(files: set[str]) -> set[str]:
    """
    List the folders that have files, at any depth.

    Args:
        files (set[str]): The files.

    Returns:
        set[str]: The folders, each with a `/` at the end.
    """
    return {f"{parent}/" for path in files for parent in PurePosixPath(path).parents} - {"./"}


def assign(files: set[str], sentences: Sentences) -> tuple[dict[str, str], list[str]]:
    """
    Find the sentence of each file and folder. The exact path wins over a pattern such as
    `api/cases/*.json`, which is for files of one kind, and a longer pattern over a shorter one.

    Args:
        files (set[str]): The files that need a sentence.
        sentences (Sentences): The sentences, by path.

    Returns:
        tuple[dict[str, str], list[str]]: The key in `sentences` of each path, and what is wrong.
    """
    keys: dict[str, str] = {}
    errors: list[str] = []
    patterns: list[str] = sorted((key for key in sentences if "*" in key), key=len, reverse=True)

    for path in sorted(files | folders_of(files)):
        matches: list[str] = [path] if path in sentences else []

        if not path.endswith("/"):
            matches += [key for key in patterns if fnmatchcase(path, key)]

        if matches:
            keys[path] = matches[0]
        else:
            errors.append(f"{path}: no sentence in {SENTENCES}")

    errors += [
        f"{key}: a sentence in {SENTENCES} with no such file"
        for key in sentences
        if key not in keys.values()
    ]
    errors += [
        f"{key}: no sentence in {language}"
        for key, sentence in sentences.items()
        for language in LANGUAGES
        if not sentence.get(language)
    ]

    return keys, errors


def wrong_steps(root: Path, steps: list[dict[str, Any]]) -> list[str]:
    """
    Check that each function of "follow a login" is still where the page says.

    Args:
        root (Path): The project's folder.
        steps (list[dict[str, Any]]): The steps, whose `python` and `go` are `file::name`.

    Returns:
        list[str]: What is wrong.
    """
    errors: list[str] = []

    for place in (step[side] for step in steps for side in ("python", "go")):
        path, _, name = place.partition("::")
        file: Path = root / path
        definition: str = rf"^\s*(?:(?:async )?def|class|type|func(?: \([^)]*\))?) {name}\b"

        if not file.is_file() or not re.search(definition, file.read_text("utf-8"), re.MULTILINE):
            errors.append(f"{place}: not there, but a step of the login in {SENTENCES} says so")

    return errors


def link(path: str, name: str) -> str:
    """
    Link to a file from docs/.

    Args:
        path (str): The file.
        name (str): The text of the link.

    Returns:
        str: The Markdown.
    """
    return f"[`{name}`](../{path})"


def folder_lines(
    folder: str, files: set[str], keys: dict[str, str], sentences: Sentences, language: str
) -> list[str]:
    """
    Write what is in a folder: its files, one line each or one for all of a kind, and then its
    folders, which open and close.

    Args:
        folder (str): The folder, with a `/` at the end; empty for the project's.
        files (set[str]): Every file, translations included.
        keys (dict[str, str]): The key in `sentences` of each path.
        sentences (Sentences): The sentences.
        language (str): The language to write in.

    Returns:
        list[str]: The lines.
    """
    here: dict[str, list[str]] = defaultdict(list)
    folders: list[str] = []

    for path in sorted(keys):
        parent, _, name = path.removesuffix("/").rpartition("/")

        if (f"{parent}/" if parent else "") != folder:
            continue

        if path.endswith("/"):
            folders.append(path)
        else:
            own: str = in_language(path, language) if path.endswith(".md") else path
            target: str = own if own in files else path
            shown: str = target.rpartition("/")[2]
            is_linked: bool = sentences[keys[path]].get("link", True)
            here[keys[path]].append(link(target, shown) if is_linked else f"`{name}`")

    lines: list[str] = [
        f"- {', '.join(names)}: {sentences[key][language]}" for key, names in here.items()
    ]

    for path in folders:
        # Markdown does not work inside <summary>, so a name between backticks becomes HTML.
        text: str = re.sub(
            r"`([^`]+)`", r"<code>\1</code>", escape(sentences[path][language], quote=False)
        )
        lines += [
            "",
            "<details>",
            f"<summary><b>{path.removesuffix('/').rpartition('/')[2]}/</b>: {text}</summary>",
            "<blockquote>",
            "",
            *folder_lines(path, files, keys, sentences, language),
            "",
            "</blockquote>",
            "</details>",
        ]

    return lines


def render(
    language: str, files: set[str], keys: dict[str, str], content: dict[str, Any], page: str
) -> str:
    """
    Write the whole page in a language.

    Args:
        language (str): The language.
        files (set[str]): Every file, translations included.
        keys (dict[str, str]): The key of the sentence of each path.
        content (dict[str, Any]): What scripts/tree.toml has.
        page (str): The page's name in English, such as `tree.md`.

    Returns:
        str: The Markdown.
    """
    text: dict[str, Any] = content["text"][language]
    languages: str = " · ".join(
        f"**{name}**" if other == language else f"[{name}]({in_language(page, other)})"
        for other, name in LANGUAGES.items()
    )
    steps: list[str] = []

    for number, step in enumerate(content["login"], start=1):
        places: list[str] = []

        for side in ("python", "go"):
            path, _, name = step[side].partition("::")
            places.append(f"{link(path, path.rpartition('/')[2])}<br>`{name}`")

        steps.append(f"| {number} | {step[language]} | {' | '.join(places)} |")

    return "\n".join(
        [
            f"<!-- Written by scripts/project_tree.py from {SENTENCES}. Do not edit it. -->",
            "",
            f"# {text['title']}",
            "",
            languages,
            "",
            text["intro"].strip(),
            "",
            f"## {text['login_title']}",
            "",
            text["login_intro"].strip(),
            "",
            f"| | {text['login_column']} | Python | Go |",
            "|---|---|---|---|",
            *steps,
            "",
            text["login_end"].strip(),
            "",
            f"## {text['map_title']}",
            "",
            text["map_intro"].strip(),
            "",
            *folder_lines("", files, keys, content["files"], language),
            "",
        ]
    )


def build(root: Path, files: set[str]) -> tuple[dict[Path, str], list[str]]:
    """
    Build the pages of a project.

    Args:
        root (Path): The project's folder, with scripts/tree.toml in it.
        files (set[str]): Its files, as `git ls-files` gives them.

    Returns:
        tuple[dict[Path, str], list[str]]: The content of each page, or what is wrong and no page.
    """
    content: dict[str, Any] = tomllib.loads((root / SENTENCES).read_text("utf-8"))
    keys, errors = assign(without_translations(files), content["files"])
    errors += wrong_steps(root, content["login"])

    if errors:
        return {}, errors

    return {
        root / "docs" / in_language("tree.md", language): render(
            language, files, keys, content, "tree.md"
        )
        for language in LANGUAGES
    }, []


def tracked_files() -> set[str]:
    """
    List the files of the repository, the ones that git knows.

    Returns:
        set[str]: Their paths.
    """
    listed: str = subprocess.run(
        ["git", "ls-files", "-z"], cwd=ROOT, check=True, capture_output=True, text=True
    ).stdout

    return set(filter(None, listed.split("\0")))


def main(arguments: list[str]) -> int:
    """
    Write the pages, or check them.

    Args:
        arguments (list[str]): `--check`, or nothing.

    Returns:
        int: 0 when all is well, 1 when something is wrong or out of date, 2 for a wrong argument.
    """
    if arguments not in ([], ["--check"]):
        print(f"Unknown arguments: {' '.join(arguments)}. Use --check or nothing.", file=sys.stderr)

        return 2

    pages, errors = build(ROOT, tracked_files())

    if not errors and arguments:
        errors = [
            f"{page.relative_to(ROOT)}: out of date, run scripts/project_tree.py"
            for page, text in pages.items()
            if not page.is_file() or page.read_text("utf-8") != text
        ]

    if errors:
        print("\n".join(errors))

        return 1

    if not arguments:
        for page, text in pages.items():
            page.write_text(text, encoding="utf-8")

    print(f"The map is {'up to date' if arguments else 'written'}, in {len(pages)} languages.")

    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
