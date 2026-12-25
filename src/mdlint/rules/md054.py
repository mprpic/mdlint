from dataclasses import dataclass, field

from mdlint.document import Document, InlineElement, InlineText
from mdlint.rules.base import Rule, RuleConfig
from mdlint.violation import Violation


@dataclass
class MD054Config(RuleConfig):
    """Configuration for MD054 rule."""

    autolink: bool = field(
        default=True,
        metadata={
            "description": "Allow autolinks (e.g., `<https://example.com>`).",
        },
    )
    inline: bool = field(
        default=True,
        metadata={
            "description": "Allow inline links and images.",
        },
    )
    full: bool = field(
        default=True,
        metadata={
            "description": "Allow full reference links and images (e.g., `[text][ref]`).",
        },
    )
    collapsed: bool = field(
        default=True,
        metadata={
            "description": "Allow collapsed reference links and images (e.g., `[ref][]`).",
        },
    )
    shortcut: bool = field(
        default=True,
        metadata={
            "description": "Allow shortcut reference links and images (e.g., `[ref]`).",
        },
    )
    url_inline: bool = field(
        default=True,
        metadata={
            "description": "Allow URLs as inline links (e.g., `[https://...](https://...)`).",
        },
    )


class MD054(Rule[MD054Config]):
    """Link and image style."""

    id = "MD054"
    name = "link-image-style"
    summary = "Link and image style"
    config_class = MD054Config

    description = (
        "This rule checks that links and images in Markdown follow a consistent "
        "style. Links and images can use inline syntax, reference syntax (full, "
        "collapsed, or shortcut), or autolink syntax. The rule can be configured "
        "to allow or disallow specific styles."
    )

    rationale = (
        "Consistent formatting makes it easier to understand a document. "
        "Autolinks are concise but appear as raw URLs. Inline links include "
        "descriptive text but take more space. Reference links are easier to "
        "read in Markdown source but require separate definitions."
    )

    example_valid = """\
# Valid Link Styles

This document uses inline links [like this](https://example.com).

Here is an ![inline image](https://example.com/image.png).

Reference links [like this][ref] are also used.

[ref]: https://example.com
"""

    example_invalid = """\
# Invalid Link Style

<https://example.com>

[inline link](https://example.com)
"""

    def check(self, document: Document, config: MD054Config) -> list[Violation]:
        """Check for link and image style violations."""
        violations: list[Violation] = []

        # If all styles are allowed, nothing to check
        if (
            config.autolink
            and config.inline
            and config.full
            and config.collapsed
            and config.shortcut
            and config.url_inline
        ):
            return violations

        for text in document.inline_texts:
            for element in text.rendered_elements:
                message = self._disallowed(text, element, config)
                if message is None:
                    continue
                line_num, column = text.position(element.start)
                violations.append(
                    Violation(
                        line=line_num,
                        column=column + 1,
                        rule_id=self.id,
                        rule_name=self.name,
                        message=message,
                        context=document.get_line(line_num),
                    )
                )

        return violations

    def _disallowed(
        self, text: InlineText, element: InlineElement, config: MD054Config
    ) -> str | None:
        """Return why an element's style is not allowed, or None if it is or is no link."""
        token, start, end = element
        if token.markup == "autolink":
            return None if config.autolink else "Autolink style not allowed"
        if element.text_end is None:
            return None

        target = text.content[element.text_end + 1 : end]
        if "label" not in token.meta:
            allowed, style = config.inline, "Inline"
            # Suggest an autolink only where the configuration allows one
            if not config.url_inline and config.autolink and token.type == "link_open":
                destination = target[1:-1].strip()
                if text.content[start + 1 : element.text_end] == destination and (
                    self._is_autolinkable(destination)
                ):
                    return "URL inline link can be converted to autolink"
        elif not target:
            allowed, style = config.shortcut, "Shortcut reference"
        elif target == "[]":
            allowed, style = config.collapsed, "Collapsed reference"
        else:
            allowed, style = config.full, "Full reference"

        kind = "image" if token.type == "image" else "link"
        return None if allowed else f"{style} {kind} style not allowed"

    @staticmethod
    def _is_autolinkable(url: str) -> bool:
        """Check if a URL can be converted to an autolink."""
        # Check if it's an absolute URL
        if not url.startswith(("http://", "https://", "ftp://")):
            return False

        # Check for disallowed characters
        if " " in url or "<" in url or ">" in url:
            return False

        return True
