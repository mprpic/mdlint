import re
from collections.abc import Iterator
from dataclasses import dataclass
from itertools import chain

from mdlint.document import Document
from mdlint.rules.base import Rule, RuleConfig
from mdlint.violation import Violation


@dataclass
class MD045Config(RuleConfig):
    """Configuration for MD045 rule."""


class MD045(Rule[MD045Config]):
    """Images should have alternate text (alt text)."""

    id = "MD045"
    name = "no-alt-text"
    summary = "Images should have alternate text (alt text)"
    config_class = MD045Config

    description = (
        "This rule is triggered when an image is missing alternate text (alt text) "
        "information. Images with whitespace-only alt text (e.g. `![ ](image.jpg)`) "
        "are also considered to be missing alt text. "
        "Alternate text can be specified inline as `![Alt text](image.jpg)`, "
        "with reference syntax as `![Alt text][ref]`, or with HTML as "
        '`<img src="image.jpg" alt="Alt text" />`.'
    )

    rationale = (
        "Alternate text is important for accessibility and describes the content of "
        "an image for people who may not be able to see it. Screen readers use alt "
        "text to describe images to visually impaired users."
    )

    example_valid = """\
# Images with Alt Text

![A descriptive alt text](image.png)

Reference style image:

![Another alt text][ref]

[ref]: image.jpg "Optional title"

HTML image with alt attribute:

<img src="image.png" alt="Alt text for HTML image" />

HTML image hidden from assistive technology:

<img src="decorative.png" aria-hidden="true" />
"""

    example_invalid = """\
# Images without Alt Text

![](image.png)

Reference style image without alt:

![][ref]

[ref]: image.jpg

HTML image without alt attribute:

<img src="image.png" />
"""

    # Pattern to match HTML img tags
    # Matches: <img>, <img ...> or <img ... />; a ">" inside a quoted attribute value does not end
    # the tag, and the attributes may span lines
    HTML_IMG_PATTERN = re.compile(r"""<img(?=[\s/>])(?:"[^"]*"|'[^']*'|[^>"'])*>""", re.IGNORECASE)

    # Pattern to match alt attribute in HTML
    # Matches: alt="value", alt='value', or alt=value
    ALT_ATTR_PATTERN = re.compile(r'\balt\s*=\s*(?:"[^"]*"|\'[^\']*\'|\S+)', re.IGNORECASE)

    # Pattern to match aria-hidden="true" attribute
    ARIA_HIDDEN_PATTERN = re.compile(r'\baria-hidden\s*=\s*["\']?true["\']?', re.IGNORECASE)

    def check(self, document: Document, config: MD045Config) -> list[Violation]:
        """Check for images without alt text."""
        violations: list[Violation] = []
        # An image inside an HTML comment does not render
        comments = document.html_comment_positions

        for line_num, column, message in chain(
            self._inline_images(document), self._html_block_images(document)
        ):
            if column in comments.get(line_num, set()):
                continue
            violations.append(
                Violation(
                    line=line_num,
                    column=column,
                    rule_id=self.id,
                    rule_name=self.name,
                    message=message,
                    context=document.get_line(line_num),
                )
            )

        return sorted(violations, key=lambda v: (v.line, v.column))

    def _inline_images(self, document: Document) -> Iterator[tuple[int, int, str]]:
        """Yield line, column and message of the images without alt text in inline content."""
        for text in document.inline_texts:
            for token, start, _ in text.rendered_elements:
                if token.type == "image" and not token.content.strip():
                    message = "Image is missing alternate text"
                elif token.type == "html_inline" and self._lacks_alt(token.content):
                    message = "HTML image is missing alt attribute"
                else:
                    continue
                line_num, column = text.position(start)
                yield line_num, column + 1, message

    def _html_block_images(self, document: Document) -> Iterator[tuple[int, int, str]]:
        """Yield line, column and message of the img tags without alt text in HTML blocks."""
        for first_line, source in document.html_block_sources():
            line_num, counted = first_line, 0
            for match in self.HTML_IMG_PATTERN.finditer(source):
                if self._lacks_alt(match.group()):
                    line_num += source.count("\n", counted, match.start())
                    counted = match.start()
                    column = match.start() - source.rfind("\n", 0, match.start())  # 1-indexed
                    yield line_num, column, "HTML image is missing alt attribute"

    def _lacks_alt(self, tag: str) -> bool:
        """Whether an HTML tag is an image that needs alt text and has none."""
        return (
            self.HTML_IMG_PATTERN.match(tag) is not None
            and not self.ARIA_HIDDEN_PATTERN.search(tag)
            and not self.ALT_ATTR_PATTERN.search(tag)
        )
