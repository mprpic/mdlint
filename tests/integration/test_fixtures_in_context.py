"""Run every rule's fixtures again in other surroundings, where its result should not change.

A rule is usually written and tested on plain paragraphs, and then goes wrong in a blockquote, a
table cell or after a backslash escape. These tests cover such combinations without a fixture for
each: a fixture is put in a context, and the rule must report the same places in it as before.
"""

import html
import itertools
import re
from collections.abc import Callable
from functools import cache
from pathlib import Path

import pytest

from mdlint.document import Document
from mdlint.linter import Linter
from mdlint.rules.base import RuleConfig
from mdlint.rules.md043 import MD043Config
from mdlint.rules.md044 import MD044Config
from mdlint.rules.md054 import MD054Config
from mdlint.rules.mdl003 import ForbiddenPattern, MDL003Config
from mdlint.rules.registry import RULE_REGISTRY
from tests.conftest import FIXTURES_DIR

# A changed document, and where each 1-indexed line of the original starts in it: its line number
# and the width of the text put before it.
Moved = tuple[str, dict[int, tuple[int, int]]]


def _indent(content: str, intro: list[str], prefix: str) -> Moved:
    lines = content.removesuffix("\n").split("\n")
    moved = {n: (n + len(intro), len(prefix)) for n in range(1, len(lines) + 1)}
    changed = [prefix + line if line else prefix.rstrip() for line in lines]
    return "\n".join(intro + changed) + "\n", moved


def in_quote(content: str) -> Moved:
    return _indent(content, [], "> ")


def in_list_item(content: str) -> Moved:
    return _indent(content, ["- Item", ""], "  ")


def after_front_matter(content: str) -> Moved:
    return _indent(content, ["---", "key: value", "---", ""], "")


def _one_line_paragraphs(content: str) -> set[int]:
    """The 1-indexed lines of the paragraphs that more text can be put around."""
    tokens = Document(Path("test.md"), content).tokens
    return {
        token.map[1]
        for opening, token in itertools.pairwise(tokens)
        if opening.type == "paragraph_open"
        and opening.level == 0
        and token.map
        and token.map[1] - token.map[0] == 1
        and "|" not in token.content
    }


def after_escapes(content: str) -> Moved:
    """Put markers that are escaped, and so open nothing, before the text of paragraphs."""
    escapes = r"Escaped \` and \[ and \<!-- or \<a then "
    paragraphs = _one_line_paragraphs(content)
    lines: list[str] = []
    moved: dict[int, tuple[int, int]] = {}
    for n, line in enumerate(content.split("\n"), start=1):
        prefix = escapes if n in paragraphs else ""
        lines.append(prefix + line)
        moved[n] = (n, len(prefix))
    return "\n".join(lines), moved


def in_table_cell(content: str) -> Moved:
    """Put paragraphs in a table cell, next to one with unpaired markers and an escaped pipe."""
    first_cells = r"| ` [x **a \| | "
    paragraphs = _one_line_paragraphs(content)
    lines: list[str] = []
    moved: dict[int, tuple[int, int]] = {}
    for n, line in enumerate(content.split("\n"), start=1):
        if n in paragraphs:
            lines += ["| a | b |", "| - | - |", f"{first_cells}{line} |"]
            moved[n] = (len(lines), len(first_cells))
        else:
            lines.append(line)
            moved[n] = (len(lines), 0)
    return "\n".join(lines), moved


# Settings for rules that report nothing by default
SETTINGS: dict[str, RuleConfig] = {
    "MD043": MD043Config(headings=["# Required"]),
    "MD044": MD044Config(names=["JavaScript", "GitHub", "Python"]),
    "MD054": MD054Config(inline=False, shortcut=False, autolink=False),
    "MDL003": MDL003Config(patterns=[ForbiddenPattern(pattern="Acme|TODO|wiki")]),
}
# Rules that check something else than the Markdown itself: MDL001 what other rules report, MDL004
# the name of the file, MDL005 the front matter, MDL006 the length, which a context changes, and
# MDL007 the links in other files
NOT_ABOUT_CONTENT = {"MDL001", "MDL004", "MDL005", "MDL006", "MDL007"}
RULES = sorted(RULE_REGISTRY.keys() - NOT_ABOUT_CONTENT)

BLOCK_CONTEXTS = [in_quote, in_list_item, after_front_matter]
INLINE_CONTEXTS = [after_escapes, in_table_cell]

# Rules about inline content, whose violations have a meaningful column
INLINE_RULES = [
    "MD011", "MD033", "MD034", "MD037", "MD038", "MD039", "MD042", "MD044", "MD045",
    "MD049", "MD050", "MD051", "MD052", "MD053", "MD054", "MD059", "MDL002", "MDL003",
]  # fmt: skip

