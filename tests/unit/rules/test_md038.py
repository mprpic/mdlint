from pathlib import Path

import pytest

from mdlint.document import Document
from mdlint.rules.md038 import MD038, MD038Config
from tests.conftest import load_fixture


class TestMD038:
    @pytest.fixture
    def rule(self) -> MD038:
        return MD038()

    @pytest.fixture
    def config(self) -> MD038Config:
        return MD038Config()

    def test_valid_document(self, rule: MD038, config: MD038Config) -> None:
        """Valid document passes the rule."""
        content = load_fixture("md038", "valid.md")
        doc = Document(Path("valid.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_invalid_document(self, rule: MD038, config: MD038Config) -> None:
        """Invalid document triggers violations."""
        content = load_fixture("md038", "invalid.md")
        doc = Document(Path("invalid.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 4
        assert violations[0].rule_id == "MD038"
        assert violations[0].rule_name == "no-space-in-code"

    def test_leading_space(self, rule: MD038, config: MD038Config) -> None:
        """Code span with leading space triggers violation."""
        content = "Text with ` leading space` here."
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert "leading" in violations[0].message.lower()

    def test_trailing_space(self, rule: MD038, config: MD038Config) -> None:
        """Code span with trailing space triggers violation."""
        content = "Text with `trailing space ` here."
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert "trailing" in violations[0].message.lower()

    def test_symmetric_single_space_padding(self, rule: MD038, config: MD038Config) -> None:
        """Symmetric single-space padding is valid per CommonMark spec."""
        content = "Text with ` both sides ` here."
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_double_space_both_sides(self, rule: MD038, config: MD038Config) -> None:
        """Code span with double spaces on both sides triggers violations."""
        content = "Text with `  both sides  ` here."
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 2

    def test_double_backticks_with_padding(self, rule: MD038, config: MD038Config) -> None:
        """Double backtick code spans with single space padding are valid."""
        content = "Code with `` `backticks` `` inside."
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_double_backtick_padding_without_backticks(
        self, rule: MD038, config: MD038Config
    ) -> None:
        """Double backtick code spans with padding but no embedded backticks are valid."""
        content = "Code with `` code `` inside."
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_proper_code_span(self, rule: MD038, config: MD038Config) -> None:
        """Properly formatted code span has no violations."""
        content = "Text with `proper code` here."
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_empty_document(self, rule: MD038, config: MD038Config) -> None:
        """Empty document has no violations."""
        content = ""
        doc = Document(Path("empty.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_no_code_spans(self, rule: MD038, config: MD038Config) -> None:
        """Document without code spans has no violations."""
        content = "# Heading\n\nSome regular text."
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_code_block_not_checked(self, rule: MD038, config: MD038Config) -> None:
        """Fenced code blocks are not checked."""
        content = "```\n` leading space`\n```"
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_multiple_spaces(self, rule: MD038, config: MD038Config) -> None:
        """Multiple spaces at start/end trigger violations."""
        content = "Text with `   multiple spaces   ` here."
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 2

    def test_column_position_leading(self, rule: MD038, config: MD038Config) -> None:
        """Column position is correctly reported for leading space."""
        content = "A ` code` B"
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert violations[0].line == 1
        # Column should point to the space after the backtick
        assert violations[0].column == 4

    def test_column_position_trailing(self, rule: MD038, config: MD038Config) -> None:
        """Column position is correctly reported for trailing space."""
        content = "A `code ` B"
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert violations[0].line == 1
        # Column should point to the trailing space
        assert violations[0].column == 8

    def test_column_position_with_padding(self, rule: MD038, config: MD038Config) -> None:
        """Column positions account for stripped padding space."""
        content = "`  code  `"
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 2
        # Leading: padding space at col 2, violation space at col 3
        assert violations[0].column == 3
        # Trailing: violation space at col 8 (before padding space at col 9)
        assert violations[1].column == 8

    def test_multiple_code_spans_on_line(self, rule: MD038, config: MD038Config) -> None:
        """Multiple code spans on same line are all checked."""
        content = "Both `  bad  ` and `  also bad  ` here."
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 4  # 2 per code span

    def test_space_only_content_valid(self, rule: MD038, config: MD038Config) -> None:
        """Code span with only spaces is valid (per CommonMark spec)."""
        content = "Text with `   ` here."
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_single_space_content_valid(self, rule: MD038, config: MD038Config) -> None:
        """Code span with single space is valid."""
        content = "Text with ` ` here."
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_tab_leading(self, rule: MD038, config: MD038Config) -> None:
        """Tab as leading whitespace triggers violation."""
        content = "Text with `\tcode` here."
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert "leading" in violations[0].message.lower()

    def test_tab_trailing(self, rule: MD038, config: MD038Config) -> None:
        """Tab as trailing whitespace triggers violation."""
        content = "Text with `code\t` here."
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert "trailing" in violations[0].message.lower()

    def test_fix_corrects_invalid(self, rule: MD038, config: MD038Config) -> None:
        """Fixing invalid content removes spaces from code spans."""
        content = load_fixture("md038", "invalid.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_fix_returns_none_for_valid(self, rule: MD038, config: MD038Config) -> None:
        """Fixing already-valid content returns None."""
        content = load_fixture("md038", "valid.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is None

    def test_fix_leading_space(self, rule: MD038, config: MD038Config) -> None:
        """Fix removes leading space from code span."""
        content = "Text with ` code` here."
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result == "Text with `code` here."

    def test_fix_trailing_space(self, rule: MD038, config: MD038Config) -> None:
        """Fix removes trailing space from code span."""
        content = "Text with `code ` here."
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result == "Text with `code` here."

    def test_fix_both_sides_with_padding(self, rule: MD038, config: MD038Config) -> None:
        """Fix removes extra spaces but preserves symmetric padding."""
        content = "Text with `  code  ` here."
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result == "Text with ` code ` here."

    def test_fix_multiple_code_spans(self, rule: MD038, config: MD038Config) -> None:
        """Fix handles multiple code spans on same line."""
        content = "Both `  bad  ` and `  also bad  ` here."
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_fix_skips_code_blocks(self, rule: MD038, config: MD038Config) -> None:
        """Fix does not modify content inside code blocks."""
        content = "```\n` leading space`\n```"
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is None

    def test_fix_whitespace_only_unchanged(self, rule: MD038, config: MD038Config) -> None:
        """Fix does not modify code spans containing only whitespace."""
        content = "Text with `   ` here."
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is None

    def test_fix_tabs(self, rule: MD038, config: MD038Config) -> None:
        """Fix removes tab whitespace from code spans."""
        content = "Text with `\tcode\t` here."
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result == "Text with `code` here."

    def test_multiline_and_nested_no_false_positives(
        self, rule: MD038, config: MD038Config
    ) -> None:
        """Multi-line and nested backtick code spans produce no false positives."""
        content = load_fixture("md038", "multiline_and_nested.md")
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_container_prefix_not_part_of_span(self, rule: MD038, config: MD038Config) -> None:
        """Quote markers and list indentation are not code span content."""
        content = load_fixture("md038", "container_prefix.md")
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert [(v.line, v.column, v.message) for v in violations] == [
            (6, 11, "Code span has leading space(s)"),
            (8, 12, "Code span has leading space(s)"),
            (11, 22, "Code span has trailing space(s)"),
        ]

    def test_fix_container_prefix(self, rule: MD038, config: MD038Config) -> None:
        """Fix strips span padding and leaves quote markers and list indentation alone."""
        content = load_fixture("md038", "container_prefix.md")
        doc = Document(Path("test.md"), content)

        result = rule.fix(doc, config)

        assert result is not None
        lines = result.splitlines()
        assert lines[2:4] == ["> A `foo", "> ` bar span wraps inside a quote."]
        assert lines[5] == "> Quoted `leading` space."
        assert lines[7:9] == ["> Wrapped `quoted", "> span` here."]
        assert lines[10] == "- Item with `trailing` space."
        assert rule.fix(Document(Path("test.md"), result), config) is None

    def test_table_cells(self, rule: MD038, config: MD038Config) -> None:
        """Each cell of a row is checked once, at its own column.

        Cells of a row are separate inline tokens that share the row's line, so a search
        that restarts at the beginning of the row finds the first cell's span every time.
        """
        content = load_fixture("md038", "table_cells.md")
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert [(v.line, v.column, v.message) for v in violations] == [
            (5, 4, "Code span has leading space(s)"),
            (5, 13, "Code span has trailing space(s)"),
            (6, 12, "Code span has leading space(s)"),
        ]

    def test_fix_table_cells(self, rule: MD038, config: MD038Config) -> None:
        content = load_fixture("md038", "table_cells.md")
        doc = Document(Path("test.md"), content)

        result = rule.fix(doc, config)

        assert result is not None
        assert result.splitlines()[4:6] == ["| `x`  | `y`   |", "| `ok`  | `z`   |"]
        assert rule.fix(Document(Path("test.md"), result), config) is None

    def test_table_cell_limits(self, rule: MD038, config: MD038Config) -> None:
        """A stray backtick in one cell does not pair with a code span in the next."""
        content = load_fixture("md038", "table_cell_limits.md")
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert [(v.line, v.column, v.message) for v in violations] == [
            (6, 19, "Code span has leading space(s)"),
            (6, 35, "Code span has trailing space(s)"),
            (7, 4, "Code span has leading space(s)"),
            (7, 34, "Code span has leading space(s)"),
            (8, 4, "Code span has leading space(s)"),
            (8, 22, "Code span has trailing space(s)"),
            (8, 34, "Code span has leading space(s)"),
            (9, 4, "Code span has leading space(s)"),
            (10, 4, "Code span has leading space(s)"),
            (12, 3, "Code span has leading space(s)"),
            (12, 8, "Code span has leading space(s)"),
            (12, 13, "Code span has leading space(s)"),
            (16, 15, "Code span has leading space(s)"),
        ]

    def test_fix_table_cell_limits(self, rule: MD038, config: MD038Config) -> None:
        """Fix edits several cells of a row without touching the text between code spans."""
        content = load_fixture("md038", "table_cell_limits.md")
        doc = Document(Path("test.md"), content)

        result = rule.fix(doc, config)

        assert result is not None
        lines = result.splitlines()
        assert lines[4:12] == [
            "| `a``         | `x`          | text   |",
            "| `a``         | `x`         | `y`   |",
            "| `a` b`      | `` `b ` ``   | `c`   |",
            "| `a\\|b` \\| ` | `c\\|`       | `d`   |",
            "| `short`     |",
            "| `a`|\\``x`| `y` |",
            "| \\``x`\\``y` | \\` z\\` | text |",
            "|`a`|`b`|`c`|",
        ]
        assert lines[15] == "> | `a``   | `x`   |"
        assert rule.fix(Document(Path("test.md"), result), config) is None

    def test_line_break_padding(self, rule: MD038, config: MD038Config) -> None:
        """A line break pads a code span like a space, so only spaces beyond it are extra."""
        content = load_fixture("md038", "line_break_padding.md")
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert [(v.line, v.column, v.message) for v in violations] == [
            (19, 23, "Code span has leading space(s)"),
            (22, 25, "Code span has trailing space(s)"),
            (26, 8, "Code span has trailing space(s)"),
            (28, 21, "Code span has leading space(s)"),
            (32, 19, "Code span has leading space(s)"),
            (35, 22, "Code span has leading space(s)"),
        ]

    def test_fix_line_break_padding(self, rule: MD038, config: MD038Config) -> None:
        """Fix keeps the padding on both sides, and the indentation next to a line break.

        Without its indentation, a line of the code span could start a heading or code block.
        """
        content = load_fixture("md038", "line_break_padding.md")
        doc = Document(Path("test.md"), content)

        result = rule.fix(doc, config)

        assert result is not None
        lines = content.splitlines()
        lines[18] = "Extra leading space ` x"
        lines[21] = "Extra trailing space ` x"
        lines[25] = "    # x ` here."
        lines[27] = "Three backticks ``` x"
        lines[31] = "> ` padding and ` x"
        lines[34] = "One line break only `x"
        assert result.splitlines() == lines
        assert rule.fix(Document(Path("test.md"), result), config) is None

    @pytest.mark.parametrize("indent", ["\t", "\u00a0", " \u3000"])
    def test_space_after_line_break_kept(
        self, rule: MD038, config: MD038Config, indent: str
    ) -> None:
        """Without the space in front of it, the hash would start a heading."""
        doc = Document(Path("test.md"), f"a `\n{indent}# x  ` b\n")

        assert [v.message for v in rule.check(doc, config)] == ["Code span has trailing space(s)"]
        assert rule.fix(doc, config) == f"a `\n{indent}# x ` b\n"

    def test_backtick_edges(self, rule: MD038, config: MD038Config) -> None:
        """A single space between a backtick in the code and the delimiter is needed."""
        content = load_fixture("md038", "backtick_edges.md")
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert [(v.line, v.column, v.message) for v in violations] == [
            (5, 12, "Code span has leading space(s)"),
            (7, 15, "Code span has trailing space(s)"),
            (9, 10, "Code span has leading space(s)"),
            (9, 14, "Code span has trailing space(s)"),
            (11, 21, "Code span has leading space(s)"),
            (11, 23, "Code span has trailing space(s)"),
            (13, 16, "Code span has trailing space(s)"),
            (15, 31, "Code span has trailing space(s)"),
            (17, 12, "Code span has leading space(s)"),
        ]

    def test_fix_backtick_edges(self, rule: MD038, config: MD038Config) -> None:
        """Fix keeps backticks in the code apart from the delimiter."""
        content = load_fixture("md038", "backtick_edges.md")
        doc = Document(Path("test.md"), content)

        result = rule.fix(doc, config)

        assert result is not None
        lines = result.splitlines()
        assert lines[2] == content.splitlines()[2]
        assert lines[4:15:2] == [
            "Leading: `` `x`` here.",
            "Trailing: ``x` `` here.",
            "Both: `` `x` `` here.",
            "Only a backtick: `` ` `` here.",
            "One side: `` `x `` here.",
            "Needed on the left only: `` `x`` here.",
        ]
        assert lines[16:] == ["> Quoted `` `x", "> y`` here."]
        assert rule.fix(Document(Path("test.md"), result), config) is None

    def test_fix_does_not_open_code_block(self, rule: MD038, config: MD038Config) -> None:
        """Without its indentation, the closing delimiter would start a fenced code block."""
        doc = Document(Path("test.md"), "a ```x\n    ``` b\n")

        assert len(rule.check(doc, config)) == 1
        assert rule.fix(doc, config) is None

    def test_unicode_spaces(self, rule: MD038, config: MD038Config) -> None:
        """Unicode spaces at the edges of code are reported and removed like ASCII ones."""
        content = load_fixture("md038", "unicode_spaces.md")
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)
        result = rule.fix(doc, config)

        assert [(v.line, v.column, v.message) for v in violations] == [
            (3, 6, "Code span has leading space(s)"),
            (3, 20, "Code span has trailing space(s)"),
            (5, 15, "Code span has leading space(s)"),
            (7, 11, "Code span has leading space(s)"),
        ]
        assert result is not None
        assert result.splitlines()[2::2] == [
            "Run `$ ls` or `pwd` now.",
            "Ideographic: `x`.",
            "Padded: ` y `.",
            "Inside or alone: `a\u00a0b` and `\u00a0`.",
        ]

    def test_literal_backticks(self, rule: MD038, config: MD038Config) -> None:
        """Backticks that are escaped or in a tag do not open a code span."""
        content = load_fixture("md038", "literal_backticks.md")
        doc = Document(Path("literal_backticks.md"), content)

        assert [(v.line, v.column) for v in rule.check(doc, config)] == [
            (5, 18),
            (7, 22),
            (7, 32),
            (11, 4),
            (11, 18),
        ]

        fixed = rule.fix(doc, config)

        assert fixed == (
            content.replace("` x`", "`x`")
            .replace("`x `", "`x`")
            .replace("` y`", "`y`")
            .replace(r"` a\|b`", r"`a\|b`")
            .replace("`c  `", "`c`")
        )

    def test_fix_next_to_words(self, rule: MD038, config: MD038Config) -> None:
        """Spaces at the edge of code move out of it only where a word touches the code span."""
        doc = Document(Path("test.md"), load_fixture("md038", "next_to_words.md"))

        result = rule.fix(doc, config)

        assert result == load_fixture("md038", "next_to_words_fixed.md")
        assert rule.fix(Document(Path("test.md"), result), config) is None

    def test_fix_next_to_punctuation(self, rule: MD038, config: MD038Config) -> None:
        """Nothing has to keep code apart from punctuation, so those spaces are removed."""
        doc = Document(Path("test.md"), '(` a`), "`b `", \\*` c`, `d `&amp; and ` e` f')

        assert rule.fix(doc, config) == '(`a`), "`b`", \\*`c`, `d`&amp; and `e` f'

    @pytest.mark.parametrize(
        ("content", "expected"),
        [
            pytest.param("word`code `.", "word`code`.", id="space-on-the-other-side"),
            pytest.param("2` code`", "2 `code`", id="digit"),
        ],
    )
    def test_fix_adds_no_other_space(
        self, rule: MD038, config: MD038Config, content: str, expected: str
    ) -> None:
        assert rule.fix(Document(Path("test.md"), content), config) == expected
