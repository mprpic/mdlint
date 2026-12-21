import re
from dataclasses import dataclass, field

from mdlint.document import Document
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

    # Pattern to match opening HTML tags (not closing tags)
    # Matches: <tag>, <tag attr="val">, <tag/>, <tag />
    # Does NOT match: </tag>, autolinks like <https://...> or <mailto:...>,
    # text like <a/b> (a "/" after the name must end the tag, as in CommonMark)
    # or text like < div> (CommonMark allows no whitespace after the "<")
    # A quoted attribute value is consumed whole, so a ">" or a tag inside it neither ends
    # the tag nor counts as another element; a stray quote is ordinary text.
    HTML_TAG_PATTERN = re.compile(
        r"<([a-zA-Z][a-zA-Z0-9-]*)(?=\s|/?>)"
        r"""(?>[^>"'=]+|=\s*"[^"]*"|=\s*'[^']*'|[="'])*>""",
        re.IGNORECASE,
    )

    # HTML whose content is not markup: comments, CDATA sections, processing instructions
    # and declarations, as CommonMark defines them
    OPAQUE_HTML_PATTERN = re.compile(
        r"<!--.*?-->|<!\[CDATA\[.*?\]\]>|<\?.*?\?>|<![A-Za-z][^>]*>",
        re.DOTALL,
    )

    BLANK_LINE_PATTERN = re.compile(r"\n[ \t]*\n")

    # The title of an inline link or image, or of a reference definition, as in
    # [a](b "title"); it may sit on the next line, but not after a blank line. The lookahead
    # lets every "](" and "]:" start a match.
    LINK_TITLE_PATTERN = re.compile(
        r"\](?=(?:\(|(:))[ \t]*\n?[ \t]*"
        r"(?:<(?:[^<>\n\\]|\\.)*>|(?!<)(?:[^\s()\\]|\\.|\((?:[^\s()\\]|\\.)*\))+)"
        r"(?:[ \t]+\n?|\n)[ \t]*"
        r'("(?:[^"\\\n]|\\.|\n(?![ \t]*\n))*"'
        r"|'(?:[^'\\\n]|\\.|\n(?![ \t]*\n))*'"
        r"|\((?:[^()\\\n]|\\.|\n(?![ \t]*\n))*\))"
        r"[ \t]*(?(1)$|\n?[ \t]*\)))",
        re.MULTILINE,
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

    def _get_opaque_html_positions(self, document: Document) -> dict[int, set[int]]:
        """Get positions inside HTML comments, CDATA sections, processing instructions and
        declarations, whose text is not markup even where it reads like a tag.

        Processes the full document content because these may span several lines. One that
        opens in code is skipped, so that, say, a `<?php` in a code block does not hide the
        HTML up to the next `?>`. So is one that runs across a blank line outside an HTML
        block: inline HTML stays within its paragraph, so a stray `<?` or `<!--` in prose
        does not hide the HTML in later paragraphs.

        Returns:
            Dict mapping 1-indexed line numbers to sets of 1-indexed
            positions that are inside such HTML.
        """
        positions: dict[int, set[int]] = {}
        content = document.content
        pos = 0
        while match := self.OPAQUE_HTML_PATTERN.search(content, pos):
            line_num = content.count("\n", 0, match.start()) + 1
            column = match.start() - content.rfind("\n", 0, match.start())
            if (
                line_num in document.code_block_lines
                or line_num in document.front_matter_lines
                or column in document.code_span_positions.get(line_num, set())
                or (
                    line_num not in document.html_block_lines
                    and self.BLANK_LINE_PATTERN.search(match.group())
                )
            ):
                pos = match.start() + 1
                continue
            self._add_span(positions, content, match.start(), match.end())
            pos = match.end()
        return positions

    def _get_link_title_positions(self, document: Document) -> dict[int, set[int]]:
        """Get positions inside link titles, which are text even where they read like a tag.

        Returns:
            Dict mapping 1-indexed line numbers to sets of 1-indexed positions.
        """
        positions: dict[int, set[int]] = {}
        content = document.content
        for match in self.LINK_TITLE_PATTERN.finditer(content):
            if match.group(1):
                line_num = content.count("\n", 0, match.start()) + 1
                if line_num not in document.reference_definition_lines:
                    continue
            self._add_span(positions, content, match.start(2), match.end(2))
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

        # Get lines that are inside code blocks (fenced or indented)
        code_block_lines = document.code_block_lines

        # Get inline code span positions per line
        code_span_positions = document.code_span_positions

        # Get positions inside comments, CDATA and the like (handles multi-line ones)
        opaque_positions = self._get_opaque_html_positions(document)

        # Get positions inside link titles
        link_title_positions = self._get_link_title_positions(document)

        # Get lines inside tables
        table_lines: set[int] = set()
        for token in document.tokens:
            if token.type == "table_open" and token.map:
                for line_num in range(token.map[0] + 1, token.map[1] + 1):
                    table_lines.add(line_num)

        for line_num, line in enumerate(document.lines, start=1):
            # Skip lines in code blocks and front matter
            if line_num in code_block_lines or line_num in document.front_matter_lines:
                continue

            # Find all HTML tags on the original line
            for match in self.HTML_TAG_PATTERN.finditer(line):
                element_name = match.group(1).lower()

                # Skip if element is in the appropriate allowed list
                effective_allowed = table_allowed if line_num in table_lines else allowed
                if element_name in effective_allowed:
                    continue

                # Calculate column position (1-indexed)
                column = match.start() + 1

                # Check if this match is inside an inline code span
                if column in code_span_positions.get(line_num, set()):
                    continue

                # Check if this match is inside an HTML comment, CDATA section or the like
                if column in opaque_positions.get(line_num, set()):
                    continue

                # A link title is text, not HTML
                if column in link_title_positions.get(line_num, set()):
                    continue

                # A link destination in angle brackets is not HTML
                if column in document.angle_destination_positions.get(line_num, set()):
                    continue

                # An escaped "<" is literal text, except inside an HTML block where
                # backslash escapes do not apply
                if line_num not in document.html_block_lines:
                    backslashes = match.start() - len(line[: match.start()].rstrip("\\"))
                    if backslashes % 2:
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

        return violations
