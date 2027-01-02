import time
from pathlib import Path

import pytest

from mdlint.document import (
    RAW_HTML_PATTERN,
    Document,
    ReferenceDefinition,
    is_blank_line,
    normalize_reference_label,
)
from mdlint.linter import Linter
from mdlint.rules.registry import RULE_REGISTRY
from tests.conftest import load_fixture


class TestDocument:
    def test_simple_document_parsing(self) -> None:
        """Parse a simple markdown document."""
        content = load_fixture("document", "simple.md")
        doc = Document(Path("simple.md"), content)

        assert doc.path == Path("simple.md")
        assert doc.content == content
        assert len(doc.lines) > 0
        assert len(doc.tokens) > 0
        assert doc.front_matter is None

    def test_document_with_front_matter(self) -> None:
        """Parse document with YAML front matter."""
        content = load_fixture("document", "with_front_matter.md")
        doc = Document(Path("with_front_matter.md"), content)

        assert doc.front_matter is not None
        assert "title: Test Document" in doc.front_matter

    def test_empty_document(self) -> None:
        """Parse empty document."""
        content = load_fixture("document", "empty.md")
        doc = Document(Path("empty.md"), content)

        assert doc.content == ""
        assert len(doc.lines) == 0
        assert doc.front_matter is None

    def test_get_line(self) -> None:
        """Test get_line method."""
        content = load_fixture("document", "simple.md")
        doc = Document(Path("simple.md"), content)

        assert doc.get_line(1) == "# Simple Document"
        assert doc.get_line(0) is None
        assert doc.get_line(1000) is None

    def test_lines_split(self) -> None:
        """Test lines are split correctly."""
        content = load_fixture("document", "simple.md")
        doc = Document(Path("simple.md"), content)

        assert doc.lines[0] == "# Simple Document"

    def test_lines_split_only_on_newlines(self) -> None:
        """Form feeds and Unicode line separators do not end a line."""
        content = load_fixture("document", "line_separators.md")
        doc = Document(Path("line_separators.md"), content)

        assert len(doc.lines) == 5
        assert doc.get_line(3) == "form\x0cfeed and line\u2028separator   "
        assert doc.get_line(5) == "last"

    @pytest.mark.parametrize(
        "content",
        [
            "---\ntitle: A\n---\n\n# Title\n",
            "A[^1] [link][a]\n\n[^1]: note\n\n    more\n\n[a]: /url 'Title'\n",
            "![*alt* `code`](a.png) ![][b]\n\n[b]: b.png\n",
            "- [ ] *open*\n- [x] __done__\n\n| a | b |\n|---|:-:|\n| `1` | <br> |\n",
            # Parsed twice, see _block_rule()
            "- a\n\n  b\n      c\n- d\n  text\n        code\n",
        ],
    )
    def test_html(self, content: str) -> None:
        """It is the same as from a new parse, also after rules have used the tokens."""
        doc = Document(Path("test.md"), content)
        expected = Document.render_html(content)

        assert doc.html == expected

        doc = Document(Path("test.md"), content)
        for rule_class in RULE_REGISTRY.values():
            rule_class().check(doc, rule_class.config_class())
            rule_class().fix(doc, rule_class.config_class())
        assert doc.html == expected


class TestDeepNesting:
    def test_text_after_nested_lists(self) -> None:
        """The parser must not stop there, or no rule sees the rest of the document."""
        nested = "".join("  " * level + "- a\n" for level in range(15))
        doc = Document(Path("test.md"), f"{nested}\n# After\n")

        assert doc.tokens[-1].type == "heading_close"