# Why a rule reports other lines in a context, and in which of its fixtures. Check a new entry
# against markdownlint and the rule's documentation first: a difference is a bug unless one of
# them says otherwise. The inline contexts and the fixes have no exceptions.
EXCEPTIONS: dict[tuple[Callable[[str], Moved], str], tuple[str, set[str]]] = {
    (in_quote, "MD012"): (
        "a line with only a quote marker is not blank to it, as in markdownlint",
        {"blank_line_at_end.md", "blank_lines_at_end.md", "invalid.md"},
    ),
    (in_quote, "MD018"): (
        "looks only at the start of lines, as markdownlint does",
        {
            "closed_headings.md",
            "consecutive_lines.md",
            "invalid.md",
            "other_blocks.md",
            "paragraph_above_table.md",
        },
    ),
    (in_quote, "MD020"): (
        "looks only at the start of lines, as markdownlint does",
        {
            "hash_in_text.md",
            "hash_in_text_fixed.md",
            "invalid.md",
            "long_closing_hashes.md",
            "mismatched_hashes.md",
            "missing_left_space.md",
            "missing_right_space.md",
            "other_blocks.md",
            "other_blocks_fixed.md",
            "wide_spacing.md",
        },
    ),
    (in_quote, "MD023"): (
        "documented to accept headings in quotes",
        {"blockquote_setext.md", "invalid.md"},
    ),
    (in_quote, "MD025"): (
        "a heading in a quote is not the document's title, as in markdownlint",
        {"invalid.md"},
    ),
    (in_quote, "MD027"): (
        "the added marker changes the width of the tabs after it",
        {"fenced_code_tabs.md", "space_between_markers.md", "tab_after_marker.md"},
    ),
    (in_quote, "MD028"): (
        "a blank line with the outer quote's marker is not blank",
        {
            "callouts.md",
            "github_alerts.md",
            "github_alerts_mixed.md",
            "invalid.md",
            "lazy_continuation.md",
            "list_blockquotes.md",
        },
    ),
    (in_quote, "MD036"): (
        "emphasis in a quote is not a heading, as in markdownlint",
        {"full_width.md", "invalid.md"},
    ),
    (in_quote, "MD041"): (
        "a quote is not a heading",
        {
            "comment_heading.md",
            "comment_no_heading.md",
            "html_h1.md",
            "html_h1_attr.md",
            "setext_h1.md",
            "valid.md",
        },
    ),
    (in_quote, "MD047"): (
        "the context adds the missing final newline",
        {"invalid.md"},
    ),
    (in_list_item, "MD004"): (
        "the marker of the list around it sets the expected style",
        {"asterisk.md", "plus.md"},
    ),
    (in_list_item, "MD018"): (
        "looks only at the start of lines, as markdownlint does",
        {
            "closed_headings.md",
            "consecutive_lines.md",
            "invalid.md",
            "other_blocks.md",
            "paragraph_above_table.md",
        },
    ),
    (in_list_item, "MD020"): (
        "looks only at the start of lines, as markdownlint does",
        {
            "hash_in_text.md",
            "hash_in_text_fixed.md",
            "invalid.md",
            "long_closing_hashes.md",
            "mismatched_hashes.md",
            "missing_left_space.md",
            "missing_right_space.md",
            "other_blocks.md",
            "other_blocks_fixed.md",
            "wide_spacing.md",
        },
    ),
    (in_list_item, "MD023"): (
        "documented to accept headings in list items",
        {"blockquote_setext.md", "invalid.md"},
    ),
    (in_list_item, "MD027"): (
        "the added indentation changes the width of the tabs after it",
        {"fenced_code_tabs.md", "space_between_markers.md", "tab_after_marker.md"},
    ),
    (in_list_item, "MD032"): (
        "only outer lists need blank lines around them",
        {
            "blockquote_adjacent_list.md",
            "blockquote_missing_blank.md",
            "comment_multiline.md",
            "invalid.md",
            "invalid_mixed_markers.md",
        },
    ),
    (in_list_item, "MD036"): (
        "emphasis in a list is not a heading, as in markdownlint",
        {"full_width.md", "invalid.md"},
    ),
    (in_list_item, "MD041"): (
        "a list is not a heading",
        {
            "comment_heading.md",
            "comment_html_h1.md",
            "comment_html_h2.md",
            "comment_no_heading.md",
            "four_dash_first_line.md",
            "h2_first.md",
            "html_div_h1.md",
            "html_h1.md",
            "html_h1_attr.md",
            "html_h2.md",
            "invalid.md",
            "preamble_heading.md",
            "preamble_html_heading.md",
            "preamble_no_heading.md",
            "preamble_wrong_level.md",
            "setext_h1.md",
            "setext_h2.md",
            "valid.md",
        },
    ),
    (in_list_item, "MD047"): (
        "the context adds the missing final newline",
        {"invalid.md"},
    ),
    (after_front_matter, "MD047"): (
        "the context adds the missing final newline",
        {"invalid.md"},
    ),
}

