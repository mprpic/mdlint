import re
from dataclasses import dataclass

from mdlint.document import Document
from mdlint.rules.base import Rule, RuleConfig
from mdlint.violation import Violation


@dataclass
class MD020Config(RuleConfig):
    """Configuration for MD020 rule."""


class MD020(Rule[MD020Config]):
    """No space inside hashes on closed ATX style heading."""

    id = "MD020"
    name = "no-missing-space-closed-atx"
    summary = "No space inside hashes on closed ATX style heading"
    config_class = MD020Config

    description = (
        "This rule is triggered when spaces are missing inside the hash "
        "characters in a closed ATX style heading. Both sides of the heading "
        "text must have a space separating it from the hash characters. "
        "`--fix` leaves hashes that a heading shows as part of its text. If they belong "
        "to the text, escape the last one, for example `## C\\#`. If they should close "
        "the heading, add a space before them."
    )

    rationale = (
        "Violations of this rule can lead to improperly rendered content. "
        "Some Markdown parsers require spaces around heading text in closed "
        "ATX style headings for proper rendering."
    )

    example_valid = """\
# Heading 1 #

## Heading 2 ##

### Heading 3 ###

Proper spacing around heading text in closed ATX style.
"""

    example_invalid = """\
#Heading 1#

##Heading 2##

###Heading 3###

Missing spaces inside hashes on closed ATX style headings.
"""

    # Pattern to match closed ATX headings with potential missing spaces
    # Matches lines starting with hashes, content, and ending with hashes. Like markdownlint, it
    # also matches lines with more than six opening hashes, which are not headings either.
    # CommonMark puts no limit on the length of the closing sequence. Only spaces and tabs separate
    # the hashes from the content; Unicode spaces are part of it. The lookahead skips the keycap
    # emoji: a hash, an optional variation selector and an enclosing keycap.
    CLOSED_ATX_PATTERN = re.compile(
        r"^(?!#\uFE0F?\u20E3)(#+)([ \t]*)([^# \t]|[^# \t].*?[^# \t\\]|[^# \t\\])([ \t]*)(#+)\s*$"
    )

    def _find_missing_space_lines(self, document: Document) -> list[tuple[int, str, re.Match[str]]]:
        """Return list of (line_num, raw_line, match) for lines missing spaces.

        A line missing the first space is part of a paragraph, and one missing only the last is an
        ATX heading. In other blocks, such as tables and Setext headings, the hashes are text.
        """
        results: list[tuple[int, str, re.Match[str]]] = []
        for token in document.tokens:
            is_atx = token.type == "heading_open" and token.markup.startswith("#")
            if not token.map or not (is_atx or token.type == "paragraph_open"):
                continue

            for index in range(*token.map):
                line = document.lines[index]
                match = self.CLOSED_ATX_PATTERN.match(line)
                if match and not (match.group(2) and match.group(4)):
                    results.append((index + 1, line, match))

        return results

    def check(self, document: Document, config: MD020Config) -> list[Violation]:
        """Check for missing spaces in closed ATX style headings."""
        violations: list[Violation] = []

        for line_num, line, match in self._find_missing_space_lines(document):
            missing_left = not match.group(2)
            missing_right = not match.group(4)

            if missing_left and missing_right:
                message = "No space inside hashes on closed ATX heading"
            elif missing_left:
                message = "No space after opening hashes on closed ATX heading"
            else:
                message = "No space before closing hashes on closed ATX heading"

            violations.append(
                Violation(
                    line=line_num,
                    column=1,
                    rule_id=self.id,
                    rule_name=self.name,
                    message=message,
                    context=line,
                )
            )

        return violations

    def fix(self, document: Document, config: MD020Config) -> str | None:
        """Fix missing spaces in closed ATX style headings by inserting spaces.

        Hashes right after the text are part of it (`## C#`), and a space would hide them. So a line
        that already has its first space is left as is. A line without it is not a heading yet. Its
        last hashes get a space only if there are as many as at the start: `##C#` becomes `## C#`.
        """
        lines = document.content.split("\n")
        changed = False
        for line_num, _, match in self._find_missing_space_lines(document):
            opening_hashes, left_space, content, right_space, closing_hashes = match.groups()
            if left_space:
                continue
            if not right_space and len(opening_hashes) == len(closing_hashes):
                right_space = " "

            lines[line_num - 1] = f"{opening_hashes} {content}{right_space}{closing_hashes}"
            changed = True

        return "\n".join(lines) if changed else None