class TestFrontMatterDetection:
    @pytest.mark.parametrize(
        ("content", "front_matter"),
        [
            ("---\na: 1\n---\n", "a: 1"),
            ("---  \na: 1\n--- \t\n", "a: 1"),
            ("---\na: 1\n...\n", "a: 1"),
            ("---\na: |\n  ---\n----\n---", "a: |\n  ---\n----"),
            ("---\n---\n", ""),
            ("+++\na = 1\n+++\n", "a = 1"),
            ("+++ \na = 1\n+++\t", "a = 1"),
        ],
    )
    def test_front_matter(self, content: str, front_matter: str) -> None:
        assert Document(Path("test.md"), content).front_matter == front_matter

    @pytest.mark.parametrize(
        "content",
        [
            "----\na: 1\n----\n",
            "---x\na: 1\n---\n",
            " ---\na: 1\n---\n",
            "\n---\na: 1\n---\n",
            "---\na: 1\n",
            "---\na: 1\n----\n",
            "---\na: 1\n+++\n",
            "++++\na = 1\n++++\n",
            "+++\na = 1\n---\n",
            "+++\na = 1\n...\n",
            "- ---\n  a: 1\n  ---\n",
        ],
    )
    def test_not_front_matter(self, content: str) -> None:
        assert Document(Path("test.md"), content).front_matter is None

    def test_toml_front_matter(self) -> None:
        """TOML front matter ends only at `+++` and is not parsed as Markdown."""
        content = load_fixture("document", "toml_front_matter.md")
        doc = Document(Path("toml_front_matter.md"), content)

        assert doc.front_matter is not None
        assert doc.front_matter.startswith('title = "Test Document"\n')
        assert doc.front_matter_lines == set(range(1, 9))
        assert [t.type for t in doc.tokens][:2] == ["front_matter", "heading_open"]


class TestFrontMatterLines:
    def test_lines_include_delimiters(self) -> None:
        content = load_fixture("document", "with_front_matter.md")
        doc = Document(Path("with_front_matter.md"), content)

        assert doc.front_matter_lines == {1, 2, 3, 4}

    def test_no_front_matter(self) -> None:
        content = load_fixture("document", "simple.md")
        doc = Document(Path("simple.md"), content)

        assert doc.front_matter_lines == set()


class TestIsBlankLine:
    @pytest.mark.parametrize(
        "line",
        [
            "",
            "   ",
            ">",
            "> >",
            ">  ",
            "<!-- x -->",
            "> <!-- prettier-ignore -->",
            "<!-- a --> <!-- b -->",
            "\t",
        ],
    )
    def test_blank(self, line: str) -> None:
        assert is_blank_line(line)

    @pytest.mark.parametrize(
        "line",
        ["text", "> text", "<!-- unclosed", "<!-- a --> x", "x <!-- a -->", "--> stray"],
    )
    def test_not_blank(self, line: str) -> None:
        assert not is_blank_line(line)


