import re
from dataclasses import dataclass, field

from mdlint.document import Document
from mdlint.rules.base import Rule, RuleConfig
from mdlint.violation import Violation

_WORD = re.compile(r"\S+")


@dataclass
class MDL006Config(RuleConfig):
    """Configuration for MDL006 rule."""

    needs_one_of = ("max_lines", "max_words")

    max_lines: int = field(
        default=0,
        metadata={"description": "Maximum number of lines. Set to 0 for no limit."},
    )
    max_words: int = field(
        default=0,
        metadata={"description": "Maximum number of words. Set to 0 for no limit."},
    )
    include_front_matter: bool = field(
        default=False,
        metadata={"description": "Whether to count the lines and words of front matter."},
    )
    include_code_blocks: bool = field(
        default=True,
        metadata={
            "description": (
                "Whether to count the words in code blocks. Their lines always count for "
                "`max_lines`."
            ),
        },
    )


class MDL006(Rule[MDL006Config]):
    """Documents should not exceed the configured length."""

    id = "MDL006"
    name = "max-length"
    summary = "Documents should not exceed the configured length"
    config_class = MDL006Config

    description = (
        "This rule reports documents with more lines than `max_lines` or more words than "
        "`max_words`. It reports nothing until one of them is set. Limits usually apply to some "
        "files only, so set them in an "
        "[override](../configuration.md#settings-for-some-files-only). For example:\n\n"
        "```toml\n"
        "[[overrides]]\n"
        'files = ["docs/adr"]\n'
        "rules.max-length.max_lines = 60\n\n"
        "[[overrides]]\n"
        'files = ["AGENTS.md"]\n'
        "rules.max-length.max_words = 2500\n"
        "```\n\n"
        "Blank lines count as lines. A word is any text between whitespace in the file as it is "
        "written, so list markers, HTML comments and link destinations count too. Front matter "
        "does not count unless `include_front_matter` is enabled. To leave out the words in code "
        "blocks, turn off `include_code_blocks`.\n\n"
        "The violation is reported where the document exceeds the limit: at the first line or "
        "word that is too much. To exempt a single file, put "
        "`<!-- mdlint: disable max-length -->` at its top, below any front matter. If the front "
        "matter alone exceeds the limit, ignore the rule for the file in an override instead.\n\n"
        "It is an error to turn on this rule by name without a limit: in a section of its "
        "options, in `select`, or with `--select` or `--extend-select`.\n\n"
        "The examples below use `max_lines = 6`."
    )

    rationale = (
        "Some documents have a size budget. Decision records are meant to be short, and context "
        "files for coding agents, such as `AGENTS.md`, are read into every session, so a long one "
        "adds cost to every run and dilutes its instructions. Such files grow a few lines at a "
        "time, which is easy to miss in review."
    )

    example_valid = """\
# Use PostgreSQL

We need a database that supports transactions.

We will use PostgreSQL.
"""

    example_invalid = """\
# Use PostgreSQL

We need a database that supports transactions.

We will use PostgreSQL.

The team compared it with five other databases.
"""

    def check(self, document: Document, config: MDL006Config) -> list[Violation]:
        """Compare the document's number of lines and words with the configured limits."""
        violations: list[Violation] = []

        skipped = frozenset() if config.include_front_matter else document.front_matter_lines
        lines = [n for n in range(1, len(document.lines) + 1) if n not in skipped]
        if 0 < config.max_lines < len(lines):
            message = f"Expected max {config.max_lines} lines, found {len(lines)}"
            violations.append(self._violation(document, lines[config.max_lines], 1, message))

        if config.max_words > 0:
            words = [
                (n, match.start() + 1)
                for n in lines
                if config.include_code_blocks or n not in document.code_block_lines
                for match in _WORD.finditer(document.lines[n - 1])
            ]
            if len(words) > config.max_words:
                message = f"Expected max {config.max_words} words, found {len(words)}"
                violations.append(self._violation(document, *words[config.max_words], message))

        return violations

    def _violation(self, document: Document, line: int, column: int, message: str) -> Violation:
        return Violation(
            line=line,
            column=column,
            rule_id=self.id,
            rule_name=self.name,
            message=message,
            context=document.get_line(line),
        )
