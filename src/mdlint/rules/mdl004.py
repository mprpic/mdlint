import re
from dataclasses import dataclass, field
from pathlib import Path

from mdlint.document import Document
from mdlint.rules.base import Rule, RuleConfig
from mdlint.violation import Violation


@dataclass
class MDL004Config(RuleConfig):
    """Configuration for MDL004 rule."""

    needs_one_of = ("pattern",)

    pattern: str = field(
        default="",
        metadata={
            "regex": True,
            "description": (
                "Python regular expression that the whole file name, including its extension, "
                "must match. If empty, nothing is checked."
            ),
        },
    )
    hint: str = field(
        default="",
        metadata={
            "description": "Says how to name the file. It is shown below the violation.",
        },
    )


class MDL004(Rule[MDL004Config]):
    """File names should match the configured pattern."""

    id = "MDL004"
    name = "file-name"
    summary = "File names should match the configured pattern"
    config_class = MDL004Config
    needs_path = True

    description = (
        "This rule reports files whose name does not match the regular expression in the "
        "`pattern` option. It reports nothing until a pattern is configured. Naming conventions "
        "usually differ between directories, so set the pattern in an "
        "[override](../configuration.md#settings-for-some-files-only). For example, for a "
        "directory of decision records:\n\n"
        "```toml\n"
        "[[overrides]]\n"
        'files = ["docs/adr"]\n'
        "rules.MDL004.pattern = 'README\\.md|\\d{4}-[a-z0-9-]+\\.md'\n"
        'rules.MDL004.hint = "decision records are named NNNN-short-title.md"\n'
        "```\n\n"
        "Write the pattern in single quotes, so that TOML keeps its backslashes.\n\n"
        "Only the name is checked, not the directories in the file's path. The pattern must "
        "match the whole name, so it needs no `^` and `$`, and it also has to allow names such as "
        "`README.md`, as above. Upper and lower case are distinct; start the pattern with `(?i)` "
        "to ignore case.\n\n"
        "The violation is reported at the start of the file. To suppress it, put "
        "`<!-- mdlint: disable MDL004 -->` on the first line, or allow the name in the pattern if "
        "the file starts with front matter. Input read from stdin has no file name, so it is not "
        "checked.\n\n"
        "It is an error to turn on this rule by name without a `pattern`: in a section of its "
        "options, in `select`, or with `--select` or `--extend-select`."
    )

    rationale = (
        "Documentation sets often name their files by a convention, such as a number and a short "
        "title, or lowercase words separated by hyphens. A file that breaks the convention sorts "
        "in the wrong place and is missed by indexes and tools that look for the pattern."
    )

    example_valid = """\
<!-- File: 0042-use-postgresql.md -->

# Use PostgreSQL
"""

    example_invalid = """\
<!-- File: 42_Use PostgreSQL.md -->

# Use PostgreSQL
"""

    def check(self, document: Document, config: MDL004Config) -> list[Violation]:
        """Check the name of the document's file against the configured pattern."""
        if not config.pattern or document.path == Path("<stdin>"):
            return []

        name = document.path.name
        if re.fullmatch(config.pattern, name):
            return []

        return [
            Violation(
                line=1,
                column=1,
                rule_id=self.id,
                rule_name=self.name,
                message=f"File name '{name}' does not match the pattern '{config.pattern}'",
                context=document.get_line(1),
                hint=config.hint or None,
            )
        ]
