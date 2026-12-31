from pathlib import Path

import pytest

from mdlint.document import Document
from mdlint.linter import Linter
from mdlint.rules.mdl001 import MDL001, MDL001Config
from mdlint.rules.registry import RULE_REGISTRY
from mdlint.violation import Violation
from tests.conftest import load_fixture

# MDL001 judges directives by other rules' violations, which only the linter sees, so these
# tests lint whole documents and keep the MDL001 reports.


def _mdl001(content: str, linter: Linter | None = None) -> list[tuple[int, str]]:
    result = (linter or Linter()).lint_stdin(content)
    return [(v.line, v.message) for v in result.violations if v.rule_id == "MDL001"]


def _rules_except(*rule_ids: str) -> set[str]:
    return set(RULE_REGISTRY) - set(rule_ids)


class TestMDL001:
    def test_check_reports_nothing_alone(self) -> None:
        """The rule's own check() cannot see other rules' violations."""
        doc = Document(Path("invalid.md"), load_fixture("mdl001", "invalid.md"))

        assert MDL001().check(doc, MDL001Config()) == []

    def test_valid_document(self) -> None:
        assert _mdl001(load_fixture("mdl001", "valid.md")) == []

    def test_invalid_document(self) -> None:
        assert _mdl001(load_fixture("mdl001", "invalid.md")) == [
            (3, "Unused suppression: MD033"),
            (6, "Unknown rule in suppression directive: no-inline-htm"),
        ]

    def test_partially_used(self) -> None:
        """Only the rules that suppress nothing are reported, so a directive can be narrowed."""
        assert _mdl001(load_fixture("mdl001", "partially_used.md")) == [
            (3, "Unused suppression: MD013"),
            (6, "Unused suppression: MD034"),
        ]

    def test_ranges(self) -> None:
        """A range counts violations up to its enable, including inside a blanket disable."""
        assert _mdl001(load_fixture("mdl001", "ranges.md")) == [
            (9, "Unused suppression: MD033"),
        ]

    def test_directives_in_code_blocks_ignored(self) -> None:
        assert _mdl001(load_fixture("mdl001", "code_block.md")) == []

    def test_unknown_names(self) -> None:
        """Unknown names are reported alone, next to known names, and in enable directives."""
        assert _mdl001(load_fixture("mdl001", "unknown_names.md")) == [
            (3, "Unknown rule in suppression directive: MD31"),
            (6, "Unknown rule in suppression directive: no-inline-htm"),
            (9, "Unknown rule in suppression directive: lnie-length"),
        ]

    def test_blanket_directives_not_judged(self) -> None:
        assert _mdl001(load_fixture("mdl001", "blanket.md")) == []

    def test_rule_not_checked_not_judged(self) -> None:
        """A rule that did not run reported nothing, so its directive cannot be judged."""
        content = load_fixture("mdl001", "partially_used.md")
        linter = Linter(enabled_rules=_rules_except("MD013"))

        assert _mdl001(content, linter) == [(6, "Unused suppression: MD034")]

    def test_disabled(self) -> None:
        linter = Linter(enabled_rules=_rules_except("MDL001"))

        assert _mdl001(load_fixture("mdl001", "invalid.md"), linter) == []

    def test_report_can_be_suppressed(self) -> None:
        content = (
            "# Title\n\n"
            "<!-- mdlint: disable-next-line MDL001 -->\n"
            "<!-- mdlint: disable-next-line MD033 -->\n"
            "Plain text.\n"
        )

        assert _mdl001(content) == []

    def test_directive_naming_mdl001_not_judged(self) -> None:
        assert _mdl001("# Title\n\n<!-- mdlint: disable MDL001 -->\n\nText.\n") == []

    def test_duplicate_names_reported_once(self) -> None:
        content = "# Title\n\n<!-- mdlint: disable-next-line MD033 no-inline-html -->\nText.\n"

        assert _mdl001(content) == [(3, "Unused suppression: MD033")]

    def test_duplicate_unknown_names_reported_once(self) -> None:
        content = "# Title\n\n<!-- mdlint: disable-next-line foo foo -->\nText.\n"

        assert _mdl001(content) == [(3, "Unknown rule in suppression directive: foo")]

    def test_directive_standing_in_for_blank_line(self) -> None:
        """A directive line counts as blank, so it can satisfy the rule it names by itself.

        Deleting such a directive brings the violation back, so it is not reported; the last
        one has a real blank line above it and is.
        """
        assert _mdl001(load_fixture("mdl001", "directive_as_blank_line.md")) == [
            (20, "Unused suppression: MD022"),
        ]

    def test_each_directive_judged_alone(self) -> None:
        """Without the first directive, the list needs a blank line above it.

        Without the second as well, "1." continues the paragraph and there is no list, so
        deleting both would hide that the first is needed.
        """
        content = (
            "Text\n"
            "<!-- mdlint: disable-next-line MD032 -->\n"
            "1. <!-- mdlint: disable-next-line MD032 -->\n"
        )

        assert _mdl001(content) == [(3, "Unused suppression: MD032")]

    def test_parsed_once_per_directive(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """All rules that a directive names are checked on one parse of the document without it."""
        parsed: list[str] = []
        init = Document.__init__

        def counting_init(self: Document, path: Path, content: str) -> None:
            parsed.append(content)
            init(self, path, content)

        monkeypatch.setattr(Document, "__init__", counting_init)
        content = "# Title\n\n<!-- mdlint: disable-next-line MD013 MD033 MD034 -->\nText.\n"

        assert _mdl001(content) == [(3, "Unused suppression: MD013, MD033, MD034")]
        assert parsed == [content, "# Title\n\nText."]

    def test_column_and_context(self) -> None:
        result = Linter().lint_stdin("# Title\n\n  <!-- mdlint: disable MD31 -->\n\nText.\n")
        violation = next(v for v in result.violations if v.rule_id == "MDL001")

        assert violation == Violation(
            line=3,
            column=3,
            rule_id="MDL001",
            rule_name="unused-suppression",
            message="Unknown rule in suppression directive: MD31",
            context="  <!-- mdlint: disable MD31 -->",
        )

    def test_directives_in_containers(self) -> None:
        """Columns point at the directive, after any blockquote and list markers.

        The last two directives separate a fence from the list item above, so they are needed.
        """
        result = Linter().lint_stdin(load_fixture("mdl001", "containers.md"))

        assert [(v.line, v.column, v.message) for v in result.violations] == [
            (5, 3, "Unused suppression: MD033"),
            (7, 3, "Unknown rule in suppression directive: MD999"),
            (11, 4, "Unused suppression: MD029"),
            (15, 4, "Unused suppression: MD033"),
            (18, 5, "Unused suppression: MD034"),
        ]

    def test_judged_after_fixing(self) -> None:
        """With --fix, directives are judged against the fixed document."""
        # The MD012 fix removes two blank lines, moving the directive from line 5 to line 3.
        content = "# Title\n\n\n\n<!-- mdlint: disable-next-line MD033 -->\nText.\n"
        assert _mdl001(content) == [(5, "Unused suppression: MD033")]

        result, fixed = Linter().fix_stdin(content)

        assert fixed == "# Title\n\n<!-- mdlint: disable-next-line MD033 -->\nText.\n"
        assert [(v.line, v.rule_id) for v in result.violations] == [(3, "MDL001")]