class TestContainerPrefix:
    # (line, container_prefix, continuation_prefix, blank_container_line)
    CASES = (
        (1, "", "", ""),  # front matter delimiter
        (2, "", "", ""),  # front matter body
        (5, "", "", ""),  # plain paragraph
        (7, "> ", "> ", ">"),
        (9, ">", ">", ">"),
        (11, "> > ", "> > ", "> >"),
        (13, "> - ", ">   ", ">"),
        (14, ">   ", ">   ", ">"),
        (16, "", "", ""),  # heading
        (18, "- ", "  ", ""),
        (19, "  ", "  ", ""),
        (23, "1. ", "   ", ""),
        (24, "   ", "   ", ""),
        (28, "-   ", "    ", ""),
        (29, "    ", "    ", ""),
        (33, "10) ", "    ", ""),
        (34, "    ", "    ", ""),
        (38, "- ", "  ", ""),
        (39, "  - ", "    ", ""),
        (40, "    ", "    ", ""),
        (44, "- ", "  ", ""),
        (45, "", "  ", ""),  # blank line inside the list item
        (46, "  > ", "  > ", "  >"),  # quote inside a list item
        (50, "> ", "> ", ">"),
        (51, "", "> ", ">"),  # lazy continuation
        (55, "> ", "> ", ">"),  # fence inside a quote
        (56, "> ", "> ", ">"),
        (57, "> ", "> ", ">"),
        (61, "- ", "  ", ""),
        (63, "  ", "  ", ""),  # table inside a list item
        (64, "  ", "  ", ""),
        (65, "  ", "  ", ""),
    )

    @pytest.fixture
    def doc(self) -> Document:
        return Document(Path("containers.md"), load_fixture("document", "containers.md"))

    @pytest.mark.parametrize(("line", "prefix", "continuation", "blank"), CASES)
    def test_prefixes(
        self, doc: Document, line: int, prefix: str, continuation: str, blank: str
    ) -> None:
        assert doc.container_prefix(line) == prefix
        assert doc.continuation_prefix(line) == continuation
        assert doc.blank_container_line(line) == blank

    @pytest.mark.parametrize(
        ("line", "prefix", "continuation"),
        [
            (3, "\t", "   "),
            (6, "\t- ", "      "),
            (7, "\t  ", "      "),
            (9, "\t\t> ", "      > "),
            (11, "> - ", ">   "),
            (13, ">\t", ">   "),
            (18, "\t", "    "),
            (22, " \t", "    "),
            (26, "\t", "  "),  # the second tab is code
            (30, "\t", "    "),
        ],
    )
    def test_tab_past_content_column(self, line: int, prefix: str, continuation: str) -> None:
        """A tab that ends past a container's content column belongs to the prefix as a whole."""
        doc = Document(Path("tabs.md"), load_fixture("document", "tab_containers.md"))

        assert doc.container_prefix(line) == prefix
        assert doc.continuation_prefix(line) == continuation

    def test_prefix_is_leading_substring(self, doc: Document) -> None:
        for line_num, line in enumerate(doc.lines, start=1):
            assert line.startswith(doc.container_prefix(line_num))

    def test_out_of_range(self, doc: Document) -> None:
        assert doc.container_prefix(0) == ""
        assert doc.continuation_prefix(1000) == ""
        assert doc.blank_container_line(-1) == ""

    @pytest.mark.parametrize(
        ("above", "below", "blank"),
        [
            (55, 56, ">"),  # inside a quote
            (57, 58, ""),  # a quote ends at the upper line
            (45, 46, ""),  # a quote starts at the lower line
            (18, 19, ""),  # inside a list item
        ],
    )
    def test_blank_line_between(self, doc: Document, above: int, below: int, blank: str) -> None:
        assert doc.blank_line_between(above, below) == blank

    @pytest.mark.parametrize(
        ("content", "expected"),
        [
            ("-\n  # Heading\n", True),
            ("- Item\n  # Heading\n", False),
            ("Text\n# Heading\n", False),
        ],
    )
    def test_follows_bare_list_marker(self, content: str, expected: bool) -> None:
        assert Document(Path("test.md"), content).follows_bare_list_marker(1) is expected


