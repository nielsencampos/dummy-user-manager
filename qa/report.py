"""
QA Report

Collects the checks the QA suite makes against the live API and renders them as an HTML page,
one section per flow, in the format of the v1 report.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from html import escape
from http import HTTPStatus
from typing import Final

METHOD_COLORS: Final[dict[str, tuple[str, str]]] = {
    "GET": ("#dbeafe", "#1d4ed8"),
    "POST": ("#dcfce7", "#15803d"),
    "PUT": ("#fef3c7", "#b45309"),
    "PATCH": ("#ede9fe", "#6d28d9"),
    "DELETE": ("#fee2e2", "#b91c1c"),
    "UI": ("#e0f2fe", "#0369a1"),
}

STYLE: Final[str] = """
body { font-family: Arial, Helvetica, sans-serif; margin: 0; background: #fff; color: #111827; }
main { width: 1400px; padding: 48px 56px; }
h1 { font-size: 34px; margin: 0 0 6px; }
.subtitle { color: #6b7280; font-size: 21px; margin-bottom: 36px; }
h2 { color: #6b7280; font-size: 20px; letter-spacing: 1px; text-transform: uppercase;
     border-bottom: 2px solid #e5e7eb; padding-bottom: 8px; margin: 34px 0 6px; }
.row { display: flex; align-items: center; gap: 16px; padding: 9px 0;
       border-bottom: 1px solid #f3f4f6; font-size: 20px; }
.method { min-width: 74px; text-align: center; font-weight: bold; border-radius: 5px;
          padding: 4px 8px; font-size: 18px; }
.label { flex: 1; font-family: "Courier New", monospace; }
.badge { font-weight: bold; border-radius: 5px; padding: 4px 12px; font-size: 18px;
         white-space: nowrap; }
.ok { background: #dcfce7; color: #15803d; }
.warn { background: #fef3c7; color: #b45309; }
.err { background: #fee2e2; color: #b91c1c; }
.note { color: #9ca3af; font-family: "Courier New", monospace; max-width: 520px;
        text-align: right; }
.fail { background: #fef2f2; }
.fail .label::after { content: "  ✗ expected " attr(data-expected); color: #b91c1c;
                      font-weight: bold; }
.attempts { display: flex; gap: 12px; margin: 12px 0; }
.attempt { flex: 1; text-align: center; border-radius: 5px; padding: 10px; font-size: 20px; }
.footer { margin-top: 40px; border: 2px solid #e5e7eb; border-radius: 8px; padding: 18px;
          text-align: center; font-size: 22px; color: #4b5563; background: #f9fafb; }
.footer.bad { color: #b91c1c; background: #fef2f2; border-color: #fecaca; }
"""


def status_text(status: int) -> str:
    """
    Return a status code with its reason phrase, such as "201 Created".

    Args:
        status (int): The HTTP status code.

    Returns:
        str: The code and its phrase.
    """
    try:
        return f"{status} {HTTPStatus(status).phrase}"
    except ValueError:
        return str(status)


def badge_class(status: int) -> str:
    """
    Pick the badge color of a status code: green for 2xx, amber for 403, red otherwise.

    Args:
        status (int): The HTTP status code.

    Returns:
        str: The CSS class.
    """
    if 200 <= status < 300:
        return "ok"

    return "warn" if status == 403 else "err"


@dataclass
class Row:
    """
    One check: what was called, the status it got, and whether that was the expected one.
    """

    method: str
    label: str
    status: int
    expected: int
    note: str

    @property
    def passed(self) -> bool:
        """
        Tell whether the status is the expected one.

        Returns:
            bool: True when the check passed.
        """
        return self.status == self.expected


@dataclass
class Attempts:
    """
    A run of attempts shown as boxes, as in the lockout sections.
    """

    statuses: list[int]
    expected: list[int]


@dataclass
class Section:
    """
    A titled group of checks.
    """

    title: str
    items: list[Row | Attempts] = field(default_factory=list)


class QaReport:
    """
    The checks of one QA run, in the order they were made.
    """

    def __init__(self) -> None:
        """
        Start an empty report.
        """
        self.sections: list[Section] = []
        self.version: str = "?"
        self.database: str = "?"
        self.api: str = "?"
        self.failed_tests: list[str] = []

    def section(self, title: str) -> None:
        """
        Start a new section; the next checks go into it.

        Args:
            title (str): The section title.
        """
        self.sections.append(Section(title))

    def check(self, method: str, label: str, status: int, expected: int, note: str = "") -> None:
        """
        Record a check, then fail the test if the status is not the expected one.

        Args:
            method (str): The HTTP method, or "UI" for a browser step.
            label (str): What was called, as shown in the report.
            status (int): The status the API answered.
            expected (int): The status the API should answer.
            note (str): A short result shown on the right.

        Raises:
            AssertionError: If the status is not the expected one.
        """
        self.sections[-1].items.append(Row(method, label, status, expected, note))

        assert status == expected, f"{method} {label}: expected {expected}, got {status}"

    def attempts(self, statuses: list[int], expected: list[int]) -> None:
        """
        Record a run of attempts (logins or password changes), then fail the test if any status
        is unexpected.

        Args:
            statuses (list[int]): The status of each attempt, in order.
            expected (list[int]): The status each attempt should get.

        Raises:
            AssertionError: If the statuses differ from the expected ones.
        """
        self.sections[-1].items.append(Attempts(statuses, expected))

        assert statuses == expected, f"attempts: expected {expected}, got {statuses}"

    @property
    def total(self) -> int:
        """
        Count the checks, each attempt included.

        Returns:
            int: The number of checks.
        """
        return sum(
            len(item.statuses) if isinstance(item, Attempts) else 1
            for section in self.sections
            for item in section.items
        )

    def _row_html(self, row: Row) -> str:
        """
        Render one check.

        Args:
            row (Row): The check.

        Returns:
            str: The HTML of the row.
        """
        background: str
        color: str
        background, color = METHOD_COLORS.get(row.method, ("#f3f4f6", "#374151"))
        note: str = f'<span class="note">{escape(row.note)}</span>' if row.note else ""

        return (
            f'<div class="row{"" if row.passed else " fail"}">'
            f'<span class="method" style="background:{background};color:{color}">'
            f"{escape(row.method)}</span>"
            f'<span class="label" data-expected="{row.expected}">{escape(row.label)}</span>'
            f'<span class="badge {badge_class(row.status)}">{status_text(row.status)}</span>'
            f"{note}</div>"
        )

    @staticmethod
    def _attempts_html(attempts: Attempts) -> str:
        """
        Render a run of attempts as boxes.

        Args:
            attempts (Attempts): The attempts.

        Returns:
            str: The HTML of the boxes.
        """
        boxes: list[str] = []

        for number, status in enumerate(attempts.statuses, start=1):
            locked: bool = status == 403
            css: str = "err" if locked else "warn"
            text: str = f"{status} Locked" if locked else str(status)

            boxes.append(f'<div class="attempt {css}">Attempt {number}<br>{text}</div>')

        return f'<div class="attempts">{"".join(boxes)}</div>'

    def to_html(self) -> str:
        """
        Render the whole report.

        Returns:
            str: A standalone HTML page.
        """
        parts: list[str] = []

        for section in self.sections:
            parts.append(f"<h2>{escape(section.title)}</h2>")

            for item in section.items:
                parts.append(
                    self._attempts_html(item)
                    if isinstance(item, Attempts)
                    else self._row_html(item)
                )

        failed: int = sum(
            1
            for section in self.sections
            for item in section.items
            if (item.statuses != item.expected if isinstance(item, Attempts) else not item.passed)
        )
        footer: str = (
            f'<div class="footer">All {self.total} checks passed ✓</div>'
            if failed == 0 and not self.failed_tests
            else f'<div class="footer bad">{failed} check(s) failed, '
            f"{len(self.failed_tests)} test(s) failed ✗</div>"
        )

        return (
            '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
            f"<title>Dummy User Manager QA v{escape(self.version)}</title>"
            f"<style>{STYLE}</style></head><body><main>"
            "<h1>Dummy User Manager — API Test Report</h1>"
            f'<div class="subtitle">{escape(self.api)} · {escape(self.database)} · '
            f"v{escape(self.version)} · OAuth2 + JWT · {self.total} checks · "
            f"{date.today().isoformat()}</div>"
            f"{''.join(parts)}{footer}</main></body></html>"
        )
