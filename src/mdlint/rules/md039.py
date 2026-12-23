import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import NamedTuple

from mdlint.document import Document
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
        search_from: dict[int, int] = {}  # the cells of a table row share a line
        for index, token in enumerate(document.tokens):
            if token.type != "inline" or not token.children or not token.map:
                continue

            # The parser drops the backslash of an escaped pipe in a table cell.
            in_cell = document.tokens[index - 1].type in ("th_open", "td_open")
            pipe = "\\|" if in_cell else "|"
            columns: list[int] = []
            for line_num, part in enumerate(token.content.split("\n"), start=token.map[0] + 1):
                source = part.strip().replace("|", pipe)
                # The parser replaces NUL characters.
                line = (document.get_line(line_num) or "").replace("\0", "\ufffd")
                columns.append(line.find(source, search_from.get(line_num, 0)))
                search_from[line_num] = columns[-1] + len(source)

            for child in token.children:
                if "text_brackets" not in child.meta:
                    continue
                start, end = child.meta["text_brackets"]
                text = token.content[start + 1 : end]
                leading = len(text) - len(text.lstrip(" \t"))
                trailing = self.TRAILING_PATTERN.search(text)
                if not leading and not trailing:
                    continue

                positions: list[tuple[int, int]] = []
                for offset in (start, end):
                    *above, before = token.content[:offset].split("\n")
                    column = columns[len(above)] + len(before.lstrip().replace("|", pipe))
                    positions.append((token.map[0] + 1 + len(above), column))
                yield _SpacedLink(text, *positions, leading, len(trailing[0]) if trailing else 0)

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
        """Fix spaces inside link text by stripping leading/trailing spaces."""
        edits: set[tuple[int, int, int]] = set()
        for link in self._find_spaced_links(document):
            # Two spaces before a line break render as a hard break, and an unescaped
            # backslash would escape the closing bracket, so those spaces stay.
            if link.leading and not re.match(r"[ \t]{2,}\n", link.text):
                line_num, column = link.opening
                edits.add((line_num, column + 1, column + 1 + link.leading))
            stripped = link.text.rstrip(" \t")
            backslashes = len(stripped) - len(stripped.rstrip("\\"))
            if link.trailing and backslashes % 2 == 0:
                line_num, column = link.closing
                edits.add((line_num, column - link.trailing, column))
        if not edits:
            return None

        lines = document.content.split("\n")
        for line_num, start, end in sorted(edits, reverse=True):
            line = lines[line_num - 1]
            lines[line_num - 1] = line[:start] + line[end:]
        return "\n".join(lines)
