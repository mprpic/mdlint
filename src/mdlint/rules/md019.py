import re
from dataclasses import dataclass

from mdlint.document import Document
from mdlint.rules.base import Rule, RuleConfig
from mdlint.violation import Violation


@dataclass
class MD019Config(RuleConfig):
    """Configuration for MD019 rule."""


class MD019(Rule[MD019Config]):
    """Multiple spaces after hash on ATX style heading."""

    id = "MD019"
    name = "no-multiple-space-atx"
    summary = "Multiple spaces after hash on ATX style heading"
    config_class = MD019Config
    preserves_rendering = True

    description = (
        "This rule is triggered when more than one space is used to separate "
        "the heading text from the hash characters in an ATX style heading."
    )

    rationale = (
        "Extra space has no purpose and does not affect the rendering of "
        "content. Using a single space keeps the source clean and consistent."
    )

    example_valid = """\
# Heading 1

## Heading 2

### Heading 3

Headings with single space after hash.
"""

    example_invalid = """\
#  Heading 1

##  Heading 2

###  Heading 3

Headings with multiple spaces after hash.
"""

    # Pattern to match ATX heading (after any container prefix and up to three spaces of
    # indentation) with multiple spaces after hash. Only spaces and tabs separate the hashes
    # from the text; other Unicode whitespace such as a no-break space is heading content.
    MULTIPLE_SPACES_PATTERN = re.compile(r"^( *#{1,6})[ \t]{2,}")

    # CommonMark closing sequence, searched for after the opening hashes: hashes preceded by a
    # space or tab and followed only by spaces or tabs. Closed headings, including ones whose
    # only content is the closing sequence, are left to MD021.
    CLOSING_SEQUENCE_PATTERN = re.compile(r"[ \t]#+[ \t]*$")

    def _find_multiple_space_lines(
        self, document: Document
    ) -> list[tuple[int, str, re.Match[str]]]:
        """Return (line_num, container_prefix, match) for headings with multiple spaces."""
        results: list[tuple[int, str, re.Match[str]]] = []

        for token in document.tokens:
            if token.type != "heading_open":
                continue

            # Only check ATX-style headings (markup starts with #)
            if not token.markup.startswith("#"):
                continue

            line = token.map[0] + 1 if token.map else 1
            raw_line = document.get_line(line)

            if raw_line:
                # Skip blockquote markers and list item markers/indentation
                prefix = document.container_prefix(line)
                stripped = raw_line[len(prefix) :]
                match = self.MULTIPLE_SPACES_PATTERN.match(stripped)
                if match and not self.CLOSING_SEQUENCE_PATTERN.search(stripped[match.end(1) :]):
                    results.append((line, prefix, match))

        return results

    def check(self, document: Document, config: MD019Config) -> list[Violation]:
        """Check for multiple spaces after hash in ATX headings."""
        violations: list[Violation] = []

        for line_num, _, _ in self._find_multiple_space_lines(document):
            violations.append(
                Violation(
                    line=line_num,
                    column=1,
                    rule_id=self.id,
                    rule_name=self.name,
                    message="Multiple spaces after hash on ATX style heading",
                    context=document.get_line(line_num),
                )
            )

        return violations

    def fix(self, document: Document, config: MD019Config) -> str | None:
        """Fix multiple spaces after hash by collapsing to a single space."""
        matching_lines = self._find_multiple_space_lines(document)
        if not matching_lines:
            return None

        lines = document.content.split("\n")
        for line_num, prefix, match in matching_lines:
            hashes = match.group(1)
            rest = lines[line_num - 1][len(prefix) + match.end() :]
            lines[line_num - 1] = prefix + hashes + " " + rest

        return "\n".join(lines)
