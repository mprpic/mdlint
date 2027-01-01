import re
from collections.abc import Iterator
from dataclasses import dataclass

from mdlint.document import Document, InlineText
from mdlint.rules.base import Rule, RuleConfig
from mdlint.violation import Violation


@dataclass
class MD011Config(RuleConfig):
    """Configuration for MD011 rule."""


class MD011(Rule[MD011Config]):
    """Reversed link syntax."""

    id = "MD011"
    name = "no-reversed-links"
    summary = "Reversed link syntax"
    config_class = MD011Config

    description = (
        "This rule is triggered when text that appears to be a link is "
        "encountered, but where the syntax appears to have been reversed "
        "(the `[]` and `()` are reversed).\n\n"
        "Note: Footnotes such as `(text)[^1]` do not trigger this rule."
    )

    rationale = (
        "Reversed links are not rendered as usable links. The text will "
        "appear literally as `(text)[url]` instead of being converted to a "
        "clickable hyperlink. This is a common mistake where the author "
        "specified the incorrect order of link components."
    )

    example_valid = """\
# Valid Links

This is a document with [correct link syntax](https://www.example.com/).

Here is [another link](https://example.org/page) in a sentence.

Reference links [like this][ref] are also fine.

[ref]: https://example.com/reference
"""

    example_invalid = """\
# Reversed Links

This is a document with (incorrect link syntax)[https://www.example.com/].

Here is (another bad link)[https://example.org/page] in a sentence.
"""

    # Ends the destination of a reversed link: its "]", or an element that a URL cannot hold
    DESTINATION_END_PATTERN = re.compile(r"[\]\0]")

    @staticmethod
    def _mask_elements(text: InlineText) -> str:
        """Return the content with every element overwritten, so that only loose brackets are left.

        A ")" keeps an element out of the text of a reversed link, because links do not nest.
        A NUL, which the parser never leaves in the content, keeps it out of the destination,
        where its markup would be lost. HTML code is overwritten like a code span, but a link
        in it still counts as one. Line breaks stay.
        """
        chars = list(text.content)
        for start, end in text.html_element_ranges("code", "pre"):
            chars[start:end] = [c if c == "\n" else "\0" for c in chars[start:end]]
        for token, start, end in text.rendered_elements:
            filler = ")" if token.type == "link_open" else "\0"
            chars[start:end] = [c if c == "\n" else filler for c in chars[start:end]]
            # An autolink is fine as a destination: (text)[<https://example.com>]
            if token.type == "link_open" and token.markup != "autolink":
                chars[start] = "\0"
        return "".join(chars)

    @classmethod
    def _scan_line(cls, line: str) -> Iterator[tuple[int, int, int]]:
        """Yield the offsets of "(", ")[" and "]" for each reversed link in a masked line.

        A match is `(text)[dest]` where the `(` is not escaped, the text holds no
        parentheses, the destination does not start with `^` (a footnote) and the `]` is
        not followed by `(`. Matches do not overlap. This is a single left-to-right scan
        because the equivalent regex backtracked quadratically on long lines of
        unclosed candidates such as `(a)[(a)[(a)[...`.
        """
        search_from = 0  # end of the previous match
        previous = -1  # index of the previous ")[" candidate
        close = -1  # next destination end at or after the current one, found once and reused
        pos = line.find(")[")
        while pos >= 0:
            # The text cannot contain ")", so its "(" lies after the previous candidate;
            # bounding the search there keeps the whole scan linear.
            lower = max(search_from, previous + 1)
            previous = pos
            opener = max(line.rfind("(", lower, pos), line.rfind(")", lower, pos))
            dest_start = pos + 2
            if (
                opener >= 0
                and line[opener] == "("
                and opener < pos - 1
                and line[pos - 1] != "\\"
                and (opener == 0 or line[opener - 1] != "\\")
                and dest_start < len(line)
                and line[dest_start] not in "]^"
            ):
                if close < dest_start:
                    match = cls.DESTINATION_END_PATTERN.search(line, dest_start)
                    if not match:
                        return
                    close = match.start()
                if (
                    line[close] == "]"
                    and line[close - 1] != "\\"
                    and line[close + 1 : close + 2] != "("
                ):
                    yield opener, pos, close
                    search_from = close + 1
            pos = line.find(")[", max(pos + 1, search_from))

    def _find_reversed_links(self, document: Document) -> Iterator[tuple[int, int, int, int]]:
        """Yield (line_num, opener, middle, close) for each reversed link.

        The line is 1-indexed. The others are the 0-indexed columns of "(", ")[" and "]".
        """
        for text in document.inline_texts:
            if ")[" not in text.content:
                continue
            line_start = 0
            for line in self._mask_elements(text).split("\n"):
                for offsets in self._scan_line(line):
                    (line_num, opener), (_, middle), (_, close) = (
                        text.position(line_start + offset) for offset in offsets
                    )
                    yield line_num, opener, middle, close
                line_start += len(line) + 1

    def check(self, document: Document, config: MD011Config) -> list[Violation]:
        """Check for reversed link syntax."""
        violations: list[Violation] = []

        for line_num, opener, _, close in self._find_reversed_links(document):
            reversed_link = document.lines[line_num - 1][opener : close + 1]
            violations.append(
                Violation(
                    line=line_num,
                    column=opener + 1,
                    rule_id=self.id,
                    rule_name=self.name,
                    message=f"Reversed link syntax: {reversed_link}",
                    context=document.get_line(line_num),
                )
            )

        return violations

    def fix(self, document: Document, config: MD011Config) -> str | None:
        """Fix reversed link syntax by swapping (text)[url] to [text](url)."""
        lines = document.content.split("\n")
        fixed = False
        for line_num, opener, middle, close in self._find_reversed_links(document):
            line = lines[line_num - 1]
            # The length stays the same, so the columns of later links on the line do too
            link = f"[{line[opener + 1 : middle]}]({line[middle + 2 : close]})"
            lines[line_num - 1] = line[:opener] + link + line[close + 1 :]
            fixed = True

        return "\n".join(lines) if fixed else None