class TestInlineTexts:
    def test_positions(self) -> None:
        """Every element is found where it is written, whatever comes before it."""
        doc = Document(Path("inline.md"), load_fixture("document", "inline_elements.md"))

        found = [
            [doc.lines[line - 1][start:end] for line, start, end in text.line_spans(*element[1:])]
            for text in doc.inline_texts
            for element in text.elements
        ]

        assert found == [
            ["`a`"],
            ["<b>"],
            ["`b`"],
            ["![alt `c`](c.png)"],
            ["`c`"],
            ["[a", "  link](d)"],
            ["`d", "lazy e`"],
            ["<https://example.com>"],
            [r"`f\|g`"],
            ["`h`"],
            ["`i`"],
            ["`j`"],
        ]

    def test_position_is_column_of_the_file(self) -> None:
        doc = Document(Path("inline.md"), load_fixture("document", "inline_elements.md"))
        text = doc.inline_texts[1]

        assert text.position(0) == (3, 3)
        assert text.position(text.content.index("![")) == (4, 7)

    @pytest.mark.parametrize(
        "content",
        [
            "> - >\t- `x`\n",
            ">\t>\t- a `x`\n",
            "| a | b | c |\n|---|---|---|\n\x1f| `x` | text | - |\n",
            "  " * 12 + "\n" + "".join("  " * i + "- a\n" for i in range(12)) + "\n`x`\n",
        ],
        ids=["marker_as_text", "marker_as_text_in_quotes", "control_character", "deep_nesting"],
    )
    def test_unusual_parser_results(self, content: str) -> None:
        """Positions are right where the parser's text differs from the line, and to the end."""
        doc = Document(Path("test.md"), content)

        found = [
            doc.lines[line - 1][start:end]
            for text in doc.inline_texts
            for _, first, last in text.elements
            for line, start, end in text.line_spans(first, last)
        ]

        assert found == ["`x`"]

    def test_tab_partly_in_container_prefix(self) -> None:
        """The parser turns such a tab into spaces, which have no column of their own."""
        doc = Document(Path("tabs.md"), "> 1. t `foo\n>\t\t\t ` x\n")

        for text in doc.inline_texts:
            for _, start, end in text.elements:
                line, first, _ = list(text.line_spans(start, end))[1]
                assert first >= len(doc.container_prefix(line))

    def test_indentation_in_code_span(self) -> None:
        """A line's indentation is in the span as far as it does not belong to a container."""
        doc = Document(Path("test.md"), "- x\n  - a `b\n\t  c` d\n")

        assert doc.code_span_positions[3] == {2, 3, 4, 5}

    def test_blank_unicode_line_in_code_span(self) -> None:
        doc = Document(Path("test.md"), "a `b\n\u00a0\n c` d\n")

        assert doc.code_span_positions[2] == {1}

    @pytest.mark.parametrize(
        ("content", "expected"),
        [
            ("a <code>b</code> c <code>d</code>", ["<code>b</code>", "<code>d</code>"]),
            ('<CODE\nclass="x">b\nc</Code >', ['<CODE\nclass="x">b\nc</Code >']),
            ("x <pre><code>a</code></pre>", ["<code>a</code>", "<pre><code>a</code></pre>"]),
            ("a <code>b <code>c</code> d</code>", ["<code>b <code>c</code>"]),
            ("a </code> b <code>c", []),
            ("a <pre>b <code>c</code>", ["<code>c</code>"]),
            ("a <code/>b</code> <codes>c</codes> <kbd>d</kbd>", []),
            ("`<code>` a \\<code>b</code> <!-- <code> --> c</code>", []),
        ],
        ids=[
            "two",
            "case_attributes_and_lines",
            "nested",
            "same_name_nested",
            "unclosed",
            "unclosed_around_closed",
            "other_tags",
            "not_tags",
        ],
    )
    def test_html_element_ranges(self, content: str, expected: list[str]) -> None:
        (text,) = Document(Path("test.md"), content).inline_texts

        ranges = text.html_element_ranges("code", "pre")

        assert [text.content[start:end] for start, end in ranges] == expected


class TestHtmlCommentPositions:
    def test_only_what_renders_as_comment(self) -> None:
        """A comment opened in an HTML block goes on below it, one in a paragraph does not."""
        content = "a <!-- b\n\n<div>x<!-- c -->\ny<!-- d\n\ne --> f\n\ng <!-- h --> \\<!-- i -->\n"
        doc = Document(Path("test.md"), content)

        assert doc.html_comment_positions == {
            3: set(range(7, 17)),
            4: set(range(2, 8)),
            5: set(),
            6: set(range(1, 6)),
            8: set(range(3, 13)),
        }

    @pytest.mark.parametrize("comment", ["<!-->", "<!--->"])
    def test_short_comment_in_html_block(self, comment: str) -> None:
        """A comment that ends within its opener does not run on to the next closing."""
        doc = Document(Path("test.md"), f"<div>\n{comment} text -->\n</div>\n")

        assert doc.html_comment_positions == {2: set(range(1, len(comment) + 1))}


