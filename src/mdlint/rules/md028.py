import re
from dataclasses import dataclass

from mdlint.document import Document
from mdlint.rules.base import Rule, RuleConfig
from mdlint.violation import Violation


@dataclass
class MD028Config(RuleConfig):
    """Configuration for MD028 rule."""


class MD028(Rule[MD028Config]):
    """Blank line inside blockquote."""

    id = "MD028"
    name = "no-blanks-blockquote"
    summary = "Blank line inside blockquote"
    config_class = MD028Config

    description = (
        "This rule detects when two blockquote sections are separated only by "
        "blank lines, without any intervening text. This creates ambiguous "
        "Markdown that may be parsed differently by different implementations.\n\n"
        "The fix merges the two blockquotes by putting a `>` marker on the blank "
        "line. It leaves the blank line alone when the second blockquote is a "
        "GitHub alert or an Obsidian callout (it starts with a marker such as "
        "`[!NOTE]` or `[!example]`), because merging would turn the marker into "
        "plain text inside the first blockquote."
    )

    rationale = (
        "Some Markdown parsers will treat two blockquotes separated by one or "
        "more blank lines as the same blockquote, while others will treat them "
        "as separate blockquotes. To avoid ambiguity, either add text between "
        "blockquotes to clearly separate them, or use the blockquote marker (`>`) "
        "on blank lines to explicitly continue the same blockquote."
    )

    example_valid = """\
> This is a blockquote.

And Jimmy also said:

> This too is a blockquote.
"""

    example_invalid = """\
> This is a blockquote
> which is immediately followed by

> this blockquote. Unfortunately
> in some parsers, these are treated as the same blockquote.
"""

    # First line of a GitHub alert or Obsidian callout, which allows any type. Text indented
    # further is code, and a bracket or parenthesis after the marker makes it a link.
    CALLOUT_LINE = re.compile(r"[ \t>]*>(?: {1,4}|\t)?\[![^\s\[\]][^\[\]]*\](?![(\[:])")

    def _find_blank_lines_between_blockquotes(
        self, document: Document
    ) -> list[tuple[int, str, int]]:
        """Find blank lines that sit between two blockquote sections.

        Uses the token stream, so a quote ends where the parser ends it (after any lazy
        continuation lines) and only quotes that are siblings in the same container count.

        Returns a list of (line_num, prefix, next_quote_line) tuples where line_num is the
        1-indexed blank line number, prefix is the container text (such as list indentation)
        to put before a ``>`` marker on that line, and next_quote_line is the 1-indexed
        first line of the following blockquote.
        """
        results: list[tuple[int, str, int]] = []
        open_maps: list[list[int] | None] = []
        tokens = document.tokens

        for index, token in enumerate(tokens):
            if token.type == "blockquote_open":
                open_maps.append(token.map)
                continue
            if token.type != "blockquote_close":
                continue
            first = open_maps.pop()
            following = tokens[index + 1] if index + 1 < len(tokens) else None
            if (
                first is None
                or following is None
                or following.type != "blockquote_open"
                or following.map is None
            ):
                continue
            gap = range(first[1] + 1, following.map[0] + 1)
            # A non-empty gap line is content the parser emits no token for (a reference
            # definition) or the `>` of an enclosing quote; either way the quotes are not
            # separated by blank lines alone.
            if any((document.get_line(line_num) or "").strip() for line_num in gap):
                continue
            for line_num in gap:
                prefix = document.continuation_prefix(line_num)
                results.append((line_num, prefix, following.map[0] + 1))

        return results

    def check(self, document: Document, config: MD028Config) -> list[Violation]:
        """Check for blank lines between blockquotes.

        The rule detects patterns like:
        > blockquote 1
        (blank line)
        > blockquote 2

        Where a blank line separates two blockquote sections.
        """
        violations: list[Violation] = []

        for line_num, _, _ in self._find_blank_lines_between_blockquotes(document):
            violations.append(
                Violation(
                    line=line_num,
                    column=1,
                    rule_id=self.id,
                    rule_name=self.name,
                    message="Blank line inside blockquote",
                    context=document.get_line(line_num),
                )
            )

        return violations

    def fix(self, document: Document, config: MD028Config) -> str | None:
        """Fix blank lines between blockquotes by adding > marker to continue the blockquote."""
        gaps = [
            gap
            for gap in self._find_blank_lines_between_blockquotes(document)
            if not self._starts_callout(document, gap[2])
        ]
        if not gaps:
            return None

        lines = document.content.split("\n")
        for line_num, prefix, _ in gaps:
            lines[line_num - 1] = prefix + ">"

        return "\n".join(lines)

    def _starts_callout(self, document: Document, line_num: int) -> bool:
        """Whether a blockquote line opens an alert or callout, which must stay a separate quote."""
        return self.CALLOUT_LINE.match(document.get_line(line_num) or "") is not None
