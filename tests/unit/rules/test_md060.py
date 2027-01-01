import re
from pathlib import Path

import pytest

from mdlint.document import Document
from mdlint.rules.md060 import MD060, MD060Config
from tests.conftest import load_fixture


def _table_cells(content: str) -> list[list[list[str]]]:
    """Cell text of every table, so tests can prove a fix kept the table intact."""
    tables: list[list[list[str]]] = []
    in_table = False
    for token in Document(Path("test.md"), content).tokens:
        if token.type == "table_open":
            tables.append([])
            in_table = True
        elif token.type == "table_close":
            in_table = False
        elif in_table and token.type == "tr_open":
            tables[-1].append([])
        elif in_table and token.type == "inline":
            tables[-1][-1].append(token.content)
    return tables


def _apply_fix(rule: MD060, content: str, config: MD060Config) -> str:
    result = rule.fix(Document(Path("test.md"), content), config)
    return content if result is None else result


class TestMD060:
    @pytest.fixture
    def rule(self) -> MD060:
        return MD060()

    @pytest.fixture
    def config(self) -> MD060Config:
        return MD060Config()

    def test_valid_aligned_table(self, rule: MD060, config: MD060Config) -> None:
        """Valid document with aligned table columns."""
        content = load_fixture("md060", "valid.md")
        doc = Document(Path("valid.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_invalid_mixed_styles(self, rule: MD060, config: MD060Config) -> None:
        """Invalid document with mixed table column styles."""
        content = load_fixture("md060", "invalid.md")
        doc = Document(Path("invalid.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 2
        assert violations[0].line == 5
        assert violations[0].column == 1
        assert violations[0].message == MD060.MSG_COMPACT_MISSING_RIGHT
        assert violations[1].line == 5
        assert violations[1].column == 9
        assert violations[1].message == MD060.MSG_COMPACT_MISSING_LEFT

    def test_no_table(self, rule: MD060, config: MD060Config) -> None:
        """Document without tables."""
        content = load_fixture("md060", "no_table.md")
        doc = Document(Path("no_table.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_aligned_style(self, rule: MD060) -> None:
        """Aligned style table passes with aligned style config."""
        config = MD060Config(style="aligned")
        content = load_fixture("md060", "aligned.md")
        doc = Document(Path("aligned.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_compact_style(self, rule: MD060) -> None:
        """Compact style table passes with compact style config."""
        config = MD060Config(style="compact")
        content = load_fixture("md060", "compact.md")
        doc = Document(Path("compact.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_tight_style(self, rule: MD060) -> None:
        """Tight style table passes with tight style config."""
        config = MD060Config(style="tight")
        content = load_fixture("md060", "tight.md")
        doc = Document(Path("tight.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_aligned_style_violation(self, rule: MD060) -> None:
        """Compact table fails with aligned style config."""
        config = MD060Config(style="aligned")
        content = load_fixture("md060", "compact.md")
        doc = Document(Path("compact.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 6
        assert violations[0].line == 4
        assert violations[0].column == 7
        assert violations[0].message == MD060.MSG_ALIGNED

    def test_compact_style_violation(self, rule: MD060) -> None:
        """Tight table fails with compact style config."""
        config = MD060Config(style="compact")
        content = load_fixture("md060", "tight.md")
        doc = Document(Path("tight.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 12
        assert violations[0].line == 3
        assert violations[0].column == 1
        assert violations[0].message == MD060.MSG_COMPACT_MISSING_RIGHT

    def test_tight_style_violation(self, rule: MD060) -> None:
        """Compact table fails with tight style config."""
        config = MD060Config(style="tight")
        content = load_fixture("md060", "compact.md")
        doc = Document(Path("compact.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 16
        assert violations[0].line == 3
        assert violations[0].column == 1
        assert violations[0].message == MD060.MSG_TIGHT_RIGHT

    def test_aligned_delimiter(self, rule: MD060) -> None:
        """Table with aligned delimiter row passes."""
        config = MD060Config(style="compact", aligned_delimiter=True)
        content = load_fixture("md060", "aligned_delimiter.md")
        doc = Document(Path("aligned_delimiter.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_no_leading_pipe(self, rule: MD060) -> None:
        """Table without leading pipe character."""
        config = MD060Config(style="compact")
        content = load_fixture("md060", "no_leading_pipe.md")
        doc = Document(Path("no_leading_pipe.md"), content)

        violations = rule.check(doc, config)

        # Table without leading pipe should still be valid for compact style
        assert len(violations) == 0

    def test_misaligned_table(self, rule: MD060) -> None:
        """Misaligned table produces alignment violations."""
        config = MD060Config(style="aligned")
        content = load_fixture("md060", "misaligned.md")
        doc = Document(Path("misaligned.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 4
        assert violations[0].line == 5
        assert violations[0].column == 5
        assert violations[0].message == MD060.MSG_ALIGNED
        assert violations[2].line == 6
        assert violations[2].column == 6

    def test_aligned_delimiter_violation(self, rule: MD060) -> None:
        """Compact table with aligned_delimiter reports delimiter misalignment."""
        config = MD060Config(style="compact", aligned_delimiter=True)
        content = load_fixture("md060", "compact.md")
        doc = Document(Path("compact.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 2
        assert violations[0].line == 4
        assert violations[0].column == 7
        assert violations[0].message == MD060.MSG_ALIGNED_DELIMITER

    def test_any_style_selects_fewest(self, rule: MD060, config: MD060Config) -> None:
        """The 'any' style selects the style with fewest violations."""
        content = load_fixture("md060", "invalid.md")
        doc = Document(Path("invalid.md"), content)

        violations = rule.check(doc, config)

        # 'any' should pick compact (2 violations) over aligned (more) or tight (more)
        assert len(violations) == 2
        assert all("compact" in v.message for v in violations)

    def test_escaped_pipe(self, rule: MD060) -> None:
        """Escaped pipes are not treated as column separators."""
        config = MD060Config(style="compact")
        content = load_fixture("md060", "escaped_pipe.md")
        doc = Document(Path("escaped_pipe.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_empty_cells(self, rule: MD060) -> None:
        """Empty cells with single space are valid for compact style."""
        config = MD060Config(style="compact")
        content = load_fixture("md060", "empty_cells.md")
        doc = Document(Path("empty_cells.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_multiple_tables(self, rule: MD060) -> None:
        """Multiple tables in one document are checked independently."""
        config = MD060Config(style="compact")
        content = load_fixture("md060", "multiple_tables.md")
        doc = Document(Path("multiple_tables.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_cjk_aligned(self, rule: MD060) -> None:
        """CJK characters use visual width for alignment checking."""
        config = MD060Config(style="aligned")
        content = load_fixture("md060", "cjk_aligned.md")
        doc = Document(Path("cjk_aligned.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_any_style_valid_aligned(self, rule: MD060, config: MD060Config) -> None:
        """Any style accepts valid aligned table."""
        content = load_fixture("md060", "aligned.md")
        doc = Document(Path("aligned.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_any_style_valid_compact(self, rule: MD060, config: MD060Config) -> None:
        """Any style accepts valid compact table."""
        content = load_fixture("md060", "compact.md")
        doc = Document(Path("compact.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_any_style_valid_tight(self, rule: MD060, config: MD060Config) -> None:
        """Any style accepts valid tight table."""
        content = load_fixture("md060", "tight.md")
        doc = Document(Path("tight.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    @pytest.mark.parametrize("style", ["any", "compact"])
    def test_list_item_indentation_is_not_padding(
        self, rule: MD060, style: MD060Config.TableStyle
    ) -> None:
        """List item indentation before a row's first pipe is not cell padding."""
        config = MD060Config(style=style)
        content = load_fixture("md060", "list_item_compact.md")
        doc = Document(Path("list_item_compact.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    @pytest.mark.parametrize("style", ["any", "compact"])
    def test_row_indentation_is_not_padding(
        self, rule: MD060, style: MD060Config.TableStyle
    ) -> None:
        """Rows indented further than their container needs are not padded cells."""
        content = load_fixture("md060", "indented_compact.md")
        doc = Document(Path("indented_compact.md"), content)

        assert rule.check(doc, MD060Config(style=style)) == []

    @pytest.mark.parametrize("style", ["any", "tight"])
    def test_row_indentation_is_not_padding_tight(
        self, rule: MD060, style: MD060Config.TableStyle
    ) -> None:
        """A tight table may be indented, even by a single space."""
        content = load_fixture("md060", "indented_tight.md")
        doc = Document(Path("indented_tight.md"), content)

        assert rule.check(doc, MD060Config(style=style)) == []

    def test_uneven_row_indentation_is_not_aligned(self, rule: MD060) -> None:
        """Indentation still counts for the aligned style, where it moves a row's pipes."""
        config = MD060Config(style="aligned")
        content = load_fixture("md060", "indented_uneven.md")
        doc = Document(Path("indented_uneven.md"), content)

        violations = rule.check(doc, config)

        assert [(v.line, v.column) for v in violations] == [(5, 1), (5, 5), (5, 9)]

    @pytest.mark.parametrize("style", ["any", "aligned"])
    def test_missing_cells_with_aligned_pipes(
        self, rule: MD060, style: MD060Config.TableStyle
    ) -> None:
        """A row with missing or extra cells is aligned if its pipes are below header pipes."""
        content = load_fixture("md060", "missing_cells_aligned.md")
        doc = Document(Path("missing_cells_aligned.md"), content)

        assert rule.check(doc, MD060Config(style=style)) == []

    def test_missing_cells_with_misaligned_pipes(self, rule: MD060) -> None:
        """A short row's pipes must be below header pipes, a full row's each below its own."""
        config = MD060Config(style="aligned")
        content = load_fixture("md060", "missing_cells_misaligned.md")
        doc = Document(Path("missing_cells_misaligned.md"), content)

        violations = rule.check(doc, config)

        assert [(v.line, v.column) for v in violations] == [
            (5, 14),
            (6, 5),
            (7, 29),
            (8, 5),
            (9, 31),
            (10, 19),
            (10, 27),
            (10, 31),
        ]

    def test_leading_pipe_missing_from_header(self, rule: MD060) -> None:
        """Aligned rows differ from the header only in the leading pipe that it lacks."""
        content = """\
Setting | Default |
------- | ------- |
| `a`   | 1       |
| `b`   | 10     |
"""
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, MD060Config(style="aligned"))

        assert [(v.line, v.column) for v in violations] == [(3, 1), (4, 1), (4, 18)]

    @pytest.mark.parametrize("style", ["any", "aligned"])
    def test_blank_first_cell_below_header_pipe(
        self, rule: MD060, style: MD060Config.TableStyle
    ) -> None:
        """A row whose first pipe is below the header's first one is aligned."""
        content = load_fixture("md060", "blank_first_cell_aligned.md")
        doc = Document(Path("blank_first_cell_aligned.md"), content)

        assert rule.check(doc, MD060Config(style=style)) == []

    def test_misaligned_pipe_after_blank_first_cell(self, rule: MD060) -> None:
        """Only the pipe that is off is reported, not the first one below the header's."""
        content = "Op | Flag  | Use\n-: | :---- | :--\n   | group  |\n"
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, MD060Config(style="aligned"))

        assert [(v.line, v.column) for v in violations] == [(3, 13)]

    def test_blockquote_marker_is_not_padding(self, rule: MD060) -> None:
        """The space after a blockquote marker is not cell padding."""
        config = MD060Config(style="tight")
        content = load_fixture("md060", "blockquote_tight.md")
        doc = Document(Path("blockquote_tight.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_containers_columns(self, rule: MD060) -> None:
        """Only unpadded rows are flagged, with columns that count the container prefix."""
        config = MD060Config(style="compact")
        content = load_fixture("md060", "containers.md")
        doc = Document(Path("containers.md"), content)

        violations = rule.check(doc, config)

        assert {v.line for v in violations} == {7, 11, 17}
        first = {v.line: v for v in reversed(violations)}
        assert first[7].column == 4
        assert first[11].column == 3
        assert first[17].column == 5
        assert all(v.message == MD060.MSG_COMPACT_MISSING_RIGHT for v in first.values())

    def test_block_start_first_cell_reported(self, rule: MD060) -> None:
        """Tables whose fix would start a list or heading are still reported."""
        config = MD060Config(style="compact")
        content = load_fixture("md060", "block_start_first_cell.md")
        doc = Document(Path("block_start_first_cell.md"), content)

        violations = rule.check(doc, config)

        assert {3, 9, 13} <= {v.line for v in violations}

    @pytest.mark.parametrize("style", ["any", "compact"])
    def test_dash_and_colon_cells_need_padding(
        self, rule: MD060, style: MD060Config.TableStyle
    ) -> None:
        """Only the delimiter row may omit the space next to a dash or colon in compact style."""
        content = load_fixture("md060", "dash_colon_cells.md")
        doc = Document(Path("dash_colon_cells.md"), content)

        violations = rule.check(doc, MD060Config(style=style))

        assert [(v.line, v.column, v.message) for v in violations] == [
            (12, 20, MD060.MSG_COMPACT_MISSING_LEFT),
            (14, 10, MD060.MSG_COMPACT_MISSING_RIGHT),
            (15, 9, MD060.MSG_COMPACT_MISSING_LEFT),
            (17, 1, MD060.MSG_COMPACT_MISSING_RIGHT),
            (17, 5, MD060.MSG_COMPACT_MISSING_LEFT),
        ]

    def test_no_break_space_outside_outer_pipes(self, rule: MD060) -> None:
        """A no-break space before the first or after the last pipe is a cell, as in GFM."""
        content = load_fixture("md060", "no_break_spaces.md")
        violations = rule.check(Document(Path("test.md"), content), MD060Config(style="compact"))
        assert [(v.line, v.column, v.message) for v in violations if v.line > 8] == [
            (13, 2, MD060.MSG_COMPACT_MISSING_LEFT),
            (14, 9, MD060.MSG_COMPACT_MISSING_RIGHT),
        ]


class TestMD060Fix:
    @pytest.fixture
    def rule(self) -> MD060:
        return MD060()

    @pytest.fixture
    def config(self) -> MD060Config:
        return MD060Config()

    def test_fix_returns_none_for_valid(self, rule: MD060, config: MD060Config) -> None:
        """Fix returns None for already-valid content."""
        content = load_fixture("md060", "valid.md")
        doc = Document(Path("test.md"), content)
        assert rule.fix(doc, config) is None

    def test_fix_returns_none_for_no_table(self, rule: MD060, config: MD060Config) -> None:
        """Fix returns None when no tables exist."""
        content = load_fixture("md060", "no_table.md")
        doc = Document(Path("test.md"), content)
        assert rule.fix(doc, config) is None

    def test_fix_returns_none_for_valid_compact(self, rule: MD060) -> None:
        """Fix returns None for valid compact table."""
        config = MD060Config(style="compact")
        content = load_fixture("md060", "compact.md")
        doc = Document(Path("test.md"), content)
        assert rule.fix(doc, config) is None

    def test_fix_returns_none_for_valid_tight(self, rule: MD060) -> None:
        """Fix returns None for valid tight table."""
        config = MD060Config(style="tight")
        content = load_fixture("md060", "tight.md")
        doc = Document(Path("test.md"), content)
        assert rule.fix(doc, config) is None

    def test_fix_returns_none_for_valid_aligned(self, rule: MD060) -> None:
        """Fix returns None for valid aligned table."""
        config = MD060Config(style="aligned")
        content = load_fixture("md060", "aligned.md")
        doc = Document(Path("test.md"), content)
        assert rule.fix(doc, config) is None

    def test_fix_invalid_any_style(self, rule: MD060, config: MD060Config) -> None:
        """Fix corrects invalid table with 'any' style (picks compact)."""
        content = load_fixture("md060", "invalid.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_fix_compact_to_aligned(self, rule: MD060) -> None:
        """Fix reformats compact table to aligned style."""
        config = MD060Config(style="aligned")
        content = load_fixture("md060", "compact.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_fix_tight_to_compact(self, rule: MD060) -> None:
        """Fix reformats tight table to compact style."""
        config = MD060Config(style="compact")
        content = load_fixture("md060", "tight.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_fix_compact_to_tight(self, rule: MD060) -> None:
        """Fix reformats compact table to tight style."""
        config = MD060Config(style="tight")
        content = load_fixture("md060", "compact.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_fix_misaligned_to_aligned(self, rule: MD060) -> None:
        """Fix corrects misaligned table to aligned style."""
        config = MD060Config(style="aligned")
        content = load_fixture("md060", "misaligned.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_fix_compact_with_aligned_delimiter(self, rule: MD060) -> None:
        """Fix aligns delimiter row with header for aligned_delimiter option."""
        config = MD060Config(style="compact", aligned_delimiter=True)
        content = load_fixture("md060", "compact.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_fix_returns_none_for_valid_aligned_delimiter(self, rule: MD060) -> None:
        """Fix returns None when aligned_delimiter is already satisfied."""
        config = MD060Config(style="compact", aligned_delimiter=True)
        content = load_fixture("md060", "aligned_delimiter.md")
        doc = Document(Path("test.md"), content)
        assert rule.fix(doc, config) is None

    def test_fix_preserves_escaped_pipes(self, rule: MD060) -> None:
        """Fix preserves escaped pipes within cells."""
        config = MD060Config(style="compact")
        content = load_fixture("md060", "escaped_pipe.md")
        doc = Document(Path("test.md"), content)
        assert rule.fix(doc, config) is None

    def test_fix_preserves_empty_cells(self, rule: MD060) -> None:
        """Fix preserves empty cells correctly."""
        config = MD060Config(style="compact")
        content = load_fixture("md060", "empty_cells.md")
        doc = Document(Path("test.md"), content)
        assert rule.fix(doc, config) is None

    def test_fix_multiple_tables(self, rule: MD060) -> None:
        """Fix returns None for valid multiple tables."""
        config = MD060Config(style="compact")
        content = load_fixture("md060", "multiple_tables.md")
        doc = Document(Path("test.md"), content)
        assert rule.fix(doc, config) is None

    def test_fix_cjk_aligned(self, rule: MD060) -> None:
        """Fix returns None for valid CJK aligned table."""
        config = MD060Config(style="aligned")
        content = load_fixture("md060", "cjk_aligned.md")
        doc = Document(Path("test.md"), content)
        assert rule.fix(doc, config) is None

    def test_fix_cjk_to_aligned(self, rule: MD060) -> None:
        """Fix reformats CJK compact table to aligned style."""
        config = MD060Config(style="aligned")
        content = """\
# CJK Table

| 名前 | 意味 |
| --- | --- |
| はい | Yes |
| いいえ | No |
"""
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_fix_no_leading_pipe_compact(self, rule: MD060) -> None:
        """Fix returns None for valid table without leading pipes."""
        config = MD060Config(style="compact")
        content = load_fixture("md060", "no_leading_pipe.md")
        doc = Document(Path("test.md"), content)
        assert rule.fix(doc, config) is None

    def test_fix_no_leading_pipe_to_tight(self, rule: MD060) -> None:
        """Fix reformats table without leading pipes to tight style."""
        config = MD060Config(style="tight")
        content = load_fixture("md060", "no_leading_pipe.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    @pytest.mark.parametrize("style", ["any", "aligned", "compact", "tight"])
    def test_fix_single_dash_delimiter(self, rule: MD060, style: MD060Config.TableStyle) -> None:
        """A delimiter row without a leading pipe never becomes a list item."""
        config = MD060Config(style=style)
        content = load_fixture("md060", "single_dash_delimiter.md")
        result = _apply_fix(rule, content, config)
        assert result != content
        assert _table_cells(result) == _table_cells(content)
        assert _apply_fix(rule, result, config) == result
        if style != "any":
            assert rule.check(Document(Path("test.md"), result), config) == []

    def test_fix_single_dash_delimiter_compact_output(self, rule: MD060) -> None:
        """A lone dash first delimiter cell is widened instead of becoming a list marker."""
        config = MD060Config(style="compact")
        content = load_fixture("md060", "single_dash_delimiter.md")
        result = _apply_fix(rule, content, config)
        assert "Header |\n-- |\nText |\n" in result
        assert "a | b\n-- | -\nx | y\n" in result

    def test_fix_single_dash_delimiter_aligned_output(self, rule: MD060) -> None:
        """Aligned columns grow to fit the widened delimiter cell."""
        config = MD060Config(style="aligned")
        content = load_fixture("md060", "single_dash_delimiter.md")
        result = _apply_fix(rule, content, config)
        assert "a  | b\n-- | -\nx  | y\n" in result

    @pytest.mark.parametrize(
        ("style", "fixed_table"),
        [
            ("aligned", "a  | b\n-- | -\nx  | y\n"),
            ("compact", "a | b\n-- | -\nx | y\n"),
        ],
    )
    def test_fix_declines_block_start_first_cell(
        self, rule: MD060, style: MD060Config.TableStyle, fixed_table: str
    ) -> None:
        """Tables whose padded first cell would start a list or heading are left unchanged."""
        config = MD060Config(style=style)
        content = load_fixture("md060", "block_start_first_cell.md")
        result = _apply_fix(rule, content, config)
        head, tail = content.rsplit("a|b\n--|-\nx|y\n", 1)
        assert result == head + fixed_table + tail
        assert _table_cells(result) == _table_cells(content)
        assert _apply_fix(rule, result, config) == result

    def test_fix_containers_compact(self, rule: MD060) -> None:
        """Rows in list items and blockquotes keep their container prefix."""
        config = MD060Config(style="compact")
        content = load_fixture("md060", "containers.md")
        result = _apply_fix(rule, content, config)
        assert result == content.replace("|x|y|", "| x | y |")
        assert _table_cells(result) == _table_cells(content)
        assert _apply_fix(rule, result, config) == result
        assert rule.check(Document(Path("test.md"), result), config) == []

    def test_fix_containers_tight(self, rule: MD060) -> None:
        """Tight rows in containers keep the prefix and its trailing space."""
        config = MD060Config(style="tight")
        content = load_fixture("md060", "containers.md")
        result = _apply_fix(rule, content, config)
        assert result == content.replace("| a | b |", "|a|b|").replace("| - | - |", "|-|-|")
        assert _table_cells(result) == _table_cells(content)
        assert _apply_fix(rule, result, config) == result
        assert rule.check(Document(Path("test.md"), result), config) == []

    def test_fix_containers_aligned(self, rule: MD060) -> None:
        """Aligned fix measures columns after the container prefix."""
        config = MD060Config(style="aligned")
        content = load_fixture("md060", "containers.md")
        result = _apply_fix(rule, content, config)
        assert result == content.replace("|x|y|", "| x | y |")
        assert _table_cells(result) == _table_cells(content)
        assert _apply_fix(rule, result, config) == result
        assert rule.check(Document(Path("test.md"), result), config) == []

    def test_fix_keeps_indentation(self, rule: MD060) -> None:
        """An indented table stays where it is when its cells are reformatted."""
        config = MD060Config(style="compact")
        content = load_fixture("md060", "indented_tight.md")
        result = _apply_fix(rule, content, config)
        assert result == content.replace("|a|b|", "| a | b |").replace(
            "|-|-|", "| - | - |"
        ).replace("|long text|y|", "| long text | y |")
        assert _table_cells(result) == _table_cells(content)
        assert rule.check(Document(Path("test.md"), result), config) == []

    def test_fix_uneven_indentation_to_aligned(self, rule: MD060) -> None:
        """The aligned fix gives every row the header's indentation."""
        config = MD060Config(style="aligned")
        content = load_fixture("md060", "indented_uneven.md")
        result = _apply_fix(rule, content, config)
        assert result == content.replace("\n| x | y |", "\n  | x | y |")
        assert _table_cells(result) == _table_cells(content)
        assert rule.check(Document(Path("test.md"), result), config) == []

    def test_fix_missing_cells_to_aligned(self, rule: MD060) -> None:
        """The aligned fix puts the pipes of rows with missing or extra cells below the header's."""
        config = MD060Config(style="aligned")
        content = load_fixture("md060", "missing_cells_misaligned.md")
        result = _apply_fix(rule, content, config)
        assert result != content
        assert _table_cells(result) == _table_cells(content)
        assert rule.check(Document(Path("test.md"), result), config) == []

    def test_fix_mixed_leading_pipes_to_aligned(self, rule: MD060) -> None:
        """Rows without the header's leading pipe get a wider first cell in its place."""
        config = MD060Config(style="aligned")
        content = load_fixture("md060", "mixed_leading_pipes.md")
        expected = """\
# Header With a Leading Pipe

| Type                | Length |
--------------------- | ------ |
| articles            | 31     |
categories            | 27     |
total                 |
notes                 | varies
a row without pipes

> | A    | 名前 |
> :----: | ---- |
> x      | はい |

# Four Columns of Indentation Would End the Table

   | A         | B |
   ----------- | - |
   long text   | y |
   | x         | y |
"""
        result = _apply_fix(rule, content, config)
        assert result == expected
        assert _table_cells(result) == _table_cells(content)
        assert _apply_fix(rule, result, config) == result
        assert rule.check(Document(Path("test.md"), result), config) == []

    @pytest.mark.parametrize("style", ["any", "aligned", "compact", "tight"])
    def test_fix_adds_no_trailing_spaces(self, rule: MD060, style: MD060Config.TableStyle) -> None:
        """A last cell without a pipe after it is not padded, and neither is one that is empty."""
        config = MD060Config(style=style)
        content = load_fixture("md060", "no_trailing_pipe.md")
        result = _apply_fix(rule, content, config)
        assert result != content
        assert [line for line in result.split("\n") if line != line.rstrip()] == []
        assert _table_cells(result) == _table_cells(content)
        assert _apply_fix(rule, result, config) == result
        assert rule.check(Document(Path("test.md"), result), config) == []

    def test_fix_no_trailing_pipe_to_aligned(self, rule: MD060) -> None:
        """Only cells with a pipe after them are padded."""
        content = load_fixture("md060", "no_trailing_pipe.md")
        expected = """\
# Tables Without a Trailing Pipe

Key      | Action
-------- | ------
`Ctrl+O` | Open
`F1`     | Help

| Key      | Action
| -------- | ------
| `Ctrl+O` | Open
| `F1`     | Help   |
|
text
"""
        assert _apply_fix(rule, content, MD060Config(style="aligned")) == expected

    @pytest.mark.parametrize("style", ["any", "aligned", "compact", "tight"])
    def test_fix_keeps_no_break_spaces(self, rule: MD060, style: MD060Config.TableStyle) -> None:
        """The fix changes only spaces and tabs around a cell."""
        config = MD060Config(style=style)
        content = load_fixture("md060", "no_break_spaces.md")
        result = _apply_fix(rule, content, config)
        assert result != content
        assert re.sub("[ -]", "", result) == re.sub("[ -]", "", content)
        assert _table_cells(result) == _table_cells(content)
        assert _apply_fix(rule, result, config) == result

    def test_fix_no_break_spaces_to_compact(self, rule: MD060) -> None:
        """A no-break space gets the same padding as any other text."""
        content = load_fixture("md060", "no_break_spaces.md")
        expected = (
            content.replace("|\u00a0\u00a0port|", "| \u00a0\u00a0port |")
            .replace("\u00a0| b", "\u00a0 | b")
            .replace("b |\u00a0", "b | \u00a0")
        )
        config = MD060Config(style="compact")
        assert _apply_fix(rule, content, config) == expected
        assert rule.check(Document(Path("test.md"), expected), config) == []

    def test_fix_leading_pipe_missing_from_header(self, rule: MD060) -> None:
        """All pipes line up, and only the leading ones that the header lacks stay reported."""
        config = MD060Config(style="aligned")
        content = load_fixture("md060", "mixed_leading_pipes_header.md")
        expected = """\
# Header Without a Leading Pipe

Setting   | Default | Description
| ------- | ------- | ----------- |
| `a`     | 1       | First       |
b         | 10      | Second item

Setting   | Default |
--------- | ------- |
| `long`  | 1       |
| `b`     | 10      |
"""
        result = _apply_fix(rule, content, config)
        assert result == expected
        assert _table_cells(result) == _table_cells(content)
        assert _apply_fix(rule, result, config) == result
        violations = rule.check(Document(Path("test.md"), result), config)
        assert [(v.line, v.column) for v in violations] == [(4, 1), (5, 1), (10, 1), (11, 1)]

    @pytest.mark.parametrize(
        "content",
        [
            "Name  | Value\n----- | -----\n| a\n",
            "Name  | Value\n| --- | -----\na     | b\nc     | d\n",
        ],
    )
    def test_fix_any_with_leading_pipe_missing_from_header(self, rule: MD060, content: str) -> None:
        """The fix does not choose the aligned style, which would leave a pipe reported."""
        config = MD060Config()

        result = _apply_fix(rule, content, config)

        assert rule.check(Document(Path("test.md"), result), config) == []

    @pytest.mark.parametrize(
        ("content", "expected"),
        [
            (
                "| Name  | Value |\n| ----- | ----- |\na | b     |\n| c     | d     |\n",
                "| Name | Value |\n| ---- | ----- |\na      | b     |\n| c    | d     |\n",
            ),
            (
                "Name  | Value\n----- | -----\na | b\nc     | d\n",
                "Name | Value\n---- | -----\na    | b\nc    | d\n",
            ),
        ],
    )
    def test_fix_any_keeps_aligned_style(self, rule: MD060, content: str, expected: str) -> None:
        """A mostly aligned table stays aligned if the fix can align all its pipes."""
        assert _apply_fix(rule, content, MD060Config()) == expected

    @pytest.mark.parametrize(
        ("style", "delimiters"),
        [
            ("compact", ("------ | ----- |", "| ----- | ------- |")),
            ("tight", ("-----|-----|", "|------|-------|")),
        ],
    )
    def test_fix_aligned_delimiter_with_mixed_leading_pipes(
        self, rule: MD060, style: MD060Config.TableStyle, delimiters: tuple[str, str]
    ) -> None:
        """The delimiter row makes up for a leading pipe that only it or the header has."""
        config = MD060Config(style=style, aligned_delimiter=True)
        content = load_fixture("md060", "mixed_leading_pipes_delimiter.md")
        result = _apply_fix(rule, content, config)
        lines = result.split("\n")
        assert (lines[3], lines[9]) == delimiters
        assert _table_cells(result) == _table_cells(content)
        assert _apply_fix(rule, result, config) == result
        violations = rule.check(Document(Path("test.md"), result), config)
        assert [(v.line, v.column) for v in violations] == [(10, 1)]

    @pytest.mark.parametrize("style", ["any", "compact"])
    def test_fix_dash_and_colon_cells(self, rule: MD060, style: MD060Config.TableStyle) -> None:
        """Dash and colon cells are padded; a compact table's unpadded delimiter row is kept."""
        content = load_fixture("md060", "dash_colon_cells.md")
        expected = (
            content.replace("Default:|", "Default: |")
            .replace("|-1 |", "| -1 |")
            .replace("label:|", "label: |")
            .replace("|---| --- |", "| --- | --- |")
        )
        assert _apply_fix(rule, content, MD060Config(style=style)) == expected

    def test_fix_tab_indented_table(self, rule: MD060) -> None:
        """A tab that reaches past an item's content column keeps the table in the item."""
        content = "1. a\n\n\t|a|b|\n\t|-|-|\n"
        config = MD060Config(style="compact")
        result = rule.fix(Document(Path("test.md"), content), config)
        assert result == "1. a\n\n\t| a | b |\n\t| - | - |\n"
