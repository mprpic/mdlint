from pathlib import Path

import pytest

from mdlint.document import Document
from mdlint.rules.md056 import MD056, MD056Config
from tests.conftest import load_fixture


class TestMD056:
    @pytest.fixture
    def rule(self) -> MD056:
        return MD056()

    @pytest.fixture
    def config(self) -> MD056Config:
        return MD056Config()

    def test_valid_table(self, rule: MD056, config: MD056Config) -> None:
        """Valid table with consistent column count."""
        content = load_fixture("md056", "valid.md")
        doc = Document(Path("valid.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_invalid_table(self, rule: MD056, config: MD056Config) -> None:
        """Invalid table with inconsistent column count."""
        content = load_fixture("md056", "invalid.md")
        doc = Document(Path("invalid.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 2
        assert violations[0].rule_id == "MD056"
        assert violations[0].line == 6
        assert "Too few cells" in violations[0].message
        assert violations[1].line == 7
        assert "Too many cells" in violations[1].message

    def test_no_tables(self, rule: MD056, config: MD056Config) -> None:
        """Document without any tables."""
        content = load_fixture("md056", "no_tables.md")
        doc = Document(Path("no_tables.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_multiple_tables(self, rule: MD056, config: MD056Config) -> None:
        """Multiple tables with different column counts."""
        content = load_fixture("md056", "multiple_tables.md")
        doc = Document(Path("multiple_tables.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_table_without_pipes_at_ends(self, rule: MD056, config: MD056Config) -> None:
        """Table without leading/trailing pipes (GFM allows this)."""
        content = load_fixture("md056", "no_outer_pipes.md")
        doc = Document(Path("no_outer_pipes.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_single_column_table(self, rule: MD056, config: MD056Config) -> None:
        """Single column table."""
        content = load_fixture("md056", "single_column.md")
        doc = Document(Path("single_column.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_too_few_cells_specific_message(self, rule: MD056, config: MD056Config) -> None:
        """Too few cells shows expected vs actual count."""
        content = load_fixture("md056", "too_few.md")
        doc = Document(Path("too_few.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert "Expected 3, found 1" in violations[0].message

    def test_too_many_cells_specific_message(self, rule: MD056, config: MD056Config) -> None:
        """Too many cells shows expected vs actual count."""
        content = load_fixture("md056", "too_many.md")
        doc = Document(Path("too_many.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert "Expected 2, found 4" in violations[0].message

    def test_escaped_pipe(self, rule: MD056, config: MD056Config) -> None:
        """Escaped pipe in cell content is not a column separator."""
        content = load_fixture("md056", "escaped_pipe.md")
        doc = Document(Path("escaped_pipe.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_empty_cells(self, rule: MD056, config: MD056Config) -> None:
        """Empty cells still count as cells."""
        content = load_fixture("md056", "empty_cells.md")
        doc = Document(Path("empty_cells.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_text_after_table_is_a_row(self, rule: MD056, config: MD056Config) -> None:
        """Text right after a table renders as a one-cell row, so it is flagged."""
        content = load_fixture("md056", "non_table_trailing.md")
        doc = Document(Path("non_table_trailing.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert violations[0].line == 5
        assert "Expected 3, found 1" in violations[0].message

    def test_row_without_pipes(self, rule: MD056, config: MD056Config) -> None:
        """A row without pipes is counted, also in a one-column table in a quote."""
        content = load_fixture("md056", "pipeless_row.md")
        doc = Document(Path("pipeless_row.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert violations[0].line == 6
        assert "Too few cells" in violations[0].message
        assert "Expected 2, found 1" in violations[0].message

    def test_data_rows_of_dashes(self, rule: MD056, config: MD056Config) -> None:
        """Data rows made only of dashes are not taken for the delimiter row."""
        content = load_fixture("md056", "dash_rows.md")
        doc = Document(Path("dash_rows.md"), content)

        violations = rule.check(doc, config)

        assert [(v.line, v.message) for v in violations] == [
            (6, "Too many cells, extra data will be missing. Expected 2, found 3"),
            (7, "Too few cells, row will be missing data. Expected 2, found 1"),
        ]

    def test_header_only_table(self, rule: MD056, config: MD056Config) -> None:
        """Table with only header and delimiter rows."""
        content = load_fixture("md056", "header_only.md")
        doc = Document(Path("header_only.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_quoted_table_in_tab_indented_item(self, rule: MD056, config: MD056Config) -> None:
        """A quote marker after a tab is not a cell."""
        content = "1. > a\n   >\n\t> | a | b |\n\t> |---|---|\n\t> | 1 | 2 |\n"
        doc = Document(Path("test.md"), content)

        assert [v.line for v in rule.check(doc, config)] == []

    def test_tag_below_table(self, rule: MD056, config: MD056Config) -> None:
        """A tag alone on the line below a table is not a row with too few cells."""
        content = '| a | b |\n| --- | --- |\n| 1 | 2 |\n<img src="x.png">\n'
        doc = Document(Path("test.md"), content)

        assert rule.check(doc, config) == []
