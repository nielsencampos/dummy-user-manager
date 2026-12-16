"""
Project Tree Tests

The map of the project (docs/tree.md) is up to date, and scripts/project_tree.py fails when it
should: a file or a folder with no sentence, a sentence with no file, a language that is missing, a
step of the login that moved. Each is tried on a small project made for the test.
"""

from __future__ import annotations

from pathlib import Path
from types import ModuleType
from typing import Final

from pytest import CaptureFixture, MonkeyPatch, fixture, mark
from scripts import project_tree

FILES: Final[frozenset[str]] = frozenset(
    {"README.md", "README.pt-BR.md", "src/a.py", "src/a.go", "src/cases/1.json", "src/cases/2.json"}
)
TEXT: Final[str] = """
[text.{language}]
title = "Map"
intro = "Intro."
login_title = "Login"
login_intro = "Start."
login_column = "What"
login_end = "End."
map_title = "All"
map_intro = "Click."
"""
LOGIN: Final[str] = """
[[login]]
en = "Step"
pt-BR = "Passo"
es-419 = "Paso"
python = "src/a.py::login"
go = "src/a.go::Login"
"""
SENTENCES: Final[dict[str, str]] = {
    path: f'[files."{path}"]\nen = "The {name}."\npt-BR = "O {name}."\nes-419 = "El {name}."\n'
    for path, name in {
        "README.md": "readme",
        "src/": "`code` & more",
        "src/a.*": "program",
        "src/cases/": "folder of cases",
        "src/cases/*.json": "cases",
    }.items()
}


@fixture
def project(tmp_path: Path) -> Path:
    """
    Make a small project with a complete map.
    """
    for path in FILES:
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text("")

    (tmp_path / "src/a.py").write_text("def login() -> None: ...\n")
    (tmp_path / "src/a.go").write_text("func (s *Service) Login(ctx context.Context) {}\n")
    write_sentences(tmp_path, SENTENCES)

    return tmp_path


def write_sentences(project: Path, sentences: dict[str, str]) -> None:
    """
    Write the scripts/tree.toml of a project.
    """
    texts: str = "".join(TEXT.format(language=name) for name in project_tree.LANGUAGES)
    (project / "docs").mkdir(exist_ok=True)
    (project / "scripts").mkdir(exist_ok=True)
    (project / project_tree.SENTENCES).write_text(texts + LOGIN + "".join(sentences.values()))


def errors_of(project: Path, files: set[str] | None = None) -> list[str]:
    """
    Build the map of a project and return what is wrong.
    """
    return project_tree.build(project, files or set(FILES))[1]


def test_the_map_of_this_project_is_up_to_date(capsys: CaptureFixture[str]) -> None:
    """
    Every file has a sentence, every sentence a file, and the three pages are what they give.
    """
    assert project_tree.main(["--check"]) == 0, capsys.readouterr().out


def test_complete_project(project: Path) -> None:
    """
    Files of one kind share a line, a folder opens and closes, and each language links to its docs.
    """
    pages, errors = project_tree.build(project, set(FILES))
    portuguese: str = pages[project / "docs/tree.pt-BR.md"]
    spanish: str = pages[project / "docs/tree.es-419.md"]

    assert errors == []
    assert "- [`README.pt-BR.md`](../README.pt-BR.md): O readme." in portuguese
    assert "- [`README.md`](../README.md): El readme." in spanish  # it has no Spanish one
    assert (
        "[`1.json`](../src/cases/1.json), [`2.json`](../src/cases/2.json): O cases." in portuguese
    )
    assert "<summary><b>src/</b>: O <code>code</code> &amp; more.</summary>" in portuguese
    assert portuguese.count("<details>") == portuguese.count("</details>") == 2


@mark.parametrize("new", ["src/b.py", "src/new/a.py", "docs/GUIDE.pt-BR.md"])
def test_file_without_a_sentence(project: Path, new: str) -> None:
    """
    A new file fails, and so does a translation of a doc that does not exist.
    """
    assert f"{new}: no sentence in scripts/tree.toml" in errors_of(project, {*FILES, new})


def test_folder_without_a_sentence(project: Path) -> None:
    """
    A folder fails too, even when a pattern fits its files.
    """
    write_sentences(project, {k: v for k, v in SENTENCES.items() if k != "src/cases/"})

    assert errors_of(project) == ["src/cases/: no sentence in scripts/tree.toml"]


@mark.parametrize("gone", ["README.md", "src/a.*", "src/cases/*.json"])
def test_sentence_without_a_file(project: Path, gone: str) -> None:
    """
    A sentence whose files are all gone fails, a pattern included.
    """
    files: set[str] = {
        path for path in FILES if not Path(path).full_match(gone) and path != "README.pt-BR.md"
    }

    assert f"{gone}: a sentence in scripts/tree.toml with no such file" in errors_of(project, files)


def test_missing_language(project: Path) -> None:
    """
    A sentence in two languages is not enough.
    """
    sentence: str = SENTENCES["README.md"].replace('es-419 = "El readme."\n', "")
    write_sentences(project, {**SENTENCES, "README.md": sentence})

    assert errors_of(project) == ["README.md: no sentence in es-419"]


@mark.parametrize(
    ("file", "content"),
    [("src/a.py", "def log_in(): ...\n"), ("src/a.go", "// Login is elsewhere\n")],
)
def test_step_of_the_login_that_moved(project: Path, file: str, content: str) -> None:
    """
    A function that was renamed fails, though its file is still there.
    """
    (project / file).write_text(content)

    assert [error.partition("::")[0] for error in errors_of(project)] == [file]


def test_check_writes_nothing(
    project: Path, monkeypatch: MonkeyPatch, capsys: CaptureFixture[str]
) -> None:
    """
    `--check` fails on an old page and leaves it as it is; without it, the page is written.
    """
    tree: ModuleType = project_tree
    monkeypatch.setattr(tree, "ROOT", project)
    monkeypatch.setattr(tree, "tracked_files", lambda: set(FILES))
    page: Path = project / "docs/tree.md"
    page.write_text("old")

    assert tree.main(["--check"]) == 1
    assert "docs/tree.md: out of date" in capsys.readouterr().out
    assert page.read_text() == "old"
    assert tree.main([]) == 0
    assert tree.main(["--check"]) == 0
    assert tree.main(["--chekc"]) == 2
