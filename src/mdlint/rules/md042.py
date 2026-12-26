from dataclasses import dataclass

from mdlint.document import Document
from mdlint.rules.base import Rule, RuleConfig
from mdlint.violation import Violation


@dataclass
class MD042Config(RuleConfig):
    """Configuration for MD042 rule."""


class MD042(Rule[MD042Config]):
    """No empty links."""

    id = "MD042"
    name = "no-empty-links"
    summary = "No empty links"
    config_class = MD042Config

    description = (
        "This rule is triggered when an empty link is encountered. Empty links "
        "have no destination or contain only an empty fragment (#). This applies "
        "to inline links, as well as full, collapsed, and shortcut reference "
        "links whose definition points to an empty destination. Links must have "
        "a valid destination to function properly."
    )

    rationale = (
        "Empty links do not lead anywhere and therefore don't function as links. "
        "They may indicate incomplete content or a placeholder that was never "
        "filled in."
    )

    example_valid = """\
# Valid Links

This is a [proper link](https://example.com/).

This is a [fragment link](#section).

Here is a [reference link][ref].

[ref]: https://example.com/reference
"""

    example_invalid = """\
# Empty Links

This is an [empty link]().

This is an [empty fragment](#).

Here is [another empty]( ).
"""

    def check(self, document: Document, config: MD042Config) -> list[Violation]:
        """Check for empty links."""
        violations: list[Violation] = []

        for text in document.inline_texts:
            for token, start, _ in text.rendered_elements:
                if token.type == "link_open" and token.attrs.get("href") in ("", "#"):
                    line_num, column = text.position(start)
                    violations.append(
                        Violation(
                            line=line_num,
                            column=column + 1,
                            rule_id=self.id,
                            rule_name=self.name,
                            message="Empty link destination",
                            context=document.get_line(line_num),
                        )
                    )

        return violations
