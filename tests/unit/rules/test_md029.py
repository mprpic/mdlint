from pathlib import Path

import pytest

from mdlint.document import Document
from mdlint.rules.md029 import MD029, MD029Config
from tests.conftest import load_fixture


class TestMD029:
    @pytest.fixture
    def rule(self) -> MD029:
        return MD029()

    def test_valid_one_style(self, rule: MD029) -> None:
        """Valid document with all '1.' prefixes using one style."""
        config = MD029Config(style="one")
        content = load_fixture("md029", "valid.md")
        doc = Document(Path("valid.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_invalid_inconsistent_prefixes(self, rule: MD029) -> None:
        """Invalid document with inconsistent prefixes using one style."""
        config = MD029Config(style="one")
        content = load_fixture("md029", "invalid.md")
        doc = Document(Path("invalid.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 2
        assert violations[0].rule_id == "MD029"
        assert violations[0].line == 4
        assert "expected 1, found 3" in violations[0].message
        assert violations[1].line == 5
        assert "expected 1, found 2" in violations[1].message

    def test_no_lists(self, rule: MD029) -> None:
        """Document without lists."""
        config = MD029Config(style="one")
        content = load_fixture("md029", "no_lists.md")
        doc = Document(Path("no_lists.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_ordered_style_valid(self, rule: MD029) -> None:
        """Valid sequential numbering with ordered style."""
        config = MD029Config(style="ordered")
        content = load_fixture("md029", "ordered_valid.md")
        doc = Document(Path("ordered_valid.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_ordered_style_invalid(self, rule: MD029) -> None:
        """Invalid prefixes with ordered style (all 1s)."""
        config = MD029Config(style="ordered")
        content = load_fixture("md029", "valid.md")
        doc = Document(Path("valid.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 2
        assert "expected 2" in violations[0].message
        assert "expected 3" in violations[1].message

    def test_ordered_style_zero_start_valid(self, rule: MD029) -> None:
        """Valid 0-starting sequential list with ordered style."""
        config = MD029Config(style="ordered")
        content = load_fixture("md029", "ordered_zero_start.md")
        doc = Document(Path("ordered_zero_start.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_ordered_style_zero_start_invalid(self, rule: MD029) -> None:
        """Zero-repeat list is invalid with ordered style (expects 0/1/2)."""
        config = MD029Config(style="ordered")
        content = load_fixture("md029", "zero_repeat.md")
        doc = Document(Path("zero_repeat.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 2
        assert "expected 1, found 0" in violations[0].message
        assert "expected 2, found 0" in violations[1].message

    def test_one_style_invalid_ordered(self, rule: MD029) -> None:
        """Invalid sequential numbering with one style."""
        config = MD029Config(style="one")
        content = load_fixture("md029", "ordered_valid.md")
        doc = Document(Path("ordered_valid.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 2
        assert "expected 1" in violations[0].message

    def test_zero_style_valid(self, rule: MD029) -> None:
        """Valid zero prefixes with zero style."""
        config = MD029Config(style="zero")
        content = load_fixture("md029", "zero_valid.md")
        doc = Document(Path("zero_valid.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_one_or_ordered_accepts_one(self, rule: MD029) -> None:
        """one_or_ordered style accepts all 1s."""
        config = MD029Config(style="one_or_ordered")
        content = load_fixture("md029", "valid.md")
        doc = Document(Path("valid.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_one_or_ordered_accepts_ordered(self, rule: MD029) -> None:
        """one_or_ordered style accepts sequential numbering."""
        config = MD029Config(style="one_or_ordered")
        content = load_fixture("md029", "ordered_valid.md")
        doc = Document(Path("ordered_valid.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_one_or_ordered_accepts_zero_start_ordered(self, rule: MD029) -> None:
        """one_or_ordered style accepts 0-starting sequential numbering."""
        config = MD029Config(style="one_or_ordered")
        content = load_fixture("md029", "ordered_zero_start.md")
        doc = Document(Path("ordered_zero_start.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_one_or_ordered_rejects_inconsistent(self, rule: MD029) -> None:
        """one_or_ordered style rejects inconsistent numbering (1/3/2)."""
        config = MD029Config(style="one_or_ordered")
        content = load_fixture("md029", "invalid.md")
        doc = Document(Path("invalid.md"), content)

        violations = rule.check(doc, config)

        # Detected as ordered (second item 3 != 1), expects 1/2/3
        assert len(violations) == 2
        assert violations[0].line == 4
        assert "expected 2, found 3" in violations[0].message
        assert violations[1].line == 5
        assert "expected 3, found 2" in violations[1].message

    def test_one_or_ordered_rejects_zero_repeat(self, rule: MD029) -> None:
        """one_or_ordered rejects 0/0/0 (detected as ordered, expects 0/1/2)."""
        config = MD029Config(style="one_or_ordered")
        content = load_fixture("md029", "zero_repeat.md")
        doc = Document(Path("zero_repeat.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 2
        assert violations[0].line == 4
        assert "expected 1, found 0" in violations[0].message
        assert violations[1].line == 5
        assert "expected 2, found 0" in violations[1].message

    def test_one_or_ordered_rejects_arbitrary_start(self, rule: MD029) -> None:
        """one_or_ordered reports a start above 1, and later items count up from the start."""
        config = MD029Config(style="one_or_ordered")
        content = load_fixture("md029", "arbitrary_start.md")
        doc = Document(Path("arbitrary_start.md"), content)

        violations = rule.check(doc, config)

        # Detected as ordered (second item 6 != 1); 6 and 7 follow on from 5
        assert len(violations) == 1
        assert "expected 1, found 5" in violations[0].message

    def test_nested_lists(self, rule: MD029) -> None:
        """Nested lists with consistent prefixes."""
        config = MD029Config(style="one")
        content = load_fixture("md029", "nested.md")
        doc = Document(Path("nested.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_single_item_list(self, rule: MD029) -> None:
        """Single-item lists are valid with one_or_ordered."""
        config = MD029Config(style="one_or_ordered")
        content = load_fixture("md029", "single_item.md")
        doc = Document(Path("single_item.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_single_item_list_invalid(self, rule: MD029) -> None:
        """Single-item list with prefix > 1 is invalid with one_or_ordered."""
        config = MD029Config(style="one_or_ordered")
        content = load_fixture("md029", "single_item_invalid.md")
        doc = Document(Path("single_item_invalid.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert "expected 1, found 5" in violations[0].message

    def test_multiple_separate_lists(self, rule: MD029) -> None:
        """Multiple separate lists are each validated independently."""
        config = MD029Config(style="one")
        content = load_fixture("md029", "multiple_lists.md")
        doc = Document(Path("multiple_lists.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_blockquoted_lists(self, rule: MD029) -> None:
        """Lists inside blockquotes are checked like top-level lists."""
        config = MD029Config()
        content = load_fixture("md029", "blockquote.md")
        doc = Document(Path("blockquote.md"), content)

        violations = rule.check(doc, config)

        assert [(v.line, v.message) for v in violations] == [
            (5, "Ordered list item prefix: expected 1, found 3"),
            (11, "Ordered list item prefix: expected 3, found 4"),
            (15, "Ordered list item prefix: expected 3, found 5"),
        ]

    def test_list_starting_on_parent_line(self, rule: MD029) -> None:
        """An item sharing its line with the parent item's marker is part of the list."""
        config = MD029Config()
        content = load_fixture("md029", "same_line_nested.md")
        doc = Document(Path("same_line_nested.md"), content)

        violations = rule.check(doc, config)

        assert [(v.line, v.message) for v in violations] == [
            (5, "Ordered list item prefix: expected 3, found 4"),
        ]

    def test_default_style_is_one_or_ordered(self) -> None:
        """Default config uses one_or_ordered style."""
        config = MD029Config()

        assert config.style == "one_or_ordered"


class TestMD029Fix:
    @pytest.fixture
    def rule(self) -> MD029:
        return MD029()

    def test_fix_one_style_corrects_invalid(self, rule: MD029) -> None:
        """Fix converts inconsistent prefixes to all 1s with one style."""
        config = MD029Config(style="one")
        content = load_fixture("md029", "invalid.md")
        doc = Document(Path("test.md"), content)

        result = rule.fix(doc, config)

        assert result is not None
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_fix_one_style_returns_none_for_valid(self, rule: MD029) -> None:
        """Fix returns None when content already uses one style."""
        config = MD029Config(style="one")
        content = load_fixture("md029", "valid.md")
        doc = Document(Path("test.md"), content)

        result = rule.fix(doc, config)

        assert result is None

    def test_fix_ordered_style_corrects_all_ones(self, rule: MD029) -> None:
        """Fix converts all-1s list to sequential numbering with ordered style."""
        config = MD029Config(style="ordered")
        content = load_fixture("md029", "valid.md")
        doc = Document(Path("test.md"), content)

        result = rule.fix(doc, config)

        assert result is not None
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_fix_ordered_style_returns_none_for_valid(self, rule: MD029) -> None:
        """Fix returns None when content already uses ordered style."""
        config = MD029Config(style="ordered")
        content = load_fixture("md029", "ordered_valid.md")
        doc = Document(Path("test.md"), content)

        result = rule.fix(doc, config)

        assert result is None

    def test_fix_ordered_style_preserves_zero_start(self, rule: MD029) -> None:
        """Fix returns None for valid zero-start ordered list."""
        config = MD029Config(style="ordered")
        content = load_fixture("md029", "ordered_zero_start.md")
        doc = Document(Path("test.md"), content)

        result = rule.fix(doc, config)

        assert result is None

    def test_fix_ordered_style_corrects_zero_repeat(self, rule: MD029) -> None:
        """Fix converts 0/0/0 to 0/1/2 with ordered style."""
        config = MD029Config(style="ordered")
        content = load_fixture("md029", "zero_repeat.md")
        doc = Document(Path("test.md"), content)

        result = rule.fix(doc, config)

        assert result is not None
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_fix_zero_style_corrects_invalid(self, rule: MD029) -> None:
        """Fix converts the prefixes after the first to 0 with zero style."""
        config = MD029Config(style="zero")
        content = load_fixture("md029", "invalid.md")
        doc = Document(Path("test.md"), content)

        result = rule.fix(doc, config)

        assert result is not None
        assert "0. Second item\n0. Third item\n" in result
        # The first item's 1 sets the rendered start, so it stays and is still reported.
        fixed_doc = Document(Path("test.md"), result)
        assert [v.line for v in rule.check(fixed_doc, config)] == [3]

    def test_fix_zero_style_returns_none_for_valid(self, rule: MD029) -> None:
        """Fix returns None when content already uses zero style."""
        config = MD029Config(style="zero")
        content = load_fixture("md029", "zero_valid.md")
        doc = Document(Path("test.md"), content)

        result = rule.fix(doc, config)

        assert result is None

    def test_fix_one_or_ordered_corrects_inconsistent(self, rule: MD029) -> None:
        """Fix corrects inconsistent numbering with one_or_ordered style."""
        config = MD029Config(style="one_or_ordered")
        content = load_fixture("md029", "invalid.md")
        doc = Document(Path("test.md"), content)

        result = rule.fix(doc, config)

        assert result is not None
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_fix_one_or_ordered_returns_none_for_valid_one(self, rule: MD029) -> None:
        """Fix returns None for valid one-style list with one_or_ordered."""
        config = MD029Config(style="one_or_ordered")
        content = load_fixture("md029", "valid.md")
        doc = Document(Path("test.md"), content)

        result = rule.fix(doc, config)

        assert result is None

    def test_fix_one_or_ordered_returns_none_for_valid_ordered(self, rule: MD029) -> None:
        """Fix returns None for valid ordered-style list with one_or_ordered."""
        config = MD029Config(style="one_or_ordered")
        content = load_fixture("md029", "ordered_valid.md")
        doc = Document(Path("test.md"), content)

        result = rule.fix(doc, config)

        assert result is None

    def test_fix_one_or_ordered_corrects_arbitrary_start(self, rule: MD029) -> None:
        """Fix leaves a list's start alone, since it changes the rendered numbers."""
        config = MD029Config(style="one_or_ordered")
        content = load_fixture("md029", "arbitrary_start.md")
        doc = Document(Path("test.md"), content)

        assert rule.fix(doc, config) is None
        assert len(rule.check(doc, config)) == 1

    def test_fix_continued_list_keeps_start(self, rule: MD029) -> None:
        """A list continued after a paragraph keeps its start; later items follow on from it."""
        config = MD029Config(style="one_or_ordered")
        content = load_fixture("md029", "continued_list.md")
        doc = Document(Path("test.md"), content)
        assert [(v.line, v.message) for v in rule.check(doc, config)] == [
            (8, "Ordered list item prefix: expected 1, found 3"),
            (10, "Ordered list item prefix: expected 5, found 6"),
        ]

        result = rule.fix(doc, config)

        assert result == content.replace("6. Fifth step", "5. Fifth step")
        fixed_doc = Document(Path("test.md"), result)
        assert [v.line for v in rule.check(fixed_doc, config)] == [8]
        assert rule.fix(fixed_doc, config) is None

    def test_fix_one_or_ordered_corrects_zero_repeat(self, rule: MD029) -> None:
        """Fix corrects 0/0/0 to 0/1/2 with one_or_ordered style."""
        config = MD029Config(style="one_or_ordered")
        content = load_fixture("md029", "zero_repeat.md")
        doc = Document(Path("test.md"), content)

        result = rule.fix(doc, config)

        assert result is not None
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_fix_nested_lists(self, rule: MD029) -> None:
        """Fix returns None for valid nested lists."""
        config = MD029Config(style="one")
        content = load_fixture("md029", "nested.md")
        doc = Document(Path("test.md"), content)

        result = rule.fix(doc, config)

        assert result is None

    def test_fix_no_lists(self, rule: MD029) -> None:
        """Fix returns None for document with no lists."""
        config = MD029Config(style="one")
        content = load_fixture("md029", "no_lists.md")
        doc = Document(Path("test.md"), content)

        result = rule.fix(doc, config)

        assert result is None

    def test_fix_preserves_indentation(self, rule: MD029) -> None:
        """Fix preserves leading indentation on list items."""
        config = MD029Config(style="one")
        content = "   1. Indented item\n   3. Another indented item\n"
        doc = Document(Path("test.md"), content)

        result = rule.fix(doc, config)

        assert result is not None
        assert "   1. Indented item\n" in result
        assert "   1. Another indented item\n" in result

    def test_fix_multiple_lists(self, rule: MD029) -> None:
        """Fix returns None for valid multiple separate lists."""
        config = MD029Config(style="one")
        content = load_fixture("md029", "multiple_lists.md")
        doc = Document(Path("test.md"), content)

        result = rule.fix(doc, config)

        assert result is None

    def test_fix_single_item_invalid(self, rule: MD029) -> None:
        """A single item's number is the list's start, so it is reported but not changed."""
        config = MD029Config(style="one_or_ordered")
        content = load_fixture("md029", "single_item_invalid.md")
        doc = Document(Path("test.md"), content)

        assert rule.fix(doc, config) is None
        assert len(rule.check(doc, config)) == 1

    def test_fix_preserves_space_padding(self, rule: MD029) -> None:
        """Fix keeps right-aligned prefixes aligned."""
        config = MD029Config(style="ordered")
        content = load_fixture("md029", "space_padded.md")
        doc = Document(Path("test.md"), content)

        result = rule.fix(doc, config)

        assert result is not None
        assert result.endswith(" 1. Item\n 2. Item\n 3. Item\n 4. Item\n")

    def test_fix_preserves_zero_padding(self, rule: MD029) -> None:
        """Fix keeps zero-padded prefixes zero-padded."""
        config = MD029Config(style="ordered")
        content = load_fixture("md029", "zero_padded.md")
        doc = Document(Path("test.md"), content)

        result = rule.fix(doc, config)

        assert result is not None
        assert result.endswith("01. Item\n02. Item\n03. Item\n04. Item\n")

    def test_fix_does_not_pad_unaligned_list(self, rule: MD029) -> None:
        """Fix adds no padding when the list was never aligned."""
        config = MD029Config(style="ordered")
        content = load_fixture("md029", "unpadded_mixed_widths.md")
        doc = Document(Path("test.md"), content)

        result = rule.fix(doc, config)

        assert result is not None
        assert result.endswith("1. Item\n2. Item\n3. Item\n4. Item\n")

    def test_fix_pads_aligned_list_for_one_style(self, rule: MD029) -> None:
        """Fix keeps alignment when collapsing an aligned list to all 1s."""
        config = MD029Config(style="one")
        content = load_fixture("md029", "space_padded.md")
        doc = Document(Path("test.md"), content)

        result = rule.fix(doc, config)

        assert result is not None
        assert result.endswith(" 1. Item\n 1. Item\n 1. Item\n 1. Item\n")

    @pytest.mark.parametrize(
        ("style", "expected"),
        [
            ("one", "01. A\n01.  B\n01. C\n\nText\n\n 8. A\n 1.  B\n 1. C\n"),
            ("ordered", "01. A\n02.  B\n03. C\n\nText\n\n 8. A\n 9.  B\n10. C\n"),
            ("zero", "01. A\n00.  B\n00. C\n\nText\n\n 8. A\n 0.  B\n 0. C\n"),
        ],
    )
    def test_fix_keeps_padding_when_marker_spacing_varies(
        self, rule: MD029, style: MD029Config.OlPrefix, expected: str
    ) -> None:
        """Numbers that end at the same column are aligned whatever follows the marker."""
        content = load_fixture("md029", "padded_varied_spacing.md")
        doc = Document(Path("test.md"), content)

        result = rule.fix(doc, MD029Config(style=style))

        assert result is not None
        assert result.endswith(expected)

    def test_fix_wider_number_takes_up_padding(self, rule: MD029) -> None:
        """A number that gets a digit uses the space before it, except in a nested list."""
        content = load_fixture("md029", "padded_growth.md")
        doc = Document(Path("test.md"), content)

        assert rule.fix(doc, MD029Config()) == (
            content.replace("\n 9. Ten", "\n10. Ten")
            .replace("\n  99. C", "\n 100. C")
            .replace("\n   9. Ten", "\n   10. Ten")
        )

    @pytest.mark.parametrize(
        ("style", "content", "expected"),
        [
            # Aligned on the left: a longer number stays where it starts
            ("ordered", " 9. A\n 10. B\n 9. C\n", " 9. A\n 10. B\n 11. C\n"),
            # No space to use up
            ("ordered", "9. A\n9. B\n", "9. A\n10. B\n"),
            # Padding "1" to the width of "10001" would make it indented code
            ("one", "10000. A\n10001.  B\n", "10000. A\n1.  B\n"),
            # Nested, so the numbers' alignment is not looked at
            ("one", "- A\n\n  10. B\n  11.  C\n", "- A\n\n  10. B\n  1.  C\n"),
            # The contents are aligned, but not the numbers
            ("one", "9.  A\n10. B\n", "9.  A\n 1. B\n"),
        ],
    )
    def test_fix_alignment_limits(
        self, rule: MD029, style: MD029Config.OlPrefix, content: str, expected: str
    ) -> None:
        doc = Document(Path("test.md"), content)

        assert rule.fix(doc, MD029Config(style=style)) == expected

    def test_fix_indents_below_wider_number(self, rule: MD029) -> None:
        """Lines that a wider number would push out of their item are indented to match."""
        content = load_fixture("md029", "wider_numbers.md")
        doc = Document(Path("test.md"), content)

        result = rule.fix(doc, MD029Config())

        assert result == load_fixture("md029", "wider_numbers_fixed.md")
        assert Document.render_html(result) == Document.render_html(content)

    @pytest.mark.parametrize(
        ("content", "expected"),
        [
            # A paragraph's later lines stay in the item
            ("9. A\n9. B\n   more\n", "9. A\n10. B\n   more\n"),
            # A narrower number leaves the content in the item
            ("1. A\n10. B\n\n    more\n", "1. A\n2. B\n\n    more\n"),
            # Indented code has to move with the content, in both directions
            ("1. A\n10. B\n\n        code\n", "1. A\n2. B\n\n       code\n"),
            ("9. A\n9. B\n\n       code\n", "9. A\n10. B\n\n        code\n"),
            ("9. A\n9.\n   text\n", "9. A\n10.\n    text\n"),
            # The first list's numbers use up their padding, so its content does not move
            (
                " 9. A\n 9. B\n\n    b\n\n---\n\n9. A\n9. B\n\n       code\n",
                " 9. A\n10. B\n\n    b\n\n---\n\n9. A\n10. B\n\n        code\n",
            ),
            # The quote opens inside the item, so its marker is not in front of the other lines
            ("9. A\n9. > q\n\n   p\n", "9. A\n10. > q\n\n    p\n"),
            # Moving the lines does not help, as the tab takes up the added space
            ("9. A\n9. B\n\n   ```\n\tx\n   ```\n", "9. A\n10. B\n\n   ```\n\tx\n   ```\n"),
        ],
    )
    def test_fix_moves_lines_only_if_needed(self, rule: MD029, content: str, expected: str) -> None:
        """Lines below a renumbered item move only if they have to and if that helps."""
        doc = Document(Path("test.md"), content)

        assert rule.fix(doc, MD029Config(style="ordered")) == expected

    def test_fix_blockquoted_lists(self, rule: MD029) -> None:
        """Fix renumbers items inside blockquotes and keeps the quote markers."""
        config = MD029Config()
        content = load_fixture("md029", "blockquote.md")
        doc = Document(Path("test.md"), content)

        result = rule.fix(doc, config)

        assert result is not None
        assert result == (
            content.replace("> 3. Three", "> 1. Three")
            .replace("> 4) Fourth", "> 3) Fourth")
            .replace(">5. Tight", ">3. Tight")
        )
        assert rule.fix(Document(Path("test.md"), result), config) is None

    def test_fix_list_starting_on_parent_line(self, rule: MD029) -> None:
        """Fix renumbers an item whose list starts on the parent item's line."""
        config = MD029Config()
        content = load_fixture("md029", "same_line_nested.md")
        doc = Document(Path("test.md"), content)

        result = rule.fix(doc, config)

        assert result is not None
        assert result.endswith("- 1. First\n  2. Second\n  3. Fourth\n")
        assert rule.fix(Document(Path("test.md"), result), config) is None

    def test_fix_renumbers_parent_on_nested_list_line(self, rule: MD029) -> None:
        """Fix renumbers a parent item whose line also starts a nested list, keeping its start."""
        config = MD029Config(style="one")
        content = load_fixture("md029", "nested_on_one_line.md")
        doc = Document(Path("test.md"), content)

        result = rule.fix(doc, config)

        assert result == content.replace("9. 3. b", "1. 3. b")

    def test_fixable_property(self, rule: MD029) -> None:
        """Rule reports as fixable."""
        assert rule.fixable is True

    def test_footnotes(self, rule: MD029) -> None:
        """The marker of a footnote can come before a list number."""
        content = load_fixture("md029", "footnotes.md")
        doc = Document(Path("footnotes.md"), content)

        assert [v.line for v in rule.check(doc, MD029Config())] == [6]
        assert rule.fix(doc, MD029Config()) == content.replace("3. next", "2. next")

    def test_alignment_is_checked_per_list(
        self, rule: MD029, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Comparing all items again for each one took long in long lists."""
        checked = 0
        numbers_aligned = MD029._numbers_aligned

        def counting_numbers_aligned(items: list) -> bool:
            nonlocal checked
            checked += 1
            return numbers_aligned(items)

        monkeypatch.setattr(MD029, "_numbers_aligned", staticmethod(counting_numbers_aligned))
        doc = Document(Path("test.md"), "1. a\n2. b\n" + "2. c\n" * 100)

        result = rule.fix(doc, MD029Config())

        assert result is not None
        assert result.endswith("\n102. c\n")
        assert checked <= 2
