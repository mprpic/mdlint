import re
from dataclasses import dataclass, field
from itertools import chain

from mdlint.document import RAW_HTML_PATTERN, Document
from mdlint.rules.base import Rule, RuleConfig
from mdlint.violation import Violation


@dataclass
class MD033Config(RuleConfig):
    """Configuration for MD033 rule."""

    allowed_elements: list[str] = field(
        default_factory=list,
        metadata={
            "description": "List of HTML element names that are allowed.",
        },
    )
    table_allowed_elements: list[str] | None = field(
        default=None,
        metadata={
            "description": (
                "List of HTML element names allowed in tables. "
                "Falls back to allowed_elements if not set."
            ),
        },
    )


class MD033(Rule[MD033Config]):
    """Inline HTML."""

    id = "MD033"
    name = "no-inline-html"
    summary = "Inline HTML"
    config_class = MD033Config

    description = (
        "This rule detects the use of raw HTML elements within Markdown content. "
        "HTML elements in code blocks, HTML comments, CDATA sections and front "
        "matter are not flagged, nor are tags with an escaped `<` (`\\<div>`), "
        "tag-like text in link titles or in another tag's quoted attribute values."
    )

    rationale = (
        "Raw HTML in Markdown documents may not render correctly in all Markdown "
        "parsers and can cause issues when converting to non-HTML formats. Using "
        "native Markdown syntax ensures better portability and consistency."
    )

    example_valid = """\
# Valid Markdown

This is a paragraph with **bold** and *italic* text.

- List item one
- List item two

```html
<div>Code blocks are allowed</div>
```
"""

    example_invalid = """\
# Invalid Document

<div>This is inline HTML</div>

Some text with <span>inline HTML</span> inside.

<p>A paragraph using HTML</p>
"""

    # A tag in an HTML block: a complete tag, which may span several lines (group 1 is the name
    # of an open tag), or else looser text that a browser still reads as an open tag, such as
    # <p class="a"id="b"> (groups 2 and 3). In inline content such text is escaped, so it is no tag.
    # Loose text ends at the line break: "a <b && c" in a script is no tag.
    # Does NOT match: autolinks like <https://...> or <mailto:...>,
    # text like <a/b> (a "/" after the name must end the tag, as in CommonMark)
    # or text like < div> (CommonMark allows no whitespace after the "<")
    # A quoted attribute value is consumed whole, so a ">" or a tag inside it neither ends
    # the tag nor counts as another element; a stray quote is ordinary text.
    BLOCK_TAG_PATTERN = re.compile(
        RAW_HTML_PATTERN.pattern + r"|<([a-zA-Z][a-zA-Z0-9-]*)(?=\s|/?>)"
        r"""(?>[^>"'=\n]+|=\s*"[^"]*"|=\s*'[^']*'|[="'])*>"""
        # An unclosed quote must not run into the next one further down
        r"|<([a-zA-Z][a-zA-Z0-9-]*)(?=\s|/?>)[^>\n]*>"
    )

    BLANK_LINE_PATTERN = re.compile(r"\n[ \t]*\n")

    # The title of an inline link or image, as in [a](b "title"); it may sit on the next line,
    # but not after a blank line. The lookahead lets every "](" start a match.
    LINK_TITLE_PATTERN = re.compile(
        r"\](?=\([ \t]*\n?[ \t]*"
        r"(?:<(?:[^<>\n\\]|\\.)*>|(?!<)(?:[^\s()\\]|\\.|\((?:[^\s()\\]|\\.)*\))+)"
        r"(?:[ \t]+\n?|\n)[ \t]*"
        r'("(?:[^"\\\n]|\\.|\n(?![ \t]*\n))*"'
        r"|'(?:[^'\\\n]|\\.|\n(?![ \t]*\n))*'"
        r"|\((?:[^()\\\n]|\\.|\n(?![ \t]*\n))*\))"
        r"[ \t]*\n?[ \t]*\))"
    )

    @staticmethod
    def _add_span(positions: dict[int, set[int]], content: str, start: int, end: int) -> None:
        """Add the 1-indexed columns of content[start:end], line by line, to positions."""
        line_num = content.count("\n", 0, start) + 1
        column = start - content.rfind("\n", 0, start)  # 1-indexed
        for i, text in enumerate(content[start:end].split("\n")):
            cols = positions.setdefault(line_num + i, set())
            first = column if i == 0 else 1
            cols.update(range(first, first + len(text)))

    @staticmethod
    def _is_escaped(text: str, index: int) -> bool:
        """Whether an odd number of backslashes precedes the character at `index`."""
        return (index - len(text[:index].rstrip("\\"))) % 2 == 1

    def _get_comment_positions(self, document: Document) -> dict[int, set[int]]:
        """Get positions inside HTML comments, whose text is not markup.

        Processes the full document content because comments may span several blocks. One that
        opens in code is skipped, so that a `<!--` in a code block does not hide the HTML up to
        the next `-->`. Outside an HTML block, so is one whose `<` is escaped, and one that runs
        across a blank line: inline HTML stays within its paragraph, so a stray `<!--` in prose
        does not hide the HTML in later paragraphs.

        Returns:
            Dict mapping 1-indexed line numbers to sets of 1-indexed positions.
        """
        positions: dict[int, set[int]] = {}
        content = document.content
        pos = 0
        while (start := content.find("<!--", pos)) >= 0:
            # "<!-->" and "<!--->" are whole comments, so the closing may overlap the opener
            end = content.find("-->", start + 2) + 3
            if end < 3:
                break
            line_num = content.count("\n", 0, start) + 1
            column = start - content.rfind("\n", 0, start)
            if (
                line_num in document.code_block_lines
                or line_num in document.front_matter_lines
                or column in document.code_span_positions.get(line_num, set())
                or (
                    line_num not in document.html_block_lines
                    and (
                        self._is_escaped(content, start)
                        or self.BLANK_LINE_PATTERN.search(content, start, end)
                    )
                )
            ):
                pos = start + 1
                continue
            self._add_span(positions, content, start, end)
            pos = end
        return positions

    def _get_link_title_positions(self, document: Document) -> dict[int, set[int]]:
        """Get positions inside link titles, which are text even where they read like a tag.

        Returns:
            Dict mapping 1-indexed line numbers to sets of 1-indexed positions.
        """
        positions: dict[int, set[int]] = {}
        content = document.content
        for match in self.LINK_TITLE_PATTERN.finditer(content):
            self._add_span(positions, content, match.start(1), match.end(1))
        return positions

    def check(self, document: Document, config: MD033Config) -> list[Violation]:
        """Check for inline HTML violations."""
        violations: list[Violation] = []

        # Normalize allowed elements to lowercase for case-insensitive matching
        allowed = {elem.lower() for elem in config.allowed_elements}
        table_allowed = (
            {elem.lower() for elem in config.table_allowed_elements}
            if config.table_allowed_elements is not None
            else allowed
        )

        # Get inline code span positions per line
        code_span_positions = document.code_span_positions

        # Get positions inside comments (handles multi-line ones)
        comment_positions = self._get_comment_positions(document)

        # Get positions inside link titles
        link_title_positions = self._get_link_title_positions(document)

        # Get lines inside tables
        table_lines: set[int] = set()
        for token in document.tokens:
            if token.type == "table_open" and token.map:
                for line_num in range(token.map[0] + 1, token.map[1] + 1):
                    table_lines.add(line_num)

        # Code blocks, front matter and reference definitions are in neither kind of source
        for first_line, source in chain(document.inline_sources(), document.html_block_sources()):
            in_html_block = first_line in document.html_block_lines
            pattern = self.BLOCK_TAG_PATTERN if in_html_block else RAW_HTML_PATTERN
            pos = counted = 0
            line_num = first_line
            while match := pattern.search(source, pos):
                start = match.start()
                line_num += source.count("\n", counted, start)
                counted = start
                column = start - source.rfind("\n", 0, start)  # 1-indexed

                # Text that only reads like a tag may run into a real one, so search on from
                # inside it
                pos = start + 1

                # Check if this match is inside an inline code span
                if column in code_span_positions.get(line_num, set()):
                    continue

                # Check if this match is inside an HTML comment
                if column in comment_positions.get(line_num, set()):
                    continue

                # A link title is text, not HTML
                if column in link_title_positions.get(line_num, set()):
                    continue

                # A link destination in angle brackets is not HTML
                if column in document.angle_destination_positions.get(line_num, set()):
                    continue

                # An escaped "<" is literal text, except inside an HTML block where
                # backslash escapes do not apply
                if not in_html_block and self._is_escaped(source, start):
                    continue

                pos = match.end()

                # Skip closing tags, which have no name group
                if match.lastindex is None:
                    continue
                element_name = match.group(match.lastindex).lower()

                # Skip if element is in the appropriate allowed list
                effective_allowed = table_allowed if line_num in table_lines else allowed
                if element_name in effective_allowed:
                    continue

                violations.append(
                    Violation(
                        line=line_num,
                        column=column,
                        rule_id=self.id,
                        rule_name=self.name,
                        message=f"Element <{element_name}> is not allowed",
                        context=document.get_line(line_num),
                    )
                )

        return sorted(violations, key=lambda v: v.line)
