import re
from dataclasses import dataclass, field

from mdlint.document import Document
from mdlint.rules.base import Rule, RuleConfig
from mdlint.violation import Violation


@dataclass
class MD059Config(RuleConfig):
    """Configuration for MD059 rule."""

    prohibited_texts: list[str] = field(
        default_factory=lambda: ["click here", "here", "link", "more"],
        metadata={
            "description": "List of prohibited link text values.",
        },
    )


class MD059(Rule[MD059Config]):
    """Link text should be descriptive."""

    id = "MD059"
    name = "descriptive-link-text"
    summary = "Link text should be descriptive"
    config_class = MD059Config

    description = (
        'This rule is triggered when a link has generic text like "click here" '
        'or "link". Link text should be descriptive and communicate the purpose '
        'of the link (e.g., "Download document" or "Installation Guide"). '
        "This rule checks Markdown links only; images and HTML links are ignored."
    )

    rationale = (
        "Descriptive link text is especially important for screen readers which "
        "sometimes present links without context. Generic text like 'click here' "
        "or 'more' does not communicate what the link leads to."
    )

    example_valid = """\
# Descriptive Links

Download the [document](https://example.com/document.pdf).

See the [Installation Guide](./install.md) for details.
"""

    example_invalid = """\
# Non-Descriptive Links

For more information, [click here](https://example.com/).

See the documentation [here](https://docs.example.com/).

Visit this [link](https://example.com/page) for details.

Read [more](https://example.com/article).
"""

    def check(self, document: Document, config: MD059Config) -> list[Violation]:
        """Check for non-descriptive link text."""
        violations: list[Violation] = []

        # Normalize prohibited texts for comparison
        prohibited_set = {self._normalize(text) for text in config.prohibited_texts}

        if not prohibited_set:
            return violations

        for link in document.links:
            # Inline code, HTML and images are not plain text to judge
            if any(markup in link.text for markup in ("`", "<", "![")):
                continue

            if self._normalize(link.text) in prohibited_set:
                line_num, column = link.opening
                link_text = " ".join(link.text.split())
                violations.append(
                    Violation(
                        line=line_num,
                        column=column + 1,
                        rule_id=self.id,
                        rule_name=self.name,
                        message=f"Non-descriptive link text: '{link_text}'",
                        context=document.get_line(line_num),
                    )
                )

        return violations

    @staticmethod
    def _normalize(text: str) -> str:
        """Normalize text by removing punctuation and extra whitespace.

        Args:
            text: Text to normalize.

        Returns:
            Normalized lowercase text.
        """
        # Replace non-word characters and underscores with spaces
        normalized = re.sub(r"[\W_]+", " ", text)
        # Collapse multiple spaces and strip
        normalized = re.sub(r"\s+", " ", normalized).strip()
        return normalized.lower()
