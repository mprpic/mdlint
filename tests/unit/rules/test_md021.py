import time
from pathlib import Path

import pytest

from mdlint.document import Document
from mdlint.rules.md019 import MD019, MD019Config
from mdlint.rules.md021 import MD021, MD021Config
from tests.conftest import load_fixture


class TestMD021:
    @pytest.fixture
    def rule(self) -> MD021:
        return MD021()

    @pytest.fixture
    def config(self) -> MD021Config:
        return MD021Config()

    def test_valid_document(self, rule: MD021, config: MD021Config) -> None:
        """Valid document with single space inside hashes passes."""
        content = load_fixture("md021", "valid.md")
        doc = Document(Path("valid.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_invalid_document(self, rule: MD021, config: MD021Config) -> None:
        """Invalid document with multiple spaces triggers violations."""
        content = load_fixture("md021", "invalid.md")
        doc = Document(Path("invalid.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 3
        assert violations[0].rule_id == "MD021"
        assert violations[0].line == 1
        assert violations[1].line == 3
        assert violations[2].line == 5

    def test_multiple_left_only(self, rule: MD021, config: MD021Config) -> None:
        """Headings with multiple spaces on left side only."""
        content = load_fixture("md021", "multiple_left_only.md")
        doc = Document(Path("multiple_left_only.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 2
        assert violations[0].line == 1
        assert violations[1].line == 3

    def test_multiple_right_only(self, rule: MD021, config: MD021Config) -> None:
        """Headings with multiple spaces on right side only."""
        content = load_fixture("md021", "multiple_right_only.md")
        doc = Document(Path("multiple_right_only.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 2
        assert violations[0].line == 1
        assert violations[1].line == 3

    def test_regular_atx_headings(self, rule: MD021, config: MD021Config) -> None:
        """Regular ATX headings without closing hashes should not trigger."""
        content = load_fixture("md021", "regular_atx.md")
        doc = Document(Path("regular_atx.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_no_headings(self, rule: MD021, config: MD021Config) -> None:
        """Document without headings."""
        content = load_fixture("md021", "no_headings.md")
        doc = Document(Path("no_headings.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_message_both_sides(self, rule: MD021, config: MD021Config) -> None:
        """Both sides multiple produces combined message."""
        content = load_fixture("md021", "invalid.md")
        doc = Document(Path("invalid.md"), content)

        violations = rule.check(doc, config)

        assert violations[0].message == "Multiple spaces inside hashes on closed ATX heading"

    def test_message_left_only(self, rule: MD021, config: MD021Config) -> None:
        """Left side multiple produces left-specific message."""
        content = load_fixture("md021", "multiple_left_only.md")
        doc = Document(Path("multiple_left_only.md"), content)

        violations = rule.check(doc, config)

        assert violations[0].message == "Multiple spaces after opening hashes on closed ATX heading"

    def test_message_right_only(self, rule: MD021, config: MD021Config) -> None:
        """Right side multiple produces right-specific message."""
        content = load_fixture("md021", "multiple_right_only.md")
        doc = Document(Path("multiple_right_only.md"), content)

        violations = rule.check(doc, config)

        assert (
            violations[0].message == "Multiple spaces before closing hashes on closed ATX heading"
        )

    def test_violation_details(self, rule: MD021, config: MD021Config) -> None:
        """Violation includes correct details."""
        content = load_fixture("md021", "invalid.md")
        doc = Document(Path("invalid.md"), content)

        violations = rule.check(doc, config)

        assert violations[0].rule_id == "MD021"
        assert violations[0].rule_name == "no-multiple-space-closed-atx"
        assert violations[0].column == 1
        assert violations[0].context is not None
        assert "#  Heading 1  #" in violations[0].context

    def test_mismatched_hashes(self, rule: MD021, config: MD021Config) -> None:
        """Mismatched opening/closing hash counts should still trigger."""
        content = load_fixture("md021", "mismatched_hashes.md")
        doc = Document(Path("mismatched_hashes.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 2
        assert violations[0].line == 1
        assert violations[1].line == 3

    def test_in_code_block(self, rule: MD021, config: MD021Config) -> None:
        """Heading-like content inside code blocks should not trigger."""
        content = "```\n#  Heading  #\n```\n"
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_tab_spacing(self, rule: MD021, config: MD021Config) -> None:
        """Tabs count as spacing and multiple tabs should trigger."""
        content = "#\t\tHeading\t\t#\n"
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1

    def test_fix_corrects_invalid(self, rule: MD021, config: MD021Config) -> None:
        """Fixing invalid content produces valid output with no violations."""
        content = load_fixture("md021", "invalid.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []
        # Verify headings were fixed to single spaces
        assert "# Heading 1 #" in result
        assert "## Heading 2 ##" in result
        assert "### Heading 3 ###" in result

    def test_fix_returns_none_for_valid(self, rule: MD021, config: MD021Config) -> None:
        """Fixing already-valid content returns None."""
        content = load_fixture("md021", "valid.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is None

    def test_fix_multiple_left_only(self, rule: MD021, config: MD021Config) -> None:
        """Fix collapses multiple spaces after opening hashes."""
        content = load_fixture("md021", "multiple_left_only.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_fix_multiple_right_only(self, rule: MD021, config: MD021Config) -> None:
        """Fix collapses multiple spaces before closing hashes."""
        content = load_fixture("md021", "multiple_right_only.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_fix_mismatched_hashes(self, rule: MD021, config: MD021Config) -> None:
        """Fix handles mismatched opening/closing hash counts."""
        content = load_fixture("md021", "mismatched_hashes.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_fix_regular_atx_returns_none(self, rule: MD021, config: MD021Config) -> None:
        """Regular ATX headings without closing hashes return None."""
        content = load_fixture("md021", "regular_atx.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is None

    def test_fix_tab_spacing(self, rule: MD021, config: MD021Config) -> None:
        """Fix collapses tabs to single space."""
        content = "#\t\tHeading\t\t#\n"
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        assert result == "# Heading #\n"

    def test_long_closing_hashes(self, rule: MD021, config: MD021Config) -> None:
        """A closing sequence longer than six hashes still closes the heading."""
        content = load_fixture("md021", "long_closing_hashes.md")
        doc = Document(Path("long_closing_hashes.md"), content)

        violations = rule.check(doc, config)

        assert [v.line for v in violations] == [1, 3, 5]
        assert violations[0].message == "Multiple spaces inside hashes on closed ATX heading"
        assert (
            violations[1].message == "Multiple spaces before closing hashes on closed ATX heading"
        )
        assert violations[2].message == "Multiple spaces after opening hashes on closed ATX heading"

    def test_fix_long_closing_hashes(self, rule: MD021, config: MD021Config) -> None:
        """Fix keeps a closing sequence longer than six hashes intact."""
        content = load_fixture("md021", "long_closing_hashes.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result == "# Heading #######\n\n## Heading ##########\n\n### Heading #######\n"

    def test_headings_in_containers(self, rule: MD021, config: MD021Config) -> None:
        """Headings inside blockquotes and list items, nested either way, are checked."""
        content = load_fixture("md021", "containers.md")
        doc = Document(Path("containers.md"), content)

        violations = rule.check(doc, config)

        assert [v.line for v in violations] == [3, 5, 7, 9, 11, 15, 17]
        assert violations[2].message == "Multiple spaces after opening hashes on closed ATX heading"
        assert (
            violations[3].message == "Multiple spaces before closing hashes on closed ATX heading"
        )

    def test_fix_headings_in_containers(self, rule: MD021, config: MD021Config) -> None:
        """Fix keeps blockquote markers and list item markers in front of the heading."""
        content = load_fixture("md021", "containers.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result == load_fixture("md021", "containers_fixed.md")
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_hashes_only(self, rule: MD021, config: MD021Config) -> None:
        """A heading whose only content is the closing sequence is closed, so it is checked."""
        content = load_fixture("md021", "hashes_only.md")
        doc = Document(Path("hashes_only.md"), content)

        violations = rule.check(doc, config)

        assert [v.line for v in violations] == [3, 5, 7, 9, 11, 13, 15]
        assert {v.message for v in violations} == {
            "Multiple spaces inside hashes on closed ATX heading"
        }

    def test_hashes_only_not_reported_by_md019(self) -> None:
        """MD019 and MD021 never report the same heading, so their fixes do not compete."""
        content = load_fixture("md021", "hashes_only.md")
        doc = Document(Path("hashes_only.md"), content)

        violations = MD019().check(doc, MD019Config())

        assert [v.line for v in violations] == [25, 27]

    def test_fix_hashes_only(self, rule: MD021, config: MD021Config) -> None:
        """Fix collapses the only gap in a heading without text."""
        content = load_fixture("md021", "hashes_only.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result == load_fixture("md021", "hashes_only_fixed.md")
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_hashes_before_non_breaking_space(self, rule: MD021, config: MD021Config) -> None:
        """Only spaces and tabs may follow a closing sequence, so these hashes are text."""
        doc = Document(Path("test.md"), "##  ##\u00a0\n")

        assert rule.check(doc, config) == []
        assert rule.fix(doc, config) is None

    def test_long_run_of_spaces(self, rule: MD021, config: MD021Config) -> None:
        """The time does not explode when a long run of spaces is not before closing hashes."""
        doc = Document(Path("test.md"), f"#{' ' * 1500}Title\n")

        start = time.perf_counter()
        assert rule.check(doc, config) == []
        assert time.perf_counter() - start < 3