class TestCodeSpanPositions:
    @pytest.fixture
    def doc(self) -> Document:
        return Document(Path("code_spans.md"), load_fixture("document", "code_spans.md"))

    @staticmethod
    def _cols(line: str, start: str, end: str, occurrence: int = 0) -> set[int]:
        """1-indexed columns from the start of `start` to the end of `end`."""
        begin = -1
        for _ in range(occurrence + 1):
            begin = line.index(start, begin + 1)
        finish = line.index(end, begin + len(start) - len(end)) + len(end)
        return set(range(begin + 1, finish + 1))

    def test_padded_double_and_wrapped_spans(self, doc: Document) -> None:
        line3 = doc.lines[2]
        expected3 = (
            self._cols(line3, "` a `", "` a `")
            | self._cols(line3, "`` `x` ``", "`` `x` ``")
            | set(range(line3.index("`wrapped") + 1, len(line3) + 1))
        )
        assert doc.code_span_positions[3] == expected3
        assert doc.code_span_positions[4] == {1, 2, 3, 4, 5}

    def test_simple_spans(self, doc: Document) -> None:
        line6 = doc.lines[5]
        assert doc.code_span_positions[6] == self._cols(line6, "`code`", "`code`") | self._cols(
            line6, "`more`", "`more`"
        )

    def test_table_cells(self, doc: Document) -> None:
        assert doc.code_span_positions[8] == self._cols(doc.lines[7], "`b`", "`b`")
        assert doc.code_span_positions[10] == self._cols(doc.lines[9], "`c`", "`c`")
        assert 9 not in doc.code_span_positions

    def test_span_wrapping_inside_blockquote(self, doc: Document) -> None:
        line12 = doc.lines[11]
        assert doc.code_span_positions[12] == set(
            range(line12.index("`multi") + 1, len(line12) + 1)
        )
        # The "> " container prefix of the continuation line is not part of the span.
        assert doc.code_span_positions[13] == {3, 4, 5, 6, 7}

    def test_escaped_and_unmatched_backticks(self, doc: Document) -> None:
        assert 15 not in doc.code_span_positions
        assert 17 not in doc.code_span_positions

    def test_stray_backtick_in_table_cell(self, doc: Document) -> None:
        """A backtick in one cell does not pair with a code span in another cell."""
        assert doc.code_span_positions[19] == self._cols(doc.lines[18], "`z`", "`z`")
        line21 = doc.lines[20]
        expected21 = self._cols(line21, "`p`", "`p`") | self._cols(line21, "`r`", "`r`")
        assert doc.code_span_positions[21] == expected21

    def test_backtick_inside_html_tag(self, doc: Document) -> None:
        """A backtick in a tag's attribute does not pair with the code spans after it."""
        line23 = doc.lines[22]
        expected23 = self._cols(line23, "`<b>`", "`<b>`") | self._cols(line23, "`<i>`", "`<i>`")
        assert doc.code_span_positions[23] == expected23


class TestReferenceDefinitions:
    @pytest.fixture
    def doc(self) -> Document:
        return Document(
            Path("reference_definitions.md"),
            load_fixture("document", "reference_definitions.md"),
        )

    def test_entries_follow_the_parser(self, doc: Document) -> None:
        # Fenced and prose lines are not definitions; quoted, wrapped and list ones are.
        assert doc.reference_definition_entries == [
            ReferenceDefinition("foo bar", "https://example.com/foo", 3, 3),
            ReferenceDefinition("foo bar", "https://example.com/duplicate", 4, 4),
            ReferenceDefinition("quoted", "https://example.com/quoted", 6, 6),
            ReferenceDefinition("wrapped", "https://example.com/wrapped", 14, 16),
            ReferenceDefinition("item", "https://example.com/item", 18, 18),
        ]

    def test_first_definition_wins(self, doc: Document) -> None:
        assert doc.reference_definitions == {
            "foo bar": "https://example.com/foo",
            "quoted": "https://example.com/quoted",
            "wrapped": "https://example.com/wrapped",
            "item": "https://example.com/item",
        }

    def test_lines_cover_wrapped_definitions(self, doc: Document) -> None:
        assert doc.reference_definition_lines == {3, 4, 6, 14, 15, 16, 18}

    @pytest.mark.parametrize(
        ("label", "expected"),
        [("Foo  Bar", "foo bar"), (" a\tb\nc ", "a b c"), ("Straße", "strasse")],
    )
    def test_normalize_label(self, label: str, expected: str) -> None:
        assert normalize_reference_label(label) == expected


