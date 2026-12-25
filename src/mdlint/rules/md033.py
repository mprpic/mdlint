import re
from collections.abc import Iterator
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

    OPEN_TAG_PATTERN = re.compile(r"<([a-zA-Z][a-zA-Z0-9-]*)")

    def _inline_tags(self, document: Document) -> Iterator[tuple[int, int, str]]:
        """Yield the 1-indexed line and column and the name of each open tag in inline content."""
        comments = document.html_comment_positions
        for text in document.inline_texts:
            for token, start, _ in text.elements:
                if token.type == "html_inline" and (
                    match := self.OPEN_TAG_PATTERN.match(token.content)
                ):
                    line_num, column = text.position(start)
                    # A comment opened in an HTML block can run on into the paragraphs below
                    if column + 1 not in comments.get(line_num, set()):
                        yield line_num, column + 1, match.group(1).lower()

    def _html_block_tags(self, document: Document) -> Iterator[tuple[int, int, str]]:
        """Yield the 1-indexed line and column and the name of each open tag in HTML blocks."""
        comments = document.html_comment_positions
        for first_line, source in document.html_block_sources():
            pos = counted = 0
            line_num = first_line
            while match := self.BLOCK_TAG_PATTERN.search(source, pos):
                start = match.start()
                line_num += source.count("\n", counted, start)
                counted = start
                column = start - source.rfind("\n", 0, start)  # 1-indexed

                # Text that only reads like a tag may run into a real one behind the comment
                if column in comments.get(line_num, set()):
                    pos = start + 1
                    continue
                pos = match.end()

                # Closing tags have no name group
                if match.lastindex is not None:
                    yield line_num, column, match.group(match.lastindex).lower()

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

        # Get lines inside tables
        table_lines: set[int] = set()
        for token in document.tokens:
            if token.type == "table_open" and token.map:
                for line_num in range(token.map[0] + 1, token.map[1] + 1):
                    table_lines.add(line_num)

        # Code, link titles and escaped text are none of these
        for line_num, column, element_name in chain(
            self._inline_tags(document), self._html_block_tags(document)
        ):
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
