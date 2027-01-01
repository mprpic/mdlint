import re
from dataclasses import dataclass, field

from mdlint.document import Document
from mdlint.rules.base import Rule, RuleConfig
from mdlint.violation import Violation


@dataclass
class ForbiddenPattern:
    """One entry of the `patterns` option."""

    pattern: str = field(metadata={"regex": True})
    hint: str = ""
    ignore_case: bool = False


@dataclass
class MDL003Config(RuleConfig):
    """Configuration for MDL003 rule."""

    needs_one_of = ("patterns",)

    patterns: list[ForbiddenPattern] = field(
        default_factory=list,
        metadata={
            "description": (
                "List of tables, one for each forbidden text. `pattern` is a Python regular "
                "expression that is searched for in each line. `hint` tells the author what to do "
                "instead. It is shown below the violation. `ignore_case = true` makes the pattern "
                "match upper and lower case alike."
            ),
        },
    )
    code_blocks: bool = field(
        default=False,
        metadata={"description": "Whether to check inside code blocks and inline code."},
    )
    front_matter: bool = field(
        default=False,
        metadata={"description": "Whether to check inside front matter."},
    )
    html_comments: bool = field(
        default=False,
        metadata={"description": "Whether to check inside HTML comments."},
    )


class MDL003(Rule[MDL003Config]):
    """Forbidden text should not appear."""

    id = "MDL003"
    name = "forbidden-text"
    summary = "Forbidden text should not appear"
    config_class = MDL003Config

    description = (
        "This rule reports every match of the regular expressions listed in the `patterns` "
        "option. It reports nothing until patterns are configured. For example:\n\n"
        "```toml\n"
        "[rules.MDL003]\n"
        "patterns = [\n"
        "  { pattern = '\\bTODO\\b', hint = \"resolve TODOs before publishing\" },\n"
        "  { pattern = 'https?://wiki\\.internal\\b', hint = \"do not link to the internal "
        'wiki" },\n'
        '  { pattern = "acme cloud", hint = "the product is now called Acme Platform", '
        "ignore_case = true },\n"
        "]\n"
        "```\n\n"
        "Write patterns in single quotes, so that TOML keeps their backslashes.\n\n"
        "Each line is searched on its own, as it is written in the file, so a pattern can match "
        "Markdown syntax and link destinations but not text that wraps onto the next line. "
        "Matches that start in a code block, inline code, front matter or an HTML comment are "
        "skipped unless the `code_blocks`, `front_matter` or `html_comments` option is enabled. "
        "Matches of no characters are ignored.\n\n"
        "It is an error to turn on this rule by name without `patterns`: in a section of its "
        "options, in `select`, or with `--select` or `--extend-select`."
    )

    rationale = (
        "Some text must not be published: a placeholder, the address of an internal host, the "
        "old name of a product, or a notice that a publishing step adds by itself. It is easy "
        "to miss in review, and a rule with a hint can also tell the author what to write "
        "instead."
    )

    example_valid = """\
# Setup

Install Acme Platform, then read the [guide](https://docs.example.com/guide).

Search the code for `TODO` to find open tasks.
"""

    example_invalid = """\
# Setup

Install Acme Cloud, then read the [guide](https://wiki.internal/guide).

TODO: describe the settings.
"""

    def check(self, document: Document, config: MDL003Config) -> list[Violation]:
        """Report each match of a forbidden pattern."""
        if not config.patterns:
            return []

        patterns = [
            (
                re.compile(entry.pattern, re.IGNORECASE if entry.ignore_case else 0),
                f"Text matches the forbidden pattern '{entry.pattern}'",
                entry.hint or None,
            )
            for entry in config.patterns
        ]
        skipped_lines: set[int] = set()
        skipped_columns: list[dict[int, set[int]]] = []
        if not config.code_blocks:
            skipped_lines |= document.code_block_lines
            skipped_columns.append(document.code_span_positions)
        if not config.front_matter:
            skipped_lines |= document.front_matter_lines
        if not config.html_comments:
            skipped_columns.append(document.html_comment_positions)

        violations: list[Violation] = []
        for line_num, line in enumerate(document.lines, start=1):
            if line_num in skipped_lines:
                continue
            skipped = set().union(*(columns.get(line_num, ()) for columns in skipped_columns))
            for regex, message, hint in patterns:
                violations.extend(
                    Violation(
                        line=line_num,
                        column=column,
                        rule_id=self.id,
                        rule_name=self.name,
                        message=message,
                        context=line,
                        hint=hint,
                    )
                    for column in self._match_columns(regex, line, skipped)
                )
        return violations

    @staticmethod
    def _match_columns(regex: re.Pattern[str], line: str, skipped: set[int]) -> list[int]:
        """The 1-indexed columns of a pattern's matches that do not start in skipped text.

        `finditer()` would not do: a match that starts in skipped text can run past its end and
        hide one that starts after it, so the search resumes at the next character instead.
        """
        columns: list[int] = []
        pos = 0
        while pos < len(line) and (match := regex.search(line, pos)):
            start, end = match.span()
            if start == end or start + 1 in skipped:
                pos = start + 1
            else:
                columns.append(start + 1)
                pos = end
        return columns
