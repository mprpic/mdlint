from pathlib import Path

import pytest
from markdown_it.token import Token

from mdlint.document import Document
from mdlint.rules.md049 import _OFFSET_PARSER, MD049, MD049Config
from tests.conftest import load_fixture


class TestMD049:
    @pytest.fixture
    def rule(self) -> MD049:
        return MD049()

    @pytest.fixture
    def config(self) -> MD049Config:
        return MD049Config()

    def test_valid_consistent_emphasis(self, rule: MD049, config: MD049Config) -> None:
        """Valid document with consistent emphasis markers."""
        content = load_fixture("md049", "valid.md")
        doc = Document(Path("valid.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_invalid_mixed_emphasis(self, rule: MD049, config: MD049Config) -> None:
        """Invalid document with mixed emphasis markers."""
        content = load_fixture("md049", "invalid.md")
        doc = Document(Path("invalid.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert violations[0].rule_id == "MD049"
        assert violations[0].line == 5
        assert violations[0].column == 15
        assert "underscore" in violations[0].message

    def test_no_emphasis(self, rule: MD049, config: MD049Config) -> None:
        """Document without emphasis."""
        content = load_fixture("md049", "no_emphasis.md")
        doc = Document(Path("no_emphasis.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_config_asterisk_style(self, rule: MD049) -> None:
        """Enforce asterisk style via config."""
        config = MD049Config(style="asterisk")
        content = load_fixture("md049", "asterisk.md")
        doc = Document(Path("asterisk.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_config_asterisk_style_violation(self, rule: MD049) -> None:
        """Asterisk style config with underscore emphasis."""
        config = MD049Config(style="asterisk")
        content = load_fixture("md049", "underscore.md")
        doc = Document(Path("underscore.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 4
        assert violations[0].line == 3
        assert violations[0].column == 15
        assert "asterisk" in violations[0].message

    def test_config_underscore_style(self, rule: MD049) -> None:
        """Enforce underscore style via config."""
        config = MD049Config(style="underscore")
        content = load_fixture("md049", "underscore.md")
        doc = Document(Path("underscore.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_config_underscore_style_violation(self, rule: MD049) -> None:
        """Underscore style config with asterisk emphasis."""
        config = MD049Config(style="underscore")
        content = load_fixture("md049", "asterisk.md")
        doc = Document(Path("asterisk.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 4
        assert violations[0].line == 3
        assert violations[0].column == 15
        assert "underscore" in violations[0].message

    def test_underscore_in_words_not_emphasis(self, rule: MD049, config: MD049Config) -> None:
        """Underscores inside words should not be treated as emphasis."""
        content = load_fixture("md049", "underscore_in_words.md")
        doc = Document(Path("underscore_in_words.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_multi_line_paragraph(self, rule: MD049) -> None:
        """Emphasis in multi-line paragraph reports correct line number."""
        config = MD049Config(style="underscore")
        content = load_fixture("md049", "multi_line.md")
        doc = Document(Path("multi_line.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert violations[0].line == 3
        assert violations[0].column == 6

    def test_code_block_emphasis_ignored(self, rule: MD049, config: MD049Config) -> None:
        """Emphasis markers inside code blocks should be ignored."""
        content = load_fixture("md049", "code_block.md")
        doc = Document(Path("code_block.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_code_span_emphasis_ignored(self, rule: MD049, config: MD049Config) -> None:
        """Emphasis markers inside code spans should be ignored."""
        content = load_fixture("md049", "code_span.md")
        doc = Document(Path("code_span.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_multiple_emphasis_same_line(self, rule: MD049) -> None:
        """Multiple emphasis markers on same line have correct columns."""
        config = MD049Config(style="underscore")
        content = load_fixture("md049", "multiple_same_line.md")
        doc = Document(Path("multiple_same_line.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 3
        assert violations[0].column == 1
        assert violations[1].column == 11
        assert violations[2].column == 21

    def test_intraword_emphasis_not_flagged(self, rule: MD049) -> None:
        """Intraword emphasis using asterisks is not flagged when underscore style is enforced."""
        config = MD049Config(style="underscore")
        content = load_fixture("md049", "intraword.md")
        doc = Document(Path("intraword.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_intraword_mixed_with_regular(self, rule: MD049) -> None:
        """Intraword emphasis is skipped but regular mismatches are still flagged."""
        config = MD049Config(style="underscore")
        doc = Document(Path("test.md"), "_regular_ and *a*1 and *wrong* emphasis.\n")

        violations = rule.check(doc, config)

        # *a*1 is intraword (not flagged), *wrong* is not (flagged)
        assert len(violations) == 1
        assert violations[0].column == 24

    def test_intraword_next_to_underscores_not_flagged(
        self, rule: MD049, config: MD049Config
    ) -> None:
        """Emphasis touching an underscore is intraword: a new "_" would merge with it."""
        content = load_fixture("md049", "intraword_underscore.md")
        doc = Document(Path("intraword_underscore.md"), content)

        violations = rule.check(doc, config)

        assert [(v.line, v.column) for v in violations] == [(15, 1)]

    def test_empty_document(self, rule: MD049, config: MD049Config) -> None:
        """Empty document produces no violations."""
        doc = Document(Path("empty.md"), "")

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_marker_positions_on_raw_lines(self, rule: MD049) -> None:
        """Columns point at the marker in the raw line, past containers and code spans."""
        content = load_fixture("md049", "marker_positions.md")
        doc = Document(Path("test.md"), content)
        config = MD049Config(style="asterisk")

        violations = rule.check(doc, config)

        assert sorted((v.line, v.column) for v in violations) == [
            (4, 3),
            (6, 14),
            (8, 22),
            (12, 11),
        ]

    def test_image_alt_text(self, rule: MD049) -> None:
        """Emphasis in image alt text is checked and can set the consistent style."""
        content = load_fixture("md049", "image_alt.md")
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, MD049Config())
        assert [(v.line, v.column) for v in violations] == [(5, 6)]

        violations = rule.check(doc, MD049Config(style="asterisk"))
        assert [(v.line, v.column) for v in violations] == [(3, 6), (7, 11), (7, 63), (9, 7)]

    def test_escaped_pipes_in_table_cells(self, rule: MD049) -> None:
        """Columns count the backslash of each escaped pipe, which the parser drops."""
        content = load_fixture("md049", "escaped_pipe.md")

        violations = rule.check(Document(Path("test.md"), content), MD049Config())

        assert [(v.line, v.column) for v in violations] == [
            (5, 12),
            (6, 18),
            (6, 33),
            (7, 10),
            (7, 16),
            (8, 3),
            (8, 11),
        ]

    def test_footnote_labels(self, rule: MD049) -> None:
        """Markers in the labels of footnotes are not emphasis, and do not hide the ones around."""
        config = MD049Config(style="asterisk")
        document = Document(Path("test.md"), load_fixture("md049", "footnote_labels.md"))

        assert [(v.line, v.column) for v in rule.check(document, config)] == [(3, 21), (5, 11)]
        fixed = load_fixture("md049", "footnote_labels_fixed.md")
        assert rule.fix(document, config) == fixed

    def test_parses_only_texts_with_wrong_markers_again(
        self, rule: MD049, config: MD049Config, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Texts whose markers all have the expected style are not parsed a second time."""
        content = "*a* b\n\n" * 20 + "*a* _b_ _c_\n\n_d_\n"
        doc = Document(Path("test.md"), content)
        parsed: list[str] = []
        parse_inline = _OFFSET_PARSER.parseInline

        def record(src: str, env: dict) -> list[Token]:
            parsed.append(src)
            return parse_inline(src, env)

        monkeypatch.setattr(_OFFSET_PARSER, "parseInline", record)

        violations = rule.check(doc, config)

        assert [(v.line, v.column) for v in violations] == [(41, 5), (41, 9), (43, 1)]
        # The first text is in the list because its marker sets the expected style
        assert parsed == ["*a* b", "*a* _b_ _c_", "_d_"]

    def test_marker_on_code_block_line_does_not_set_style(
        self, rule: MD049, config: MD049Config
    ) -> None:
        """A marker whose computed line belongs to a code block is not looked at."""
        doc = Document(Path("test.md"), "*a*\n\n_b_ and *c*\n")
        doc.code_block_lines = {1}

        assert [(v.line, v.column) for v in rule.check(doc, config)] == [(3, 9)]


class TestMD049Fix:
    @pytest.fixture
    def rule(self) -> MD049:
        return MD049()

    @pytest.fixture
    def config(self) -> MD049Config:
        return MD049Config()

    def test_fix_consistent_converts_to_first_style(self, rule: MD049, config: MD049Config) -> None:
        """Fix in consistent mode converts all emphasis to match the first marker."""
        content = load_fixture("md049", "invalid.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []
        # First marker is *, so underscores should become asterisks
        assert "*italic*" in result.split("\n")[4]

    def test_fix_returns_none_for_valid(self, rule: MD049, config: MD049Config) -> None:
        """Fix returns None when there are no violations."""
        content = load_fixture("md049", "valid.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is None

    def test_fix_asterisk_style(self, rule: MD049) -> None:
        """Fix converts underscores to asterisks when asterisk style is configured."""
        config = MD049Config(style="asterisk")
        content = load_fixture("md049", "underscore.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_fix_underscore_style(self, rule: MD049) -> None:
        """Fix converts asterisks to underscores when underscore style is configured."""
        config = MD049Config(style="underscore")
        content = load_fixture("md049", "asterisk.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_fix_already_correct_style(self, rule: MD049) -> None:
        """Fix returns None when all emphasis already matches the configured style."""
        config = MD049Config(style="asterisk")
        content = load_fixture("md049", "asterisk.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is None

    def test_fix_no_emphasis(self, rule: MD049, config: MD049Config) -> None:
        """Fix returns None for document without emphasis."""
        content = load_fixture("md049", "no_emphasis.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is None

    def test_fix_multiple_same_line(self, rule: MD049) -> None:
        """Fix replaces multiple emphasis markers on the same line."""
        config = MD049Config(style="underscore")
        content = load_fixture("md049", "multiple_same_line.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []
        assert result.startswith("_foo_ and _bar_ and _baz_")

    def test_fix_multi_line(self, rule: MD049) -> None:
        """Fix replaces emphasis in multi-line paragraphs."""
        config = MD049Config(style="underscore")
        content = load_fixture("md049", "multi_line.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_fix_skips_intraword_emphasis(self, rule: MD049) -> None:
        """Fix does not convert intraword asterisks to underscores."""
        config = MD049Config(style="underscore")
        content = load_fixture("md049", "intraword.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is None

    def test_fix_intraword_mixed_with_regular(self, rule: MD049) -> None:
        """Fix converts regular mismatches but skips intraword emphasis."""
        config = MD049Config(style="underscore")
        doc = Document(Path("test.md"), "_regular_ and *a*1 and *wrong* emphasis.\n")
        result = rule.fix(doc, config)
        assert result is not None
        assert "_wrong_" in result
        assert "*a*1" in result
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_fix_skips_emphasis_next_to_underscores(self, rule: MD049, config: MD049Config) -> None:
        """Fix leaves emphasis touching an underscore alone and converts the rest."""
        content = load_fixture("md049", "intraword_underscore.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result == content.replace("*regular*", "_regular_")

    def test_fix_empty_document(self, rule: MD049, config: MD049Config) -> None:
        """Fix returns None for empty document."""
        doc = Document(Path("empty.md"), "")
        result = rule.fix(doc, config)
        assert result is None

    def test_fixable_property(self, rule: MD049) -> None:
        """Rule reports as fixable."""
        assert rule.fixable is True

    def test_fix_marker_positions_on_raw_lines(self, rule: MD049) -> None:
        """Fix rewrites the markers themselves, not text at the inline-content offset."""
        content = load_fixture("md049", "marker_positions.md")
        doc = Document(Path("test.md"), content)
        config = MD049Config(style="asterisk")

        result = rule.fix(doc, config)

        assert result is not None
        lines = result.splitlines()
        assert lines[3] == "- *em*"
        assert lines[5] == "> Quote with *em*"
        assert lines[7] == "Use `snake_case` and *em*."
        assert lines[11] == "| `_a_` | *a* |"
        assert rule.check(Document(Path("test.md"), result), config) == []
        assert rule.fix(Document(Path("test.md"), result), config) is None

    def test_fix_image_alt_text(self, rule: MD049) -> None:
        """Fix rewrites markers in image alt text and takes the consistent style from them."""
        content = load_fixture("md049", "image_alt.md")
        doc = Document(Path("test.md"), content)

        result = rule.fix(doc, MD049Config())
        assert result is not None
        assert result.split("\n")[4] == "Then _asterisk_ emphasis is inconsistent."

        config = MD049Config(style="asterisk")
        result = rule.fix(doc, config)
        assert result is not None
        lines = result.split("\n")
        assert lines[2] == "![An *underscored* word](a.png) sets the style."
        assert lines[6] == (
            "[![Linked *alt*](b.png)](https://example.com) and ![Reference *alt*][ref]."
        )
        assert lines[8:10] == ["![Two *line", "alt* text](c.png)"]
        assert rule.check(Document(Path("test.md"), result), config) == []

    @pytest.mark.parametrize(
        ("fixture", "converted", "left"),
        [
            (
                "adjacent_asterisk.md",
                [
                    ("_plain_", "*plain*"),
                    ("**Note: _nested_**", "**Note: *nested***"),
                ],
                [(3, 2), (5, 4)],
            ),
            (
                "adjacent_underscore.md",
                [
                    ("*plain*", "_plain_"),
                    ("*_nested_ first*", "__nested_ first_"),
                    ("*See [this][_ref]*", "_See [this][_ref]_"),
                    ("****x***, y*", "*_**x**_, y*"),
                ],
                [(3, 1), (9, 1)],
            ),
        ],
    )
    def test_fix_skips_merging_markers(
        self,
        rule: MD049,
        config: MD049Config,
        fixture: str,
        converted: list[tuple[str, str]],
        left: list[tuple[int, int]],
    ) -> None:
        """If converting all emphasis changes the rendering, fix leaves the merging markers."""
        content = load_fixture("md049", fixture)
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
            ("blocked_asterisk.md", "_", "*"),
            ("blocked_underscore.md", "*", "_"),
        ],
    )
    def test_fix_converts_around_blocked_pairs(
        self, rule: MD049, config: MD049Config, fixture: str, old: str, new: str
    ) -> None:
        """A pair with the other marker in its text does not keep the rest from being fixed."""
        content = load_fixture("md049", fixture)
        expected = content
        for word in ["first", "last", "one", "four", "a", "d", "g"]:
            expected = expected.replace(f"{old}{word}{old}", f"{new}{word}{new}")

        result = rule.fix(Document(Path("test.md"), content), config)

        assert result == expected
        assert Document.render_html(expected) == Document.render_html(content)

    def test_fix_skips_reference_labels(self, rule: MD049, config: MD049Config) -> None:
        """Fix leaves emphasis text that is also a reference label and converts the rest."""
        content = load_fixture("md049", "reference_label.md")
        expected = content
        for old, new in [
            ("_plain_", "*plain*"),
            ("[_text_]", "[*text*]"),
            ("[_alt_]", "[*alt*]"),
            ("[_inline_]", "[*inline*]"),
            ("_see [_label_] here_", "*see [_label_] here*"),
            ("styles [_both_]", "styles [*both*]"),
        ]:
            expected = expected.replace(old, new)

        result = rule.fix(Document(Path("test.md"), content), config)

        assert result == expected
        assert Document.render_html(expected) == Document.render_html(content)
        assert rule.fix(Document(Path("test.md"), expected), config) in (None, expected)

    def test_links_to_any_address(self, rule: MD049, config: MD049Config) -> None:
        """Markers in an address are not emphasis, and do not keep the rest from being fixed."""
        content = load_fixture("md049", "any_address.md")
        doc = Document(Path("any_address.md"), content)

        assert [(v.line, v.column) for v in rule.check(doc, config)] == [(3, 60)]
        assert rule.fix(doc, config) == content.replace("*another*", "_another_")

    def test_fix_escaped_pipes_in_table_cells(self, rule: MD049, config: MD049Config) -> None:
        """Fix converts markers in cells with escaped pipes and keeps the backslashes."""
        content = load_fixture("md049", "escaped_pipe.md")

        result = rule.fix(Document(Path("test.md"), content), config)

        assert result == content.replace("_", "*")
