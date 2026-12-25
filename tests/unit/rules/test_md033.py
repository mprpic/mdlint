from pathlib import Path

import pytest

from mdlint.document import Document
from mdlint.rules.md033 import MD033, MD033Config
from tests.conftest import load_fixture


class TestMD033:
    @pytest.fixture
    def rule(self) -> MD033:
        return MD033()

    @pytest.fixture
    def config(self) -> MD033Config:
        return MD033Config()

    def test_valid_document(self, rule: MD033, config: MD033Config) -> None:
        """Valid document passes the rule."""
        content = load_fixture("md033", "valid.md")
        doc = Document(Path("valid.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_invalid_document(self, rule: MD033, config: MD033Config) -> None:
        """Invalid document triggers violations."""
        content = load_fixture("md033", "invalid.md")
        doc = Document(Path("invalid.md"), content)

        violations = rule.check(doc, config)

        # Only opening tags are flagged, not closing tags
        assert len(violations) == 3
        assert violations[0].rule_id == "MD033"
        assert violations[0].line == 3
        assert "div" in violations[0].message
        assert violations[1].line == 5
        assert "span" in violations[1].message
        assert violations[2].line == 7
        assert "p" in violations[2].message

    def test_allowed_elements(self, rule: MD033) -> None:
        """Allowed elements do not trigger violations."""
        content = load_fixture("md033", "allowed_elements.md")
        doc = Document(Path("allowed_elements.md"), content)
        config = MD033Config(allowed_elements=["br"])

        violations = rule.check(doc, config)

        # Only the div should be flagged, not the br elements
        assert len(violations) == 1
        assert "div" in violations[0].message

    def test_allowed_elements_case_insensitive(self, rule: MD033) -> None:
        """Allowed elements are matched case-insensitively."""
        content = "<BR>Line break"
        doc = Document(Path("test.md"), content)
        config = MD033Config(allowed_elements=["br"])

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_html_block(self, rule: MD033, config: MD033Config) -> None:
        """HTML blocks are detected."""
        content = """\
# Test

<div>
Block HTML
</div>
"""
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) >= 1
        assert violations[0].rule_id == "MD033"

    def test_html_inline(self, rule: MD033, config: MD033Config) -> None:
        """Inline HTML is detected."""
        content = "Text with <strong>inline HTML</strong> inside."
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        # Only opening tag is flagged, not closing tag
        assert len(violations) == 1
        assert "strong" in violations[0].message

    def test_self_closing_tags(self, rule: MD033, config: MD033Config) -> None:
        """Self-closing tags are detected."""
        content = "Line break here<br/>more text"
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert "br" in violations[0].message

    def test_html_in_code_block_ignored(self, rule: MD033, config: MD033Config) -> None:
        """HTML inside code blocks is not flagged."""
        content = """\
# Test

```html
<div>This is in a code block</div>
```
"""
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_html_comments_ignored(self, rule: MD033, config: MD033Config) -> None:
        """HTML comments are not flagged."""
        content = """\
# Test

<!-- This is a comment -->

Some text.
"""
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_multiple_allowed_elements(self, rule: MD033) -> None:
        """Multiple allowed elements work correctly."""
        content = """\
<br>
<hr>
<div>Not allowed</div>
"""
        doc = Document(Path("test.md"), content)
        config = MD033Config(allowed_elements=["br", "hr"])

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert "div" in violations[0].message

    def test_default_config(self) -> None:
        """Test default configuration values."""
        config = MD033Config()

        assert config.allowed_elements == []
        assert config.table_allowed_elements is None

    def test_violation_context(self, rule: MD033, config: MD033Config) -> None:
        """Violations include the line content as context."""
        content = "<div>Inline HTML</div>"
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) > 0
        assert violations[0].context == content

    def test_closing_tags_not_reported_separately(self, rule: MD033) -> None:
        """Closing tags are reported for completeness."""
        content = "<div>content</div>"
        doc = Document(Path("test.md"), content)
        config = MD033Config(allowed_elements=["div"])

        violations = rule.check(doc, config)

        # Both opening and closing div tags should be allowed
        assert len(violations) == 0

    def test_multiline_html_comment_ignored(self, rule: MD033, config: MD033Config) -> None:
        """HTML tags inside multi-line and single-line comments are not flagged."""
        content = load_fixture("md033", "multiline_comment.md")
        doc = Document(Path("multiline_comment.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_comment_boundary_tags(self, rule: MD033, config: MD033Config) -> None:
        """Tags on same line as comment boundaries are correctly handled."""
        content = load_fixture("md033", "comment_boundary.md")
        doc = Document(Path("comment_boundary.md"), content)

        violations = rule.check(doc, config)

        # Line 1: <!-- comment --><div>after comment</div> — div flagged at col 17
        # Line 2: <b>before comment</b> <!-- — b flagged at col 1
        # Line 3: <div>not real</div> — starts an HTML block, which ends the paragraph the
        #   "<!--" is in, so no comment is open and div is flagged
        # Line 4: --> — comment close, not flagged
        # Line 5-6: multi-line comment, not flagged
        # Line 7: --> <span>after multiline close</span> — span flagged
        assert [(v.line, v.column, v.message) for v in violations] == [
            (1, 17, "Element <div> is not allowed"),
            (2, 1, "Element <b> is not allowed"),
            (3, 1, "Element <div> is not allowed"),
            (7, 5, "Element <span> is not allowed"),
        ]

    def test_html_in_inline_code_span_ignored(self, rule: MD033, config: MD033Config) -> None:
        """HTML inside inline code spans is not flagged."""
        content = load_fixture("md033", "inline_code.md")
        doc = Document(Path("inline_code.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_multiple_tags_on_same_line(self, rule: MD033, config: MD033Config) -> None:
        """Multiple opening tags on the same line are all flagged."""
        content = load_fixture("md033", "multiple_tags.md")
        doc = Document(Path("multiple_tags.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 2
        assert violations[0].column == 1
        assert "b" in violations[0].message
        assert violations[1].column == 4
        assert "i" in violations[1].message

    def test_hyphenated_element_names(self, rule: MD033, config: MD033Config) -> None:
        """Element names with hyphens, such as custom elements, are flagged."""
        content = load_fixture("md033", "hyphenated.md")
        doc = Document(Path("hyphenated.md"), content)

        violations = rule.check(doc, config)

        assert [(v.line, v.column, v.message) for v in violations] == [
            (3, 1, "Element <my-tag> is not allowed"),
            (5, 8, "Element <x-icon> is not allowed"),
            (5, 42, "Element <ui-card-v2> is not allowed"),
        ]

    def test_hyphenated_allowed_elements(self, rule: MD033) -> None:
        """Hyphenated element names can be allowed."""
        content = load_fixture("md033", "hyphenated.md")
        doc = Document(Path("hyphenated.md"), content)
        config = MD033Config(allowed_elements=["My-Tag", "x-icon"])

        violations = rule.check(doc, config)

        assert [v.message for v in violations] == ["Element <ui-card-v2> is not allowed"]

    def test_slash_after_name_not_a_tag(self, rule: MD033, config: MD033Config) -> None:
        """A "/" after the name that does not end the tag makes it text, not HTML."""
        content = load_fixture("md033", "slash_after_name.md")
        doc = Document(Path("slash_after_name.md"), content)

        violations = rule.check(doc, config)

        assert [(v.line, v.column, v.message) for v in violations] == [
            (5, 14, "Element <br> is not allowed"),
            (5, 24, "Element <img> is not allowed"),
        ]

    def test_slash_after_name_allowed_elements(self, rule: MD033) -> None:
        """Self-closing tags still match the allowed elements."""
        content = load_fixture("md033", "slash_after_name.md")
        doc = Document(Path("slash_after_name.md"), content)
        config = MD033Config(allowed_elements=["br", "img"])

        assert rule.check(doc, config) == []

    def test_space_after_bracket_not_a_tag(self, rule: MD033, config: MD033Config) -> None:
        """Whitespace after "<" makes it text, so "< div>" is not an element."""
        content = load_fixture("md033", "space_after_bracket.md")
        doc = Document(Path("space_after_bracket.md"), content)

        violations = rule.check(doc, config)

        assert [(v.line, v.column, v.message) for v in violations] == [
            (5, 24, "Element <br> is not allowed"),
            (9, 16, "Element <br> is not allowed"),
        ]

    def test_space_after_bracket_allowed_elements(self, rule: MD033) -> None:
        """Real tags beside "< br>" text still follow both allowed lists."""
        content = load_fixture("md033", "space_after_bracket.md")
        doc = Document(Path("space_after_bracket.md"), content)

        assert rule.check(doc, MD033Config(allowed_elements=["br"])) == []
        violations = rule.check(doc, MD033Config(table_allowed_elements=["br"]))
        assert [(v.line, v.column) for v in violations] == [(5, 24)]

    def test_angle_bracket_destination_not_html(self, rule: MD033, config: MD033Config) -> None:
        """A link destination in angle brackets is not HTML, even if it reads like a tag."""
        content = load_fixture("md033", "angle_destination.md")
        doc = Document(Path("angle_destination.md"), content)

        violations = rule.check(doc, config)

        assert [(v.line, v.column, v.message) for v in violations] == [
            (12, 10, "Element <img> is not allowed"),
            (14, 16, "Element <img> is not allowed"),
        ]

    def test_autolinks_not_flagged(self, rule: MD033, config: MD033Config) -> None:
        """Autolinks in angle brackets are not flagged as HTML elements."""
        content = load_fixture("md033", "autolinks.md")
        doc = Document(Path("autolinks.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_table_allowed_elements(self, rule: MD033) -> None:
        """table_allowed_elements allows specific elements only in tables."""
        content = load_fixture("md033", "table.md")
        doc = Document(Path("table.md"), content)
        config = MD033Config(table_allowed_elements=["br"])

        violations = rule.check(doc, config)

        # In table: br allowed, div not allowed
        # Outside: nothing allowed (allowed_elements is empty)
        assert len(violations) == 3
        assert violations[0].line == 4
        assert "div" in violations[0].message
        assert violations[1].line == 6
        assert "br" in violations[1].message
        assert violations[2].line == 7
        assert "div" in violations[2].message

    def test_table_allowed_elements_defaults_to_allowed(self, rule: MD033) -> None:
        """table_allowed_elements falls back to allowed_elements when not set."""
        content = load_fixture("md033", "table.md")
        doc = Document(Path("table.md"), content)
        config = MD033Config(allowed_elements=["br", "div"])

        violations = rule.check(doc, config)

        # table_allowed_elements is None, so falls back to allowed_elements
        assert len(violations) == 0

    def test_table_allowed_elements_independent_from_allowed(self, rule: MD033) -> None:
        """table_allowed_elements and allowed_elements are independent."""
        content = load_fixture("md033", "table.md")
        doc = Document(Path("table.md"), content)
        config = MD033Config(
            allowed_elements=["div"],
            table_allowed_elements=["br"],
        )

        violations = rule.check(doc, config)

        # In table: br allowed, div not allowed
        # Outside: div allowed, br not allowed
        assert len(violations) == 2
        assert violations[0].line == 4
        assert "div" in violations[0].message
        assert violations[1].line == 6
        assert "br" in violations[1].message

    def test_front_matter_ignored(self, rule: MD033, config: MD033Config) -> None:
        """Front matter is metadata, not Markdown content, so tags in it are not flagged."""
        content = load_fixture("md033", "front_matter.md")
        doc = Document(Path("front_matter.md"), content)

        violations = rule.check(doc, config)

        assert violations == []

    def test_escaped_tag_ignored(self, rule: MD033, config: MD033Config) -> None:
        """An escaped ``<`` is literal text; an escaped backslash before it is not."""
        content = load_fixture("md033", "escaped.md")
        doc = Document(Path("escaped.md"), content)

        violations = rule.check(doc, config)

        assert [(v.line, v.column, v.message) for v in violations] == [
            (5, 24, "Element <span> is not allowed"),
        ]

    def test_link_title_not_html(self, rule: MD033, config: MD033Config) -> None:
        """A tag inside a link or reference definition title is text, not HTML."""
        content = load_fixture("md033", "link_title.md")
        doc = Document(Path("link_title.md"), content)

        violations = rule.check(doc, config)

        assert [(v.line, v.column, v.message) for v in violations] == [
            (17, 29, "Element <br> is not allowed"),
            (19, 29, "Element <u> is not allowed"),
            (19, 49, "Element <cite> is not allowed"),
        ]

    def test_link_title_allowed_elements(self, rule: MD033) -> None:
        """Allowed lists still apply to the real elements next to link titles."""
        content = load_fixture("md033", "link_title.md")
        doc = Document(Path("link_title.md"), content)
        config = MD033Config(allowed_elements=["u"], table_allowed_elements=["br"])

        violations = rule.check(doc, config)

        assert [(v.line, v.column) for v in violations] == [(19, 49)]

    def test_cdata_processing_instruction_declaration_ignored(
        self, rule: MD033, config: MD033Config
    ) -> None:
        """A tag inside CDATA, a processing instruction or a declaration is not an element."""
        content = load_fixture("md033", "opaque_html.md")
        doc = Document(Path("opaque_html.md"), content)

        violations = rule.check(doc, config)

        assert [(v.line, v.column, v.message) for v in violations] == [
            (15, 35, "Element <b> is not allowed"),
        ]

    def test_tag_in_quoted_attribute_value_ignored(self, rule: MD033, config: MD033Config) -> None:
        """A tag inside a quoted attribute value is part of the enclosing tag."""
        content = load_fixture("md033", "quoted_attribute.md")
        doc = Document(Path("quoted_attribute.md"), content)

        violations = rule.check(doc, config)

        assert [(v.line, v.column, v.message) for v in violations] == [
            (3, 1, "Element <div> is not allowed"),
            (5, 8, "Element <abbr> is not allowed"),
            (7, 8, "Element <abbr> is not allowed"),
            (11, 3, "Element <br> is not allowed"),
        ]

    def test_quoted_attribute_allowed_elements(self, rule: MD033) -> None:
        """Allowed lists match the enclosing tag, not the tags inside its attributes."""
        content = load_fixture("md033", "quoted_attribute.md")
        doc = Document(Path("quoted_attribute.md"), content)
        config = MD033Config(allowed_elements=["abbr"], table_allowed_elements=["br"])

        violations = rule.check(doc, config)

        assert [(v.line, v.column) for v in violations] == [(3, 1)]

    def test_unclosed_inline_opaque_html_does_not_hide_later_paragraphs(
        self, rule: MD033, config: MD033Config
    ) -> None:
        """A stray ``<?`` or ``<!--`` in prose does not hide HTML after a blank line."""
        content = load_fixture("md033", "unclosed_opaque_html.md")
        doc = Document(Path("unclosed_opaque_html.md"), content)

        violations = rule.check(doc, config)

        assert [(v.line, v.column, v.message) for v in violations] == [
            (5, 6, "Element <b> is not allowed"),
            (7, 7, "Element <b> is not allowed"),
            (11, 6, "Element <i> is not allowed"),
            (13, 5, "Element <i> is not allowed"),
        ]

    def test_tag_spanning_lines(self, rule: MD033, config: MD033Config) -> None:
        """A tag wrapped onto later lines is reported where it starts."""
        content = load_fixture("md033", "multiline_tag.md")
        doc = Document(Path("multiline_tag.md"), content)

        violations = rule.check(doc, config)

        assert [(v.line, v.column, v.message) for v in violations] == [
            (3, 1, "Element <table> is not allowed"),
            (4, 3, "Element <tr> is not allowed"),
            (5, 5, "Element <td> is not allowed"),
            (6, 7, "Element <a> is not allowed"),
            (13, 8, "Element <img> is not allowed"),
            (14, 15, "Element <kbd> is not allowed"),
            (15, 23, "Element <br> is not allowed"),
            (18, 12, "Element <span> is not allowed"),
            (21, 3, "Element <div> is not allowed"),
            (25, 1, "Element <div> is not allowed"),
            (26, 1, "Element <p> is not allowed"),
            (29, 19, "Element <i> is not allowed"),
            (42, 1, "Element <script> is not allowed"),
        ]

    def test_tag_spanning_lines_allowed_elements(self, rule: MD033) -> None:
        """Allowed lists apply to tags that span several lines."""
        content = load_fixture("md033", "multiline_tag.md")
        doc = Document(Path("multiline_tag.md"), content)
        config = MD033Config(
            allowed_elements=["table", "tr", "td", "a", "kbd", "br", "span", "div", "p", "script"]
        )

        violations = rule.check(doc, config)

        assert [(v.line, v.column) for v in violations] == [(13, 8), (29, 19)]

    def test_malformed_inline_tag_is_text(self, rule: MD033, config: MD033Config) -> None:
        """Malformed tags are text in inline content, but a browser reads them in HTML blocks."""
        content = load_fixture("md033", "malformed_tag.md")
        doc = Document(Path("malformed_tag.md"), content)

        violations = rule.check(doc, config)

        assert [(v.line, v.column, v.message) for v in violations] == [
            (5, 30, "Element <b> is not allowed"),
            (11, 1, "Element <div> is not allowed"),
            (12, 1, "Element <p> is not allowed"),
            (15, 1, "Element <div> is not allowed"),
            (16, 1, "Element <a> is not allowed"),
        ]

    def test_escaped_comment(self, rule: MD033, config: MD033Config) -> None:
        """Only what renders as a comment hides tags, but across blank lines if in a block."""
        content = load_fixture("md033", "escaped_comment.md")
        doc = Document(Path("escaped_comment.md"), content)

        violations = [(v.line, v.column, v.message) for v in rule.check(doc, config)]

        assert violations == [
            (3, 7, "Element <b> is not allowed"),
            (7, 5, "Element <b> is not allowed"),
            (9, 1, "Element <div> is not allowed"),
            (12, 25, "Element <b> is not allowed"),
        ]

    def test_comment_openers(self, rule: MD033, config: MD033Config) -> None:
        """Only what the parser or a browser reads as a comment hides the tags in it."""
        content = load_fixture("md033", "comment_openers.md")
        doc = Document(Path("comment_openers.md"), content)

        violations = rule.check(doc, config)

        assert [(v.line, v.column, v.message) for v in violations] == [
            (3, 7, "Element <b> is not allowed"),
            (7, 35, "Element <b> is not allowed"),
            (9, 47, "Element <b> is not allowed"),
            (9, 74, "Element <u> is not allowed"),
            (12, 11, "Element <b> is not allowed"),
            (14, 18, "Element <b> is not allowed"),
            (18, 9, "Element <b> is not allowed"),
            (20, 1, "Element <div> is not allowed"),
            (27, 1, "Element <p> is not allowed"),  # starts a block, so no comment is open
            (30, 41, "Element <b> is not allowed"),
            (30, 57, "Element <i> is not allowed"),
            (32, 35, "Element <b> is not allowed"),
        ]