class TestFootnotes:
    @pytest.fixture
    def doc(self) -> Document:
        return Document(Path("footnotes.md"), load_fixture("document", "footnotes.md"))

    def test_definitions(self, doc: Document) -> None:
        """They interrupt a paragraph, and their labels have no spaces."""
        assert doc.footnotes == {"^a", "^b", "^c"}
        maps = [token.map for token in doc.tokens if token.type == "footnote_open"]
        assert maps == [[2, 4], [4, 14], [16, 20], [23, 24]]
        assert doc.reference_definitions == {"^two words": "https://example.com/two"}
        assert doc.code_block_lines == set()

    def test_references(self, doc: Document) -> None:
        """Without a definition they are text, and before a destination they are a link."""
        children = doc.tokens[1].children or []
        labels = [t.attrs["id"] for t in children if t.type == "footnote_reference"]
        assert labels == ["^A", "^B", "^B"]
        assert [link.text for link in doc.links] == ["^a", "see [^b]"]

    def test_container_prefix(self, doc: Document) -> None:
        prefixes = {n: doc.container_prefix(n) for n in (3, 4, 5, 7, 11, 13, 17, 18, 20)}
        assert prefixes == {
            3: "[^a]: ",
            4: "",  # a lazy continuation line
            5: "[^b]:",
            7: "    ",
            11: "      - ",
            13: "        ",
            17: ">    [^c]: - ",
            18: ">        - ",
            20: ">          ",
        }
        assert doc.continuation_prefix(3) == "    "
        assert doc.continuation_prefix(17) == ">          "

    def test_rendering_shows_changes(self) -> None:
        """Fixes compare the HTML, so moving text out of a footnote has to change it."""
        inside = Document.render_html("[^1]: a\n\n    b\n")
        assert inside != Document.render_html("[^1]: a\n\nb\n")
        assert inside != Document.render_html("[^2]: a\n\n    b\n")

    @pytest.mark.parametrize(
        ("content", "expected"),
        [
            ("> q\n[^1]: x\n", {"blockquote": [0, 1], "footnote": [1, 2]}),
            ("a\n\n    [^1]: x\n", {"code_block": [2, 3]}),
            # The tab ends at column 12, so the item's other lines need 9 columns of indentation
            ("[^12]: -\ta\n\n        b\n", {"list_item": [0, 2], "code_block": [2, 3]}),
            ("- [^1]: x\n    - y\n", {"footnote": [0, 1], "list_item": [1, 2]}),
            ("- a\n  - b\n\n    [^1]: x\n- c\n", {"bullet_list": [1, 4]}),
        ],
    )
    def test_boundaries(self, content: str, expected: dict[str, list[int]]) -> None:
        """Where a footnote and the blocks around it end, as on GitHub."""
        tokens = Document(Path("test.md"), content).tokens
        # Of each type, the last block
        maps = {token.type.removesuffix("_open"): token.map for token in tokens if token.map}
        assert expected.items() <= maps.items()


class TestCodeShortcodes:
    """The content of some Hugo shortcodes is code."""

    def test_blocks(self) -> None:
        doc = Document(Path("test.md"), load_fixture("document", "code_shortcodes.md"))

        maps = [token.map for token in doc.tokens if token.type == "code_shortcode"]
        assert maps == [[3, 11], [15, 20], [21, 24]]
        assert doc.code_block_lines == {*range(4, 12), *range(16, 21), *range(22, 25)}
        assert [token.type for token in doc.tokens].count("heading_open") == 1

    @pytest.mark.parametrize(
        "content",
        [
            "{{< highlight yaml >}}\n# a\n",
            "{{< highlight yaml >}}\n# a\n{{< /mermaid >}}\n",
            "> {{< highlight yaml >}}\n\n# a\n\n{{< /highlight >}}\n",
            "    {{< highlight yaml >}}\n\n# a\n{{< /highlight >}}\n",
            "{{< highlighted >}}\n# a\n{{< /highlighted >}}\n",
            "{{< note >}}\n# a\n{{< /note >}}\n",
            '{{< tab name="x" >}}\n# a\n{{< /tab >}}\n',
            '{{< tab codelang="sh" file="a.sh" />}}\n# a\n{{< /tab >}}\n',
            "{{< highlight sh >}}a{{< /highlight >}}\n# a\n{{< /highlight >}}\n",
        ],
    )
    def test_markdown(self, content: str) -> None:
        tokens = Document(Path("test.md"), content).tokens

        assert "heading_open" in [token.type for token in tokens]

    def test_unclosed_below_quote(self) -> None:
        """The one below the quote is looked at before the text of the quote is parsed."""
        content = "> {{< mermaid >}}\n> # a\n> {{< /mermaid >}}\n{{< mermaid >}}\n"

        assert Document(Path("test.md"), content).code_block_lines == {1, 2, 3}

    def test_fix_leaves_them_alone(self) -> None:
        content = load_fixture("document", "code_shortcodes.md")

        assert Linter().fix_stdin(content)[1] == content