# Rules whose fix changes the text on purpose, and not only its markup
TEXT_CHANGING_FIXES = {"MD011", "MD014", "MD018", "MD020", "MD026", "MD039", "MD044"}


@cache
def _fixtures(rule_id: str) -> list[tuple[str, str]]:
    """Name and content of a rule's fixtures, without those that only work at a file's start."""
    fixtures = [
        (path.name, path.read_text(encoding="utf-8"))
        for path in sorted((FIXTURES_DIR / rule_id.lower()).glob("*.md"))
    ]
    return [
        (name, content)
        for name, content in fixtures
        if content.strip() and not content.startswith(("---\n", "+++\n"))
    ]


def _places(rule_id: str, content: str) -> list[tuple[int, int]]:
    """Lines and columns of a rule's violations."""
    rule = RULE_REGISTRY[rule_id]()
    config = SETTINGS.get(rule_id) or rule.config_class()
    violations = rule.check(Document(Path("test.md"), content), config)
    return sorted((violation.line, violation.column) for violation in violations)


def _name(value: object) -> str | None:
    """Test ID of a context; pytest names the other parameters."""
    return getattr(value, "__name__", None)


@pytest.mark.parametrize("rule_id", RULES)
def test_fixtures_have_violations(rule_id: str) -> None:
    """Without any, the other tests would pass for a rule whatever it does."""
    assert any(_places(rule_id, content) for _, content in _fixtures(rule_id)), "see SETTINGS"


@pytest.mark.parametrize("rule_id", RULES)
@pytest.mark.parametrize("context", BLOCK_CONTEXTS, ids=_name)
def test_same_lines_in_block_context(context: Callable[[str], Moved], rule_id: str) -> None:
    """A rule reports the same lines inside other blocks, unless EXCEPTIONS says why not."""
    different = set()
    for name, content in _fixtures(rule_id):
        changed, moved = context(content)
        # Rules that report whole lines give column 1 everywhere, so columns are not compared
        expected = [moved[line][0] for line, _ in _places(rule_id, content)]
        if [line for line, _ in _places(rule_id, changed)] != expected:
            different.add(name)

    _, expected_to_differ = EXCEPTIONS.get((context, rule_id), ("", set()))
    assert different == expected_to_differ


@pytest.mark.parametrize("rule_id", INLINE_RULES)
@pytest.mark.parametrize("context", INLINE_CONTEXTS, ids=_name)
def test_same_columns_in_inline_context(context: Callable[[str], Moved], rule_id: str) -> None:
    """Text around it does not change what a rule finds in a piece of inline content."""
    for name, content in _fixtures(rule_id):
        changed, moved = context(content)
        expected = sorted(
            (moved[line][0], column + moved[line][1]) for line, column in _places(rule_id, content)
        )
        assert _places(rule_id, changed) == expected, name


@pytest.mark.parametrize("rule_id", RULES)
def test_same_places_for_any_address(rule_id: str) -> None:
    """Links to `file:` addresses, which markdown-it refuses, count like those it accepts."""
    for name, content in _fixtures(rule_id):
        refused, accepted = (content.replace("https:", scheme) for scheme in ("file:", "fish:"))
        assert _places(rule_id, refused) == _places(rule_id, accepted), name


def _visible_text(content: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]*>", "", Document.render_html(content))).split())


@pytest.mark.parametrize("rule_id", [r for r in RULES if RULE_REGISTRY[r]().fixable])
@pytest.mark.parametrize("context", BLOCK_CONTEXTS + INLINE_CONTEXTS, ids=_name)
def test_fix_in_context(context: Callable[[str], Moved], rule_id: str) -> None:
    """In every context, fixing again changes nothing, and the text a reader sees stays."""
    configs = {rule_id: SETTINGS[rule_id]} if rule_id in SETTINGS else None
    linter = Linter(rule_configs=configs, enabled_rules={rule_id})
    for name, content in _fixtures(rule_id):
        changed, _ = context(content)
        _, fixed = linter.fix_stdin(changed)
        assert linter.fix_stdin(fixed)[1] == fixed, name
        if rule_id not in TEXT_CHANGING_FIXES:
            assert _visible_text(fixed) == _visible_text(changed), name
