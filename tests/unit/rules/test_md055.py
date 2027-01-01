import itertools
from pathlib import Path

import pytest

from mdlint.document import Document
from mdlint.rules.md055 import MD055, MD055Config
from tests.conftest import load_fixture


class TestMD055:
    @pytest.fixture
    def rule(self) -> MD055:
        return MD055()

    @pytest.fixture
    def config(self) -> MD055Config:
        return MD055Config()

    def test_valid_document(self, rule: MD055, config: MD055Config) -> None:
        """Valid document with consistent table pipe style."""
        content = load_fixture("md055", "valid.md")
        doc = Document(Path("valid.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_invalid_document(self, rule: MD055, config: MD055Config) -> None:
        """Invalid document with inconsistent table pipe style."""
        content = load_fixture("md055", "invalid.md")
        doc = Document(Path("invalid.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 2
        assert violations[0].rule_id == "MD055"
        assert violations[0].line == 4
        assert violations[0].column == len("| -------- | --------")
        assert violations[0].message == "Missing trailing pipe"
        assert violations[1].line == 5
        assert violations[1].column == 1
        assert violations[1].message == "Missing leading pipe"

    def test_no_tables(self, rule: MD055, config: MD055Config) -> None:
        """Document without tables passes."""
        content = "# Heading\n\nJust some text, no tables.\n"
        doc = Document(Path("no_tables.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_single_row_table(self, rule: MD055, config: MD055Config) -> None:
        """Single row table with consistent style passes."""
        content = """\
| Header 1 | Header 2 |
| -------- | -------- |
| Cell 1   | Cell 2   |
"""
        doc = Document(Path("single_row.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_no_leading_or_trailing_consistent(self, rule: MD055, config: MD055Config) -> None:
        """Table without leading or trailing pipes is consistent."""
        content = """\
Header 1 | Header 2
-------- | --------
Cell 1   | Cell 2
"""
        doc = Document(Path("no_pipes.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_leading_only_consistent(self, rule: MD055, config: MD055Config) -> None:
        """Table with leading pipes only is consistent."""
        content = """\
| Header 1 | Header 2
| -------- | --------
| Cell 1   | Cell 2
"""
        doc = Document(Path("leading_only.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_trailing_only_consistent(self, rule: MD055, config: MD055Config) -> None:
        """Table with trailing pipes only is consistent."""
        content = """\
Header 1 | Header 2 |
-------- | -------- |
Cell 1   | Cell 2   |
"""
        doc = Document(Path("trailing_only.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_missing_trailing_pipe(self, rule: MD055, config: MD055Config) -> None:
        """Table row missing trailing pipe is detected."""
        content = """\
| Header 1 | Header 2 |
| -------- | --------
| Cell 1   | Cell 2   |
"""
        doc = Document(Path("missing_trailing.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert violations[0].line == 2
        assert violations[0].column == len("| -------- | --------")
        assert violations[0].message == "Missing trailing pipe"

    def test_missing_leading_pipe(self, rule: MD055, config: MD055Config) -> None:
        """Table row missing leading pipe is detected."""
        content = """\
| Header 1 | Header 2 |
| -------- | -------- |
  Cell 1   | Cell 2   |
"""
        doc = Document(Path("missing_leading.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert violations[0].line == 3
        assert violations[0].column == 1
        assert violations[0].message == "Missing leading pipe"

    def test_style_leading_and_trailing(self, rule: MD055) -> None:
        """Leading and trailing style requires pipes on both ends."""
        config = MD055Config(style="leading_and_trailing")
        content = """\
Header 1 | Header 2
-------- | --------
Cell 1   | Cell 2
"""
        doc = Document(Path("no_pipes.md"), content)

        violations = rule.check(doc, config)

        # All 3 rows should have violations for missing both leading and trailing
        assert len(violations) == 6

    def test_style_no_leading_or_trailing(self, rule: MD055) -> None:
        """No leading or trailing style requires no pipes on either end."""
        config = MD055Config(style="no_leading_or_trailing")
        content = """\
| Header 1 | Header 2 |
| -------- | -------- |
| Cell 1   | Cell 2   |
"""
        doc = Document(Path("with_pipes.md"), content)

        violations = rule.check(doc, config)

        # All 3 rows should have violations for having both leading and trailing
        assert len(violations) == 6

    def test_style_leading_only(self, rule: MD055) -> None:
        """Leading only style requires leading pipes but no trailing pipes."""
        config = MD055Config(style="leading_only")
        content = """\
| Header 1 | Header 2 |
| -------- | -------- |
| Cell 1   | Cell 2   |
"""
        doc = Document(Path("with_pipes.md"), content)

        violations = rule.check(doc, config)

        # All 3 rows have trailing pipes (unexpected)
        assert len(violations) == 3
        assert all("trailing" in v.message.lower() for v in violations)

    def test_style_trailing_only(self, rule: MD055) -> None:
        """Trailing only style requires trailing pipes but no leading pipes."""
        config = MD055Config(style="trailing_only")
        content = """\
| Header 1 | Header 2 |
| -------- | -------- |
| Cell 1   | Cell 2   |
"""
        doc = Document(Path("with_pipes.md"), content)

        violations = rule.check(doc, config)

        # All 3 rows have leading pipes (unexpected)
        assert len(violations) == 3
        assert all("leading" in v.message.lower() for v in violations)

    def test_multiple_tables_consistent(self, rule: MD055, config: MD055Config) -> None:
        """Multiple tables with consistent style passes."""
        content = """\
| Table 1 A | Table 1 B |
| --------- | --------- |
| Cell 1    | Cell 2    |

| Table 2 A | Table 2 B |
| --------- | --------- |
| Cell 3    | Cell 4    |
"""
        doc = Document(Path("multiple_tables.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_multiple_tables_inconsistent_across_tables(
        self, rule: MD055, config: MD055Config
    ) -> None:
        """Style set by first table enforces on subsequent tables."""
        content = """\
| Table 1 A | Table 1 B |
| --------- | --------- |
| Cell 1    | Cell 2    |

Table 2 A | Table 2 B
--------- | ---------
Cell 3    | Cell 4
"""
        doc = Document(Path("inconsistent_tables.md"), content)

        violations = rule.check(doc, config)

        # Second table: 3 rows each missing both leading and trailing pipes
        assert len(violations) == 6

    def test_blockquote_table_consistent(self, rule: MD055, config: MD055Config) -> None:
        """Table inside a blockquote with consistent pipes passes."""
        content = load_fixture("md055", "blockquote_consistent.md")
        doc = Document(Path("blockquote_consistent.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_blockquote_table_inconsistent(self, rule: MD055, config: MD055Config) -> None:
        """Table inside a blockquote with inconsistent pipes is detected."""
        content = load_fixture("md055", "blockquote_inconsistent.md")
        doc = Document(Path("blockquote_inconsistent.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 2
        assert violations[0].line == 2
        assert violations[0].message == "Missing trailing pipe"
        assert violations[1].line == 3
        assert violations[1].message == "Missing leading pipe"

    def test_nested_blockquote_table(self, rule: MD055, config: MD055Config) -> None:
        """Table inside a nested blockquote with consistent pipes passes."""
        content = load_fixture("md055", "nested_blockquote.md")
        doc = Document(Path("nested_blockquote.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_list_item_table(self, rule: MD055, config: MD055Config) -> None:
        """Table inside a list item with consistent pipes passes."""
        content = load_fixture("md055", "list_item.md")
        doc = Document(Path("list_item.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_container_prefix_table(self, rule: MD055, config: MD055Config) -> None:
        """List markers and blockquote markers in front of rows are not taken for content."""
        content = load_fixture("md055", "container_prefix.md")
        doc = Document(Path("container_prefix.md"), content)

        violations = rule.check(doc, config)

        assert [(v.line, v.message) for v in violations] == [
            (5, "Missing trailing pipe"),
            (9, "Missing leading pipe"),
        ]

    @pytest.mark.parametrize(
        "style",
        [
            "consistent",
            "leading_and_trailing",
            "leading_only",
            "trailing_only",
            "no_leading_or_trailing",
        ],
    )
    def test_fix_container_prefix_table(self, rule: MD055, style: MD055Config.PipeStyle) -> None:
        """Fixing rows in list items and blockquotes keeps their prefixes and the rendering."""
        config = MD055Config(style=style)
        content = load_fixture("md055", "container_prefix.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        assert Document.render_html(result) == Document.render_html(content)
        assert rule.check(Document(Path("test.md"), result), config) == []

    @pytest.mark.parametrize(
        ("style", "remaining"),
        [
            (
                "no_leading_or_trailing",
                [
                    *itertools.product((5, 6, 7, 11, 12, 13), ("leading", "trailing")),
                    (21, "leading"),
                    (22, "trailing"),
                ],
            ),
            ("leading_only", [(22, "trailing")]),
            ("trailing_only", [(5, "leading"), (6, "leading"), (7, "leading"), (21, "leading")]),
        ],
    )
    def test_fix_strip_breaks_table(
        self, rule: MD055, style: MD055Config.PipeStyle, remaining: list[tuple[int, str]]
    ) -> None:
        """Pipes a table needs stay and are reported, and other tables are still fixed."""
        config = MD055Config(style=style)
        content = load_fixture("md055", "strip_breaks_table.md")
        result = rule.fix(Document(Path("test.md"), content), config)
        assert result is not None
        assert Document.render_html(result) == Document.render_html(content)
        fixed_doc = Document(Path("test.md"), result)
        assert [(v.line, v.message) for v in rule.check(fixed_doc, config)] == [
            (line, f"Unexpected {end} pipe") for line, end in remaining
        ]
        # A second pass must not strip what the first one kept
        assert rule.fix(fixed_doc, config) is None

    @pytest.mark.parametrize(
        ("style", "remaining"),
        [
            ("trailing_only", [3, 4, 5, 7, 8, 9, 11, 12, 13, 17, 18, 19, 21, 22, 23]),
            # With no pipe left, "<br>" alone would end its table and "---" underline a heading
            (
                "no_leading_or_trailing",
                [3, 4, 5, 7, 8, 9, 11, 12, 13, 17, 18, 19, 21, 22, 23, 25, 26, 27, 28, 32, 33, 34],
            ),
        ],
    )
    def test_fix_keeps_pipe_before_block_start(
        self, rule: MD055, style: MD055Config.PipeStyle, remaining: list[int]
    ) -> None:
        """A table stays as it is if a row would become a heading, list, quote or HTML block."""
        config = MD055Config(style=style)
        content = load_fixture("md055", "block_start_cells.md")
        result = rule.fix(Document(Path("test.md"), content), config)
        assert result is not None
        assert Document.render_html(result) == Document.render_html(content)
        lines, fixed_lines = content.split("\n"), result.split("\n")
        assert [fixed_lines[n - 1] for n in remaining] == [lines[n - 1] for n in remaining]
        violations = rule.check(Document(Path("test.md"), result), config)
        assert [v.line for v in violations if "leading" in v.message] == remaining

    def test_fix_consistent_with_block_start_cell(self, rule: MD055, config: MD055Config) -> None:
        """The style of the first table is not forced on a table that needs its leading pipes."""
        table = "| # | Step |\n| --- | --- |\n| 1 | Build |\n"
        doc = Document(Path("test.md"), f"a | b\n--- | ---\n1 | 2\n\n{table}")

        assert len(rule.check(doc, config)) == 6
        assert rule.fix(doc, config) is None

    @pytest.mark.parametrize("style", ["leading_and_trailing", "no_leading_or_trailing"])
    def test_fix_indented_rows(self, rule: MD055, style: MD055Config.PipeStyle) -> None:
        """The indentation that puts a table in a list item is kept."""
        config = MD055Config(style=style)
        content = load_fixture("md055", "indented_rows.md")
        result = rule.fix(Document(Path("test.md"), content), config)
        assert result is not None
        assert Document.render_html(result) == Document.render_html(content)
        assert rule.check(Document(Path("test.md"), result), config) == []

    def test_fix_keeps_escaped_pipe(self, rule: MD055) -> None:
        """An escaped pipe at the end of a row is text, not an outer pipe."""
        config = MD055Config(style="no_leading_or_trailing")
        doc = Document(Path("test.md"), "| A | B |\n| --- | --- |\n| a | b \\|\n")

        assert rule.fix(doc, config) == "A | B\n--- | ---\na | b \\|\n"

    def test_no_break_space_after_header(self, rule: MD055, config: MD055Config) -> None:
        """A no-break space after the header's last pipe does not hide that pipe."""
        content = "| A | B |\u00a0\n| --- | --- |\n| a | b |\n"
        doc = Document(Path("test.md"), content)
        assert rule.check(doc, config) == []
        assert rule.fix(doc, config) is None

    def test_fix_adds_pipes_around_no_break_spaces(self, rule: MD055, config: MD055Config) -> None:
        """A new outer pipe does not replace the no-break or em space next to it."""
        content = load_fixture("md055", "no_break_spaces.md")
        result = rule.fix(Document(Path("test.md"), content), config)
        assert result == content.replace("\u2003port | 80\u00a0", "| \u2003port | 80\u00a0 |")

    def test_fix_removes_pipes_around_no_break_spaces(self, rule: MD055) -> None:
        """No-break spaces stay, and a cell of only such spaces keeps its outer pipe."""
        config = MD055Config(style="no_leading_or_trailing")
        content = load_fixture("md055", "no_break_spaces.md")
        result = rule.fix(Document(Path("test.md"), content), config)
        assert (
            result
            == """\
# No-Break and Em Spaces

Option | Default\u2003
------ | -------
\u00a0host | localhost\u00a0
\u2003port | 80\u00a0

# Cells of Only Such Spaces

A | B
-- | --
| \u00a0 | b
a | \u00a0 |
a | b

# After the Last Pipe

A | B | C
-- | -- | --
a | b |\u00a0
"""
        )

    def test_row_without_pipes(self, rule: MD055, config: MD055Config) -> None:
        """Text right after a table is a row and is checked like any other."""
        content = load_fixture("md055", "pipeless_row.md")
        doc = Document(Path("pipeless_row.md"), content)

        violations = rule.check(doc, config)

        assert [(v.line, v.message) for v in violations] == [
            (6, "Missing leading pipe"),
            (6, "Missing trailing pipe"),
            (10, "Missing leading pipe"),
            (10, "Missing trailing pipe"),
        ]

    @pytest.mark.parametrize(
        "style",
        [
            "consistent",
            "leading_and_trailing",
            "leading_only",
            "trailing_only",
            "no_leading_or_trailing",
        ],
    )
    def test_fix_row_without_pipes(self, rule: MD055, style: MD055Config.PipeStyle) -> None:
        """Fixing a row without pipes keeps the rendered table."""
        config = MD055Config(style=style)
        content = load_fixture("md055", "pipeless_row.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        assert Document.render_html(result) == Document.render_html(content)
        assert rule.check(Document(Path("test.md"), result), config) == []

    def test_fix_corrects_invalid(self, rule: MD055, config: MD055Config) -> None:
        """Fixing invalid content produces valid output."""
        content = load_fixture("md055", "invalid.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        # The first row has leading+trailing, so fix should add missing pipes
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_fix_returns_none_for_valid(self, rule: MD055, config: MD055Config) -> None:
        """Fixing already-valid content returns None."""
        content = load_fixture("md055", "valid.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is None

    def test_fix_missing_trailing_pipe(self, rule: MD055, config: MD055Config) -> None:
        """Fix adds missing trailing pipe."""
        content = """\
| Header 1 | Header 2 |
| -------- | --------
| Cell 1   | Cell 2   |
"""
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        assert "| -------- | -------- |" in result

    def test_fix_missing_leading_pipe(self, rule: MD055, config: MD055Config) -> None:
        """Fix adds missing leading pipe."""
        content = """\
| Header 1 | Header 2 |
| -------- | -------- |
  Cell 1   | Cell 2   |
"""
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        assert "| Cell 1   | Cell 2   |" in result

    def test_fix_style_leading_and_trailing(self, rule: MD055) -> None:
        """Fix adds leading and trailing pipes when style requires them."""
        config = MD055Config(style="leading_and_trailing")
        content = """\
Header 1 | Header 2
-------- | --------
Cell 1   | Cell 2
"""
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_fix_style_no_leading_or_trailing(self, rule: MD055) -> None:
        """Fix removes leading and trailing pipes when style forbids them."""
        config = MD055Config(style="no_leading_or_trailing")
        content = """\
| Header 1 | Header 2 |
| -------- | -------- |
| Cell 1   | Cell 2   |
"""
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_fix_blockquote_inconsistent(self, rule: MD055, config: MD055Config) -> None:
        """Fix handles tables inside blockquotes."""
        content = load_fixture("md055", "blockquote_inconsistent.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_fix_multiple_tables_inconsistent(self, rule: MD055, config: MD055Config) -> None:
        """Fix handles multiple tables with inconsistent styles."""
        content = """\
| Table 1 A | Table 1 B |
| --------- | --------- |
| Cell 1    | Cell 2    |

Table 2 A | Table 2 B
--------- | ---------
Cell 3    | Cell 4
"""
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_quoted_table_in_tab_indented_item(self, rule: MD055) -> None:
        """A quote marker after a tab does not hide the leading pipe."""
        config = MD055Config(style="leading_and_trailing")
        content = "1. > a\n   >\n\t> | a | b |\n\t> |---|---|\n"
        doc = Document(Path("test.md"), content)

        assert [v.line for v in rule.check(doc, config)] == []
