from pathlib import Path

import pytest

from mdlint.document import Document
from mdlint.rules.md028 import MD028, MD028Config
from tests.conftest import load_fixture


class TestMD028:
    @pytest.fixture
    def rule(self) -> MD028:
        return MD028()

    @pytest.fixture
    def config(self) -> MD028Config:
        return MD028Config()

    def test_valid_document(self, rule: MD028, config: MD028Config) -> None:
        """Valid document passes the rule."""
        content = load_fixture("md028", "valid.md")
        doc = Document(Path("valid.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_invalid_document(self, rule: MD028, config: MD028Config) -> None:
        """Invalid document triggers violations."""
        content = load_fixture("md028", "invalid.md")
        doc = Document(Path("invalid.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert violations[0].rule_id == "MD028"
        assert violations[0].line == 3
        assert "blank" in violations[0].message.lower()

    def test_continued_blockquote_valid(self, rule: MD028, config: MD028Config) -> None:
        """Blockquotes with > on blank lines are valid (same blockquote)."""
        content = load_fixture("md028", "continued_blockquote.md")
        doc = Document(Path("continued_blockquote.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_no_blockquotes(self, rule: MD028, config: MD028Config) -> None:
        """Document without blockquotes passes."""
        content = "# Heading\n\nSome text here.\n"
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_single_blockquote(self, rule: MD028, config: MD028Config) -> None:
        """Single blockquote passes."""
        content = "> This is a blockquote.\n"
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_multiple_blank_lines_between_blockquotes(
        self, rule: MD028, config: MD028Config
    ) -> None:
        """Multiple blank lines between blockquotes trigger multiple violations."""
        content = "> First blockquote\n\n\n> Second blockquote\n"
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        # Each blank line between blockquotes is a violation
        assert len(violations) == 2
        assert violations[0].line == 2
        assert violations[1].line == 3

    def test_blockquote_with_text_between(self, rule: MD028, config: MD028Config) -> None:
        """Blockquotes separated by text are valid."""
        content = "> First blockquote\n\nSome text\n\n> Second blockquote\n"
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_multiple_separate_violations(self, rule: MD028, config: MD028Config) -> None:
        """Multiple separate blank line violations in document."""
        content = "> Quote 1\n\n> Quote 2\n\n> Quote 3\n"
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 2
        assert violations[0].line == 2
        assert violations[1].line == 4

    def test_nested_blockquotes(self, rule: MD028, config: MD028Config) -> None:
        """Nested blockquotes with proper continuation are valid."""
        content = "> Outer\n> > Inner\n"
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_column_is_one(self, rule: MD028, config: MD028Config) -> None:
        """Column should always be 1 for blank line violations."""
        content = "> First\n\n> Second\n"
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert violations[0].column == 1

    def test_fenced_code_block_no_false_positive(self, rule: MD028, config: MD028Config) -> None:
        """Lines starting with > inside fenced code blocks are not blockquotes."""
        content = load_fixture("md028", "fenced_code_block.md")
        doc = Document(Path("fenced_code_block.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_indented_code_block_no_false_positive(self, rule: MD028, config: MD028Config) -> None:
        """Lines starting with > inside indented code blocks are not blockquotes."""
        content = load_fixture("md028", "indented_code_block.md")
        doc = Document(Path("indented_code_block.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_blockquotes_inside_list_item(self, rule: MD028, config: MD028Config) -> None:
        """Blockquotes inside list items separated by blank line trigger violation."""
        content = load_fixture("md028", "list_blockquotes.md")
        doc = Document(Path("list_blockquotes.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert violations[0].line == 4

    def test_fix_corrects_invalid(self, rule: MD028, config: MD028Config) -> None:
        """Fix adds > to blank lines between blockquotes."""
        content = load_fixture("md028", "invalid.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_fix_returns_none_for_valid(self, rule: MD028, config: MD028Config) -> None:
        """Fix returns None for already valid content."""
        content = load_fixture("md028", "valid.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is None

    def test_fix_multiple_blank_lines(self, rule: MD028, config: MD028Config) -> None:
        """Fix handles multiple blank lines between blockquotes."""
        content = "> First blockquote\n\n\n> Second blockquote\n"
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        assert result == "> First blockquote\n>\n>\n> Second blockquote\n"
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_fix_multiple_separate_violations(self, rule: MD028, config: MD028Config) -> None:
        """Fix handles multiple separate blank line violations."""
        content = "> Quote 1\n\n> Quote 2\n\n> Quote 3\n"
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        assert result == "> Quote 1\n>\n> Quote 2\n>\n> Quote 3\n"
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_fix_list_blockquotes(self, rule: MD028, config: MD028Config) -> None:
        """Fix preserves indentation for blockquotes inside list items."""
        content = load_fixture("md028", "list_blockquotes.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []
        # Verify indentation is preserved
        fixed_lines = result.split("\n")
        assert fixed_lines[3] == "  >"

    def test_fix_continued_blockquote_returns_none(self, rule: MD028, config: MD028Config) -> None:
        """Fix returns None for blockquotes already using > on blank lines."""
        content = load_fixture("md028", "continued_blockquote.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is None

    def test_fix_no_blockquotes(self, rule: MD028, config: MD028Config) -> None:
        """Fix returns None when there are no blockquotes."""
        content = "# Heading\n\nSome text here.\n"
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is None

    def test_github_alerts_still_reported(self, rule: MD028, config: MD028Config) -> None:
        """Alerts separated by a blank line are separate quotes, so the gap is reported."""
        content = load_fixture("md028", "github_alerts.md")
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert [v.line for v in violations] == [3]

    def test_fix_declines_before_github_alert(self, rule: MD028, config: MD028Config) -> None:
        """Merging would turn the second alert's marker into plain text in the first."""
        content = load_fixture("md028", "github_alerts.md")
        doc = Document(Path("test.md"), content)
        assert rule.fix(doc, config) is None

    def test_fix_merges_only_non_alert_quotes(self, rule: MD028, config: MD028Config) -> None:
        """Plain quotes are merged; a following alert (any case) is left separate."""
        content = load_fixture("md028", "github_alerts_mixed.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result == "> Plain one.\n>\n> Plain two.\n\n> [!caution]\n> Careful.\n"
        assert rule.fix(Document(Path("test.md"), result), config) is None

    def test_quote_ending_with_lazy_line(self, rule: MD028, config: MD028Config) -> None:
        """A quote ends after its lazy continuation lines, so the blank line after them counts."""
        content = load_fixture("md028", "lazy_continuation.md")
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert [v.line for v in violations] == [3, 9]

    def test_fix_quote_ending_with_lazy_line(self, rule: MD028, config: MD028Config) -> None:
        """The merged blank line keeps the list indentation of the quotes it joins."""
        content = load_fixture("md028", "lazy_continuation.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        fixed_lines = result.split("\n")
        assert fixed_lines[2] == ">"
        assert fixed_lines[8] == "  >"
        assert rule.check(Document(Path("test.md"), result), config) == []

    def test_quotes_in_different_containers(self, rule: MD028, config: MD028Config) -> None:
        """A quote in a list item and a quote after the list are not one split quote."""
        content = load_fixture("md028", "different_containers.md")
        doc = Document(Path("test.md"), content)

        assert rule.check(doc, config) == []
        assert rule.fix(doc, config) is None

    def test_callouts_reported_but_not_merged(self, rule: MD028, config: MD028Config) -> None:
        """Gaps before Obsidian callouts of any type are reported, but the fix keeps them."""
        content = load_fixture("md028", "callouts.md")
        doc = Document(Path("test.md"), content)

        assert [v.line for v in rule.check(doc, config)] == [4, 7, 9, 11, 16]
        assert rule.fix(doc, config) is None

    @pytest.mark.parametrize(
        "line",
        [
            "[!x](url)",
            "[!x][ref]",
            "[!x]: url",
            "![x]",
            "[![badge](image)](url)",
            "text [!x]",
            "- [!x]",
            "    [!x]",
        ],
    )
    def test_fix_merges_quote_that_is_not_a_callout(
        self, rule: MD028, config: MD028Config, line: str
    ) -> None:
        """Links, images, list items and code that resemble a callout marker are merged."""
        doc = Document(Path("test.md"), f"> First\n\n> {line}\n")
        assert rule.fix(doc, config) == f"> First\n>\n> {line}\n"
