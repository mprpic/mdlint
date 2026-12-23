import itertools
from dataclasses import dataclass, field
from typing import Literal

from mdlint.document import Document
from mdlint.rules.base import Rule, RuleConfig
from mdlint.violation import Violation


@dataclass
class MD055Config(RuleConfig):
    """Configuration for MD055 rule."""

    PipeStyle = Literal[
        "consistent",
        "leading_and_trailing",
        "leading_only",
        "trailing_only",
        "no_leading_or_trailing",
    ]

    style: PipeStyle = field(
        default="consistent",
        metadata={
            "description": "Required table pipe style.",
            "option_descriptions": {
                "consistent": "All rows must match the first row's style",
                "leading_and_trailing": "All rows must have leading and trailing pipes",
                "leading_only": "All rows must have leading pipes only",
                "trailing_only": "All rows must have trailing pipes only",
                "no_leading_or_trailing": "No rows should have leading or trailing pipes",
            },
        },
    )


class MD055(Rule[MD055Config]):
    """Table pipe style should be consistent."""

    id = "MD055"
    name = "table-pipe-style"
    summary = "Table pipe style should be consistent"
    config_class = MD055Config
    preserves_rendering = True

    description = (
        "This rule ensures that table rows use a consistent style for leading "
        "and trailing pipe characters. By default, the style is determined by "
        "the first table row in the document, and all subsequent rows must match. "
        "Note that text immediately following a table (i.e., not separated by an "
        "empty line) is treated as part of the table per the GFM specification "
        "and may also trigger this rule."
    )

    rationale = (
        "Some parsers have difficulty with tables that are missing their leading "
        "or trailing pipe characters. The use of leading/trailing pipes can also "
        "help provide visual clarity and maintain consistent formatting."
    )

    example_valid = """\
# Consistent Table Pipe Style

| Header 1 | Header 2 |
| -------- | -------- |
| Cell 1   | Cell 2   |
| Cell 3   | Cell 4   |

Another table with the same style:

| Name  | Value |
| ----- | ----- |
| Alpha | 100   |
| Beta  | 200   |
"""

    example_invalid = """\
# Inconsistent Table Pipe Style

| Header 1 | Header 2 |
| -------- | --------
  Cell 1   | Cell 2   |
"""

    def check(self, document: Document, config: MD055Config) -> list[Violation]:
        """Check for table pipe style consistency."""
        violations: list[Violation] = []

        table_rows = MD055._get_table_rows(document)
        if not table_rows:
            return violations

        expected_leading, expected_trailing = self._resolve_expected_style(
            document, config, table_rows
        )
        if expected_leading is None:
            return violations

        # In "consistent" mode, skip the first row (it defines the style)
        start = 1 if config.style == "consistent" else 0

        for line_num in table_rows[start:]:
            line_content = document.get_line(line_num)
            if line_content is None:
                continue

            has_leading, has_trailing = self._check_pipe_style(document, line_num)

            if has_leading != expected_leading:
                if expected_leading:
                    message = "Missing leading pipe"
                else:
                    message = "Unexpected leading pipe"
                violations.append(
                    Violation(
                        line=line_num,
                        column=1,
                        rule_id=self.id,
                        rule_name=self.name,
                        message=message,
                        context=line_content,
                    )
                )

            if has_trailing != expected_trailing:
                if expected_trailing:
                    message = "Missing trailing pipe"
                else:
                    message = "Unexpected trailing pipe"
                violations.append(
                    Violation(
                        line=line_num,
                        column=len(line_content),
                        rule_id=self.id,
                        rule_name=self.name,
                        message=message,
                        context=line_content,
                    )
                )

        return violations

    def fix(self, document: Document, config: MD055Config) -> str | None:
        """Fix table pipe style by adding or removing leading/trailing pipes."""
        table_rows = MD055._get_table_rows(document)
        if not table_rows:
            return None

        expected_leading, expected_trailing = self._resolve_expected_style(
            document, config, table_rows
        )
        if expected_leading is None:
            return None

        lines = document.content.split("\n")
        # markdown-it tries a table before a list item, so the first row of a table that opens
        # a list item would, without its leading pipe, turn the list marker into a cell of a
        # table outside the list.
        list_item_starts = {
            table.map[0] + 1
            for item, table in itertools.pairwise(document.tokens)
            if item.type == "list_item_open" and table.type == "table_open" and table.map
        }

        # Line number -> container prefix, row before and row after the fix
        rows: dict[int, tuple[str, str, str]] = {}
        for line_num in table_rows:
            line = lines[line_num - 1]
            has_leading, has_trailing = self._check_pipe_style(document, line_num)
            # Indentation can place the row in a list item, so it stays in the prefix.
            content = line[len(document.container_prefix(line_num)) :].lstrip()
            prefix = line[: len(line) - len(content)]
            original = content

            if not has_leading and expected_leading:
                content = "| " + content
            elif has_leading and not expected_leading and line_num not in list_item_starts:
                # The pipe before an empty cell stays: the next pipe would take its place and
                # the row would lose the cell. The same goes for the pipe after one below. An
                # escaped pipe there is text.
                stripped = content[1:].lstrip()
                if not stripped.startswith("|"):
                    content = stripped

            if not has_trailing and expected_trailing:
                content = content.rstrip() + " |"
            elif has_trailing and not expected_trailing:
                stripped = content.rstrip()[:-1].rstrip()
                if not (stripped.endswith("|") or content.rstrip().endswith("\\|")):
                    content = stripped

            rows[line_num] = (prefix, original, content)

        # Without its outer pipes a row can turn into another block ("- | -" is a list item) and
        # a one-column table into a paragraph. Leaving such a table alone keeps the fix engine
        # from discarding the fixes in the rest of the file.
        for token in document.tokens:
            if token.type != "table_open" or not token.map:
                continue
            start, end = token.map
            prefixes, before, after = zip(*(rows[n + 1] for n in range(start, end)), strict=True)
            if Document.render_html("\n".join(before)) == Document.render_html("\n".join(after)):
                lines[start:end] = map(str.__add__, prefixes, after)

        fixed = "\n".join(lines)
        return fixed if fixed != document.content else None

    def _resolve_expected_style(
        self,
        document: Document,
        config: MD055Config,
        table_rows: list[int],
    ) -> tuple[bool | None, bool | None]:
        """Determine the expected leading/trailing pipe style.

        Returns:
            Tuple of (expected_leading, expected_trailing), or (None, None)
            if no table rows exist.
        """
        style = config.style
        if style == "leading_and_trailing":
            return True, True
        if style == "leading_only":
            return True, False
        if style == "trailing_only":
            return False, True
        if style == "no_leading_or_trailing":
            return False, False
        # "consistent" — derive from first row
        if document.get_line(table_rows[0]) is None:
            return None, None
        return self._check_pipe_style(document, table_rows[0])

    @staticmethod
    def _get_table_rows(document: Document) -> list[int]:
        """Get line numbers of all table rows (including delimiter rows).

        Every line in a table's map is a row, including text without any pipe that
        directly follows the table, which GFM folds into it as a row.

        Returns:
            List of 1-indexed line numbers for all table rows.
        """
        table_rows: list[int] = []

        for token in document.tokens:
            if token.type == "table_open" and token.map:
                # table.map is [start, end), 0-indexed, so this yields 1-indexed lines
                table_rows.extend(range(token.map[0] + 1, token.map[1] + 1))

        return table_rows

    @staticmethod
    def _check_pipe_style(document: Document, line_num: int) -> tuple[bool, bool]:
        """Check if a line has leading and trailing pipes.

        Skips the line's container prefix (blockquote markers and list item markers or
        indentation) so that tables inside blockquotes and list items are measured by
        their own pipes, not by the ``>`` or ``-`` in front of them.

        Returns:
            Tuple of (has_leading_pipe, has_trailing_pipe).
        """
        line = document.get_line(line_num) or ""
        stripped = line[len(document.container_prefix(line_num)) :].strip()
        has_leading = stripped.startswith("|")
        has_trailing = stripped.endswith("|")
        return has_leading, has_trailing
