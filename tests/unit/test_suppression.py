import time
from pathlib import Path

import pytest

from mdlint.document import Document
from mdlint.linter import Linter
from mdlint.suppression import Directive, _is_suppressed, _parse_directives, filter_suppressed
from mdlint.violation import Violation
from tests.conftest import load_fixture


def _make_doc(content: str) -> Document:
    return Document(Path("test.md"), content)


def _make_violation(line: int, rule_id: str = "MD001") -> Violation:
    return Violation(
        line=line,
        column=1,
        rule_id=rule_id,
        rule_name="test-rule",
        message="Test violation",
    )


class TestParseDirectives:
    """Tests for _parse_directives."""

    def test_single_rule(self) -> None:
        doc = _make_doc("<!-- mdlint: disable MD001 -->\n")
        directives = _parse_directives(doc)

        assert len(directives) == 1
        assert directives[0].kind == "disable"
        assert directives[0].rule_ids == ["MD001"]
        assert directives[0].line == 1

    def test_multiple_rules(self) -> None:
        doc = _make_doc("<!-- mdlint: disable MD001 MD013 MD033 -->\n")
        directives = _parse_directives(doc)

        assert len(directives) == 1
        assert directives[0].rule_ids == ["MD001", "MD013", "MD033"]

    def test_blanket_disable(self) -> None:
        doc = _make_doc("<!-- mdlint: disable -->\n")
        directives = _parse_directives(doc)

        assert len(directives) == 1
        assert directives[0].kind == "disable"
        assert directives[0].rule_ids == []

    def test_enable(self) -> None:
        doc = _make_doc("<!-- mdlint: enable MD001 -->\n")
        directives = _parse_directives(doc)

        assert len(directives) == 1
        assert directives[0].kind == "enable"

    def test_disable_next_line(self) -> None:
        doc = _make_doc("<!-- mdlint: disable-next-line MD001 -->\n")
        directives = _parse_directives(doc)

        assert len(directives) == 1
        assert directives[0].kind == "disable-next-line"

    def test_multiple_directives(self) -> None:
        doc = _make_doc(
            "# Heading\n<!-- mdlint: disable MD001 -->\n### Skip\n<!-- mdlint: enable MD001 -->\n"
        )
        directives = _parse_directives(doc)

        assert len(directives) == 2
        assert directives[0].line == 2
        assert directives[1].line == 4

    def test_lines_not_searched_without_directives(self) -> None:
        doc = _make_doc("# Heading\n\n<!-- comment -->\n")

        assert _parse_directives(doc) == []
        assert "code_block_lines" not in vars(doc)

    def test_code_block_excluded(self) -> None:
        doc = _make_doc("# Heading\n\n```\n<!-- mdlint: disable MD001 -->\n```\n")
        directives = _parse_directives(doc)

        assert len(directives) == 0

    def test_malformed_comment_ignored(self) -> None:
        doc = _make_doc("<!-- mdlint: invalid MD001 -->\n")
        directives = _parse_directives(doc)

        assert len(directives) == 0

    def test_not_a_comment(self) -> None:
        doc = _make_doc("mdlint: disable MD001\n")
        directives = _parse_directives(doc)

        assert len(directives) == 0

    def test_indented_directive(self) -> None:
        doc = _make_doc("  <!-- mdlint: disable MD001 -->\n")
        directives = _parse_directives(doc)

        assert len(directives) == 1

    def test_extra_whitespace(self) -> None:
        doc = _make_doc("<!--  mdlint:  disable  MD001  -->\n")
        directives = _parse_directives(doc)

        assert len(directives) == 1
        assert directives[0].rule_ids == ["MD001"]

    @pytest.mark.parametrize("space", ["", " ", "   ", "\t\u00a0"])
    def test_whitespace_without_names(self, space: str) -> None:
        directives = _parse_directives(_make_doc(f"<!-- mdlint: disable{space}-->\n"))

        assert [d.blanket for d in directives] == [True]

    def test_name_directly_before_end(self) -> None:
        doc = _make_doc("<!-- mdlint: disable MD001--->\n")
        directives = _parse_directives(doc)

        assert directives[0].unknown_names == ["MD001-"]

    def test_long_run_of_spaces(self) -> None:
        """The time does not explode when the comment turns out not to be a directive."""
        doc = _make_doc(f"<!-- mdlint: disable{' ' * 3000}x\n")

        start = time.perf_counter()
        assert _parse_directives(doc) == []
        assert time.perf_counter() - start < 3

    def test_rule_name(self) -> None:
        doc = _make_doc("<!-- mdlint: disable no-inline-html -->\n")
        directives = _parse_directives(doc)

        assert len(directives) == 1
        assert directives[0].rule_ids == ["MD033"]

    def test_lowercase_id(self) -> None:
        doc = _make_doc("<!-- mdlint: disable md033 -->\n")
        directives = _parse_directives(doc)

        assert len(directives) == 1
        assert directives[0].rule_ids == ["MD033"]

    def test_comma_separated(self) -> None:
        doc = _make_doc("<!-- mdlint: disable MD033, MD013 -->\n")
        directives = _parse_directives(doc)

        assert len(directives) == 1
        assert directives[0].rule_ids == ["MD033", "MD013"]

    def test_comma_separated_without_spaces(self) -> None:
        doc = _make_doc("<!-- mdlint: disable-next-line MD033,MD013 -->\n")
        directives = _parse_directives(doc)

        assert len(directives) == 1
        assert directives[0].rule_ids == ["MD033", "MD013"]

    def test_mixed_separators_and_forms(self) -> None:
        doc = _make_doc("<!-- mdlint: enable md001, line-length MD033 -->\n")
        directives = _parse_directives(doc)

        assert len(directives) == 1
        assert directives[0].rule_ids == ["MD001", "MD013", "MD033"]

    def test_unknown_name_dropped(self) -> None:
        doc = _make_doc("<!-- mdlint: disable MD999 no-inline-html -->\n")
        directives = _parse_directives(doc)

        assert len(directives) == 1
        assert directives[0].rule_ids == ["MD033"]
        assert directives[0].unknown_names == ["MD999"]

    def test_only_unknown_names_not_blanket(self) -> None:
        doc = _make_doc("<!-- mdlint: disable MD999 no-such-rule -->\n")
        directives = _parse_directives(doc)

        assert len(directives) == 1
        assert directives[0].rule_ids == []
        assert directives[0].unknown_names == ["MD999", "no-such-rule"]
        assert not directives[0].blanket


