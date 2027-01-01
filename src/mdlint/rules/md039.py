import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import NamedTuple

from mdlint.document import Document, is_word_char
from mdlint.rules.base import Rule, RuleConfig
from mdlint.violation import Violation


@dataclass
class MD039Config(RuleConfig):
    """Configuration for MD039 rule."""


class _SpacedLink(NamedTuple):
    """A link with spaces or tabs at the edges of its text, as written in the source."""

    text: str
    opening: tuple[int, int]  # 1-indexed line and 0-indexed column of the "["
    closing: tuple[int, int]  # the same for the "]"
    end: tuple[int, int]  # the same for the character after the link
    leading: int  # number of spaces and tabs after the "["
    trailing: int  # number before the "]"


class MD039(Rule[MD039Config]):
    """Spaces inside link text."""

    id = "MD039"
    name = "no-space-in-links"
    summary = "Spaces inside link text"
    config_class = MD039Config

    description = (
        "This rule is triggered when a link contains spaces or tabs at the "
        "beginning or end of the link text. The link text is the portion inside the "
        "square brackets."
    )

    rationale = (
        "Consistent formatting makes it easier to understand a document. "
        "Spaces at the beginning or end of link text are usually accidental "
        "and can look awkward when rendered."
    )

    example_valid = """\
# Valid Links

This is a [properly formatted link](https://www.example.com/).

Here is [another link](https://example.org/page) in a sentence.

Links with inline code [`TextArea` documentation](https://example.com/) are fine.

Reference links [like this][ref] are also fine.

[ref]: https://example.com/reference
"""

    example_invalid = """\
# Links with Spaces

This is a [ link with leading space](https://www.example.com/).

Here is [link with trailing space ](https://example.org/page) in a sentence.

And [ spaces on both sides ](https://example.net/) is also wrong.
"""

    # Whitespace that only indents the last line of the text is not a trailing space.
    TRAILING_PATTERN = re.compile(r"(?<![\n \t])[ \t]+\Z")

    def _find_spaced_links(self, document: Document) -> Iterator[_SpacedLink]:
        """Find links with leading/trailing spaces in link text."""
        for link in document.links:
            leading = len(link.text) - len(link.text.lstrip(" \t"))
            trailing = self.TRAILING_PATTERN.search(link.text)
            if leading or trailing:
                yield _SpacedLink(*link, leading, len(trailing[0]) if trailing else 0)

    def check(self, document: Document, config: MD039Config) -> list[Violation]:
        """Check for spaces inside link text."""
        violations: list[Violation] = []

        for link in self._find_spaced_links(document):
            line_num, column = link.opening
            context = document.get_line(line_num)

            if link.leading:
                violations.append(
                    Violation(
                        line=line_num,
                        column=column + 1,
                        rule_id=self.id,
                        rule_name=self.name,
                        message="Link text has leading space(s)",
                        context=context,
                    )
                )

            if link.trailing:
                violations.append(
                    Violation(
                        line=line_num,
                        column=column + 1,
                        rule_id=self.id,
                        rule_name=self.name,
                        message="Link text has trailing space(s)",
                        context=context,
                    )
                )

        return violations

    def fix(self, document: Document, config: MD039Config) -> str | None:
        """Strip spaces at the edges of link text, or move them out if a word is next to them."""
        edits: set[tuple[int, int, int, str]] = set()
        lines = document.content.split("\n")
        for link in self._find_spaced_links(document):
            line_num, column = link.opening
            end_line, end = link.end
            word_before = is_word_char(lines[line_num - 1][column - 1 : column])
            word_after = is_word_char(lines[end_line - 1][end : end + 1])
            # Empty brackets after a label, as in "[label][](url)", read as a collapsed
            # reference and the link is lost, so blank text right after brackets stays.
            if not link.text.strip(" \t") and document.lines[line_num - 1][:column].endswith("]"):
                continue
            # Two spaces before a line break render as a hard break, and an unescaped
            # backslash would escape the closing bracket, so those spaces stay.
            if link.leading and not re.match(r"[ \t]{2,}\n", link.text):
                edits.add((line_num, column + 1, column + 1 + link.leading, ""))
                if word_before:
                    edits.add((line_num, column, column, " "))
            stripped = link.text.rstrip(" \t")
            backslashes = len(stripped) - len(stripped.rstrip("\\"))
            if link.trailing and backslashes % 2 == 0:
                line_num, column = link.closing
                edits.add((line_num, column - link.trailing, column, ""))
                if word_after:
                    edits.add((end_line, end, end, " "))
        if not edits:
            return None

        for line_num, start, end, replacement in sorted(edits, reverse=True):
            line = lines[line_num - 1]
            lines[line_num - 1] = line[:start] + replacement + line[end:]
        return "\n".join(lines)
