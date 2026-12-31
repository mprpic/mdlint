from pathlib import Path

import pytest
from markdown_it.token import Token

from mdlint.document import Document
from mdlint.rules.md049 import _OFFSET_PARSER
from mdlint.rules.md050 import MD050, MD050Config
from tests.conftest import load_fixture


class TestMD050:
    @pytest.fixture
    def rule(self) -> MD050:
        return MD050()

    @pytest.fixture
    def config(self) -> MD050Config:
        return MD050Config()

    def test_valid_consistent_style(self, rule: MD050, config: MD050Config) -> None:
        """Valid document with consistent strong style."""
        content = load_fixture("md050", "valid.md")
        doc = Document(Path("valid.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_invalid_mixed_styles(self, rule: MD050, config: MD050Config) -> None:
        """Invalid document with mixed strong styles."""
        content = load_fixture("md050", "invalid.md")
        doc = Document(Path("invalid.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert violations[0].rule_id == "MD050"
        assert violations[0].line == 5
        assert violations[0].column == 15
        assert "asterisk" in violations[0].message
        assert "underscore" in violations[0].message

    def test_no_strong_text(self, rule: MD050, config: MD050Config) -> None:
        """Document without any strong text."""
        content = load_fixture("md050", "no_strong.md")
        doc = Document(Path("no_strong.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_config_asterisk_style(self, rule: MD050) -> None:
        """Enforce asterisk style via config."""
        config = MD050Config(style="asterisk")
        content = load_fixture("md050", "asterisk.md")
        doc = Document(Path("asterisk.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_config_asterisk_style_violation(self, rule: MD050) -> None:
        """Asterisk style config with underscore markers."""
        config = MD050Config(style="asterisk")
        content = load_fixture("md050", "underscore.md")
        doc = Document(Path("underscore.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 3
        assert "asterisk" in violations[0].message

    def test_config_underscore_style(self, rule: MD050) -> None:
        """Enforce underscore style via config."""
        config = MD050Config(style="underscore")
        content = load_fixture("md050", "underscore.md")
        doc = Document(Path("underscore.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_config_underscore_style_violation(self, rule: MD050) -> None:
        """Underscore style config with asterisk markers."""
        config = MD050Config(style="underscore")
        content = load_fixture("md050", "asterisk.md")
        doc = Document(Path("asterisk.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 3
        assert "underscore" in violations[0].message

    def test_consistent_first_asterisk(self, rule: MD050, config: MD050Config) -> None:
        """Consistent mode uses first strong style found (asterisks)."""
        content = load_fixture("md050", "invalid.md")
        doc = Document(Path("invalid.md"), content)

        violations = rule.check(doc, config)

        # First style is asterisk, so underscore should be violation
        assert len(violations) == 1
        assert "underscore" in violations[0].message

    def test_consistent_first_underscore(self, rule: MD050, config: MD050Config) -> None:
        """Consistent mode uses first strong style found (underscores)."""
        content = """\
# Test

This uses __underscores__ first.

Then uses **asterisks** later.
"""
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        # First style is underscore, so asterisk should be violation
        assert len(violations) == 1
        assert violations[0].line == 5
        assert violations[0].column == 11
        assert "asterisk" in violations[0].message

    def test_intraword_underscores_no_false_positive(
        self, rule: MD050, config: MD050Config
    ) -> None:
        """Intra-word underscores are not parsed as strong emphasis."""
        content = load_fixture("md050", "intraword.md")
        doc = Document(Path("intraword.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_multiline_paragraph(self, rule: MD050, config: MD050Config) -> None:
        """Correct line/column for strong markers across paragraph lines."""
        content = load_fixture("md050", "multiline.md")
        doc = Document(Path("multiline.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert violations[0].line == 2
        assert violations[0].column == 5

    def test_intraword_underscores_before_strong(self, rule: MD050) -> None:
        """Correct line when intra-word __ text precedes actual strong marker."""
        config = MD050Config(style="asterisk")
        content = load_fixture("md050", "intraword_before_strong.md")
        doc = Document(Path("intraword_before_strong.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert violations[0].line == 2
        assert violations[0].column == 5

    def test_intraword_asterisks_not_flagged(self, rule: MD050, config: MD050Config) -> None:
        """Strong touching a word character or an underscore is not flagged for underscore."""
        content = load_fixture("md050", "intraword_asterisk.md")
        doc = Document(Path("intraword_asterisk.md"), content)

        violations = rule.check(doc, config)

        assert [(v.line, v.column) for v in violations] == [(11, 5)]

    def test_strong_in_list(self, rule: MD050, config: MD050Config) -> None:
        """Strong markers in list items."""
        content = load_fixture("md050", "list.md")
        doc = Document(Path("list.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert violations[0].line == 2
        assert violations[0].column == 13

    def test_strong_in_blockquote(self, rule: MD050, config: MD050Config) -> None:
        """Strong markers in blockquotes."""
        content = load_fixture("md050", "blockquote.md")
        doc = Document(Path("blockquote.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert violations[0].line == 3

    def test_strong_in_heading(self, rule: MD050) -> None:
        """Strong markers in headings."""
        config = MD050Config(style="underscore")
        content = load_fixture("md050", "heading.md")
        doc = Document(Path("heading.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert violations[0].line == 1
        assert violations[0].column == 16

    def test_marker_positions_on_raw_lines(self, rule: MD050) -> None:
        """Columns point at the marker in the raw line, past containers and code spans."""
        content = load_fixture("md050", "marker_positions.md")
        doc = Document(Path("test.md"), content)
        config = MD050Config(style="asterisk")

        violations = rule.check(doc, config)

        assert sorted((v.line, v.column) for v in violations) == [
            (3, 21),
            (6, 3),
            (8, 14),
            (12, 13),
        ]

    def test_image_alt_text(self, rule: MD050) -> None:
        """Strong in image alt text is checked and can set the consistent style."""
        content = load_fixture("md050", "image_alt.md")
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, MD050Config())
        assert [(v.line, v.column) for v in violations] == [(5, 6)]

        violations = rule.check(doc, MD050Config(style="asterisk"))
        assert [(v.line, v.column) for v in violations] == [(3, 6), (7, 11), (7, 65), (9, 7)]

    def test_escaped_pipes_in_table_cells(self, rule: MD050) -> None:
        """Columns count the backslash of each escaped pipe, which the parser drops."""
        content = load_fixture("md050", "escaped_pipe.md")

        violations = rule.check(Document(Path("test.md"), content), MD050Config())

        assert [(v.line, v.column) for v in violations] == [
            (5, 14),
            (6, 18),
            (6, 35),
            (7, 10),
            (7, 18),
            (8, 3),
            (8, 13),
        ]

    def test_parses_only_texts_with_wrong_markers_again(
        self, rule: MD050, config: MD050Config, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Texts whose markers all have the expected style are not parsed a second time."""
        content = "**a** b\n\n" * 20 + "**a** __b__ __c__\n\n__d__\n"
        doc = Document(Path("test.md"), content)
        parsed: list[str] = []
        parse_inline = _OFFSET_PARSER.parseInline

        def record(src: str, env: dict) -> list[Token]:
            parsed.append(src)
            return parse_inline(src, env)

        monkeypatch.setattr(_OFFSET_PARSER, "parseInline", record)

        violations = rule.check(doc, config)

        assert [(v.line, v.column) for v in violations] == [(41, 7), (41, 13), (43, 1)]
        assert parsed == ["**a** __b__ __c__", "__d__"]


class TestMD050Fix:
    @pytest.fixture
    def rule(self) -> MD050:
        return MD050()

    @pytest.fixture
    def config(self) -> MD050Config:
        return MD050Config()

    def test_fix_consistent_converts_to_first_style(self, rule: MD050, config: MD050Config) -> None:
        """Fix in consistent mode converts all strong to match the first marker."""
        content = load_fixture("md050", "invalid.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []
        # First marker is **, so __ should become **
        assert "**underscores**" in result.split("\n")[4]

    def test_fix_returns_none_for_valid(self, rule: MD050, config: MD050Config) -> None:
        """Fix returns None when there are no violations."""
        content = load_fixture("md050", "valid.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is None

    def test_fix_asterisk_style(self, rule: MD050) -> None:
        """Fix converts underscores to asterisks when asterisk style is configured."""
        config = MD050Config(style="asterisk")
        content = load_fixture("md050", "underscore.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_fix_underscore_style(self, rule: MD050) -> None:
        """Fix converts asterisks to underscores when underscore style is configured."""
        config = MD050Config(style="underscore")
        content = load_fixture("md050", "asterisk.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_fix_already_correct_style(self, rule: MD050) -> None:
        """Fix returns None when all strong already matches the configured style."""
        config = MD050Config(style="asterisk")
        content = load_fixture("md050", "asterisk.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is None

    def test_fix_no_strong(self, rule: MD050, config: MD050Config) -> None:
        """Fix returns None for document without strong text."""
        content = load_fixture("md050", "no_strong.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is None

    def test_fix_multiline(self, rule: MD050, config: MD050Config) -> None:
        """Fix replaces strong markers in multi-line paragraphs."""
        content = load_fixture("md050", "multiline.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_fix_list(self, rule: MD050, config: MD050Config) -> None:
        """Fix replaces strong markers in list items."""
        content = load_fixture("md050", "list.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_fix_blockquote(self, rule: MD050, config: MD050Config) -> None:
        """Fix replaces strong markers in blockquotes."""
        content = load_fixture("md050", "blockquote.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_fix_skips_intraword_asterisks(self, rule: MD050, config: MD050Config) -> None:
        """Fix leaves intraword strong alone and converts the rest."""
        content = load_fixture("md050", "intraword_asterisk.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result == content.replace("**regular**", "__regular__")

    def test_fix_empty_document(self, rule: MD050, config: MD050Config) -> None:
        """Fix returns None for empty document."""
        doc = Document(Path("empty.md"), "")
        result = rule.fix(doc, config)
        assert result is None

    def test_fixable_property(self, rule: MD050) -> None:
        """Rule reports as fixable."""
        assert rule.fixable is True

    def test_fix_marker_positions_on_raw_lines(self, rule: MD050) -> None:
        """Fix rewrites the markers themselves, not text at the inline-content offset."""
        content = load_fixture("md050", "marker_positions.md")
        doc = Document(Path("test.md"), content)
        config = MD050Config(style="asterisk")

        result = rule.fix(doc, config)

        assert result is not None
        lines = result.splitlines()
        assert lines[2] == "Call `__init__` and **bold**."
        assert lines[5] == "- **strong**"
        assert lines[7] == "> Quote with **strong**"
        assert lines[11] == "| `__a__` | **a** |"
        assert rule.check(Document(Path("test.md"), result), config) == []
        assert rule.fix(Document(Path("test.md"), result), config) is None

    def test_fix_image_alt_text(self, rule: MD050) -> None:
        """Fix rewrites markers in image alt text and takes the consistent style from them."""
        content = load_fixture("md050", "image_alt.md")
        doc = Document(Path("test.md"), content)

        result = rule.fix(doc, MD050Config())
        assert result is not None
        assert result.split("\n")[4] == "Then __asterisk__ strong is inconsistent."

        config = MD050Config(style="asterisk")
        result = rule.fix(doc, config)
        assert result is not None
        lines = result.split("\n")
        assert lines[2] == "![An **underscored** word](a.png) sets the style."
        assert lines[6] == (
            "[![Linked **alt**](b.png)](https://example.com) and ![Reference **alt**][ref]."
        )
        assert lines[8:10] == ["![Two **line", "alt** text](c.png)"]
        assert rule.check(Document(Path("test.md"), result), config) == []

    @pytest.mark.parametrize(
        ("fixture", "converted", "left"),
        [
            (
                "adjacent_underscore.md",
                [
                    ("**plain**", "__plain__"),
                    ("**Note: _left_**", "__Note: _left___"),
                    ("**Note: _nested_**", "__Note: _nested___"),
                    ("**two**", "__two__"),
                ],
                [(3, 1), (5, 1), (9, 10)],
            ),
            (
                "adjacent_asterisk.md",
                [
                    ("__plain__", "**plain**"),
                    ("*__nested__*", "***nested***"),
                ],
                [(3, 1), (5, 6)],
            ),
        ],
    )
    def test_fix_skips_merging_markers(
        self,
        rule: MD050,
        config: MD050Config,
        fixture: str,
        converted: list[tuple[str, str]],
        left: list[tuple[int, int]],
    ) -> None:
        """If converting all strong changes the rendering, fix leaves the merging markers."""
        content = load_fixture("md050", fixture)
        expected = content
        for old, new in converted:
            expected = expected.replace(old, new)

        result = rule.fix(Document(Path("test.md"), content), config)

        assert result == expected
        violations = rule.check(Document(Path("test.md"), result), config)
        assert [(v.line, v.column) for v in violations] == left

    @pytest.mark.parametrize(
        ("fixture", "old", "new"),
        [
            ("blocked_asterisk.md", "__", "**"),
            ("blocked_underscore.md", "**", "__"),
        ],
    )
    def test_fix_converts_around_blocked_pairs(
        self, rule: MD050, config: MD050Config, fixture: str, old: str, new: str
    ) -> None:
        """A pair with the other marker in its text does not keep the rest from being fixed."""
        content = load_fixture("md050", fixture)
        expected = content
        for word in ["first", "last", "one", "four", "a", "d", "g"]:
            expected = expected.replace(f"{old}{word}{old}", f"{new}{word}{new}")

        result = rule.fix(Document(Path("test.md"), content), config)

        assert result == expected
        assert Document.render_html(expected) == Document.render_html(content)

    def test_fix_skips_reference_labels(self, rule: MD050, config: MD050Config) -> None:
        """Fix leaves strong text that is also a reference label and converts the rest."""
        content = load_fixture("md050", "reference_label.md")
        expected = content
        for old, new in [
            ("__plain__", "**plain**"),
            ("[__text__]", "[**text**]"),
            ("[__alt__]", "[**alt**]"),
            ("[__inline__]", "[**inline**]"),
            ("__see [__label__] here__", "**see [__label__] here**"),
            ("styles [__both__]", "styles [**both**]"),
        ]:
            expected = expected.replace(old, new)

        result = rule.fix(Document(Path("test.md"), content), config)

        assert result == expected
        assert Document.render_html(expected) == Document.render_html(content)
        assert rule.fix(Document(Path("test.md"), expected), config) in (None, expected)

    def test_fix_converts_merging_markers_next_to_label(
        self, rule: MD050, config: MD050Config
    ) -> None:
        """Markers that merge with a neighbor are converted if only the label is in the way."""
        content = "**x** [*__a__*] *__b__*\n\n[*__a__*]: https://example.com/\n"
        doc = Document(Path("test.md"), content)

        assert rule.fix(doc, config) == content.replace("*__b__*", "***b***")

    def test_fix_escaped_pipes_in_table_cells(self, rule: MD050, config: MD050Config) -> None:
        """Fix converts markers in cells with escaped pipes and keeps the backslashes."""
        content = load_fixture("md050", "escaped_pipe.md")

        result = rule.fix(Document(Path("test.md"), content), config)

        assert result == content.replace("__", "**")
