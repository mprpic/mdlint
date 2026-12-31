from pathlib import Path

import pytest

from mdlint.document import Document
from mdlint.linter import Linter
from mdlint.rules.md027 import MD027, MD027Config
from tests.conftest import load_fixture


class TestMD027:
    @pytest.fixture
    def rule(self) -> MD027:
        return MD027()

    @pytest.fixture
    def config(self) -> MD027Config:
        return MD027Config()

    def test_valid_document(self, rule: MD027, config: MD027Config) -> None:
        """Valid document with single space after blockquote marker passes."""
        content = load_fixture("md027", "valid.md")
        doc = Document(Path("valid.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_invalid_document(self, rule: MD027, config: MD027Config) -> None:
        """Invalid document with multiple spaces triggers violations."""
        content = load_fixture("md027", "invalid.md")
        doc = Document(Path("invalid.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 2
        assert violations[0].rule_id == "MD027"
        assert violations[0].line == 1
        assert violations[1].line == 2

    def test_no_blockquotes(self, rule: MD027, config: MD027Config) -> None:
        """Document without blockquotes passes."""
        doc = Document(Path("no_blockquotes.md"), "# Heading\n\nSome text.\n")

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_nested_blockquote(self, rule: MD027, config: MD027Config) -> None:
        """Nested blockquotes with multiple spaces are detected."""
        content = "> Outer quote\n>>  Inner quote with extra space\n"
        doc = Document(Path("nested.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert violations[0].line == 2

    def test_empty_blockquote(self, rule: MD027, config: MD027Config) -> None:
        """Empty blockquote lines pass."""
        content = ">\n> Some text\n>\n"
        doc = Document(Path("empty.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_indented_code_block_in_blockquote(self, rule: MD027, config: MD027Config) -> None:
        """Indented code blocks inside blockquotes are not flagged."""
        content = "> Some text:\n>\n>     indented code\n>     more code\n>\n> Back to normal\n"
        doc = Document(Path("code_block.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_blockquote_with_heading(self, rule: MD027, config: MD027Config) -> None:
        """Blockquote containing a heading does not trigger violations."""
        content = "> # Heading\n>\n> Some text\n"
        doc = Document(Path("heading.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_blockquote_with_list(self, rule: MD027, config: MD027Config) -> None:
        """Blockquote containing a list does not trigger violations."""
        content = "> - Item 1\n> - Item 2\n> - Item 3\n"
        doc = Document(Path("list.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_nested_list_in_blockquote(self, rule: MD027, config: MD027Config) -> None:
        """Indentation that belongs to a list item inside the blockquote is not flagged."""
        content = load_fixture("md027", "list_in_blockquote.md")
        doc = Document(Path("list_in_blockquote.md"), content)

        assert rule.check(doc, config) == []
        assert rule.fix(doc, config) is None

    def test_nested_blockquote_with_space(self, rule: MD027, config: MD027Config) -> None:
        """Extra space after the inner marker of space-separated nested quotes is detected."""
        content = load_fixture("md027", "nested_blockquote.md")
        doc = Document(Path("nested_blockquote.md"), content)

        violations = rule.check(doc, config)

        assert [(v.line, v.column) for v in violations] == [(2, 4)]

    def test_html_block(self, rule: MD027, config: MD027Config) -> None:
        """A ``>`` inside an HTML block is literal text, not a blockquote."""
        content = load_fixture("md027", "html_block.md")
        doc = Document(Path("html_block.md"), content)

        assert rule.check(doc, config) == []

    def test_paragraph_continuation(self, rule: MD027, config: MD027Config) -> None:
        """Deeply indented paragraph continuation lines are still reported."""
        content = load_fixture("md027", "paragraph_continuation.md")
        doc = Document(Path("paragraph_continuation.md"), content)

        violations = rule.check(doc, config)

        assert [v.line for v in violations] == [1, 2]

    def test_whitespace_only_lines(self, rule: MD027, config: MD027Config) -> None:
        """Extra spaces on a quote line with no other content are reported."""
        content = load_fixture("md027", "whitespace_only.md")
        doc = Document(Path("whitespace_only.md"), content)

        violations = rule.check(doc, config)

        assert [(v.line, v.column) for v in violations] == [(4, 2), (6, 2), (9, 4), (13, 4)]

    def test_tab_after_marker(self, rule: MD027, config: MD027Config) -> None:
        """A tab in a quoted line's indentation counts as list indentation as far as it reaches."""
        content = load_fixture("md027", "tab_after_marker.md")
        doc = Document(Path("tab_after_marker.md"), content)

        violations = rule.check(doc, config)

        assert [(v.line, v.column) for v in violations] == [(9, 2), (11, 2), (13, 4)]

    def test_fix_tab_after_marker(self, rule: MD027, config: MD027Config) -> None:
        """Fix leaves tab list indentation alone and drops extra space after other tabs."""
        content = load_fixture("md027", "tab_after_marker.md")
        result = rule.fix(Document(Path("test.md"), content), config)
        assert result == (
            "# Tabs After the Blockquote Marker\n\n"
            "> - Item\n>\t\tcontinuation indented with tabs\n>\t\t\n"
            ">\t continuation indented with a tab and a space\n\n"
            "> 10. Item\n> lazy continuation short of the content column\n\n"
            "> Paragraph with a tab and a space\n\n> > Nested quote with a tab and a space\n\n"
            "  > - Item\n  > \tcontinuation with a tab past the content column\n"
        )

    def test_fenced_code(self, rule: MD027, config: MD027Config) -> None:
        """The indentation of a fenced block is reported, but not that of the code in it."""
        content = load_fixture("md027", "fenced_code.md")
        doc = Document(Path("fenced_code.md"), content)

        violations = rule.check(doc, config)

        assert [(v.line, v.column) for v in violations] == [
            *((line, 2) for line in (3, 4, 5, 6, 9, 10, 11, 12, 16)),
            *((line, 4) for line in (24, 25, 26, 28, 29, 30)),
            *((line, 2) for line in (32, 33, 34, 35, 40, 41)),
        ]

    def test_quote_in_tab_indented_item(self, rule: MD027, config: MD027Config) -> None:
        """A tab in front of a quote does not hide the quote."""
        content = "1. a\n\n\t>  b\n"
        doc = Document(Path("test.md"), content)

        assert [v.line for v in rule.check(doc, config)] == [3]

    def test_document_without_quotes_is_not_scanned(
        self, rule: MD027, config: MD027Config, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Lines are only looked at if the document has a quote."""
        monkeypatch.delattr(Document, "container_prefix")
        doc = Document(Path("test.md"), "# Title\n\n-  item -> `>`\n\n<b>  text</b>\n")

        assert rule.check(doc, config) == []

    def test_fenced_code_tabs(self, rule: MD027, config: MD027Config) -> None:
        """Tabs before a fence or its code count as extra space, tabs in the code do not."""
        content = load_fixture("md027", "fenced_code_tabs.md")
        doc = Document(Path("fenced_code_tabs.md"), content)

        assert [(v.line, v.column) for v in rule.check(doc, config)] == [
            (line, 2) for line in (3, 4, 5, 6, 8, 9, 10, 12, 13, 14)
        ]

    def test_space_between_markers(self, rule: MD027, config: MD027Config) -> None:
        """Extra space is reported after every marker of a nested quote, not just the last."""
        content = load_fixture("md027", "space_between_markers.md")
        doc = Document(Path("space_between_markers.md"), content)

        violations = rule.check(doc, config)

        assert [(v.line, v.column) for v in violations] == [
            *[(3, 2), (5, 2), (5, 5), (6, 2), (9, 4), (10, 2), (10, 7)],
            *((line, 4) for line in (12, 13, 14)),
            *((line, 2) for line in range(16, 25)),
            *((line, 2) for line in (29, 30, 31, 33, 35)),
            *[(35, 5), (37, 2), (39, 2), (39, 5), (39, 7)],
        ]

    @pytest.mark.parametrize("filename", ["fenced_code.md", "fenced_code_tabs.md"])
    def test_fix_leaves_fenced_code(self, rule: MD027, config: MD027Config, filename: str) -> None:
        assert rule.fix(Document(Path(filename), load_fixture("md027", filename)), config) is None

    def test_fix_leaves_space_between_markers(self, rule: MD027, config: MD027Config) -> None:
        """Only the space after the innermost marker is collapsed."""
        doc = Document(Path("test.md"), ">  >  Text\n>  > - Item\n")

        assert rule.fix(doc, config) == ">  > Text\n>  > - Item\n"

    def test_violation_details(self, rule: MD027, config: MD027Config) -> None:
        """Violation includes correct details."""
        content = load_fixture("md027", "invalid.md")
        doc = Document(Path("invalid.md"), content)

        violations = rule.check(doc, config)

        assert violations[0].rule_id == "MD027"
        assert violations[0].rule_name == "no-multiple-space-blockquote"
        assert violations[0].context is not None
        assert ">  This is a blockquote" in violations[0].context

    def test_fix_corrects_invalid(self, rule: MD027, config: MD027Config) -> None:
        """Fix collapses multiple spaces to one after blockquote marker."""
        content = load_fixture("md027", "invalid.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_fix_returns_none_for_valid(self, rule: MD027, config: MD027Config) -> None:
        """Fix returns None when content is already valid."""
        content = load_fixture("md027", "valid.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is None

    def test_fix_nested_blockquote(self, rule: MD027, config: MD027Config) -> None:
        """Fix corrects nested blockquotes with multiple spaces."""
        content = "> Outer quote\n>>  Inner quote with extra space\n"
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        assert result == "> Outer quote\n>> Inner quote with extra space\n"

    def test_fix_preserves_code_blocks(self, rule: MD027, config: MD027Config) -> None:
        """Fix does not modify content inside code blocks."""
        content = "> Some text:\n>\n>     indented code\n>     more code\n>\n> Back to normal\n"
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is None

    def test_fix_produces_expected_output(self, rule: MD027, config: MD027Config) -> None:
        """Fix of invalid fixture produces correct spacing."""
        invalid = load_fixture("md027", "invalid.md")
        doc = Document(Path("test.md"), invalid)
        result = rule.fix(doc, config)
        expected = "> This is a blockquote with bad indentation\n> there should only be one.\n"
        assert result == expected

    def test_fix_nested_blockquote_with_space(self, rule: MD027, config: MD027Config) -> None:
        """Fix collapses the space after the inner marker of nested quotes."""
        content = load_fixture("md027", "nested_blockquote.md")
        result = rule.fix(Document(Path("test.md"), content), config)
        assert result == "> Outer quote\n> > Inner quote with extra space\n"

    def test_fix_declines_when_text_would_start_a_block(
        self, rule: MD027, config: MD027Config
    ) -> None:
        """Fix leaves a continuation line alone if removing its indent would change the block."""
        content = load_fixture("md027", "paragraph_continuation.md")
        result = rule.fix(Document(Path("test.md"), content), config)
        assert result == "> Paragraph with extra space\n>     ---\n"

    def test_fix_whitespace_only_lines(self, rule: MD027, config: MD027Config) -> None:
        """Fix drops all spaces after the marker on a quote line with no other content."""
        content = load_fixture("md027", "whitespace_only.md")
        result = rule.fix(Document(Path("test.md"), content), config)
        assert result == (
            "# Whitespace-Only Quote Lines\n\n> Paragraph\n>\n> Paragraph\n>\n\n"
            "> > Nested\n> >\n> > Nested\n\n- > Quote in list\n  >\n  > Quote in list\n\n"
            "> - Item\n>   \n>   continuation of item\n"
        )

    @pytest.mark.parametrize(
        "filename",
        [
            "invalid.md",
            "nested_blockquote.md",
            "paragraph_continuation.md",
            "whitespace_only.md",
            "tab_after_marker.md",
        ],
    )
    def test_fix_is_idempotent(self, rule: MD027, config: MD027Config, filename: str) -> None:
        """Fixing an already fixed document changes nothing."""
        content = load_fixture("md027", filename)
        once = rule.fix(Document(Path("test.md"), content), config)
        assert once is not None
        assert rule.fix(Document(Path("test.md"), once), config) is None


class TestListIndentRulesAgree:
    """MD005, MD007 and MD027 must not undo each other's work on lists in blockquotes."""

    @pytest.mark.parametrize(
        ("rule_id", "filename"),
        [("md027", "list_in_blockquote.md"), ("md007", "blockquote_in_list.md")],
    )
    def test_fix_leaves_valid_list_unchanged(self, rule_id: str, filename: str) -> None:
        """Running the three fixes together keeps a valid list in a blockquote as is."""
        content = load_fixture(rule_id, filename)
        linter = Linter(enabled_rules={"MD005", "MD007", "MD027"})

        result, fixed = linter.fix_stdin(content)

        assert fixed == content
        assert result.violations == []