class TestIsSuppressed:
    """Tests for _is_suppressed."""

    def test_not_suppressed_without_directives(self) -> None:
        assert not _is_suppressed("MD001", 1, [])

    def test_suppressed_by_disable(self) -> None:
        directives = [Directive(line=1, kind="disable", rule_ids=["MD001"])]
        assert _is_suppressed("MD001", 2, directives)

    def test_not_suppressed_different_rule(self) -> None:
        directives = [Directive(line=1, kind="disable", rule_ids=["MD013"])]
        assert not _is_suppressed("MD001", 2, directives)

    def test_suppressed_by_blanket_disable(self) -> None:
        directives = [Directive(line=1, kind="disable", rule_ids=[])]
        assert _is_suppressed("MD001", 2, directives)
        assert _is_suppressed("MD013", 2, directives)

    def test_reenabled_after_enable(self) -> None:
        directives = [
            Directive(line=1, kind="disable", rule_ids=["MD001"]),
            Directive(line=3, kind="enable", rule_ids=["MD001"]),
        ]
        assert _is_suppressed("MD001", 2, directives)
        assert not _is_suppressed("MD001", 4, directives)

    def test_blanket_enable_resets_all(self) -> None:
        directives = [
            Directive(line=1, kind="disable", rule_ids=["MD001"]),
            Directive(line=2, kind="disable", rule_ids=["MD013"]),
            Directive(line=3, kind="enable", rule_ids=[]),
        ]
        assert not _is_suppressed("MD001", 4, directives)
        assert not _is_suppressed("MD013", 4, directives)

    def test_enable_within_blanket_disable(self) -> None:
        directives = [
            Directive(line=1, kind="disable", rule_ids=[]),
            Directive(line=2, kind="enable", rule_ids=["MD001"]),
        ]
        # MD001 is re-enabled, so not suppressed
        assert not _is_suppressed("MD001", 3, directives)
        # MD013 is still suppressed by blanket disable
        assert _is_suppressed("MD013", 3, directives)

    def test_disable_next_line(self) -> None:
        directives = [Directive(line=2, kind="disable-next-line", rule_ids=["MD001"])]
        assert not _is_suppressed("MD001", 2, directives)
        assert _is_suppressed("MD001", 3, directives)
        assert not _is_suppressed("MD001", 4, directives)

    def test_disable_next_line_blanket(self) -> None:
        directives = [Directive(line=2, kind="disable-next-line", rule_ids=[])]
        assert _is_suppressed("MD001", 3, directives)
        assert _is_suppressed("MD013", 3, directives)
        assert not _is_suppressed("MD001", 4, directives)

    def test_only_unknown_names_suppress_nothing(self) -> None:
        directives = [Directive(line=1, kind="disable", rule_ids=[], unknown_names=["MD999"])]
        assert not _is_suppressed("MD001", 2, directives)

    def test_not_suppressed_before_directive(self) -> None:
        directives = [Directive(line=5, kind="disable", rule_ids=["MD001"])]
        assert not _is_suppressed("MD001", 3, directives)