class TestTablePrecedence:
    """As in GFM, a line that starts another block is never a table's row."""

    @pytest.mark.parametrize(
        ("content", "block"),
        [
            ("# a | b\n--- | ---\n1 | 2\n", "heading_open"),
            ("- a | b\n--- | ---\n1 | 2\n", "bullet_list_open"),
            ("1. a | b\n--- | ---\n1 | 2\n", "ordered_list_open"),
            ("> a | b\n--- | ---\n1 | 2\n", "blockquote_open"),
            ("<!-- --> | b\n--- | ---\n1 | 2\n", "html_block"),
            ("``` | b\n--- | ---\n1 | 2\n", "fence"),
            ("a |\n---\n1 |\n", "heading_open"),
            ("- a |\n  --- \t\n", "heading_open"),
            ("text\n# a | b\n--- | ---\n", "heading_open"),
        ],
    )
    def test_not_a_table(self, content: str, block: str) -> None:
        types = [token.type for token in Document(Path("test.md"), content).tokens]
        assert block in types
        assert "table_open" not in types

    def test_table_in_list_item(self) -> None:
        """A table without leading pipes can start on the line of the list marker."""
        doc = Document(Path("test.md"), "- a | b\n  --- | ---\n  1 | 2\n")
        assert [token.type for token in doc.tokens[:3]] == [
            "bullet_list_open",
            "list_item_open",
            "table_open",
        ]

    @pytest.mark.parametrize("line", ["<br>", '<img src="x.png">', "</b>", "<div>", "# a", "2. a"])
    def test_table_ends(self, line: str) -> None:
        """A tag alone on its line ends a table, although it cannot end a paragraph."""
        doc = Document(Path("test.md"), f"| a | b |\n| --- | --- |\n| 1 | 2 |\n{line}\n")
        assert [token.map for token in doc.tokens if token.type == "table_open"] == [[0, 3]]
        # Looking for the end of the table leaves no tokens of the next block in it
        assert sum(token.type == "html_block" for token in doc.tokens) == line.startswith("<")

    def test_tag_does_not_end_paragraph(self) -> None:
        """Only a table ends at a tag alone on its line."""
        doc = Document(Path("test.md"), "text\n<br>\n")
        assert [token.map for token in doc.tokens if token.type == "paragraph_open"] == [[0, 2]]

    @pytest.mark.parametrize(
        "content",
        [
            "text\na | b\n--- | ---\n",
            "[a]: b|c\n--- | ---\n1 | 2\n",
            "| # | b |\n| - | - |\n| <br> |\n",
        ],
    )
    def test_still_a_table(self, content: str) -> None:
        tokens = Document(Path("test.md"), content).tokens
        assert [token.map[1] for token in tokens if token.type == "table_open" and token.map] == [3]


class TestFenceDelimiterLines:
    @pytest.mark.parametrize(
        ("content", "expected"),
        [
            ("```\ncode\n```", {1, 3}),
            ("```\n```\n", {1, 2}),
            ("```\n", {1}),
            ("~~~\n```\n", {1}),
            ("````\ncode\n```\n", {1}),
            ("```\ncode\n    ```", {1}),  # indented too far to close the fence
            ("> ```\n> code\n>", {1}),
            ("1. a\n\n\t```\n\tcode\n\t  ```\n", {3, 5}),
            ("1. a\n\n\t```\n\tcode\n\t   ```\n", {3}),
        ],
    )
    def test_closed_only_by_parser(self, content: str, expected: set[int]) -> None:
        assert Document(Path("test.md"), content).fence_delimiter_lines == expected


