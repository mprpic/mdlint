from pathlib import Path

import pytest

from mdlint.document import Document
from mdlint.rules.md030 import MD030, MD030Config
from tests.conftest import load_fixture


class TestMD030:
    @pytest.fixture
    def rule(self) -> MD030:
        return MD030()

    @pytest.fixture
    def config(self) -> MD030Config:
        return MD030Config()

    def test_valid_document(self, rule: MD030, config: MD030Config) -> None:
        """Valid document with correct single space after list markers."""
        content = load_fixture("md030", "valid.md")
        doc = Document(Path("valid.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_invalid_document(self, rule: MD030, config: MD030Config) -> None:
        """Invalid document with incorrect spacing after list markers."""
        content = load_fixture("md030", "invalid.md")
        doc = Document(Path("invalid.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 4
        assert violations[0].rule_id == "MD030"
        assert violations[0].line == 3
        assert violations[0].column == 2
        assert "Expected 1 space" in violations[0].message
        assert "found 2" in violations[0].message
        assert violations[1].line == 4
        assert violations[1].column == 2
        assert "found 3" in violations[1].message
        assert violations[2].line == 6
        assert violations[2].column == 3
        assert violations[3].line == 7
        assert violations[3].column == 3

    def test_no_lists(self, rule: MD030, config: MD030Config) -> None:
        """Document without lists passes."""
        content = load_fixture("md030", "no_lists.md")
        doc = Document(Path("no_lists.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_multi_paragraph_list(self, rule: MD030) -> None:
        """Multi-paragraph list with custom spacing."""
        content = load_fixture("md030", "multi_paragraph.md")
        doc = Document(Path("multi_paragraph.md"), content)
        config = MD030Config(ul_multi=3, ol_multi=4)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_custom_ul_single(self, rule: MD030) -> None:
        """Test with custom unordered list single-paragraph spacing."""
        content = load_fixture("md030", "custom_ul_single.md")
        doc = Document(Path("custom_ul_single.md"), content)
        config = MD030Config(ul_single=2)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_custom_ol_single(self, rule: MD030) -> None:
        """Test with custom ordered list single-paragraph spacing."""
        content = load_fixture("md030", "custom_ol_single.md")
        doc = Document(Path("custom_ol_single.md"), content)
        config = MD030Config(ol_single=2)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_default_config(self) -> None:
        """Test default configuration values."""
        config = MD030Config()

        assert config.ul_single == 1
        assert config.ol_single == 1
        assert config.ul_multi == 1
        assert config.ol_multi == 1

    def test_nested_lists(self, rule: MD030, config: MD030Config) -> None:
        """Test nested lists with correct spacing."""
        content = load_fixture("md030", "nested.md")
        doc = Document(Path("nested.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_mixed_list_types(self, rule: MD030, config: MD030Config) -> None:
        """Test mixed ordered and unordered lists."""
        content = load_fixture("md030", "mixed_list_types.md")
        doc = Document(Path("mixed_list_types.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_code_shortcode_counts_as_block(self, rule: MD030) -> None:
        """An item with a Hugo shortcode for code below its text has more than one block."""
        content = "-   a\n\n    {{< mermaid >}}\n    graph LR\n    {{< /mermaid >}}\n"

        assert rule.check(Document(Path("test.md"), content), MD030Config(ul_multi=3)) == []

    def test_nested_list_multi_paragraph_detection(self, rule: MD030) -> None:
        """Outer list with multi-paragraph items retains status across nested lists."""
        content = load_fixture("md030", "nested_multi_paragraph_valid.md")
        doc = Document(Path("nested_multi_paragraph_valid.md"), content)
        config = MD030Config(ul_multi=3)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_nested_list_multi_paragraph_violation(self, rule: MD030) -> None:
        """Outer multi-paragraph list reports violations even with nested lists."""
        content = load_fixture("md030", "nested_multi_paragraph_invalid.md")
        doc = Document(Path("nested_multi_paragraph_invalid.md"), content)
        config = MD030Config(ul_multi=3)

        violations = rule.check(doc, config)

        # Outer list items should expect 3 spaces (multi), but have 1
        assert len(violations) == 2
        assert violations[0].line == 1
        assert violations[1].line == 5

    def test_star_marker(self, rule: MD030, config: MD030Config) -> None:
        """Test * unordered list marker."""
        content = load_fixture("md030", "star_marker.md")
        doc = Document(Path("star_marker.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 2
        assert violations[0].column == 2
        assert "found 2" in violations[0].message

    def test_plus_marker(self, rule: MD030, config: MD030Config) -> None:
        """Test + unordered list marker."""
        content = load_fixture("md030", "plus_marker.md")
        doc = Document(Path("plus_marker.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 2
        assert violations[0].column == 2
        assert "found 2" in violations[0].message

    def test_multi_digit_ordered_marker(self, rule: MD030, config: MD030Config) -> None:
        """Test multi-digit ordered list markers report correct column."""
        content = load_fixture("md030", "multi_digit_ordered.md")
        doc = Document(Path("multi_digit_ordered.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 2
        assert violations[0].column == 4
        assert violations[1].column == 4

    def test_sublist_triggers_multi_paragraph(self, rule: MD030) -> None:
        """A sub-list counts as a block element, making the parent list multi-paragraph."""
        content = load_fixture("md030", "sublist_multi_paragraph.md")
        doc = Document(Path("sublist_multi_paragraph.md"), content)
        config = MD030Config(ul_multi=3)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_blockquoted_list(self, rule: MD030, config: MD030Config) -> None:
        """Lists inside blockquotes are checked, with or without a space after '>'."""
        content = load_fixture("md030", "blockquoted_list.md")
        doc = Document(Path("blockquoted_list.md"), content)

        violations = rule.check(doc, config)

        assert [(v.line, v.column) for v in violations] == [(1, 4), (2, 4), (4, 4), (6, 3)]
        assert all("found 2" in v.message for v in violations)

    def test_paren_marker(self, rule: MD030, config: MD030Config) -> None:
        """Ordered list items with ')' delimiters are checked."""
        content = load_fixture("md030", "paren_marker.md")
        doc = Document(Path("paren_marker.md"), content)

        violations = rule.check(doc, config)

        assert [(v.line, v.column) for v in violations] == [(1, 3), (2, 3)]

    def test_blockquoted_multi_paragraph(self, rule: MD030) -> None:
        """Multi-paragraph items inside blockquotes use the multi-paragraph setting."""
        content = load_fixture("md030", "blockquoted_multi_paragraph.md")
        doc = Document(Path("blockquoted_multi_paragraph.md"), content)
        config = MD030Config(ol_multi=2)

        violations = rule.check(doc, config)

        assert [v.line for v in violations] == [1, 5]
        assert all("Expected 2 spaces" in v.message for v in violations)

    def test_fix_corrects_invalid(self, rule: MD030, config: MD030Config) -> None:
        """Fix adjusts spaces after list markers to match expected count."""
        content = load_fixture("md030", "invalid.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_fix_preserves_final_newline(self, rule: MD030, config: MD030Config) -> None:
        """Fix keeps the file's trailing newline."""
        content = load_fixture("md030", "invalid.md")
        doc = Document(Path("test.md"), content)

        result = rule.fix(doc, config)

        assert result is not None
        assert result.endswith("2. Second item with three spaces\n")
        assert rule.fix(Document(Path("test.md"), result), config) is None

    def test_fix_blockquoted_list(self, rule: MD030, config: MD030Config) -> None:
        """Fix adjusts spacing inside blockquotes and keeps the quote markers."""
        content = load_fixture("md030", "blockquoted_list.md")
        doc = Document(Path("test.md"), content)

        result = rule.fix(doc, config)

        assert result == "> - Item one\n> - Item two\n\n>1. Item\n\n>+ Item\n"
        assert rule.fix(Document(Path("test.md"), result), config) is None

    def test_fix_paren_marker(self, rule: MD030, config: MD030Config) -> None:
        """Fix works with ')' ordered list delimiters."""
        content = load_fixture("md030", "paren_marker.md")
        doc = Document(Path("test.md"), content)

        result = rule.fix(doc, config)

        assert result == "1) Item one\n2) Item two\n"
        assert rule.fix(Document(Path("test.md"), result), config) is None

    def test_fix_blockquoted_multi_paragraph(self, rule: MD030) -> None:
        """Fix moves continuation paragraphs inside a blockquote along with the marker."""
        content = load_fixture("md030", "blockquoted_multi_paragraph.md")
        doc = Document(Path("test.md"), content)
        config = MD030Config(ol_multi=2)

        result = rule.fix(doc, config)

        assert result == "> 1)  First item\n>\n>     Second paragraph\n>\n> 2)  Second item\n"
        assert rule.fix(Document(Path("test.md"), result), config) is None

    def test_fix_returns_none_for_valid(self, rule: MD030, config: MD030Config) -> None:
        """Fix returns None when document is already valid."""
        content = load_fixture("md030", "valid.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is None

    def test_fix_star_marker(self, rule: MD030, config: MD030Config) -> None:
        """Fix works with * markers."""
        content = load_fixture("md030", "star_marker.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_fix_plus_marker(self, rule: MD030, config: MD030Config) -> None:
        """Fix works with + markers."""
        content = load_fixture("md030", "plus_marker.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_fix_nested_multi_paragraph(self, rule: MD030) -> None:
        """Fix adjusts spacing for multi-paragraph lists."""
        content = load_fixture("md030", "nested_multi_paragraph_invalid.md")
        doc = Document(Path("test.md"), content)
        config = MD030Config(ul_multi=3)
        result = rule.fix(doc, config)
        assert result is not None
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_fix_no_lists(self, rule: MD030, config: MD030Config) -> None:
        """Fix returns None for document without lists."""
        content = load_fixture("md030", "no_lists.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is None

    def test_fix_multi_digit_ordered(self, rule: MD030, config: MD030Config) -> None:
        """Fix works with multi-digit ordered list markers."""
        content = load_fixture("md030", "multi_digit_ordered.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_indented_code_item(self, rule: MD030, config: MD030Config) -> None:
        """Spaces before an item's indented code block are code indentation, not spacing."""
        content = load_fixture("md030", "indented_code_item.md")
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert [v.line for v in violations] == [11, 15]

    def test_indented_code_item_custom_spacing(self, rule: MD030) -> None:
        """Custom spacing still applies to ordinary items next to indented code items."""
        content = load_fixture("md030", "indented_code_item.md")
        doc = Document(Path("test.md"), content)

        assert rule.check(doc, MD030Config(ul_single=2, ol_single=2)) == []

    def test_fix_indented_code_item(self, rule: MD030, config: MD030Config) -> None:
        """Fix leaves indented code items alone and fixes the ordinary items."""
        content = load_fixture("md030", "indented_code_item.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        assert "-      code in a bullet item" in result
        assert "1.      code in an ordered item" in result
        assert "> -      code in a quoted item" in result
        assert "- bullet item" in result
        assert "1. ordered item" in result

    def test_fix_tab_indented_code(self, rule: MD030) -> None:
        """Fix keeps the indentation of code whose lines start with tabs."""
        content = load_fixture("md030", "tab_indented_code.md")
        doc = Document(Path("test.md"), content)
        config = MD030Config(ol_multi=2)

        result = rule.fix(doc, config)

        assert result is not None
        assert "\n    deploy \\\n     --zone=a\n     \t--deep\n" in result
        assert Document.render_html(result) == Document.render_html(content)
        assert rule.check(Document(Path("test.md"), result), config) == []

    @pytest.mark.parametrize(
        ("content", "expected"),
        [
            # The tab still puts the paragraph inside the item
            ("1. A\n\n\tB\n", "1.  A\n\n \tB\n"),
            # The tabs come after a quote marker
            (
                "> 1. A\n>\n>    ```\n> \t\tcode\n>    ```\n",
                "> 1.  A\n>\n>     ```\n>        code\n>     ```\n",
            ),
            (
                ">\t1. A\n>\n>\t   ```\n>\t\tx\n>\t   ```\n",
                ">\t1.  A\n>\n>       ```\n>        x\n>       ```\n",
            ),
            # A lazy line is not indented to match
            ("> 1. A\nlazy\n>\n>    B\n", "> 1.  A\nlazy\n>\n>     B\n"),
            # Expanding the tabs would not keep the code either, so they stay
            ("1. A\n\n\t\tcode\n", "1.  A\n\n \t\tcode\n"),
        ],
    )
    def test_fix_moves_other_lines(self, rule: MD030, content: str, expected: str) -> None:
        """An item's lines follow its text; tabs are expanded only where that needs it."""
        config = MD030Config(ul_single=2, ul_multi=2, ol_single=2, ol_multi=2)

        assert rule.fix(Document(Path("test.md"), content), config) == expected

    def test_footnotes(self, rule: MD030) -> None:
        """The marker of a footnote can come before a list marker."""
        content = load_fixture("md030", "footnotes.md")
        doc = Document(Path("footnotes.md"), content)

        assert [(v.line, v.column) for v in rule.check(doc, MD030Config())] == [
            (5, 8),
            (6, 6),
            (8, 9),
        ]
        assert rule.fix(doc, MD030Config()) == (
            content.replace("-  first", "- first")
            .replace("-   next", "- next")
            .replace("1.  ordered", "1. ordered")
            .replace("          second", "         second")
        )
