from pathlib import Path

import pytest

from mdlint.document import Document
from mdlint.rules.md052 import MD052, MD052Config
from tests.conftest import load_fixture


class TestMD052:
    @pytest.fixture
    def rule(self) -> MD052:
        return MD052()

    @pytest.fixture
    def config(self) -> MD052Config:
        return MD052Config()

    def test_valid_document(self, rule: MD052, config: MD052Config) -> None:
        """Valid document passes the rule."""
        content = load_fixture("md052", "valid.md")
        doc = Document(Path("valid.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_invalid_document(self, rule: MD052, config: MD052Config) -> None:
        """Invalid document triggers violations."""
        content = load_fixture("md052", "invalid.md")
        doc = Document(Path("invalid.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 3
        assert violations[0].rule_id == "MD052"
        assert violations[0].line == 3
        assert "undefined" in violations[0].message.lower()
        assert violations[1].line == 5
        assert "missing" in violations[1].message.lower()
        assert violations[2].line == 7
        assert "no-image" in violations[2].message.lower()

    def test_full_reference_link_undefined(self, rule: MD052, config: MD052Config) -> None:
        """Full reference links with undefined labels are flagged."""
        content = """\
# Test

See [this link][undefined-ref] for more.

[other-ref]: https://example.com
"""
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert violations[0].line == 3
        assert "undefined-ref" in violations[0].message

    def test_collapsed_reference_link_undefined(self, rule: MD052, config: MD052Config) -> None:
        """Collapsed reference links with undefined labels are flagged."""
        content = """\
# Test

See [undefined][] for more.
"""
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert violations[0].line == 3
        assert "undefined" in violations[0].message

    def test_shortcut_syntax_disabled_by_default(self, rule: MD052, config: MD052Config) -> None:
        """Shortcut syntax is not checked by default."""
        content = load_fixture("md052", "shortcut_syntax.md")
        doc = Document(Path("shortcut_syntax.md"), content)

        violations = rule.check(doc, config)

        # Shortcut syntax should not trigger violations by default
        assert len(violations) == 0

    def test_shortcut_syntax_enabled(self, rule: MD052) -> None:
        """Shortcut syntax triggers violations when enabled."""
        content = load_fixture("md052", "shortcut_syntax.md")
        doc = Document(Path("shortcut_syntax.md"), content)
        config = MD052Config(shortcut_syntax=True)

        violations = rule.check(doc, config)

        # Both shortcut references should be flagged
        assert len(violations) == 2
        assert violations[0].line == 3
        assert "shortcut" in violations[0].message.lower()
        assert violations[1].line == 5
        assert "another-shortcut" in violations[1].message.lower()

    def test_ignored_labels_default(self, rule: MD052, config: MD052Config) -> None:
        """Default ignored labels include 'x' for task lists."""
        content = load_fixture("md052", "ignored_labels.md")
        doc = Document(Path("ignored_labels.md"), content)

        violations = rule.check(doc, config)

        # Only 'undefined' should be flagged, not 'x'
        assert len(violations) == 1
        assert "undefined" in violations[0].message.lower()

    def test_custom_ignored_labels(self, rule: MD052) -> None:
        """Custom ignored labels are respected."""
        content = """\
# Test

See [custom-ignore][] link.

And [flagged][] reference.
"""
        doc = Document(Path("test.md"), content)
        config = MD052Config(ignored_labels=["custom-ignore"])

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert "flagged" in violations[0].message

    def test_image_reference_undefined(self, rule: MD052, config: MD052Config) -> None:
        """Image references with undefined labels are flagged."""
        content = """\
# Test

![alt text][no-such-image]
"""
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert "no-such-image" in violations[0].message

    def test_image_reference_collapsed(self, rule: MD052, config: MD052Config) -> None:
        """Collapsed image references with undefined labels are flagged."""
        content = """\
# Test

![missing][]
"""
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert "missing" in violations[0].message

    def test_defined_references_pass(self, rule: MD052, config: MD052Config) -> None:
        """Defined references do not trigger violations."""
        content = """\
# Test

[link][defined]

[defined]: https://example.com
"""
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_case_insensitive_label_matching(self, rule: MD052, config: MD052Config) -> None:
        """Label matching is case-insensitive."""
        content = """\
# Test

[link][MyLabel]

[mylabel]: https://example.com
"""
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_reference_in_code_block_ignored(self, rule: MD052, config: MD052Config) -> None:
        """References inside code blocks are not checked."""
        content = """\
# Test

```markdown
[undefined][ref]
```
"""
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_reference_in_inline_code_ignored(self, rule: MD052, config: MD052Config) -> None:
        """References inside inline code are not checked."""
        content = """\
# Test

Use `[undefined][ref]` syntax for links.
"""
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_multiple_references_same_label(self, rule: MD052, config: MD052Config) -> None:
        """Multiple uses of same undefined label are all flagged."""
        content = """\
# Test

[text1][undefined]

[text2][undefined]
"""
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 2
        assert violations[0].line == 3
        assert violations[1].line == 5

    def test_violation_context(self, rule: MD052, config: MD052Config) -> None:
        """Violations include line content as context."""
        content = "[link][undefined]"
        doc = Document(Path("test.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert violations[0].context == content

    def test_reference_in_html_comment_ignored(self, rule: MD052, config: MD052Config) -> None:
        """References inside HTML comments are not checked."""
        content = load_fixture("md052", "html_comment.md")
        doc = Document(Path("html_comment.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_definition_in_code_block_does_not_count(
        self, rule: MD052, config: MD052Config
    ) -> None:
        """A definition shown inside a code block does not define the label."""
        content = load_fixture("md052", "code_block_definition.md")
        doc = Document(Path("code_block_definition.md"), content)

        violations = rule.check(doc, config)

        assert [(v.line, v.message) for v in violations] == [
            (3, 'Missing link/image reference definition: "ref"')
        ]

    def test_definition_in_blockquote_counts(self, rule: MD052, config: MD052Config) -> None:
        """A definition inside a blockquote defines the label."""
        content = load_fixture("md052", "blockquote_definition.md")
        doc = Document(Path("blockquote_definition.md"), content)

        assert rule.check(doc, config) == []

    def test_label_whitespace_is_collapsed(self, rule: MD052, config: MD052Config) -> None:
        """Labels match with internal whitespace collapsed and case ignored."""
        content = load_fixture("md052", "label_whitespace.md")
        doc = Document(Path("label_whitespace.md"), content)

        assert rule.check(doc, config) == []

    def test_reference_forms(self, rule: MD052, config: MD052Config) -> None:
        """References are found where they start, also when nested, wrapped or in containers."""
        content = load_fixture("md052", "reference_forms.md")
        doc = Document(Path("reference_forms.md"), content)

        assert [(v.line, v.column, v.message.split(": ")[1]) for v in rule.check(doc, config)] == [
            (3, 1, '"around-image"'),
            (3, 33, '"around-brackets"'),
            (5, 9, '"outer"'),
            (5, 10, '"inner"'),
            (7, 14, '"wrapped-text"'),
            (8, 38, '"wrapped label"'),
            (9, 12, '"a collapsed label"'),
            (12, 32, '"in quote"'),
            (13, 15, '"in-item"'),
            (15, 9, '"head"'),
            (17, 6, '"cell"'),
            (17, 24, '"cell"'),
            (19, 24, '"two"'),
            (21, 18, r'"esc\]aped"'),
            (23, 15, '"in-alt"'),
            (25, 49, '"alt"'),
            (25, 77, '"alt"'),
            (27, 1, '"around-link"'),
        ]

    def test_not_references(self, rule: MD052, config: MD052Config) -> None:
        """Brackets that could not become a link are not references."""
        content = load_fixture("md052", "not_references.md")
        doc = Document(Path("not_references.md"), content)

        assert rule.check(doc, config) == []

    def test_inline_link_after_empty_brackets(self, rule: MD052) -> None:
        """An inline link is no label for the empty brackets before it, but may be one for text."""
        content = load_fixture("md052", "empty_brackets.md")
        doc = Document(Path("empty_brackets.md"), content)
        expected = [
            (13, 7, '"undefined"'),
            (13, 24, '"no-image"'),
            (13, 41, '"spaced"'),
            (15, 1, '"label"'),
            (15, 40, '"image"'),
            (17, 1, '"nested"'),
        ]

        for shortcut_syntax in (False, True):
            violations = rule.check(doc, MD052Config(shortcut_syntax=shortcut_syntax))

            assert [(v.line, v.column, v.message.split(": ")[1]) for v in violations] == expected

    def test_shortcut_forms(self, rule: MD052) -> None:
        """Shortcut checking reports each reference once and skips other uses of brackets."""
        content = load_fixture("md052", "shortcut_forms.md")
        doc = Document(Path("shortcut_forms.md"), content)
        config = MD052Config(shortcut_syntax=True)

        assert [(v.line, v.column, v.message.split(": ")[1]) for v in rule.check(doc, config)] == [
            (3, 8, '"label"'),
            (3, 32, '"a shortcut"'),
            (4, 14, '"image"'),
            (6, 71, '"be"'),
        ]

    def test_references_to_any_address(self, rule: MD052, config: MD052Config) -> None:
        """A definition or link to a script or local file is one like any other."""
        content = load_fixture("md052", "any_address.md")
        doc = Document(Path("any_address.md"), content)

        assert [(v.line, v.column) for v in rule.check(doc, config)] == [(3, 42)]

    def test_default_config(self) -> None:
        """Test default configuration values."""
        config = MD052Config()

        assert config.shortcut_syntax is False
        assert config.ignored_labels == ["x"]

    def test_footnotes(self, rule: MD052, config: MD052Config) -> None:
        """A footnote is no missing reference, and the brackets next to it are not its text."""
        doc = Document(Path("footnotes.md"), load_fixture("md052", "footnotes.md"))

        assert [(v.line, v.column, v.message.split('"')[1]) for v in rule.check(doc, config)] == [
            (5, 26, "undefined"),
            (5, 45, "^missing"),
            (5, 66, "^also"),
        ]
