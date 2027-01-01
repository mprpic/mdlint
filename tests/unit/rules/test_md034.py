from pathlib import Path
from unittest.mock import Mock

import pytest

from mdlint.document import Document
from mdlint.rules.md034 import MD034, MD034Config
from tests.conftest import load_fixture


class TestMD034:
    @pytest.fixture
    def rule(self) -> MD034:
        return MD034()

    @pytest.fixture
    def config(self) -> MD034Config:
        return MD034Config()

    def test_valid_document(self, rule: MD034, config: MD034Config) -> None:
        """Valid document with properly formatted URLs passes the rule."""
        content = load_fixture("md034", "valid.md")
        doc = Document(Path("valid.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_invalid_document(self, rule: MD034, config: MD034Config) -> None:
        """Invalid document with bare URLs triggers violations."""
        content = load_fixture("md034", "invalid.md")
        doc = Document(Path("invalid.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 2
        assert violations[0].rule_id == "MD034"
        assert violations[0].rule_name == "no-bare-urls"

    def test_bare_http_url(self, rule: MD034, config: MD034Config) -> None:
        """Bare HTTP URL is detected."""
        content = "Visit http://example.com/ for more info."
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert violations[0].line == 1
        assert "http://example.com/" in violations[0].message

    def test_bare_https_url(self, rule: MD034, config: MD034Config) -> None:
        """Bare HTTPS URL is detected."""
        content = "Visit https://example.com/ for more info."
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert violations[0].line == 1

    def test_bare_email(self, rule: MD034, config: MD034Config) -> None:
        """Bare email address is detected."""
        content = "Contact user@example.com for help."
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert violations[0].line == 1
        assert "user@example.com" in violations[0].message

    def test_url_in_angle_brackets(self, rule: MD034, config: MD034Config) -> None:
        """URL in angle brackets is valid."""
        content = "Visit <https://example.com/> for more info."
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_email_in_angle_brackets(self, rule: MD034, config: MD034Config) -> None:
        """Email in angle brackets is valid."""
        content = "Contact <user@example.com> for help."
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_url_in_link_syntax(self, rule: MD034, config: MD034Config) -> None:
        """URL in markdown link syntax is valid."""
        content = "Visit [example](https://example.com/) for more info."
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_url_in_image_syntax(self, rule: MD034, config: MD034Config) -> None:
        """URL in image syntax is valid."""
        content = "![alt text](https://example.com/image.png)"
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_url_in_inline_code(self, rule: MD034, config: MD034Config) -> None:
        """URL in inline code is valid."""
        content = "Use `https://example.com/` in your config."
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_url_in_code_block(self, rule: MD034, config: MD034Config) -> None:
        """URL in fenced code block is valid."""
        content = """\
```
https://example.com/
```
"""
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_url_in_indented_code_block(self, rule: MD034, config: MD034Config) -> None:
        """URL in indented code block is valid."""
        content = """\
Some text:

    https://example.com/
"""
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_multiple_bare_urls(self, rule: MD034, config: MD034Config) -> None:
        """Multiple bare URLs on the same line are detected."""
        content = "Check https://one.com/ and https://two.com/ for info."
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 2

    def test_column_position(self, rule: MD034, config: MD034Config) -> None:
        """Column position is correctly reported."""
        content = "Visit https://example.com/ today."
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert violations[0].column == 7  # "Visit " is 6 chars, URL starts at 7

    def test_empty_document(self, rule: MD034, config: MD034Config) -> None:
        """Empty document has no violations."""
        content = ""
        doc = Document(Path("empty.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_context_includes_line_content(self, rule: MD034, config: MD034Config) -> None:
        """Violation context includes the full line content."""
        content = "Bare URL: https://example.com/"
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert violations[0].context == content

    def test_reference_definition_excluded(self, rule: MD034, config: MD034Config) -> None:
        """URL in reference link definition is valid."""
        content = "[example]: https://example.com/"
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_shortcut_link_excluded(self, rule: MD034, config: MD034Config) -> None:
        """Shortcut link syntax with URL is valid."""
        content = "[https://example.com/]"
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_ftp_url(self, rule: MD034, config: MD034Config) -> None:
        """Bare FTP URL is detected."""
        content = "Download from ftp://files.example.com/file.zip today."
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert "ftp://files.example.com/file.zip" in violations[0].message

    def test_url_in_html_attribute(self, rule: MD034, config: MD034Config) -> None:
        """URL inside HTML tag attribute is not flagged."""
        content = '<a href="https://example.com">link</a>'
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_url_in_html_img_src(self, rule: MD034, config: MD034Config) -> None:
        """URL inside HTML img src attribute is not flagged."""
        content = '<img src="https://example.com/img.png" alt="photo">'
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_url_between_html_tags(self, rule: MD034, config: MD034Config) -> None:
        """Bare URL between HTML tags is still flagged."""
        content = "<b>https://example.com</b>"
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1

    def test_trailing_period_stripped(self, rule: MD034, config: MD034Config) -> None:
        """Trailing period is stripped from URL in violation message."""
        content = "Visit https://example.com."
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert violations[0].message == "Bare URL used: https://example.com"

    def test_trailing_comma_stripped(self, rule: MD034, config: MD034Config) -> None:
        """Trailing comma is stripped from URL in violation message."""
        content = "See https://example.com, then continue."
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert violations[0].message == "Bare URL used: https://example.com"

    def test_trailing_semicolon_stripped(self, rule: MD034, config: MD034Config) -> None:
        """Trailing semicolon is stripped from URL in violation message."""
        content = "Link: https://example.com;"
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert violations[0].message == "Bare URL used: https://example.com"

    def test_url_with_balanced_parentheses(self, rule: MD034, config: MD034Config) -> None:
        """URL with balanced parentheses is fully captured."""
        content = "See https://en.wikipedia.org/wiki/Markdown_(markup) for info."
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert "https://en.wikipedia.org/wiki/Markdown_(markup)" in violations[0].message

    def test_url_with_path_no_trailing_paren(self, rule: MD034, config: MD034Config) -> None:
        """URL without parentheses in path is not affected."""
        content = "Visit https://example.com/path/to/page for info."
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert "https://example.com/path/to/page" in violations[0].message

    def test_email_with_plus(self, rule: MD034, config: MD034Config) -> None:
        """Email with plus addressing is detected."""
        content = "Contact user+tag@example.com for help."
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert "user+tag@example.com" in violations[0].message

    def test_fix_corrects_invalid(self, rule: MD034, config: MD034Config) -> None:
        """Fix wraps bare URLs and emails in angle brackets."""
        content = load_fixture("md034", "invalid.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_fix_returns_none_for_valid(self, rule: MD034, config: MD034Config) -> None:
        """Fix returns None when there are no bare URLs."""
        content = load_fixture("md034", "valid.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is None

    def test_fix_bare_url(self, rule: MD034, config: MD034Config) -> None:
        """Fix wraps a bare URL in angle brackets."""
        content = "Visit https://example.com/ for more info."
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result == "Visit <https://example.com/> for more info."

    def test_fix_bare_email(self, rule: MD034, config: MD034Config) -> None:
        """Fix wraps a bare email in angle brackets."""
        content = "Contact user@example.com for help."
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result == "Contact <user@example.com> for help."

    def test_fix_multiple_bare_urls(self, rule: MD034, config: MD034Config) -> None:
        """Fix wraps multiple bare URLs on the same line."""
        content = "Check https://one.com/ and https://two.com/ for info."
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result == "Check <https://one.com/> and <https://two.com/> for info."

    def test_fix_url_with_trailing_punctuation(self, rule: MD034, config: MD034Config) -> None:
        """Fix wraps URL and preserves trailing punctuation outside brackets."""
        content = "Visit https://example.com."
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result == "Visit <https://example.com>."

    def test_fix_preserves_code_blocks(self, rule: MD034, config: MD034Config) -> None:
        """Fix does not modify URLs inside code blocks."""
        content = "```\nhttps://example.com/\n```\n"
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is None

    def test_fix_preserves_inline_code(self, rule: MD034, config: MD034Config) -> None:
        """Fix does not modify URLs inside inline code."""
        content = "Use `https://example.com/` in your config."
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is None

    def test_fix_preserves_link_syntax(self, rule: MD034, config: MD034Config) -> None:
        """Fix does not modify URLs in markdown link syntax."""
        content = "Visit [example](https://example.com/) for more info."
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is None

    def test_fix_url_between_html_tags(self, rule: MD034, config: MD034Config) -> None:
        """Fix wraps bare URL between HTML tags."""
        content = "<b>https://example.com</b>"
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result == "<b><https://example.com></b>"

    def test_url_boundaries(self, rule: MD034, config: MD034Config) -> None:
        """Emphasis markers, mailto: and user info are split from or kept in the URL correctly."""
        content = load_fixture("md034", "url_boundaries.md")
        doc = Document(Path("url_boundaries.md"), content)

        violations = rule.check(doc, config)

        assert [(v.line, v.column, v.message) for v in violations] == [
            (3, 9, "Bare URL used: https://example.com"),
            (5, 6, "Bare URL used: mailto:user@example.com"),
            (9, 5, "Bare URL used: https://user@example.com/x"),
        ]

    def test_fix_url_boundaries(self, rule: MD034, config: MD034Config) -> None:
        """Fix wraps exactly the URL, once, without breaking emphasis or schemes."""
        content = load_fixture("md034", "url_boundaries.md")

        result = _fix_idempotent(rule, config, content)

        assert result is not None
        assert result.splitlines()[2::2] == [
            "Visit **<https://example.com>** now.",
            "Mail <mailto:user@example.com> now.",
            "Clone ssh://git@github.com/x now.",
            "See <https://user@example.com/x> now.",
            "See https://. now.",
        ]

    def test_email_domains(self, rule: MD034, config: MD034Config) -> None:
        """An email domain ends where GFM ends it, and one ending in no letter is no address."""
        content = load_fixture("md034", "email_domains.md")
        doc = Document(Path("email_domains.md"), content)

        violations = rule.check(doc, config)

        assert [(v.line, v.column, v.message) for v in violations] == [
            (3, 10, "Bare URL used: foo@instance.container.d"),
            (5, 11, "Bare URL used: foo@instance.container.d"),
            (7, 10, "Bare URL used: foo@a.b"),
            (9, 10, "Bare URL used: foo@a.b-c"),
            (11, 10, "Bare URL used: foo@a.b"),
        ]

    def test_fix_email_domains(self, rule: MD034, config: MD034Config) -> None:
        """Fix wraps the whole address GFM links, leaving a trailing "." outside."""
        content = load_fixture("md034", "email_domains.md")

        result = _fix_idempotent(rule, config, content)

        assert result is not None
        assert result.splitlines()[2:11:2] == [
            "Write to <foo@instance.container.d> for help.",
            "Write to (<foo@instance.container.d>) for help.",
            "Write to <foo@a.b>. for help.",
            "Write to <foo@a.b-c> for help.",
            "Write to <foo@a.b>..c for help.",
        ]
        assert result.splitlines()[11:] == content.splitlines()[11:]

    def test_fix_leaves_invalid_autolinks(self, rule: MD034, config: MD034Config) -> None:
        """An address that is no link in angle brackets is reported but not wrapped."""
        content = load_fixture("md034", "invalid_autolinks.md")
        doc = Document(Path("invalid_autolinks.md"), content)

        assert [v.line for v in rule.check(doc, config)] == [3, 5, 5, 7, 9, 11, 13]

        result = _fix_idempotent(rule, config, content)

        assert result is not None
        assert result.splitlines()[2::2] == [
            "Write to foo@a-.com for help.",
            "Write to foo@b.a-.com or <bar@example.com> for help.",
            f"Write to foo@{'a' * 64}.com for help.",
            f"Write to <foo@{'a' * 63}.com> for help.",
            "Write to <mailto:foo@a-.com> for help.",
            "Write to <-_%+.foo@example.com> for help.",
        ]

    def test_url_in_parentheses(self, rule: MD034, config: MD034Config) -> None:
        """A URL or email in parentheses in plain text is bare; one in a link destination is not."""
        content = load_fixture("md034", "parentheses.md")
        doc = Document(Path("parentheses.md"), content)

        violations = rule.check(doc, config)

        assert [(v.line, v.column, v.message) for v in violations] == [
            (3, 6, "Bare URL used: https://example.com"),
            (5, 2, "Bare URL used: https://rev.example.com"),
            (7, 6, "Bare URL used: https://en.wikipedia.org/wiki/Markdown_(markup)"),
            (9, 7, "Bare URL used: user@example.com"),
            (9, 29, "Bare URL used: mailto:user@example.com"),
            (11, 6, "Bare URL used: https://example.com/a"),
            (11, 36, "Bare URL used: https://example.com/b"),
            (21, 12, "Bare URL used: https://example.com/x"),
        ]

    def test_fix_url_in_parentheses(self, rule: MD034, config: MD034Config) -> None:
        """Fix keeps the enclosing parentheses outside the angle brackets."""
        content = load_fixture("md034", "parentheses.md")

        result = _fix_idempotent(rule, config, content)

        assert result is not None
        assert result.splitlines()[2::2] == [
            "See (<https://example.com>) here.",
            "(<https://rev.example.com>)[title]",
            "See (<https://en.wikipedia.org/wiki/Markdown_(markup)>) here.",
            "Mail (<user@example.com>) or (<mailto:user@example.com>) now.",
            "See (<https://example.com/a>). Then (<https://example.com/b>), done.",
            "A [link](https://example.com/link) and ![image](https://example.com/image.png).",
            "A [![badge](https://example.com/badge.svg)](https://example.com/repo) badge.",
            "A [link](https://example.com/wiki/Markdown_(markup)) with parentheses.",
            "A [][text](https://example.com/after-empty-brackets) link.",
            "See [a][b](<https://example.com/x>) here.",
            "See [a][c](https://example.com/y) here.",
            "[b]: https://example.com/b",
        ]

    def test_non_text_contexts_ignored(self, rule: MD034, config: MD034Config) -> None:
        """URLs that are not rendered as Markdown text, or are already linked, are not flagged."""
        content = load_fixture("md034", "non_text_contexts.md")
        doc = Document(Path("non_text_contexts.md"), content)

        assert rule.check(doc, config) == []
        assert _fix_idempotent(rule, config, content) is None

    def test_html_wrapping_across_lines(self, rule: MD034, config: MD034Config) -> None:
        """URLs in tags and comments that wrap lines are skipped; text that is not HTML is not."""
        content = load_fixture("md034", "html_across_lines.md")
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert [(v.line, v.column, v.message) for v in violations] == [
            (10, 45, "Bare URL used: https://example.com/bare"),
            (17, 13, "Bare URL used: https://example.com/not-a-tag"),
        ]

    def test_fix_html_wrapping_across_lines(self, rule: MD034, config: MD034Config) -> None:
        """Fix leaves wrapped tags intact and only wraps the bare URLs."""
        content = load_fixture("md034", "html_across_lines.md")

        result = _fix_idempotent(rule, config, content)

        assert result == content.replace(
            "https://example.com/bare.", "<https://example.com/bare>."
        ).replace("https://example.com/not-a-tag", "<https://example.com/not-a-tag>")

    def test_addresses_in_autolinks(self, rule: MD034, config: MD034Config) -> None:
        """Addresses anywhere in an autolink are linked; text that only looks like one is not."""
        content = load_fixture("md034", "autolinks.md")
        doc = Document(Path("autolinks.md"), content)

        violations = rule.check(doc, config)

        assert [(v.line, v.column, v.message) for v in violations] == [
            (12, 14, "Bare URL used: mailto:c@example.com"),
            (12, 35, "Bare URL used: d@example.com"),
            (14, 32, "Bare URL used: f@example.com"),
            (16, 13, "Bare URL used: https://example.com/bare"),
        ]

    def test_fix_after_backslash(self, rule: MD034, config: MD034Config) -> None:
        """An address is not wrapped after a backslash that would escape the bracket."""
        content = load_fixture("md034", "backslashes.md")
        doc = Document(Path("backslashes.md"), content)

        assert [v.line for v in rule.check(doc, config)] == [3, 3, 5, 7, 9]

        result = _fix_idempotent(rule, config, content)

        assert result is not None
        assert result.splitlines()[2::2] == [
            r"See \https://example.com/a and <https://example.com/b> now.",
            r"See \\<https://example.com/c> now.",
            r"Write to first\_last@example.com now.",
            r"> - See \\\https://example.com/d now.",
        ]

    def test_table_cells(self, rule: MD034, config: MD034Config) -> None:
        """An address or autolink ends with its table cell, but not at an escaped pipe."""
        content = load_fixture("md034", "table_cells.md")
        doc = Document(Path("table_cells.md"), content)

        violations = rule.check(doc, config)

        assert [(v.line, v.column, v.message) for v in violations] == [
            (3, 5, "Bare URL used: https://example.com/h"),
            (5, 3, "Bare URL used: https://example.com/a"),
            (6, 3, "Bare URL used: https://example.com/a"),
            (6, 25, "Bare URL used: https://example.com/b"),
            (7, 3, r"Bare URL used: https://example.com/a\|b"),
            (7, 57, "Bare URL used: https://example.com/b"),
            (8, 25, "Bare URL used: b@example.com"),
            (13, 16, "Bare URL used: https://example.com/a"),
            (15, 11, "Bare URL used: https://example.com/a|b"),
        ]

    def test_fix_table_cells(self, rule: MD034, config: MD034Config) -> None:
        """Fix keeps the angle brackets inside the cell."""
        content = load_fixture("md034", "table_cells.md")

        result = _fix_idempotent(rule, config, content)

        assert result == load_fixture("md034", "table_cells_fixed.md")

    def test_parsed_elements(self, rule: MD034, config: MD034Config) -> None:
        """Escaped brackets and elements of another table cell do not hide an address."""
        content = load_fixture("md034", "parsed_elements.md")
        doc = Document(Path("parsed_elements.md"), content)

        assert [(v.line, v.column) for v in rule.check(doc, config)] == [(3, 8), (7, 23)]

        result = _fix_idempotent(rule, config, content)

        assert result == content.replace(
            "https://example.com/a", "<https://example.com/a>"
        ).replace("https://example.com/b", "<https://example.com/b>")

    def test_nested_anchors(self, rule: MD034, config: MD034Config) -> None:
        """An anchor runs to the first closing tag, even if another one opens in it."""
        content = "<a href=x>https://a.com <a> https://b.com</a> https://c.com\n"

        violations = rule.check(Document(Path("test.md"), content), config)

        assert [v.column for v in violations] == [47]

    def test_blank_unicode_line(self, rule: MD034, config: MD034Config) -> None:
        """Some versions of the parser drop such a line from the paragraph it starts."""
        content = "\u00a0\nSee https://a.com now\n"

        assert _fix_idempotent(rule, config, content) == "\u00a0\nSee <https://a.com> now\n"

    def test_links_to_any_address(self, rule: MD034, config: MD034Config) -> None:
        """Links and definitions count as such even if a browser would not open the address."""
        content = load_fixture("md034", "any_address.md")
        doc = Document(Path("any_address.md"), content)

        assert [(v.line, v.column) for v in rule.check(doc, config)] == [(5, 8)]
        assert _fix_idempotent(rule, config, content) == content.replace(
            "bare https://example.com/", "bare <https://example.com/>"
        )

    def test_footnotes(self, rule: MD034, config: MD034Config) -> None:
        """A footnote that is only a URL shows it, unlike a link definition."""
        content = load_fixture("md034", "footnotes.md")
        doc = Document(Path("footnotes.md"), content)

        assert [(v.line, v.column) for v in rule.check(doc, config)] == [(5, 7), (8, 9), (10, 9)]
        fixed = rule.fix(doc, config)
        assert fixed is not None
        assert "[^1]: <https://example.com/one>\n" in fixed
        assert "    See <https://example.com/three>.\n" in fixed

    def test_address_ends(self, rule: MD034, config: MD034Config) -> None:
        """Entities and backslashes at the end are not part of an address."""
        content = load_fixture("md034", "address_ends.md")
        fixed = load_fixture("md034", "address_ends_fixed.md")

        assert _fix_idempotent(rule, config, content) == fixed

    def test_brackets_and_quotes(self, rule: MD034, config: MD034Config) -> None:
        """A bracket or quote ends an address only if its counterpart is not part of it."""
        content = load_fixture("md034", "brackets_and_quotes.md")
        doc = Document(Path("brackets_and_quotes.md"), content)

        urls = [(v.line, v.message.split("/", 3)[-1]) for v in rule.check(doc, config)]

        assert urls == [
            (3, "Two's_complement"),
            (4, "?tag[]=a&tag[]=b"),
            (5, "Set_(math_(sets))"),
            (6, "a"),
            (6, "b"),
            (6, "c"),
            (7, "Two's_complement"),
            (7, "(a)"),
            (8, "a"),
            (8, "b"),
            (12, "a[1]"),
            (12, "a[0][b]=1"),
            (13, "a(b"),
            (13, "a"),
            (14, "a"),
            (14, "c"),
            (15, "a"),
            (15, "a"),
            (15, "a"),
            (16, "?q="),
            (16, "a"),
            (17, "$(cat"),
            (17, "a"),
        ]

    def test_fix_brackets_and_quotes(self, rule: MD034, config: MD034Config) -> None:
        """Fix wraps whole addresses and leaves those alone whose end is not clear."""
        content = load_fixture("md034", "brackets_and_quotes.md")

        result = _fix_idempotent(rule, config, content)

        assert result == load_fixture("md034", "brackets_and_quotes_fixed.md")

    @pytest.mark.parametrize(
        ("before", "url", "after"),
        [
            ("[a](", "https://a.com/y", ") python"),
            ("[a](", "https://a.com/y_(b)", "),python"),
            ('<a href="', "https://a.com", '">python</a>'),
            ("<a href='", "https://a.com/it's", "'>python</a>"),
            ("<a href=", "https://a.com", ">python</a>"),
            ('"', "https://a.com", '","python"'),
            ("{'url':'", "https://a.com", "','python'}"),
            ("(f'", "https://a.com/", "',python)"),
            ("[a]: ", "https://a.com/?b[]=python", ""),
        ],
    )
    def test_find_urls_in_any_context(self, before: str, url: str, after: str) -> None:
        """MD044 uses this on source lines, so text after a URL must not count as part of it."""
        assert MD034.find_urls(before + url + after) == [(len(before), len(before + url))]

    @pytest.mark.parametrize(
        ("content", "fixed", "count"),
        [
            ("Ask me@a.com's team or me@b.com[^1].", "Ask <me@a.com>'s team or <me@b.com>[^1].", 2),
            ("https://a.com/,[b](c),https://d.com/", None, 2),
            ('https://a.com/"https://b.com/', None, 2),
            ("See https://a.com's docs", None, 1),
            ("See https://a.com/b[c d]", None, 1),
            ("See https://a.com/b[^1]\u2014so", None, 1),
            ("https://a.com/https://b.com/", "<https://a.com/https://b.com/>", 1),
            ("_'https://a.com/b'_ c", "_'<https://a.com/b>'_ c", 1),
            ('"https://a.com","https://b.com"', '"<https://a.com>","<https://b.com>"', 2),
            ("https://a.com/b[1] https://c.com", "https://a.com/b[1] <https://c.com>", 2),
            ("https://a.com/b[1]<br>https://c.com", "https://a.com/b[1]<br><https://c.com>", 2),
        ],
    )
    def test_fix_next_to_other_text(
        self, rule: MD034, config: MD034Config, content: str, fixed: str | None, count: int
    ) -> None:
        """Every address is reported, and the fix leaves those with an unclear end alone."""
        assert len(rule.check(Document(Path("test.md"), content), config)) == count
        assert _fix_idempotent(rule, config, content) == fixed

    def test_entity_inside_address(self, rule: MD034, config: MD034Config) -> None:
        """Only the entity at the end is cut off, not one in the middle of an address."""
        doc = Document(Path("test.md"), "See https://a.com/?x=1&amp;y=2&amp; now\n")

        assert [v.message for v in rule.check(doc, config)] == [
            "Bare URL used: https://a.com/?x=1&amp;y=2"
        ]

    def test_patterns_only_search_text_that_can_match(self, monkeypatch) -> None:
        """Text without "://" or "@" is not searched for a URL or an address."""
        url_pattern = Mock(wraps=MD034.URL_START_PATTERN)
        email_pattern = Mock(wraps=MD034.EMAIL_PATTERN)
        monkeypatch.setattr(MD034, "URL_START_PATTERN", url_pattern)
        monkeypatch.setattr(MD034, "EMAIL_PATTERN", email_pattern)

        assert MD034.find_urls("Plain text: http or mailto") == []
        assert MD034.find_urls("See HTTPS://a.com now") == [(4, 17)]
        assert MD034.find_urls("Ask me@a.com now") == [(4, 12)]

        url_pattern.finditer.assert_called_once_with("See HTTPS://a.com now")
        email_pattern.finditer.assert_called_once_with("Ask me@a.com now")


def _fix_idempotent(rule: MD034, config: MD034Config, content: str) -> str | None:
    """Fix content and assert that fixing the result again changes nothing."""
    result = rule.fix(Document(Path("test.md"), content), config)
    if result is not None:
        assert rule.fix(Document(Path("test.md"), result), config) is None
    return result
