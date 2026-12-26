from pathlib import Path

import pytest

from mdlint.document import Document
from mdlint.rules.md019 import MD019, MD019Config
from tests.conftest import load_fixture


class TestMD019:
    @pytest.fixture
    def rule(self) -> MD019:
        return MD019()

    @pytest.fixture
    def config(self) -> MD019Config:
        return MD019Config()

    def test_valid_document(self, rule: MD019, config: MD019Config) -> None:
        """Valid document with single space after hash passes."""
        content = load_fixture("md019", "valid.md")
        doc = Document(Path("valid.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_invalid_document(self, rule: MD019, config: MD019Config) -> None:
        """Invalid document with multiple spaces triggers violations."""
        content = load_fixture("md019", "invalid.md")
        doc = Document(Path("invalid.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 3
        assert violations[0].rule_id == "MD019"
        assert violations[0].line == 1
        assert violations[1].line == 3
        assert violations[2].line == 5

    def test_no_headings(self, rule: MD019, config: MD019Config) -> None:
        """Document without headings passes."""
        content = load_fixture("md019", "no_headings.md")
        doc = Document(Path("no_headings.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_setext_headings(self, rule: MD019, config: MD019Config) -> None:
        """Setext headings are not checked (no hash marks)."""
        content = load_fixture("md019", "setext_heading.md")
        doc = Document(Path("setext.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_mixed_valid_invalid(self, rule: MD019, config: MD019Config) -> None:
        """Only invalid headings are flagged."""
        content = load_fixture("md019", "mixed_valid_invalid.md")
        doc = Document(Path("mixed.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert violations[0].line == 3
        assert "Multiple spaces" in violations[0].message

    def test_violation_details(self, rule: MD019, config: MD019Config) -> None:
        """Violation includes correct details."""
        content = load_fixture("md019", "invalid.md")
        doc = Document(Path("invalid.md"), content)

        violations = rule.check(doc, config)

        assert violations[0].rule_id == "MD019"
        assert violations[0].rule_name == "no-multiple-space-atx"
        assert violations[0].column == 1
        assert violations[0].context is not None
        assert "#  Heading 1" in violations[0].context

    def test_code_blocks_ignored(self, rule: MD019, config: MD019Config) -> None:
        """Hash-prefixed lines inside code blocks are not flagged."""
        content = "# Valid Heading\n\n```\n#  Not a heading\n##   Also not a heading\n```\n"
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_three_or_more_spaces(self, rule: MD019, config: MD019Config) -> None:
        """Headings with three or more spaces after hash are flagged."""
        content = "#   Three spaces\n\n##    Four spaces\n"
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 2
        assert violations[0].line == 1
        assert violations[1].line == 3

    def test_fix_corrects_invalid(self, rule: MD019, config: MD019Config) -> None:
        """Fix collapses multiple spaces after hash to a single space."""
        content = load_fixture("md019", "invalid.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        assert "# Heading 1\n" in result
        assert "## Heading 2\n" in result
        assert "### Heading 3\n" in result
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_fix_returns_none_for_valid(self, rule: MD019, config: MD019Config) -> None:
        """Fix returns None when content is already valid."""
        content = load_fixture("md019", "valid.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is None

    def test_fix_mixed_valid_invalid(self, rule: MD019, config: MD019Config) -> None:
        """Fix only modifies invalid headings, leaving valid ones untouched."""
        content = load_fixture("md019", "mixed_valid_invalid.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        expected = (
            "# Valid heading\n\n"
            "## Invalid heading with multiple spaces\n\n"
            "### Another valid heading\n"
        )
        assert result == expected
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_fix_three_or_more_spaces(self, rule: MD019, config: MD019Config) -> None:
        """Fix handles three or more spaces after hash."""
        content = "#   Three spaces\n\n##    Four spaces\n"
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        assert result == "# Three spaces\n\n## Four spaces\n"
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_fix_ignores_code_blocks(self, rule: MD019, config: MD019Config) -> None:
        """Fix does not modify lines inside code blocks."""
        content = "# Valid Heading\n\n```\n#  Not a heading\n##   Also not a heading\n```\n"
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is None

    def test_headings_in_containers(self, rule: MD019, config: MD019Config) -> None:
        """Headings inside blockquotes and list items, nested either way, are checked."""
        content = load_fixture("md019", "containers.md")
        doc = Document(Path("containers.md"), content)

        violations = rule.check(doc, config)

        assert [v.line for v in violations] == [3, 5, 7, 9, 11, 15, 17]

    def test_fix_headings_in_containers(self, rule: MD019, config: MD019Config) -> None:
        """Fix keeps blockquote markers and list item markers in front of the heading."""
        content = load_fixture("md019", "containers.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result == load_fixture("md019", "containers_fixed.md")
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_closed_headings_ignored(self, rule: MD019, config: MD019Config) -> None:
        """Closed ATX headings are left to MD021; hashes that do not close stay open."""
        content = load_fixture("md019", "closed.md")
        doc = Document(Path("closed.md"), content)

        violations = rule.check(doc, config)

        assert [v.line for v in violations] == [15, 17, 19, 21]

    def test_fix_leaves_closed_headings(self, rule: MD019, config: MD019Config) -> None:
        """Fix does not touch closed ATX headings."""
        content = load_fixture("md019", "closed.md")
        doc = Document(Path("closed.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        lines = result.split("\n")
        assert lines[:13] == content.split("\n")[:13]
        assert lines[14:21:2] == [
            "# Hash inside text #not-closing",
            "# Escaped hash \\#",
            "# No space before hash#",
            "# Open",
        ]
        fixed_doc = Document(Path("closed.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_unicode_spaces_are_content(self, rule: MD019, config: MD019Config) -> None:
        """Only spaces and tabs count as separators; a no-break space is heading text."""
        content = load_fixture("md019", "unicode_spaces.md")
        doc = Document(Path("unicode_spaces.md"), content)

        violations = rule.check(doc, config)

        assert [v.line for v in violations] == [7]

    def test_fix_keeps_unicode_spaces(self, rule: MD019, config: MD019Config) -> None:
        """Fix collapses only the spaces and tabs, keeping a no-break space after them."""
        content = load_fixture("md019", "unicode_spaces.md")
        doc = Document(Path("unicode_spaces.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        lines = result.split("\n")
        assert lines[6] == "# \u00a0Two spaces then no-break space"
        assert lines[:6] + lines[7:] == content.split("\n")[:6] + content.split("\n")[7:]
        fixed_doc = Document(Path("unicode_spaces.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_tab_indented_heading(self, rule: MD019, config: MD019Config) -> None:
        """A tab past the content column of a list item does not hide a heading."""
        content = "1. a\n\n\t##  B\n"
        doc = Document(Path("test.md"), content)

        assert [v.line for v in rule.check(doc, config)] == [3]
        assert rule.fix(doc, config) == "1. a\n\n\t## B\n"
