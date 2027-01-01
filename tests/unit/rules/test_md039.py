from pathlib import Path

import pytest

from mdlint.document import Document
from mdlint.rules.md039 import MD039, MD039Config
from tests.conftest import load_fixture


class TestMD039:
    @pytest.fixture
    def rule(self) -> MD039:
        return MD039()

    @pytest.fixture
    def config(self) -> MD039Config:
        return MD039Config()

    def test_valid_document(self, rule: MD039, config: MD039Config) -> None:
        """Valid document with properly formatted links passes the rule."""
        content = load_fixture("md039", "valid.md")
        doc = Document(Path("valid.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_invalid_document(self, rule: MD039, config: MD039Config) -> None:
        """Invalid document with spaces in link text triggers violations."""
        content = load_fixture("md039", "invalid.md")
        doc = Document(Path("invalid.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 4  # Leading, trailing, and both sides (counts as 2)
        assert violations[0].rule_id == "MD039"
        assert violations[0].rule_name == "no-space-in-links"

    def test_leading_space_detection(self, rule: MD039, config: MD039Config) -> None:
        """Leading space in link text is detected."""
        content = "[ link with leading space](https://example.com/)"
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert violations[0].line == 1
        assert violations[0].column == 1
        assert "leading" in violations[0].message.lower()

    def test_trailing_space_detection(self, rule: MD039, config: MD039Config) -> None:
        """Trailing space in link text is detected."""
        content = "[link with trailing space ](https://example.com/)"
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert violations[0].line == 1
        assert violations[0].column == 1
        assert "trailing" in violations[0].message.lower()

    def test_both_sides_spaces_detected(self, rule: MD039, config: MD039Config) -> None:
        """Spaces on both sides of link text are detected as two violations."""
        content = "[ spaces on both sides ](https://example.com/)"
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 2
        # Both violations should be on the same line
        assert violations[0].line == 1
        assert violations[1].line == 1

    def test_column_position_reported(self, rule: MD039, config: MD039Config) -> None:
        """Column position is correctly reported."""
        content = "Some text [ link](https://example.com/) more text"
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert violations[0].line == 1
        assert violations[0].column == 11  # Position of the opening bracket

    def test_multiple_links_on_same_line(self, rule: MD039, config: MD039Config) -> None:
        """Multiple problematic links on the same line are reported."""
        content = "[ first ](https://first.com/) and [ second ](https://second.com/)"
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        # 4 violations: 2 per link (leading + trailing)
        assert len(violations) == 4

    def test_code_blocks_ignored(self, rule: MD039, config: MD039Config) -> None:
        """Links in code blocks are ignored."""
        content = """\
```
[ link with space ](https://example.com/)
```
"""
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_inline_code_ignored(self, rule: MD039, config: MD039Config) -> None:
        """Links in inline code are ignored."""
        content = "Use `[ link ](url)` for example."
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_empty_document(self, rule: MD039, config: MD039Config) -> None:
        """Empty document has no violations."""
        content = ""
        doc = Document(Path("empty.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_context_includes_line_content(self, rule: MD039, config: MD039Config) -> None:
        """Violation context includes the full line content."""
        content = "Bad link: [ text ](https://example.com/)"
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 2
        assert violations[0].context == content

    def test_reference_links_checked(self, rule: MD039, config: MD039Config) -> None:
        """Reference style links are also checked."""
        content = "[ link text ][ref]\n\n[ref]: https://example.com"
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 2  # Leading and trailing

    def test_image_links_not_checked(self, rule: MD039, config: MD039Config) -> None:
        """Image alt text with spaces is not checked (matches reference implementations)."""
        content = "![ image alt ](image.png)"
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_no_violation_for_empty_link(self, rule: MD039, config: MD039Config) -> None:
        """Empty link text does not trigger violations."""
        content = "[](https://example.com/)"
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_multiple_spaces_detected(self, rule: MD039, config: MD039Config) -> None:
        """Multiple leading/trailing spaces are detected."""
        content = "[   multiple spaces   ](https://example.com/)"
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 2  # Leading and trailing

    def test_fix_corrects_invalid(self, rule: MD039, config: MD039Config) -> None:
        """Fixing invalid content strips spaces from link text."""
        content = load_fixture("md039", "invalid.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_fix_returns_none_for_valid(self, rule: MD039, config: MD039Config) -> None:
        """Fixing already-valid content returns None."""
        content = load_fixture("md039", "valid.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is None

    def test_fix_leading_space(self, rule: MD039, config: MD039Config) -> None:
        """Fix strips leading space from link text."""
        content = "[ link text](https://example.com/)"
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result == "[link text](https://example.com/)"

    def test_fix_trailing_space(self, rule: MD039, config: MD039Config) -> None:
        """Fix strips trailing space from link text."""
        content = "[link text ](https://example.com/)"
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result == "[link text](https://example.com/)"

    def test_fix_both_sides(self, rule: MD039, config: MD039Config) -> None:
        """Fix strips spaces from both sides of link text."""
        content = "[ link text ](https://example.com/)"
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result == "[link text](https://example.com/)"

    def test_fix_multiple_spaces(self, rule: MD039, config: MD039Config) -> None:
        """Fix strips multiple spaces from link text."""
        content = "[   multiple spaces   ](https://example.com/)"
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result == "[multiple spaces](https://example.com/)"

    def test_fix_multiple_links_on_same_line(self, rule: MD039, config: MD039Config) -> None:
        """Fix handles multiple links on the same line."""
        content = "[ first ](https://first.com/) and [ second ](https://second.com/)"
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result == "[first](https://first.com/) and [second](https://second.com/)"

    def test_fix_does_not_alter_images(self, rule: MD039, config: MD039Config) -> None:
        """Fix does not modify image alt text."""
        content = "![ image alt ](image.png)"
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is None

    def test_valid_multiline_links(self, rule: MD039, config: MD039Config) -> None:
        """Multi-line links without spacing issues pass the rule."""
        content = load_fixture("md039", "valid_multiline.md")
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_invalid_multiline_links(self, rule: MD039, config: MD039Config) -> None:
        """Multi-line links with leading/trailing spaces are detected."""
        content = load_fixture("md039", "invalid_multiline.md")
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 2
        assert "leading" in violations[0].message.lower()
        assert "trailing" in violations[1].message.lower()

    def test_image_badges_in_link(self, rule: MD039, config: MD039Config) -> None:
        """Links containing image badges do not trigger false positives."""
        content = load_fixture("md039", "image_badges.md")
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        # Only the last link has actual leading/trailing spaces around the badge
        assert len(violations) == 2
        assert "leading" in violations[0].message.lower()
        assert "trailing" in violations[1].message.lower()
        assert violations[0].line == 7

    def test_fix_reference_links(self, rule: MD039, config: MD039Config) -> None:
        """Fix handles reference style links."""
        content = "[ link text ][ref]\n\n[ref]: https://example.com"
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        assert "[link text]" in result
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_plain_brackets_before_link(self, rule: MD039, config: MD039Config) -> None:
        """Bracketed text that is not a link is skipped when locating the link."""
        content = load_fixture("md039", "plain_brackets_before_link.md")
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert [(v.line, v.column) for v in violations] == [
            (3, 16),
            (3, 16),
            (5, 27),
            (5, 27),
            (7, 29),
            (7, 29),
            (9, 5),
            (9, 5),
        ]

    def test_shortcut_label_matched_by_case_folding(self, rule: MD039, config: MD039Config) -> None:
        """A shortcut link whose label matches its definition only under case folding is checked."""
        content = load_fixture("md039", "case_folded_label.md")
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)
        result = rule.fix(doc, config)

        assert [(v.line, v.column) for v in violations] == [(3, 5), (3, 5)]
        assert result is not None
        assert result.splitlines()[2] == "See [Straße] for details."

    def test_fix_plain_brackets_before_link(self, rule: MD039, config: MD039Config) -> None:
        """Fix edits the link, not an earlier identical bracketed text."""
        content = load_fixture("md039", "plain_brackets_before_link.md")
        doc = Document(Path("test.md"), content)

        result = rule.fix(doc, config)

        assert result is not None
        lines = result.splitlines()
        assert lines[2] == "Say [ hi ] and [hi](https://example.com/)."
        assert lines[4] == "Code `[ hi ](x)` precedes [hi](https://example.com/)."
        assert lines[6] == r"Escaped \[ hi ](x) precedes [hi](https://example.com/)."
        assert lines[8] == "See [docs] for details."
        assert rule.fix(Document(Path("test.md"), result), config) is None

    def test_fix_multiline_link(self, rule: MD039, config: MD039Config) -> None:
        """Fix strips spaces from link text that wraps across lines."""
        content = load_fixture("md039", "invalid_multiline.md")
        doc = Document(Path("test.md"), content)

        result = rule.fix(doc, config)

        assert result is not None
        assert rule.check(Document(Path("test.md"), result), config) == []
        assert rule.fix(Document(Path("test.md"), result), config) is None

    def test_escaped_characters_in_link_text(self, rule: MD039, config: MD039Config) -> None:
        """Links whose text contains backslash escapes are checked and fixed with escapes kept."""
        content = load_fixture("md039", "escaped_text.md")
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)
        result = rule.fix(doc, config)

        assert [(v.line, v.column, v.message) for v in violations] == [
            (3, 1, "Link text has trailing space(s)"),
            (5, 5, "Link text has leading space(s)"),
            (5, 39, "Link text has trailing space(s)"),
            (9, 1, "Link text has leading space(s)"),
            (9, 1, "Link text has trailing space(s)"),
        ]
        assert result is not None
        lines = result.splitlines()
        assert lines[2] == r"[\*foo\*](https://example.com/)"
        assert lines[4] == r"See [a\_b](https://example.com/) and [\[note\]][ref]."
        assert lines[6] == r"Plain [\*bar\*](https://example.com/) has no spaces."
        assert lines[8] == r"[\#tag\!]"
        assert rule.fix(Document(Path("test.md"), result), config) is None

    def test_tabs_in_link_text(self, rule: MD039, config: MD039Config) -> None:
        """Tabs at the edges of link text are detected and stripped like spaces."""
        content = load_fixture("md039", "tabs.md")
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)
        result = rule.fix(doc, config)

        assert [(v.line, v.column, v.message) for v in violations] == [
            (3, 1, "Link text has leading space(s)"),
            (5, 1, "Link text has trailing space(s)"),
            (7, 5, "Link text has leading space(s)"),
            (7, 5, "Link text has trailing space(s)"),
            (9, 1, "Link text has leading space(s)"),
        ]
        assert result is not None
        lines = result.splitlines()
        assert lines[2] == "[Tabbed leading](https://example.com/)"
        assert lines[4] == "[Tabbed trailing](https://example.com/)"
        assert (
            lines[6] == "See [mixed](https://example.com/) and [tab\tinside](https://example.com/)."
        )
        assert lines[8] == "[ref][ref]"
        assert rule.fix(Document(Path("test.md"), result), config) is None

    def test_text_the_parser_rewrites(self, rule: MD039, config: MD039Config) -> None:
        """Links are found and fixed in place when parsing changes how their text is written."""
        content = load_fixture("md039", "rewritten_text.md")
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)
        result = rule.fix(doc, config)

        assert [(v.line, v.column, v.message.split()[3]) for v in violations] == [
            (3, 5, "leading"),
            (3, 5, "trailing"),
            (5, 1, "trailing"),
            (8, 6, "leading"),
            (9, 37, "leading"),
            (9, 37, "trailing"),
            (12, 6, "leading"),
            (12, 6, "trailing"),
            (16, 21, "leading"),
            (16, 21, "trailing"),
        ]
        assert result is not None
        lines = result.split("\n")
        assert lines[2] == "See [a &amp; b](https://example.com/) here."
        assert lines[4:6] == ["[foo ", "bar](https://example.com/)"]
        assert lines[7:10] == [
            "> 1. [",
            ">    foo](https://example.com/) and [bar\\",
            "> baz](https://example.com/)",
        ]
        assert lines[11] == "Code [`` a ` ``](https://example.com/) with padding."
        assert lines[15] == r"| `[ a \| b ](c)` | [a \| b](c) |"
        assert lines[16:] == content.split("\n")[16:]
        assert rule.fix(Document(Path("test.md"), result), config) is None

    def test_fix_keeps_spaces_that_affect_rendering(self, rule: MD039, config: MD039Config) -> None:
        """Spaces that make a hard break or follow a backslash are reported but not removed."""
        content = load_fixture("md039", "unfixable_spaces.md")
        doc = Document(Path("test.md"), content)

        assert [v.line for v in rule.check(doc, config)] == [3, 6]
        assert rule.fix(doc, config) is None

    def test_fix_blank_text_after_brackets(self, rule: MD039, config: MD039Config) -> None:
        """Blank link text stays where emptying it could make a collapsed reference."""
        content = load_fixture("md039", "blank_text_after_brackets.md")
        doc = Document(Path("test.md"), content)

        assert sorted({v.line for v in rule.check(doc, config)}) == [3, 5, 8, 10, 12]
        assert rule.fix(doc, config) == content.replace("[ref] [ ]", "[ref] []").replace(
            "[ x ]", "[x]"
        )

    @pytest.mark.parametrize(
        ("content", "expected"),
        [
            ("\0 a\n[ b ](https://example.com/)", "\0 a\n[b](https://example.com/)"),  # NUL
            (
                "[a\\\\ ](https://example.com/)",
                "[a\\\\](https://example.com/)",
            ),  # escaped backslash
        ],
    )
    def test_fix_unusual_characters(
        self, rule: MD039, config: MD039Config, content: str, expected: str
    ) -> None:
        assert rule.fix(Document(Path("test.md"), content), config) == expected

    def test_fix_next_to_words(self, rule: MD039, config: MD039Config) -> None:
        """Spaces at the edge of link text move out of it only where a word touches the link."""
        doc = Document(Path("test.md"), load_fixture("md039", "next_to_words.md"))

        result = rule.fix(doc, config)

        assert result == load_fixture("md039", "next_to_words_fixed.md")
        assert rule.fix(Document(Path("test.md"), result), config) is None

    @pytest.mark.parametrize(
        ("content", "expected"),
        [
            pytest.param("([ ](url)word", "([](url) word", id="blank-text"),
            pytest.param("'[ab ](url\n\"T\")word'", "'[ab](url\n\"T\") word'", id="wrapped"),
        ],
    )
    def test_fix_word_after_link(
        self, rule: MD039, config: MD039Config, content: str, expected: str
    ) -> None:
        assert rule.fix(Document(Path("test.md"), content), config) == expected
