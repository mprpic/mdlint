from dataclasses import dataclass

from mdlint.document import Document, is_blank_line
from mdlint.rules.base import Rule, RuleConfig
from mdlint.violation import Violation


@dataclass
class MD032Config(RuleConfig):
    """Configuration for MD032 rule."""


class MD032(Rule[MD032Config]):
    """Lists should be surrounded by blank lines."""

    id = "MD032"
    name = "blanks-around-lists"
    summary = "Lists should be surrounded by blank lines"
    config_class = MD032Config
    preserves_rendering = True

    description = (
        "This rule enforces blank lines around lists. It triggers when "
        "lists (ordered or unordered) are not preceded or followed by a "
        "blank line. The first list in a document does not require a blank "
        "line above, even directly below front matter, and the last list at "
        "the end of a document does not require a blank line below.\n\n"
        "Lines holding only blockquote markers (`>`) or HTML comments count as "
        "blank, as does every line of a comment that spans several lines, so "
        "lists inside blockquotes and lists directly below a directive comment "
        "are accepted."
    )

    rationale = (
        "Aside from aesthetic reasons, some Markdown parsers require a blank line before a list "
        "when it follows a paragraph, or the list items may be treated as plain text."
    )

    example_valid = """\
Some text here.

* Item 1
* Item 2
* Item 3

More text here.

1. First
2. Second
3. Third

Final text.
"""

    example_invalid = """\
Some text here.
* Item 1
* Item 2
* Item 3

1. First
2. Second
3. Third
# More text here.
"""

    def _get_list_ranges(self, document: Document) -> list[tuple[int, int]]:
        """Return top-level list ranges as 1-indexed (start, end) tuples.

        markdown-it-py splits lists with mixed markers into separate
        tokens; merge consecutive ranges so they are treated as one list.
        Only ranges in the same blockquote are merged: a list that ends a
        quote and a list right after the quote are separate lists.
        """
        list_ranges: list[tuple[int, int]] = []
        # Index of the innermost open blockquote for each range (-1 outside quotes)
        range_quotes: list[int] = []
        quote_stack: list[int] = []
        nesting = 0

        for index, token in enumerate(document.tokens):
            if token.type == "blockquote_open":
                quote_stack.append(index)
            elif token.type == "blockquote_close":
                quote_stack.pop()
            elif token.type in ("bullet_list_open", "ordered_list_open"):
                if nesting == 0 and token.map:
                    list_start = token.map[0] + 1  # 1-indexed
                    list_end = token.map[1]  # 1-indexed last line
                    quote = quote_stack[-1] if quote_stack else -1

                    # Merge with previous range if they are adjacent in the same quote
                    if (
                        list_ranges
                        and range_quotes[-1] == quote
                        and list_ranges[-1][1] + 1 >= list_start
                    ):
                        prev_start, prev_end = list_ranges[-1]
                        list_ranges[-1] = (prev_start, max(prev_end, list_end))
                    else:
                        list_ranges.append((list_start, list_end))
                        range_quotes.append(quote)

                nesting += 1
            elif token.type in ("bullet_list_close", "ordered_list_close"):
                nesting -= 1

        return list_ranges

    def check(self, document: Document, config: MD032Config) -> list[Violation]:
        """Check for blanks-around-lists violations."""
        violations: list[Violation] = []

        for list_start, list_end in self._get_list_ranges(document):
            # Check blank line above
            if list_start > 1:
                line_above = document.get_line(list_start - 1)
                if (
                    line_above is not None
                    and not is_blank_line(line_above)
                    and list_start - 1 not in document.comment_block_lines
                    and list_start - 1 not in document.front_matter_lines
                ):
                    violations.append(
                        Violation(
                            line=list_start,
                            column=1,
                            rule_id=self.id,
                            rule_name=self.name,
                            message="Expected blank line above list",
                            context=document.get_line(list_start),
                        )
                    )

            # Check blank line below
            # List token maps may include a trailing blank line in
            # their range; if the last mapped line is already blank,
            # no violation is possible.
            last_line = document.get_line(list_end)
            if (
                last_line is not None
                and not is_blank_line(last_line)
                and list_end < len(document.lines)
            ):
                line_below = document.get_line(list_end + 1)
                if (
                    line_below is not None
                    and not is_blank_line(line_below)
                    and list_end + 1 not in document.comment_block_lines
                ):
                    violations.append(
                        Violation(
                            line=list_end,
                            column=1,
                            rule_id=self.id,
                            rule_name=self.name,
                            message="Expected blank line below list",
                            context=last_line,
                        )
                    )

        return violations

    def fix(self, document: Document, config: MD032Config) -> str | None:
        """Fix blanks-around-lists violations by inserting missing blank lines."""
        list_ranges = self._get_list_ranges(document)
        if not list_ranges:
            return None

        lines = document.content.split("\n")
        num_doc_lines = len(document.lines)
        changed = False

        # Process lists from bottom to top so insertions don't shift indices
        for list_start, list_end in reversed(list_ranges):
            # list_start/list_end are 1-indexed

            # Fix blank line below: list token maps may include a trailing
            # blank line; only check below if the last mapped line is non-blank.
            last_line = document.get_line(list_end)
            if last_line is not None and not is_blank_line(last_line) and list_end < num_doc_lines:
                # lines[list_end] is the blank the next list's fix inserted above itself, if any
                if (
                    not is_blank_line(lines[list_end])
                    and list_end + 1 not in document.comment_block_lines
                ):
                    lines.insert(list_end, document.blank_line_between(list_end, list_end + 1))
                    changed = True

            # Fix blank line above
            if (
                list_start > 1
                and not is_blank_line(lines[list_start - 2])
                and list_start - 1 not in document.comment_block_lines
                and list_start - 1 not in document.front_matter_lines
            ):
                lines.insert(
                    list_start - 1, document.blank_line_between(list_start - 1, list_start)
                )
                changed = True

        if not changed:
            return None

        return "\n".join(lines)
