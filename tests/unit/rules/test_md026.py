import time
from pathlib import Path

import pytest

from mdlint.document import Document
from mdlint.rules.md026 import MD026, MD026Config
from tests.conftest import load_fixture


class TestMD026:
    @pytest.fixture
    def rule(self) -> MD026:
        return MD026()

    @pytest.fixture
    def config(self) -> MD026Config:
        return MD026Config()

    def test_valid_document(self, rule: MD026, config: MD026Config) -> None:
        """Valid document passes the rule."""
        content = load_fixture("md026", "valid.md")
        doc = Document(Path("valid.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_invalid_document(self, rule: MD026, config: MD026Config) -> None:
        """Invalid document triggers violations."""
        content = load_fixture("md026", "invalid.md")
        doc = Document(Path("invalid.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 3
        assert violations[0].line == 1
        assert violations[0].column == 22
        assert violations[0].rule_id == "MD026"
        assert "." in violations[0].message
        assert violations[1].line == 3
        assert violations[1].column == 22
        assert ":" in violations[1].message
        assert violations[2].line == 5
        assert violations[2].column == 27
        assert ";" in violations[2].message

    def test_question_marks_allowed(self, rule: MD026, config: MD026Config) -> None:
        """Question marks are allowed by default."""
        content = "# Is this a question?\n"
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_custom_punctuation(self, rule: MD026) -> None:
        """Custom punctuation configuration."""
        config = MD026Config(punctuation="?")
        content = "# Is this a question?\n"
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert "?" in violations[0].message

    def test_empty_punctuation_disables_rule(self, rule: MD026) -> None:
        """Empty punctuation string disables the rule."""
        config = MD026Config(punctuation="")
        content = "# Heading with period.\n"
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_no_headings(self, rule: MD026, config: MD026Config) -> None:
        """Document without headings."""
        content = "Just some text without headings.\n"
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_closing_atx_hashes(self, rule: MD026, config: MD026Config) -> None:
        """Closing ATX hashes do not hide trailing punctuation."""
        content = "## Heading with period. ##\n"
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert violations[0].line == 1
        assert violations[0].column == 23
        assert "." in violations[0].message

    def test_closing_atx_hashes_no_punctuation(self, rule: MD026, config: MD026Config) -> None:
        """Closing ATX hashes without trailing punctuation pass."""
        content = "## Clean heading ##\n"
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_setext_heading(self, rule: MD026, config: MD026Config) -> None:
        """Setext headings are checked for trailing punctuation."""
        content = "Heading text.\n===\n"
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert violations[0].line == 1
        assert violations[0].column == 13
        assert "." in violations[0].message

    def test_setext_heading_valid(self, rule: MD026, config: MD026Config) -> None:
        """Setext headings without trailing punctuation pass."""
        content = "Clean heading\n===\n"
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_html_entity_not_flagged(self, rule: MD026, config: MD026Config) -> None:
        """HTML entity references at end of heading are not flagged."""
        content = "# Heading with &copy;\n\n## Heading with &#169;\n\n### Heading with &#x000A9;\n"
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_html_entity_only_exempts_semicolon(self, rule: MD026, config: MD026Config) -> None:
        """HTML entity exemption only applies to semicolons."""
        content = "# Heading with period.\n"
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert "." in violations[0].message

    def test_bare_semicolon_still_flagged(self, rule: MD026, config: MD026Config) -> None:
        """A bare trailing semicolon (not an HTML entity) is still flagged."""
        content = "# Heading with semicolon;\n"
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert ";" in violations[0].message

    def test_shortcodes_and_runs(self, rule: MD026, config: MD026Config) -> None:
        """A trailing emoji shortcode is not punctuation; a time or other text is."""
        content = load_fixture("md026", "shortcodes_and_runs.md")
        doc = Document(Path("shortcodes_and_runs.md"), content)

        violations = rule.check(doc, config)

        assert [(v.line, v.column) for v in violations] == [
            (3, 9),
            (5, 11),
            (7, 16),
            (9, 22),
            (11, 24),
            (13, 14),
            (15, 5),
        ]
        assert "':'" in violations[2].message

    def test_shortcode_after_word(self, rule: MD026, config: MD026Config) -> None:
        """A shortcode right after a word is not punctuation; a bare colon or ratio is."""
        content = load_fixture("md026", "shortcode_after_word.md")
        doc = Document(Path("shortcode_after_word.md"), content)

        violations = rule.check(doc, config)

        assert [(v.line, v.column) for v in violations] == [(7, 20), (9, 11), (11, 18)]
        assert "'.'" in violations[0].message

    @pytest.mark.parametrize(
        ("punctuation", "lines"),
        [(".", [7]), (":", [9, 11])],
    )
    def test_shortcode_after_word_custom_punctuation(
        self, rule: MD026, punctuation: str, lines: list[int]
    ) -> None:
        """A configured punctuation set still exempts shortcodes after a word."""
        content = load_fixture("md026", "shortcode_after_word.md")
        doc = Document(Path("shortcode_after_word.md"), content)

        violations = rule.check(doc, MD026Config(punctuation=punctuation))

        assert [v.line for v in violations] == lines

    def test_fix_shortcode_after_word(self, rule: MD026, config: MD026Config) -> None:
        """Fix keeps the closing colon of a shortcode right after a word."""
        content = load_fixture("md026", "shortcode_after_word.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result == (
            "# Heading:rocket:\n\n## Launch v2:tada:\n\n### Score:100:\n\n"
            "#### Heading:smile:\n\n##### Note\n\n###### Ratio 16:9\n"
        )
        assert rule.fix(Document(Path("test.md"), result), config) is None

    def test_setext_multiline_checks_last_line(self, rule: MD026, config: MD026Config) -> None:
        """Only the last text line of a setext heading ends the heading."""
        content = load_fixture("md026", "setext_multiline.md")
        doc = Document(Path("setext_multiline.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert violations[0].line == 2
        assert violations[0].column == 12
        assert "." in violations[0].message

    def test_full_width_punctuation(self, rule: MD026, config: MD026Config) -> None:
        """Full-width punctuation is flagged by default, except the question mark."""
        content = load_fixture("md026", "full_width.md")
        doc = Document(Path("full_width.md"), content)

        violations = rule.check(doc, config)

        assert [v.line for v in violations] == [1, 3, 5]

    def test_fix_corrects_invalid(self, rule: MD026, config: MD026Config) -> None:
        """Fix removes trailing punctuation from headings."""
        content = load_fixture("md026", "invalid.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_fix_returns_none_for_valid(self, rule: MD026, config: MD026Config) -> None:
        """Fix returns None when no violations exist."""
        content = load_fixture("md026", "valid.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is None

    def test_fix_closing_atx_hashes(self, rule: MD026, config: MD026Config) -> None:
        """Fix removes punctuation before closing ATX hashes."""
        content = "## Heading with period. ##\n"
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result == "## Heading with period ##\n"
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_fix_setext_heading(self, rule: MD026, config: MD026Config) -> None:
        """Fix removes trailing punctuation from setext headings."""
        content = "Heading text.\n===\n"
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result == "Heading text\n===\n"
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_fix_preserves_html_entities(self, rule: MD026, config: MD026Config) -> None:
        """Fix does not remove semicolons from HTML entities."""
        content = "# Heading with &copy;\n"
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is None

    def test_fix_empty_punctuation(self, rule: MD026) -> None:
        """Fix returns None when punctuation config is empty."""
        config = MD026Config(punctuation="")
        content = "# Heading with period.\n"
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is None

    def test_fix_custom_punctuation(self, rule: MD026) -> None:
        """Fix respects custom punctuation configuration."""
        config = MD026Config(punctuation="?")
        content = "# Is this a question?\n"
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result == "# Is this a question\n"
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_fix_shortcodes_and_runs(self, rule: MD026, config: MD026Config) -> None:
        """Fix strips the whole punctuation run and declines when nothing would remain."""
        content = load_fixture("md026", "shortcodes_and_runs.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result == (
            "# Heading :rocket:\n\n## Done\n\n### Wait\n\n#### Time 10:30\n\n"
            "##### Launch :rocket:\n\n###### Copyright &copy;\n\n> ## Quoted\n\n# ...\n"
        )
        fixed_doc = Document(Path("test.md"), result)
        assert [v.line for v in rule.check(fixed_doc, config)] == [15]
        assert rule.fix(fixed_doc, config) is None

    def test_fix_setext_multiline(self, rule: MD026, config: MD026Config) -> None:
        """Fix edits the last text line of a multi-line setext heading."""
        content = load_fixture("md026", "setext_multiline.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result == "First line,\nsecond line\n============\n"
        assert rule.fix(Document(Path("test.md"), result), config) is None

    def test_fix_full_width_punctuation(self, rule: MD026, config: MD026Config) -> None:
        """Fix strips full-width punctuation."""
        content = load_fixture("md026", "full_width.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result == "# 标题\n\n## 标题\n\n### 标题\n\n#### 问题？\n"
        assert rule.fix(Document(Path("test.md"), result), config) is None

    def test_fix_escaped_punctuation(self, rule: MD026, config: MD026Config) -> None:
        """Fix removes the backslash that escapes a removed mark, but no literal backslash."""
        content = load_fixture("md026", "escaped_punctuation.md")
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)
        result = rule.fix(doc, config)

        assert [v.line for v in violations] == [1, 3, 5, 7, 9, 11, 13, 15, 17, 19, 21, 24, 27]
        assert result == (
            "# Welcome\n\n## Step 1 ##\n\n### Go\n\n#### Go\n\n##### Go\n\n"
            "###### Literal backslash\\\\\n\n# Escaped backslash and mark\\\\\n\n"
            "## Full-width mark\\\n\n### Entity &copy;\n\n#### Not an entity &copy\n\n"
            "> ## Quoted\n\nTwo lines\\!\nwith an escape\n---\n\n# \\!\n"
        )
        assert rule.fix(Document(Path("test.md"), result), config) is None

    @pytest.mark.parametrize(
        ("punctuation", "heading", "fixed"),
        [
            ("?", r"# Why\?\?", "# Why"),
            ("!", r"# Why\?\!", r"# Why\?"),
            ("!\\", r"# Go\!", "# Go"),
            ("!\\", r"# Go\\!", "# Go"),
            ("\\", r"# Go\!", None),
        ],
    )
    def test_fix_escaped_custom_punctuation(
        self, rule: MD026, punctuation: str, heading: str, fixed: str | None
    ) -> None:
        """Escapes of configured marks are removed; other escapes stay."""
        doc = Document(Path("test.md"), heading)
        assert rule.fix(doc, MD026Config(punctuation=punctuation)) == fixed

    @pytest.mark.parametrize(
        ("heading", "fixed"),
        [
            ("# Fish &amp; chips;", "# Fish &amp; chips"),
            ("# Fish &amp; chips &copy;;:", "# Fish &amp; chips &copy;"),
            ("# :rocket: Launch:", "# :rocket: Launch"),
            ("# Launch :one::two::", "# Launch :one::two:"),
            ("# Ratio 1:2:3:", "# Ratio 1:2:3"),
        ],
    )
    def test_fix_only_last_symbol_counts(
        self, rule: MD026, config: MD026Config, heading: str, fixed: str
    ) -> None:
        """Only an entity or shortcode at the very end protects its punctuation."""
        assert rule.fix(Document(Path("test.md"), heading), config) == fixed

    @pytest.mark.parametrize(
        ("heading", "fixed"),
        [
            pytest.param(f"# a{' ' * 60_000}b", None, id="spaces"),
            pytest.param(f"# a{':' * 20_000}", "# a", id="colons"),
            pytest.param("# a" + r"\:" * 20_000, "# a", id="escaped-colons"),
            pytest.param("# a" + "\\" * 60_001 + ":", "# a" + "\\" * 60_000, id="backslashes"),
        ],
    )
    def test_long_runs(
        self, rule: MD026, config: MD026Config, heading: str, fixed: str | None
    ) -> None:
        """The time does not explode with the length of a run of spaces or punctuation."""
        doc = Document(Path("test.md"), heading)

        start = time.perf_counter()
        assert rule.fix(doc, config) == fixed
        assert time.perf_counter() - start < 3
