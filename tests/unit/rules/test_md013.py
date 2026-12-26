import time
from pathlib import Path

import pytest

from mdlint.document import Document
from mdlint.rules.md013 import MD013, MD013Config
from tests.conftest import load_fixture


class TestMD013:
    @pytest.fixture
    def rule(self) -> MD013:
        return MD013()

    @pytest.fixture
    def config(self) -> MD013Config:
        return MD013Config()

    def test_valid_document(self, rule: MD013, config: MD013Config) -> None:
        """Valid document with lines under the limit."""
        content = load_fixture("md013", "valid.md")
        doc = Document(Path("valid.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_invalid_document(self, rule: MD013, config: MD013Config) -> None:
        """Invalid document with lines exceeding the limit."""
        content = load_fixture("md013", "invalid.md")
        doc = Document(Path("invalid.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 2
        assert violations[0].rule_id == "MD013"
        assert violations[0].line == 3
        assert "80" in violations[0].message
        assert violations[1].line == 5

    def test_long_url_exception(self, rule: MD013, config: MD013Config) -> None:
        """Lines with no whitespace beyond the limit are allowed."""
        content = load_fixture("md013", "long_url.md")
        doc = Document(Path("long_url.md"), content)

        violations = rule.check(doc, config)

        # Only the line with spaces beyond the limit should be flagged
        assert len(violations) == 1
        assert violations[0].line == 7

    def test_ignore_code_blocks(self, rule: MD013) -> None:
        """Test excluding code blocks from line length check."""
        content = load_fixture("md013", "code_block.md")
        doc = Document(Path("code_block.md"), content)
        config = MD013Config(code_blocks=False)

        violations = rule.check(doc, config)

        # Only the normal text line should be flagged
        assert len(violations) == 1
        assert violations[0].line == 9

    def test_include_code_blocks(self, rule: MD013, config: MD013Config) -> None:
        """Test including code blocks in line length check (default)."""
        content = load_fixture("md013", "code_block.md")
        doc = Document(Path("code_block.md"), content)

        violations = rule.check(doc, config)

        # Fenced code line has no spaces so is allowed, indented code and normal text flagged
        assert len(violations) == 2

    def test_ignore_headings(self, rule: MD013) -> None:
        """Test excluding headings from line length check."""
        content = load_fixture("md013", "headings.md")
        doc = Document(Path("headings.md"), content)
        config = MD013Config(headings=False)

        violations = rule.check(doc, config)

        # No violations when headings are excluded
        assert len(violations) == 0

    def test_include_headings(self, rule: MD013, config: MD013Config) -> None:
        """Test including headings in line length check (default)."""
        content = load_fixture("md013", "headings.md")
        doc = Document(Path("headings.md"), content)

        violations = rule.check(doc, config)

        # Both long headings should be flagged
        assert len(violations) == 2
        assert violations[0].line == 1
        assert violations[1].line == 5

    def test_ignore_tables(self, rule: MD013) -> None:
        """Test excluding tables from line length check."""
        content = load_fixture("md013", "tables.md")
        doc = Document(Path("tables.md"), content)
        config = MD013Config(tables=False)

        violations = rule.check(doc, config)

        # No violations when tables are excluded
        assert len(violations) == 0

    def test_include_tables(self, rule: MD013, config: MD013Config) -> None:
        """Test including tables in line length check (default)."""
        content = load_fixture("md013", "tables.md")
        doc = Document(Path("tables.md"), content)

        violations = rule.check(doc, config)

        # Header (line 3) and data (line 5) rows have spaces and are flagged;
        # separator row (line 4) has no whitespace so passes wrapping check
        assert len(violations) == 2
        assert violations[0].line == 3
        assert violations[1].line == 5

    def test_custom_line_length(self, rule: MD013) -> None:
        """Test with custom line length."""
        content = load_fixture("md013", "custom_length.md")
        doc = Document(Path("custom_length.md"), content)
        config = MD013Config(line_length=40)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert violations[0].line == 4
        assert violations[0].message == "Expected max 40 characters, found 54"

    def test_strict_mode(self, rule: MD013) -> None:
        """Test strict mode that flags all long lines."""
        content = load_fixture("md013", "strict_mode.md")
        doc = Document(Path("strict_mode.md"), content)
        config = MD013Config(strict=True)

        violations = rule.check(doc, config)

        # Both long lines should be flagged in strict mode
        assert len(violations) == 2
        assert violations[0].line == 3
        assert violations[1].line == 5

    def test_default_mode_allows_no_space_lines(self, rule: MD013, config: MD013Config) -> None:
        """Test that default mode allows lines with no spaces beyond limit."""
        content = load_fixture("md013", "strict_mode.md")
        doc = Document(Path("strict_mode.md"), content)

        violations = rule.check(doc, config)

        # Only the line with spaces beyond the limit
        assert len(violations) == 1
        assert violations[0].line == 5

    def test_heading_line_length(self, rule: MD013) -> None:
        """Test separate line length for headings."""
        content = load_fixture("md013", "headings.md")
        doc = Document(Path("headings.md"), content)
        config = MD013Config(heading_line_length=100)

        violations = rule.check(doc, config)

        # Only the first heading (89 chars) should pass, second (94 chars) too
        assert len(violations) == 0

    def test_code_block_line_length(self, rule: MD013) -> None:
        """Test separate line length for code blocks."""
        content = load_fixture("md013", "code_block.md")
        doc = Document(Path("code_block.md"), content)
        config = MD013Config(code_block_line_length=120)

        violations = rule.check(doc, config)

        # Code blocks have higher limit, only normal text should be flagged
        assert len(violations) == 1
        assert violations[0].line == 9

    def test_heading_line_length_follows_line_length(self, rule: MD013) -> None:
        """Headings use line_length when heading_line_length is not set."""
        content = load_fixture("md013", "headings.md")
        doc = Document(Path("headings.md"), content)
        config = MD013Config(line_length=120)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_heading_line_length_overrides_line_length(self, rule: MD013) -> None:
        """An explicit heading_line_length still applies when line_length is raised."""
        content = load_fixture("md013", "headings.md")
        doc = Document(Path("headings.md"), content)
        config = MD013Config(line_length=120, heading_line_length=80)

        violations = rule.check(doc, config)

        assert [v.line for v in violations] == [1, 5]
        assert violations[0].message == "Expected max 80 characters, found 89"

    def test_code_block_line_length_follows_line_length(self, rule: MD013) -> None:
        """Code blocks use line_length when code_block_line_length is not set."""
        content = load_fixture("md013", "code_block.md")
        doc = Document(Path("code_block.md"), content)
        config = MD013Config(line_length=120)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_code_block_line_length_overrides_line_length(self, rule: MD013) -> None:
        """An explicit code_block_line_length still applies when line_length is raised."""
        content = load_fixture("md013", "code_block.md")
        doc = Document(Path("code_block.md"), content)
        config = MD013Config(line_length=120, code_block_line_length=80)

        violations = rule.check(doc, config)

        assert [v.line for v in violations] == [7]

    def test_default_config(self) -> None:
        """Test default configuration values."""
        config = MD013Config()

        assert config.line_length == 80
        assert config.heading_line_length is None
        assert config.code_block_line_length is None
        assert config.code_blocks is True
        assert config.tables is True
        assert config.headings is True
        assert config.strict is False

    def test_violation_message(self, rule: MD013, config: MD013Config) -> None:
        """Test violation message format."""
        content = load_fixture("md013", "invalid.md")
        doc = Document(Path("invalid.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 2
        assert violations[0].message == "Expected max 80 characters, found 87"
        assert violations[1].message == "Expected max 80 characters, found 92"

    def test_boundary_line_length(self, rule: MD013, config: MD013Config) -> None:
        """Test lines at exactly the limit and one character over."""
        content = load_fixture("md013", "boundary.md")
        doc = Document(Path("boundary.md"), content)

        violations = rule.check(doc, config)

        # Line 1 (80 chars) is exactly at limit - no violation
        # Line 3 (81 chars) exceeds limit - violation
        assert len(violations) == 1
        assert violations[0].line == 3
        assert violations[0].column == 81
        assert violations[0].message == "Expected max 80 characters, found 81"

    def test_setext_headings(self, rule: MD013, config: MD013Config) -> None:
        """Test that setext headings are detected and checked."""
        content = load_fixture("md013", "setext_heading.md")
        doc = Document(Path("setext_heading.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 2
        assert violations[0].line == 1
        assert violations[1].line == 6

    def test_setext_headings_excluded(self, rule: MD013) -> None:
        """Test that setext headings are excluded when headings=False."""
        content = load_fixture("md013", "setext_heading.md")
        doc = Document(Path("setext_heading.md"), content)
        config = MD013Config(headings=False)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_reference_definitions_exempted(self, rule: MD013, config: MD013Config) -> None:
        """Test that reference definition lines are always exempt."""
        content = load_fixture("md013", "reference_def.md")
        doc = Document(Path("reference_def.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_reference_definitions_strict(self, rule: MD013) -> None:
        """Test that reference definitions are exempt even in strict mode."""
        content = load_fixture("md013", "reference_def.md")
        doc = Document(Path("reference_def.md"), content)
        config = MD013Config(strict=True)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_reference_definitions_in_containers_and_wrapped(self, rule: MD013) -> None:
        """Definitions inside blockquotes and every line of a wrapped definition are exempt."""
        content = load_fixture("md013", "reference_def_containers.md")
        doc = Document(Path("reference_def_containers.md"), content)
        config = MD013Config(strict=True)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_reference_definitions_in_code_blocks_checked(self, rule: MD013) -> None:
        """Reference-definition syntax inside a code block is code, not a definition."""
        content = load_fixture("md013", "reference_def_in_code_block.md")
        doc = Document(Path("reference_def_in_code_block.md"), content)
        config = MD013Config(strict=True)

        violations = rule.check(doc, config)

        assert [v.line for v in violations] == [4]

    def test_reference_definitions_in_code_blocks_ignored(self, rule: MD013) -> None:
        """Code block lines are still skipped when code_blocks=False."""
        content = load_fixture("md013", "reference_def_in_code_block.md")
        doc = Document(Path("reference_def_in_code_block.md"), content)
        config = MD013Config(strict=True, code_blocks=False)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_dashes_with_text_are_not_front_matter(self, rule: MD013) -> None:
        """`---x` on the first line does not open front matter, so the text below is checked."""
        content = load_fixture("md013", "dash_text_first_line.md")
        doc = Document(Path("dash_text_first_line.md"), content)

        assert [v.line for v in rule.check(doc, MD013Config())] == [2]

    def test_front_matter_ignored(self, rule: MD013) -> None:
        """Front matter lines are not checked, even in strict mode."""
        content = load_fixture("md013", "front_matter.md")
        doc = Document(Path("front_matter.md"), content)
        config = MD013Config(strict=True)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_link_only_lines_exempted(self, rule: MD013, config: MD013Config) -> None:
        """Test that lines containing only links/images are exempt."""
        content = load_fixture("md013", "link_only.md")
        doc = Document(Path("link_only.md"), content)

        violations = rule.check(doc, config)

        # Line 1 (link only) and line 5 (image only) are exempt
        # Line 3 (text with link) is flagged
        assert len(violations) == 1
        assert violations[0].line == 3

    def test_link_only_lines_flagged_in_strict_mode(self, rule: MD013) -> None:
        """The link-only exemption does not apply in strict mode."""
        content = load_fixture("md013", "link_only.md")
        doc = Document(Path("link_only.md"), content)
        config = MD013Config(strict=True)

        violations = rule.check(doc, config)

        assert [v.line for v in violations] == [1, 3, 5]

    def test_link_only_table_rows_exempted(self, rule: MD013, config: MD013Config) -> None:
        """A table row is exempt if its cells hold nothing but links and images."""
        content = load_fixture("md013", "link_only_table.md")
        doc = Document(Path("link_only_table.md"), content)

        violations = rule.check(doc, config)

        # Line 1 has a word next to the link in the header; lines 8-11 have text or code
        assert [v.line for v in violations] == [1, 8, 9, 10, 11]

    def test_link_only_table_rows_flagged_in_strict_mode(self, rule: MD013) -> None:
        """The link-only exemption does not apply to table rows in strict mode."""
        content = load_fixture("md013", "link_only_table.md")
        doc = Document(Path("link_only_table.md"), content)
        config = MD013Config(strict=True)

        violations = rule.check(doc, config)

        assert [v.line for v in violations] == [1, *range(3, 12), 13, 19]

    def test_link_only_headings_exempted(self, rule: MD013, config: MD013Config) -> None:
        """Headings that hold only links are exempt, those with other text are not."""
        content = load_fixture("md013", "link_only_heading.md")
        doc = Document(Path("link_only_heading.md"), content)

        violations = rule.check(doc, config)

        assert [v.line for v in violations] == [5, 10]

    def test_long_trailing_token_is_linear(self, rule: MD013, config: MD013Config) -> None:
        """A huge token followed by a word is checked in linear time."""
        content = f"# T\n\n![x](data:image/png;base64,{'A' * 40000}) caption\n"
        doc = Document(Path("test.md"), content)

        start = time.perf_counter()
        violations = rule.check(doc, config)
        elapsed = time.perf_counter() - start

        assert [v.line for v in violations] == [3]
        assert elapsed < 0.5
