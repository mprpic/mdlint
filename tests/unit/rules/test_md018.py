from pathlib import Path

import pytest

from mdlint.document import Document
from mdlint.rules.md018 import MD018, MD018Config
from mdlint.rules.md020 import MD020, MD020Config
from tests.conftest import load_fixture


class TestMD018:
    @pytest.fixture
    def rule(self) -> MD018:
        return MD018()

    @pytest.fixture
    def config(self) -> MD018Config:
        return MD018Config()

    def test_valid_headings_with_space(self, rule: MD018, config: MD018Config) -> None:
        """Valid document with proper spacing after hash."""
        content = load_fixture("md018", "valid.md")
        doc = Document(Path("valid.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_invalid_headings_missing_space(self, rule: MD018, config: MD018Config) -> None:
        """Invalid document with missing space after hash."""
        content = load_fixture("md018", "invalid.md")
        doc = Document(Path("invalid.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 3
        assert violations[0].rule_id == "MD018"
        assert violations[0].line == 1
        assert violations[0].column == 1
        assert "space" in violations[0].message.lower()
        assert violations[1].line == 3
        assert violations[2].line == 5

    def test_code_blocks_ignored(self, rule: MD018, config: MD018Config) -> None:
        """Lines inside code blocks should be ignored."""
        content = load_fixture("md018", "code_blocks.md")
        doc = Document(Path("code_blocks.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_no_headings(self, rule: MD018, config: MD018Config) -> None:
        """Document without headings."""
        content = load_fixture("md018", "no_headings.md")
        doc = Document(Path("no_headings.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_only_hash_characters(self, rule: MD018, config: MD018Config) -> None:
        """Lines with only hash characters should be ignored."""
        content = "###\n\n####\n\n##\N{NO-BREAK SPACE}\n"
        doc = Document(Path("only_hash.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_mixed_valid_invalid(self, rule: MD018, config: MD018Config) -> None:
        """Mix of valid and invalid headings."""
        content = "# Valid\n\n##Invalid\n\n### Also Valid\n"
        doc = Document(Path("mixed.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert violations[0].line == 3
        assert violations[0].context == "##Invalid"

    def test_html_blocks_ignored(self, rule: MD018, config: MD018Config) -> None:
        """Lines inside HTML blocks should be ignored."""
        content = load_fixture("md018", "html_block.md")
        doc = Document(Path("html_block.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_hash_in_middle_of_line(self, rule: MD018, config: MD018Config) -> None:
        """Hash characters in the middle of a line are not headings."""
        content = "This is a #tag and not a heading\n\nAnother line with ##double hash\n"
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_fix_corrects_invalid(self, rule: MD018, config: MD018Config) -> None:
        """Fix inserts space after hash in invalid headings."""
        content = load_fixture("md018", "invalid.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        expected = load_fixture("md018", "valid.md")
        assert result == expected
        # Verify the fixed content has no violations
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_fix_returns_none_for_valid(self, rule: MD018, config: MD018Config) -> None:
        """Fix returns None when content is already valid."""
        content = load_fixture("md018", "valid.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is None

    def test_fix_mixed_valid_invalid(self, rule: MD018, config: MD018Config) -> None:
        """Fix only modifies invalid headings, leaving valid ones untouched."""
        content = "# Valid\n\n##Invalid\n\n### Also Valid\n"
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        assert result == "# Valid\n\n## Invalid\n\n### Also Valid\n"
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_fix_ignores_code_blocks(self, rule: MD018, config: MD018Config) -> None:
        """Fix does not modify lines inside code blocks."""
        content = load_fixture("md018", "code_blocks.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is None

    def test_fix_ignores_html_blocks(self, rule: MD018, config: MD018Config) -> None:
        """Fix does not modify lines inside HTML blocks."""
        content = load_fixture("md018", "html_block.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is None

    def test_multiline_inline_not_flagged(self, rule: MD018, config: MD018Config) -> None:
        """Continuation of multi-line inline content should not be flagged."""
        content = load_fixture("md018", "multiline_inline.md")
        doc = Document(Path("multiline_inline.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_fix_ignores_multiline_inline(self, rule: MD018, config: MD018Config) -> None:
        """Fix does not modify continuation lines of multi-line inline content."""
        content = load_fixture("md018", "multiline_inline.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is None

    def test_closed_headings_left_to_md020(self, rule: MD018, config: MD018Config) -> None:
        """Closed headings are reported by MD020 only, never by both rules or by neither."""
        content = load_fixture("md018", "closed_headings.md")
        doc = Document(Path("closed_headings.md"), content)

        md018_lines = [v.line for v in rule.check(doc, config)]
        md020_lines = [v.line for v in MD020().check(doc, MD020Config())]

        assert md018_lines == [9]
        assert md020_lines == [3, 5, 7, 11, 13]

    def test_fix_leaves_closed_headings(self, rule: MD018, config: MD018Config) -> None:
        """Fix rewrites only the lines that MD018 reports."""
        content = load_fixture("md018", "closed_headings.md")
        doc = Document(Path("closed_headings.md"), content)

        result = rule.fix(doc, config)

        assert result == load_fixture("md018", "closed_headings_fixed.md")
        assert rule.fix(Document(Path("closed_headings.md"), result), config) is None

    @pytest.mark.parametrize(
        "keycap",
        [
            pytest.param("#\N{VARIATION SELECTOR-16}\N{COMBINING ENCLOSING KEYCAP}", id="emoji"),
            pytest.param("#\N{COMBINING ENCLOSING KEYCAP}", id="unqualified"),
        ],
    )
    def test_keycap_emoji_ignored(self, rule: MD018, config: MD018Config, keycap: str) -> None:
        """A keycap emoji at the start of a line is text, and a space would break it."""
        doc = Document(Path("test.md"), f"{keycap} Keycap\n")

        assert rule.check(doc, config) == []
        assert rule.fix(doc, config) is None

    @pytest.mark.parametrize(
        "separator",
        [
            pytest.param("\N{NO-BREAK SPACE}", id="no-break-space"),
            pytest.param("\N{FIGURE SPACE}", id="figure-space"),
            pytest.param("\N{IDEOGRAPHIC SPACE}", id="ideographic-space"),
            pytest.param("\N{ZERO WIDTH NO-BREAK SPACE} ", id="byte-order-mark"),
        ],
    )
    def test_unicode_space_is_not_a_separator(
        self, rule: MD018, config: MD018Config, separator: str
    ) -> None:
        """Only an ASCII space or tab makes a heading, so other spaces are reported."""
        doc = Document(Path("test.md"), f"#{separator}Title\n")

        assert [v.line for v in rule.check(doc, config)] == [1]

        result = rule.fix(doc, config)
        assert result == f"# {separator}Title\n"
        assert rule.fix(Document(Path("test.md"), result), config) is None

    def test_tab_is_a_separator(self, rule: MD018, config: MD018Config) -> None:
        """A tab after the hash makes a heading."""
        doc = Document(Path("test.md"), "#\tTitle\n")

        assert rule.check(doc, config) == []

    @pytest.mark.parametrize(
        ("fixture", "reported"),
        [
            pytest.param("front_matter.md", 8, id="yaml"),
            pytest.param("front_matter_toml.md", 6, id="toml"),
        ],
    )
    def test_front_matter_ignored(
        self, rule: MD018, config: MD018Config, fixture: str, reported: int
    ) -> None:
        """Comments in front matter are not headings, so only the body is reported and fixed."""
        content = load_fixture("md018", fixture)
        doc = Document(Path(fixture), content)

        assert [v.line for v in rule.check(doc, config)] == [reported]
        assert rule.fix(doc, config) == content.replace("#Missing space", "# Missing space")

    def test_fix_consecutive_lines(self, rule: MD018, config: MD018Config) -> None:
        """One fix also covers the lines that turning the line above into a heading exposes."""
        doc = Document(Path("test.md"), load_fixture("md018", "consecutive_lines.md"))

        result = rule.fix(doc, config)

        assert result == load_fixture("md018", "consecutive_lines_fixed.md")
        assert rule.check(Document(Path("test.md"), result), config) == []

    def test_fix_consecutive_lines_without_final_newline(
        self, rule: MD018, config: MD018Config
    ) -> None:
        """The last line may be one that the fix exposes."""
        doc = Document(Path("test.md"), "#First\n#Second\n#Third")

        assert rule.fix(doc, config) == "# First\n# Second\n# Third"

    def test_other_blocks_ignored(self, rule: MD018, config: MD018Config) -> None:
        """A hash that starts a table row, Setext heading or link title line is text."""
        doc = Document(Path("test.md"), load_fixture("md018", "other_blocks.md"))

        assert [v.line for v in rule.check(doc, config)] == [26]
        assert rule.fix(doc, config) == load_fixture("md018", "other_blocks_fixed.md")

    def test_fix_stops_at_table(self, rule: MD018, config: MD018Config) -> None:
        """The fix for consecutive lines leaves a table right below the paragraph alone."""
        doc = Document(Path("test.md"), load_fixture("md018", "paragraph_above_table.md"))

        assert [v.line for v in rule.check(doc, config)] == [1]
        assert rule.fix(doc, config) == load_fixture("md018", "paragraph_above_table_fixed.md")
