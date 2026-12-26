from dataclasses import dataclass, field

from mdlint.document import Document
from mdlint.rules.base import Rule, RuleConfig
from mdlint.violation import Violation


@dataclass
class MD012Config(RuleConfig):
    """Configuration for MD012 rule."""

    maximum: int = field(
        default=1,
        metadata={
            "description": (
                "Maximum number of consecutive blank lines allowed. Default is 1, "
                "meaning only single blank lines are permitted."
            ),
        },
    )


class MD012(Rule[MD012Config]):
    """No multiple consecutive blank lines."""

    id = "MD012"
    name = "no-multiple-blanks"
    summary = "No multiple consecutive blank lines"
    config_class = MD012Config
    preserves_rendering = True

    description = (
        "This rule detects multiple consecutive blank lines in markdown "
        "documents. It triggers when the number of consecutive blank lines "
        "exceeds the configured maximum (default: 1). Multiple consecutive "
        "blank lines inside code blocks and front matter are excluded and "
        "will not trigger this rule.\n\n"
        "The end of the file counts as one more blank line. By default, a file "
        "that ends with an empty line therefore triggers this rule. With "
        "`maximum` set to 2, a file may end with one empty line.\n\n"
        "This rule also checks blank lines around headings. If MD022's "
        "`lines_above` or `lines_below` is higher than 1, this rule reports "
        "the blank lines that MD022 requires. To allow them, set `maximum` "
        "to at least that value."
    )

    rationale = (
        "Except in a code block, blank lines serve no purpose and do not "
        "affect the rendering of content. Multiple consecutive blank lines "
        "create unnecessary whitespace in source files and can indicate "
        "formatting inconsistencies."
    )

    example_valid = """\
# Heading

Some text here.

Some more text here.
"""

    example_invalid = """\
# Heading

Some text here.


Some more text here.
"""

    def _extra_blank_lines(self, document: Document, maximum: int) -> dict[int, str]:
        """Messages for the blank lines above the maximum, by line number."""
        excluded_lines = document.code_block_lines | document.front_matter_lines

        # The final line break counts as a blank line, so fewer are allowed in front of it
        maximum_at_end = max(maximum - 1, 0)
        text = document.content.rstrip()
        last_text_line = text.count("\n") + 1 if text else 0
        ends_with_newline = document.content.endswith("\n")

        extra: dict[int, str] = {}
        blank_count = 0
        for line_num, line in enumerate(document.lines, start=1):
            if line_num in excluded_lines or line.strip():
                blank_count = 0
                continue

            blank_count += 1

            if ends_with_newline and line_num > last_text_line:
                if blank_count > maximum_at_end:
                    extra[line_num] = (
                        f"Expected at most {maximum_at_end} blank lines at the end of "
                        f"the file, found {blank_count}"
                    )
            elif blank_count > maximum:
                extra[line_num] = (
                    f"Expected at most {maximum} consecutive blank lines, found {blank_count}"
                )

        return extra

    def check(self, document: Document, config: MD012Config) -> list[Violation]:
        """Check for multiple consecutive blank lines."""
        return [
            Violation(
                line=line_num,
                column=1,
                rule_id=self.id,
                rule_name=self.name,
                message=message,
                context=None,
            )
            for line_num, message in self._extra_blank_lines(document, config.maximum).items()
        ]

    def fix(self, document: Document, config: MD012Config) -> str | None:
        """Fix multiple consecutive blank lines by collapsing them to the maximum allowed."""
        extra = self._extra_blank_lines(document, config.maximum)
        if not extra:
            return None

        lines = document.content.split("\n")
        return "\n".join(line for i, line in enumerate(lines, start=1) if i not in extra)
