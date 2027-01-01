import time
from pathlib import Path
from urllib.parse import quote

import pytest

from mdlint.document import Document
from mdlint.rules.md051 import MD051, MD051Config
from tests.conftest import load_fixture


class TestMD051:
    @pytest.fixture
    def rule(self) -> MD051:
        return MD051()

    @pytest.fixture
    def config(self) -> MD051Config:
        return MD051Config()

    def test_valid_document(self, rule: MD051, config: MD051Config) -> None:
        """Valid document with correct link fragments passes the rule."""
        content = load_fixture("md051", "valid.md")
        doc = Document(Path("valid.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_invalid_document(self, rule: MD051, config: MD051Config) -> None:
        """Invalid document with broken link fragments triggers violations."""
        content = load_fixture("md051", "invalid.md")
        doc = Document(Path("invalid.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 2
        assert violations[0].rule_id == "MD051"
        assert violations[0].rule_name == "link-fragments"

    def test_valid_fragment_link(self, rule: MD051, config: MD051Config) -> None:
        """Valid fragment link to existing heading passes."""
        content = """\
# My Heading

[Link](#my-heading)
"""
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_invalid_fragment_link(self, rule: MD051, config: MD051Config) -> None:
        """Invalid fragment link to non-existent heading is detected."""
        content = """\
# My Heading

[Link](#non-existent)
"""
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert violations[0].line == 3
        assert "#non-existent" in violations[0].message

    def test_top_fragment_always_valid(self, rule: MD051, config: MD051Config) -> None:
        """The #top fragment is always valid."""
        content = """\
# Heading

[Back to top](#top)
"""
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_case_sensitivity(self, rule: MD051, config: MD051Config) -> None:
        """Fragment links are case sensitive by default."""
        content = """\
# My Heading

[Link](#My-Heading)
"""
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        # Should fail because GitHub algorithm converts to lowercase
        assert len(violations) == 1
        assert "Expected: #my-heading" in violations[0].message

    def test_ignore_case_config(self, rule: MD051) -> None:
        """With ignore_case=True, case differences are ignored."""
        config = MD051Config(ignore_case=True)
        content = """\
# My Heading

[Link](#My-Heading)
"""
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_html_id_anchor(self, rule: MD051, config: MD051Config) -> None:
        """HTML elements with id attribute create valid anchors."""
        content = """\
<div id="custom-anchor"></div>

[Link](#custom-anchor)
"""
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_html_a_name_anchor(self, rule: MD051, config: MD051Config) -> None:
        """HTML <a> elements with name attribute create valid anchors."""
        content = """\
<a name="bookmark"></a>

[Link](#bookmark)
"""
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_custom_anchor_in_heading(self, rule: MD051, config: MD051Config) -> None:
        """Custom anchor syntax {#custom-name} in headings is recognized."""
        content = """\
# Heading Name {#custom-name}

[Link](#custom-name)
"""
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_duplicate_headings(self, rule: MD051, config: MD051Config) -> None:
        """Duplicate headings get numbered fragments."""
        content = """\
# Heading

## Heading

[First](#heading)
[Second](#heading-1)
"""
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_heading_with_punctuation(self, rule: MD051, config: MD051Config) -> None:
        """Punctuation is removed from heading fragments."""
        content = """\
# Hello, World!

[Link](#hello-world)
"""
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_heading_with_special_chars(self, rule: MD051, config: MD051Config) -> None:
        """Special characters in headings are handled correctly."""
        content = """\
# What's New?

[Link](#whats-new)
"""
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    @pytest.mark.parametrize("space", ["\u00a0", "&nbsp;", "\u2003", "\u3000"])
    def test_heading_with_non_ascii_space(
        self, rule: MD051, config: MD051Config, space: str
    ) -> None:
        """GitHub removes spaces other than U+0020 from the slug, without a dash."""
        content = f"# Data{space}wrangling x\n\n[a](#datawrangling-x)\n[b](#data-wrangling-x)\n"
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert [violation.line for violation in violations] == [4]

    @pytest.mark.parametrize(
        ("char", "slug_char"),
        [
            ("٣", "٣"),  # decimal digit
            ("Ⅷ", "ⅷ"),  # letter number
            ("‿", "‿"),  # connector punctuation
            ("\u200c", "\u200c"),
            ("\u200d", "\u200d"),
            ("Ⓐ", "ⓐ"),
            ("ⓩ", "ⓩ"),
            ("\U0001f130", "\U0001f130"),  # squared letters
            ("\U0001f149", "\U0001f149"),
            ("\U0001f150", "\U0001f150"),  # negative circled letters
            ("\U0001f169", "\U0001f169"),
            ("\U0001f170", "\U0001f170"),  # negative squared letters
            ("\U0001f189", "\U0001f189"),
            ("²", ""),
            ("½", ""),
            ("①", ""),
            ("\u200b", ""),  # zero-width space
            ("\U0001f14a", ""),  # squared "HV"
            ("\U0001f16a", ""),  # raised "MC"
            ("\U0001f18a", ""),  # crossed squared "P"
            ("🚀", ""),
        ],
    )
    def test_slug_characters(
        self, rule: MD051, config: MD051Config, char: str, slug_char: str
    ) -> None:
        """Slugs keep what Unicode calls word characters and nothing else, as on GitHub."""
        doc = Document(Path("test.md"), f"# A{char}B\n")

        assert set(rule.collect_fragments(doc)) == {
            "#top",
            "#" + quote(f"a{slug_char}b"),
        }

    def test_slug_characters_in_links(self, rule: MD051, config: MD051Config) -> None:
        """Links to headings with emoji and superscripts follow GitHub's anchors."""
        content = load_fixture("md051", "slug_characters.md")
        doc = Document(Path("slug_characters.md"), content)

        violations = rule.check(doc, config)

        assert [(v.line, v.message) for v in violations] == [
            (14, "Link fragment #the-on²-case not found in document"),
        ]

    def test_repeated_empty_slugs(self, rule: MD051, config: MD051Config) -> None:
        """Headings of only symbols, spaces or images are numbered on GitHub, empty ones are not."""
        content = load_fixture("md051", "empty_slugs.md")
        doc = Document(Path("empty_slugs.md"), content)

        violations = rule.check(doc, config)

        assert [(v.line, v.message) for v in violations] == [
            (17, "Link fragment #-3 not found in document"),
        ]

    def test_number_of_repeated_heading_in_use(self, rule: MD051, config: MD051Config) -> None:
        """Numbering a repeat as "a-1" does not restart the count of a heading named "a 1"."""
        doc = Document(Path("test.md"), "# a 1\n\n# a\n\n# a\n\n# a 1\n\n[x](#a-1-1)\n")

        assert rule.check(doc, config) == []

    def test_repeated_heading_numbers(self, rule: MD051, config: MD051Config) -> None:
        """Repeats get the next number that no heading has, and take it for later headings."""
        content = load_fixture("md051", "repeated_heading_numbers.md")
        doc = Document(Path("repeated_heading_numbers.md"), content)

        violations = rule.check(doc, config)

        assert [(v.line, v.message) for v in violations] == [
            (17, "Link fragment #taken-3 not found in document"),
            (28, "Link fragment #given-1-2 not found in document"),
        ]

    def test_repeated_custom_anchor_numbers(self, rule: MD051, config: MD051Config) -> None:
        """Repeats are numbered as GitHub does and as renderers that support {#anchor} do."""
        content = load_fixture("md051", "repeated_custom_anchors.md")
        doc = Document(Path("repeated_custom_anchors.md"), content)

        violations = rule.check(doc, config)

        assert [(v.line, v.message) for v in violations] == [
            (14, "Link fragment #setup-3 not found in document"),
            (27, "Link fragment #linux-2 not found in document"),
            (35, "Link fragment #usage-api-1 not found in document"),
            (41, "Link fragment #network-1 not found in document"),
        ]

    def test_html_anchors_take_no_numbers(self, rule: MD051) -> None:
        """GitHub numbers only headings, whatever other anchors the document has."""
        doc = Document(Path("test.md"), '<a id="foo"></a>\n<a id="top-1"></a>\n\n# foo\n\n# top\n')

        assert set(rule.collect_fragments(doc)) == {"#top", "#foo", "#top-1"}

    def test_external_link_ignored(self, rule: MD051, config: MD051Config) -> None:
        """External links (not starting with #) are ignored."""
        content = """\
# Heading

[External](https://example.com)
[Path](/path/to/file)
[Relative](./other.md#section)
"""
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_github_line_fragment(self, rule: MD051, config: MD051Config) -> None:
        """GitHub line fragment syntax is valid."""
        content = """\
# Heading

[Line 20](#L20)
[Lines 19-21](#L19C5-L21C11)
"""
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_ignored_pattern(self, rule: MD051) -> None:
        """Fragments matching ignored_pattern are not checked."""
        config = MD051Config(ignored_pattern=r"^figure-")
        content = """\
# Heading

[Figure 1](#figure-1)
[Figure 2](#figure-2)
"""
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_code_block_ignored(self, rule: MD051, config: MD051Config) -> None:
        """Links in code blocks are ignored."""
        content = """\
# Heading

```markdown
[Link](#non-existent)
```
"""
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_inline_code_ignored(self, rule: MD051, config: MD051Config) -> None:
        """Links in inline code are ignored."""
        content = """\
# Heading

Use `[Link](#non-existent)` as an example.
"""
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_reference_link_fragment(self, rule: MD051, config: MD051Config) -> None:
        """Reference links with fragment destinations are checked."""
        content = """\
# Heading

[Link][ref]

[ref]: #non-existent
"""
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1

    def test_setext_heading(self, rule: MD051, config: MD051Config) -> None:
        """Setext-style headings create valid anchors."""
        content = """\
Heading One
===========

[Link](#heading-one)
"""
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_empty_document(self, rule: MD051, config: MD051Config) -> None:
        """Empty document has no violations."""
        content = ""
        doc = Document(Path("empty.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_column_position_reported(self, rule: MD051, config: MD051Config) -> None:
        """Column position is correctly reported."""
        content = """\
# Heading

Some text [bad](#missing) more text
"""
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert violations[0].line == 3
        assert violations[0].column == 11

    def test_context_includes_line_content(self, rule: MD051, config: MD051Config) -> None:
        """Violation context includes the full line content."""
        content = """\
# Heading

Bad link: [test](#missing)
"""
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert violations[0].context == "Bad link: [test](#missing)"

    def test_heading_with_link(self, rule: MD051, config: MD051Config) -> None:
        """Heading containing a link produces correct fragment (link text only)."""
        content = """\
## Heading with [a link](http://example.com)

[link](#heading-with-a-link)
"""
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_heading_with_image(self, rule: MD051, config: MD051Config) -> None:
        """Heading containing an image excludes alt text from fragment."""
        content = """\
## Heading with ![alt](img.png)

[link](#heading-with-)
"""
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_heading_with_emphasis(self, rule: MD051, config: MD051Config) -> None:
        """Heading containing emphasis produces correct fragment."""
        content = """\
## The *important* heading

[link](#the-important-heading)
"""
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_reference_def_in_code_block(self, rule: MD051, config: MD051Config) -> None:
        """Reference definitions inside code blocks are not checked."""
        content = """\
# Heading

```
[ref]: #non-existent
```
"""
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_markdown_comment_syntax(self, rule: MD051, config: MD051Config) -> None:
        """Markdown comment syntax [//]: # (text) should not be flagged."""
        content = load_fixture("md051", "comment_syntax.md")
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_custom_anchors(self, rule: MD051, config: MD051Config) -> None:
        """Explicit anchors, the slug without them, and GitHub's literal slug are all valid."""
        content = load_fixture("md051", "custom_anchors.md")
        doc = Document(Path("custom_anchors.md"), content)

        assert rule.check(doc, config) == []

    def test_custom_anchors_as_written(self, rule: MD051, config: MD051Config) -> None:
        """Anchors keep their case and punctuation, and can be IDs in an attribute list."""
        content = load_fixture("md051", "custom_anchors_as_written.md")
        doc = Document(Path("custom_anchors_as_written.md"), content)

        violations = rule.check(doc, config)

        assert [(v.line, v.message) for v in violations] == [
            (7, "Expected: #Eviction; Actual: #eviction"),
            (17, "Link fragment #Pod.init not found in document"),
            (48, "Link fragment #use-cards-2 not found in document"),
            (56, "Link fragment #note not found in document"),
            (56, "Link fragment #plain not found in document"),
        ]

    def test_link_titles_are_not_part_of_the_fragment(
        self, rule: MD051, config: MD051Config
    ) -> None:
        """Titles after the destination are ignored, in links and quoted definitions alike."""
        content = load_fixture("md051", "link_titles.md")
        doc = Document(Path("link_titles.md"), content)

        violations = rule.check(doc, config)

        assert [(v.line, v.message) for v in violations] == [
            (6, "Expected: #intro; Actual: #Intro"),
            (8, "Expected: #intro; Actual: #Intro"),
            (10, "Expected: #intro; Actual: #Intro"),
        ]

    @pytest.mark.parametrize("space", ["\t", "\n", "\f", "\x1c", "\x85", "\u00a0", "\u3000"])
    def test_destination_ends_at_any_whitespace(self, space: str) -> None:
        """The destination stops at whitespace of any kind, or where the link does."""
        line = f"[a]({space}#b{space}'t')"

        assert MD051._destination_span(line, 4, len(line) - 1) == (5, 7)
        assert MD051._destination_span(line, 4, 6) == (5, 6)

    def test_only_id_and_name_attributes_register_anchors(
        self, rule: MD051, config: MD051Config
    ) -> None:
        """Attributes that merely end in "id" or "name" do not create anchors."""
        content = load_fixture("md051", "html_attributes.md")
        doc = Document(Path("html_attributes.md"), content)

        violations = rule.check(doc, config)

        assert [v.line for v in violations] == [7, 8]

    def test_heading_text_is_not_trimmed(self, rule: MD051, config: MD051Config) -> None:
        """Whitespace left next to inline HTML stays in the slug, as on GitHub."""
        content = load_fixture("md051", "heading_whitespace.md")
        doc = Document(Path("heading_whitespace.md"), content)

        violations = rule.check(doc, config)

        assert [(v.line, v.message) for v in violations] == [
            (6, "Link fragment #alpha not found in document")
        ]

    def test_html_anchor_in_code_block(self, rule: MD051, config: MD051Config) -> None:
        """HTML anchors inside code blocks are not valid targets."""
        content = """\
```
<div id="fake-anchor"></div>
```

[link](#fake-anchor)
"""
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert "#fake-anchor" in violations[0].message

    def test_html_anchor_forms(self, rule: MD051, config: MD051Config) -> None:
        """Anchors with special characters, unquoted values or wrapped tags are found."""
        content = load_fixture("md051", "html_anchor_forms.md")
        doc = Document(Path("html_anchor_forms.md"), content)

        violations = rule.check(doc, config)

        assert [(v.line, v.message) for v in violations] == [
            (25, "Expected: #foo:bar; Actual: #Foo:Bar"),
            (25, "Link fragment #in-code not found in document"),
        ]

    def test_anchor_in_heading_after_blank_unicode_line(self, rule: MD051) -> None:
        """Some versions of the parser drop the first line, but it is still a heading."""
        doc = Document(Path("test.md"), '\u00a0\n<a id="Foo">x\n===\n')

        assert "#foo" not in rule.collect_fragments(doc)

    def test_html_anchor_case(self, rule: MD051, config: MD051Config) -> None:
        """Lowercase links to HTML anchors work on GitHub unless the anchor is in a heading."""
        content = load_fixture("md051", "html_anchor_case.md")
        doc = Document(Path("html_anchor_case.md"), content)

        violations = rule.check(doc, config)

        assert [(v.line, v.message) for v in violations] == [
            (16, "Expected: #In-Heading; Actual: #in-heading"),
            (17, "Expected: #Name-Attr; Actual: #NAME-ATTR"),
            (21, "Expected: #In-Html; Actual: #in-html"),
            (29, "Expected: #Twice; Actual: #TWICE"),
        ]
        assert rule.check(doc, MD051Config(ignore_case=True)) == []

        fixed = rule.fix(doc, config)

        assert fixed is not None
        assert fixed.split("\n")[11:17] == [
            "[Name](#name-attr), [as written](#Name-Attr)",
            "[Id](#id-attr), [as written](#Id-Attr)",
            "[Block](#block-id), [as written](#Block-Id)",
            "[Heading](#In-Heading)",
            "[Heading in lowercase](#In-Heading)",
            "[Other case](#Name-Attr)",
        ]


class TestMD051Fix:
    @pytest.fixture
    def rule(self) -> MD051:
        return MD051()

    @pytest.fixture
    def config(self) -> MD051Config:
        return MD051Config()

    def test_fix_returns_none_for_valid(self, rule: MD051, config: MD051Config) -> None:
        """Fixing already-valid content returns None."""
        content = load_fixture("md051", "valid.md")
        doc = Document(Path("test.md"), content)

        result = rule.fix(doc, config)

        assert result is None

    def test_fix_case_mismatch(self, rule: MD051, config: MD051Config) -> None:
        """Fix corrects case-mismatched link fragments."""
        content = """\
# My Heading

[Link](#My-Heading)
"""
        doc = Document(Path("test.md"), content)

        result = rule.fix(doc, config)

        assert result is not None
        assert "[Link](#my-heading)" in result
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_fix_leaves_nonexistent_fragments(self, rule: MD051, config: MD051Config) -> None:
        """Fix does not change non-existent fragment links."""
        content = load_fixture("md051", "invalid.md")
        doc = Document(Path("test.md"), content)

        result = rule.fix(doc, config)

        assert result is None

    def test_fix_multiple_case_mismatches(self, rule: MD051, config: MD051Config) -> None:
        """Fix corrects multiple case-mismatched fragments."""
        content = """\
# First Heading

## Second Heading

[Link 1](#First-Heading)
[Link 2](#Second-Heading)
"""
        doc = Document(Path("test.md"), content)

        result = rule.fix(doc, config)

        assert result is not None
        assert "[Link 1](#first-heading)" in result
        assert "[Link 2](#second-heading)" in result
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_fix_reference_definition_case_mismatch(self, rule: MD051, config: MD051Config) -> None:
        """Fix corrects case-mismatched reference definition fragments."""
        content = """\
# Heading

[Link][ref]

[ref]: #Heading
"""
        doc = Document(Path("test.md"), content)

        result = rule.fix(doc, config)

        assert result is not None
        assert "[ref]: #heading" in result
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_fix_skips_code_blocks(self, rule: MD051, config: MD051Config) -> None:
        """Fix does not modify links inside code blocks."""
        content = """\
# Heading

```markdown
[Link](#Heading)
```
"""
        doc = Document(Path("test.md"), content)

        result = rule.fix(doc, config)

        assert result is None

    def test_fix_skips_inline_code(self, rule: MD051, config: MD051Config) -> None:
        """Fix does not modify links inside inline code spans."""
        content = """\
# Heading

Use `[Link](#Heading)` as example.
"""
        doc = Document(Path("test.md"), content)

        result = rule.fix(doc, config)

        assert result is None

    def test_fix_mixed_valid_and_case_mismatch(self, rule: MD051, config: MD051Config) -> None:
        """Fix only corrects case mismatches, leaving valid and non-existent links alone."""
        content = """\
# Heading

[Valid](#heading)
[Case mismatch](#Heading)
[Non-existent](#missing)
"""
        doc = Document(Path("test.md"), content)

        result = rule.fix(doc, config)

        assert result is not None
        assert "[Valid](#heading)" in result
        assert "[Case mismatch](#heading)" in result
        assert "[Non-existent](#missing)" in result

    def test_fix_keeps_link_titles(self, rule: MD051, config: MD051Config) -> None:
        """Fix replaces only the destination, keeping titles and quote markers."""
        content = load_fixture("md051", "link_titles.md")
        doc = Document(Path("link_titles.md"), content)

        result = rule.fix(doc, config)

        assert result == content.replace("#Intro", "#intro")
        fixed_doc = Document(Path("link_titles.md"), result)
        assert rule.check(fixed_doc, config) == []
        assert rule.fix(fixed_doc, config) is None

    def test_tags_in_text(self, rule: MD051, config: MD051Config) -> None:
        """A tag that is only shown in a code span or escaped sets no anchor."""
        content = load_fixture("md051", "tags_in_text.md")
        doc = Document(Path("tags_in_text.md"), content)

        assert [v.message for v in rule.check(doc, config)] == [
            "Link fragment #code not found in document",
            "Link fragment #escaped not found in document",
        ]

    def test_fix_in_table_cell(self, rule: MD051, config: MD051Config) -> None:
        """A pipe in the fragment keeps its backslash, or the link would end with the cell."""
        content = '<i id="q|z"></i>\n\n| a |\n|---|\n| [x](#Q\\|z) |\n'

        fixed = rule.fix(Document(Path("test.md"), content), config)

        assert fixed == content.replace("#Q", "#q")

    def test_link_syntax(self, rule: MD051, config: MD051Config) -> None:
        """Links are those the parser finds, with any text, and not text that looks like one."""
        content = load_fixture("md051", "link_syntax.md")
        doc = Document(Path("link_syntax.md"), content)

        assert [(v.line, v.column, v.message) for v in rule.check(doc, config)] == [
            (3, 21, "Link fragment #missing-a not found in document"),
            (3, 38, "Link fragment #missing-b not found in document"),
            (3, 60, "Link fragment #missing-c not found in document"),
            (5, 5, "Expected: #link-syntax; Actual: #Link-Syntax"),
            (6, 34, "Link fragment #missing-d not found in document"),
        ]
        assert rule.fix(doc, config) == content.replace("#Link-Syntax", "#link-syntax")

    @pytest.mark.parametrize("run", ["a", " "])
    def test_long_unclosed_tag(self, rule: MD051, config: MD051Config, run: str) -> None:
        """The time does not explode with the length of a tag that no ">" follows."""
        doc = Document(Path("test.md"), f"<div>\n<a{run * 30_000}\n</div>\n")

        start = time.perf_counter()
        assert rule.check(doc, config) == []
        assert time.perf_counter() - start < 3
