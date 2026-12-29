import re
from dataclasses import dataclass

from mdlint.document import Document
from mdlint.rules.base import Rule, RuleConfig
from mdlint.rules.md020 import MD020
from mdlint.violation import Violation


@dataclass
class MD018Config(RuleConfig):
    """Configuration for MD018 rule."""


class MD018(Rule[MD018Config]):
    """No space after hash on atx style heading."""

    id = "MD018"
    name = "no-missing-space-atx"
    summary = "No space after hash on atx style heading"
    config_class = MD018Config

    description = (
        "This rule checks that ATX-style headings have a space between the "
        "hash characters (`#`) and the heading text. For example, `# Heading` "
        "is correct, but `#Heading` is not. Closed headings such as `#Heading#` "
        "are checked by MD020 instead."
    )

    rationale = (
        "Missing a space after the hash characters in an ATX-style heading "
        "can cause the heading to be improperly rendered. Some Markdown parsers "
        "require a space after the hash to recognize the line as a heading."
    )

    example_valid = """\
# Heading 1

## Heading 2

### Heading 3
"""

    example_invalid = """\
#Heading 1

##Heading 2

###Heading 3
"""

    # Pattern to match lines starting with hash(es) followed by heading text, without the space or
    # tab that CommonMark requires between them (Unicode spaces do not make a heading). The first
    # lookahead skips the keycap emoji: a hash, an optional variation selector and an enclosing
    # keycap. The second skips lines that have only whitespace after the hashes.
    ATX_MISSING_SPACE_PATTERN = re.compile(r"^(?!#\uFE0F?\u20E3)(#+)(?!\s*$)[^# \t]")

    def _match_missing_space(self, line: str) -> re.Match[str] | None:
        """Match a line missing space after hash, unless MD020 reports it as a closed heading."""
        match = self.ATX_MISSING_SPACE_PATTERN.match(line)
        # Use MD020's own pattern so that each line it does not recognize (e.g. one ending in an
        # escaped hash) is still reported here.
        if match and not MD020.CLOSED_ATX_PATTERN.match(line):
            return match
        return None

    def _find_missing_space_paragraphs(self, document: Document) -> list[tuple[int, int]]:
        """Return (start, end) lines of paragraphs whose first line is missing space after hash.

        Without the space, the line is not a heading but starts a paragraph. In other blocks, such
        as tables and Setext headings, a hash is text. The lines are 0-indexed, the end exclusive.
        """
        return [
            (token.map[0], token.map[1])
            for token in document.tokens
            if token.type == "paragraph_open"
            and token.map
            and self._match_missing_space(document.lines[token.map[0]])
        ]

    def check(self, document: Document, config: MD018Config) -> list[Violation]:
        """Check for missing space after hash in atx headings."""
        violations: list[Violation] = []

        for start, _ in self._find_missing_space_paragraphs(document):
            violations.append(
                Violation(
                    line=start + 1,
                    column=1,
                    rule_id=self.id,
                    rule_name=self.name,
                    message="No space after hash on atx style heading",
                    context=document.lines[start],
                )
            )

        return violations

    def fix(self, document: Document, config: MD018Config) -> str | None:
        """Fix missing space after hash in atx headings by inserting a space."""
        paragraphs = self._find_missing_space_paragraphs(document)
        if not paragraphs:
            return None

        lines = document.content.split("\n")
        for start, end in paragraphs:
            # The lines right below a reported line are part of its paragraph and not reported.
            # Once it is a heading, the next one starts a paragraph and needs the same fix.
            for index in range(start, end):
                match = self._match_missing_space(lines[index])
                if not match:
                    break
                hashes = match.group(1)
                lines[index] = hashes + " " + lines[index][match.end(1) :]
                # More than six hashes never make a heading, so the paragraph goes on.
                if len(hashes) > 6:
                    break

        return "\n".join(lines)