class TestFilterSuppressed:
    """Tests for filter_suppressed."""

    def test_no_directives_passthrough(self) -> None:
        doc = _make_doc("# Heading\n\n### Skip\n")
        violations = [_make_violation(3)]

        result = filter_suppressed(doc, violations)

        assert result == violations

    def test_disable_range(self) -> None:
        doc = _make_doc(
            "# Heading\n"
            "<!-- mdlint: disable MD001 -->\n"
            "### Skip\n"
            "<!-- mdlint: enable MD001 -->\n"
            "##### After\n"
        )
        violations = [_make_violation(3), _make_violation(5)]

        result = filter_suppressed(doc, violations)

        assert len(result) == 1
        assert result[0].line == 5

    def test_disable_next_line(self) -> None:
        doc = _make_doc(
            "# Heading\n<!-- mdlint: disable-next-line MD001 -->\n### Skip\n##### After\n"
        )
        violations = [_make_violation(3), _make_violation(4)]

        result = filter_suppressed(doc, violations)

        assert len(result) == 1
        assert result[0].line == 4

    def test_md033_exemption(self) -> None:
        doc = _make_doc("# Heading\n<!-- mdlint: disable MD001 -->\n### Skip\n")
        violations = [
            _make_violation(2, "MD033"),
            _make_violation(3, "MD001"),
        ]

        result = filter_suppressed(doc, violations)

        assert len(result) == 0

    def test_md033_not_exempted_on_non_directive_lines(self) -> None:
        doc = _make_doc("# Heading\n<!-- mdlint: disable MD001 -->\n<!-- some other comment -->\n")
        violations = [_make_violation(3, "MD033")]

        result = filter_suppressed(doc, violations)

        assert len(result) == 1

    def test_blanket_disable(self) -> None:
        doc = _make_doc("# Heading\n<!-- mdlint: disable -->\n### Skip\n##### Also skip\n")
        violations = [_make_violation(3), _make_violation(4)]

        result = filter_suppressed(doc, violations)

        assert len(result) == 0

    def test_enable_within_blanket_disable(self) -> None:
        doc = _make_doc(
            "# Heading\n"
            "<!-- mdlint: disable -->\n"
            "<!-- mdlint: enable MD001 -->\n"
            "### Should trigger MD001\n"
        )
        violations = [
            _make_violation(4, "MD001"),
            _make_violation(4, "MD013"),
        ]

        result = filter_suppressed(doc, violations)

        assert len(result) == 1
        assert result[0].rule_id == "MD001"

    def test_disable_by_rule_name(self) -> None:
        doc = _make_doc("# T\n\n<!-- mdlint: disable no-inline-html -->\n<b>x</b>\n")
        violations = [_make_violation(4, "MD033"), _make_violation(4, "MD013")]

        result = filter_suppressed(doc, violations)

        assert len(result) == 1
        assert result[0].rule_id == "MD013"

    def test_unknown_name_does_not_disable_all(self) -> None:
        doc = _make_doc("# T\n\n<!-- mdlint: disable MD999 -->\n<b>x</b>\n")
        violations = [_make_violation(4, "MD033")]

        result = filter_suppressed(doc, violations)

        assert result == violations

    def test_empty_violations(self) -> None:
        doc = _make_doc("<!-- mdlint: disable -->\n# Heading\n")

        result = filter_suppressed(doc, [])

        assert result == []


class TestContainers:
    """Directives inside blockquotes and list items, linted as whole documents."""

    def test_all_kinds(self) -> None:
        result = Linter().lint_stdin(load_fixture("suppression", "containers.md"))

        assert [(v.line, v.rule_id) for v in result.violations] == [
            (6, "MD033"),
            (13, "MD033"),
            (23, "MD033"),
        ]

    def test_code_blocks_excluded(self) -> None:
        doc = _make_doc(load_fixture("suppression", "containers_code_block.md"))

        assert _parse_directives(doc) == []