class TestTextBelowContainer:
    @pytest.mark.parametrize(
        "block",
        ["```", "~~~", "# a", "***", "---", "- a", "2. a", "> a", "<div>", "[^1]: a", "a"],
    )
    @pytest.mark.parametrize(
        "above",
        ["   1. text", "-    text", "   1. > text", "   1. a\n      - text", "- a\n     1. text"],
    )
    def test_continues_paragraph(self, above: str, block: str) -> None:
        """Indented code cannot interrupt a paragraph, whatever block it looks like."""
        indent = "      " if above.startswith("- a") else "    "
        doc = Document(Path("test.md"), f"{above}\n{indent}{block}\n")
        last_text = [token for token in doc.tokens if token.type == "inline"][-1]
        lines = [line.strip() for line in last_text.content.split("\n")]
        assert lines == ["text", block]

    @pytest.mark.parametrize("above", ["> > text", "> - > text"])
    @pytest.mark.parametrize("block", ["```", "# a", "---", "- a", "<div>"])
    def test_continues_paragraph_in_nested_quote(self, above: str, block: str) -> None:
        doc = Document(Path("test.md"), f"{above}\n    {block}\n")
        texts = [token.content for token in doc.tokens if token.type == "inline"]
        assert [[line.strip() for line in text.split("\n")] for text in texts] == [["text", block]]

    @pytest.mark.parametrize(
        ("content", "block", "lines"),
        [
            ("   1. text\n   ```\n   a\n", "fence", [1, 3]),
            ("   1. text\n      ```\n      a\n", "fence", [1, 3]),
            # The line is in the outer item, and not indented enough there to be code
            ("- a\n     1. text\n    # b\n", "heading_open", [2, 3]),
            ("   1. text\n\n    ```\n", "code_block", [2, 3]),
            ("   1. # a\n    ```\n", "code_block", [1, 2]),
            ("   1.     a\n    b\n", "code_block", [1, 2]),
        ],
    )
    def test_other_blocks(self, content: str, block: str, lines: list[int]) -> None:
        """Less indented lines still interrupt, and code can follow anything but a paragraph."""
        tokens = Document(Path("test.md"), content).tokens
        assert [token.map for token in tokens if token.type == block][-1] == lines

    def test_parsed_again_only_if_needed(self) -> None:
        """The slower rules are not used for code that follows a blank line."""
        doc = Document(Path("test.md"), "1. text\n   ```\n   a\n   ```\n\n       code\n")
        assert "outer_columns" not in doc._parse_env

    def test_definitions_recorded_once(self) -> None:
        """Nothing is left of the first pass when a document is parsed again."""
        doc = Document(Path("test.md"), "[r]: u\n\n   1. [r]\n    ```\n")
        assert len(doc.reference_definition_entries) == 1


class TestRawHtmlPattern:
    @pytest.mark.parametrize(
        "tag",
        [
            "<a\tb\n=\r\nc\fd\v/>",
            "</a\n>",
            "<a b=c\u00a0d e='\u00a0' f=\"\u2028\">",  # part of the values
            # Not CommonMark, but browsers accept these in an HTML block
            "<a b='c'\u00a0d>",
            "<a b=\u00a0'c'\u00a0/>",
        ],
    )
    def test_whitespace_in_tag(self, tag: str) -> None:
        match = RAW_HTML_PATTERN.search(f"x {tag} >")

        assert match is not None
        assert match.group() == tag

    def test_value_without_quotes_is_not_split(self) -> None:
        """The value goes on after a no-break space, so a second "=" cannot follow."""
        assert RAW_HTML_PATTERN.search("<a b=c\u00a0d=e>") is None

    @pytest.mark.parametrize("unit", ["\u00a0a\u00a0a=a", " b=\u00a0a"])
    def test_unclosed_tag_with_no_break_spaces(self, unit: str) -> None:
        """Each of them could be read in two ways, which doubled the time of a failed match."""
        content = "<a b=a" + unit * 24 + "<"

        start = time.perf_counter()
        match = RAW_HTML_PATTERN.search(content)
        elapsed = time.perf_counter() - start

        assert match is None
        assert elapsed < 2
