from dataclasses import dataclass

from mdlint.document import Document
from mdlint.rules.base import Rule, RuleConfig
from mdlint.violation import Violation


@dataclass
class MDL001Config(RuleConfig):
    """Configuration for MDL001 rule."""


class MDL001(Rule[MDL001Config]):
    """Suppression directives should suppress something."""

    id = "MDL001"
    name = "unused-suppression"
    summary = "Suppression directives should suppress something"
    config_class = MDL001Config

    description = (
        "This rule is triggered by an inline `disable` or `disable-next-line` directive that "
        "names a rule with no violation in the lines the directive covers, and by a directive "
        "that names a rule mdlint does not know. A directive naming several rules is reported "
        "with only the rules that suppress nothing, so it can be narrowed rather than "
        "removed.\n\n"
        "A rule that the current run does not check (deselected with `select` or `ignore`, in "
        "the configuration or on the command line) reports nothing, so its directives cannot "
        "be judged and are left alone. So are directives that name no rule, which also cover "
        "the rules that did not run, and directives inside code blocks.\n\n"
        "Only rule names are checked: a comment that is not a valid directive, such as "
        "`<!-- mdlint: disable-line MD013 -->`, is an ordinary HTML comment and is not "
        "reported."
    )

    rationale = (
        "A directive is added for one violation, then outlives it: the long line is shortened "
        "or the HTML is removed, and the directive keeps disabling the rule. Nothing points "
        "this out, so the rule stays off where it should apply again. A rule name with a typo "
        "is worse: the directive disables nothing but looks like it works."
    )

    example_valid = """\
# Shortcuts

<!-- mdlint: disable-next-line MD033 -->
Press <kbd>Ctrl</kbd>+<kbd>C</kbd> to copy.
"""

    example_invalid = """\
# Shortcuts

<!-- mdlint: disable-next-line MD033 -->
Press Ctrl+C to copy.

<!-- mdlint: disable-next-line no-inline-htm -->
Press <kbd>Ctrl</kbd>+<kbd>V</kbd> to paste.
"""

    def check(self, document: Document, config: MDL001Config) -> list[Violation]:
        """Report nothing here: whether a directive is used depends on other rules' violations.

        The linter runs the check itself, with `find_unused_directives()` from
        `mdlint.suppression`, once every rule has reported.
        """
        return []
