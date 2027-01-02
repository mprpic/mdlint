import re
from pathlib import Path
from unittest.mock import patch

import pytest

from mdlint.document import Document
from mdlint.rules.md034 import MD034
from mdlint.rules.md044 import MD044, MD044Config
from tests.conftest import load_fixture


class TestMD044:
    @pytest.fixture
    def rule(self) -> MD044:
        return MD044()

    @pytest.fixture
    def config(self) -> MD044Config:
        return MD044Config(names=["JavaScript", "GitHub", "Python"])

    def test_valid_document(self, rule: MD044, config: MD044Config) -> None:
        """Valid document passes the rule."""
        content = load_fixture("md044", "valid.md")
        doc = Document(Path("valid.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_invalid_document(self, rule: MD044, config: MD044Config) -> None:
        """Invalid document triggers violations."""
        content = load_fixture("md044", "invalid.md")
        doc = Document(Path("invalid.md"), content)

        violations = rule.check(doc, config)

        assert len(violations) == 6
        assert violations[0].rule_id == "MD044"
        assert "javascript" in violations[0].message
        assert "JavaScript" in violations[0].message

    def test_no_names_configured(self, rule: MD044) -> None:
        """No violations when no names are configured."""
        content = "This has javascript and github mentions."
        doc = Document(Path("test.md"), content)
        config = MD044Config()

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_single_name(self, rule: MD044) -> None:
        """Single name configuration works."""
        content = "I love javascript!"
        doc = Document(Path("test.md"), content)
        config = MD044Config(names=["JavaScript"])

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert "javascript" in violations[0].message
        assert "JavaScript" in violations[0].message

    def test_case_insensitive_matching(self, rule: MD044) -> None:
        """Names are matched case-insensitively."""
        content = "JAVASCRIPT and Javascript and javascript"
        doc = Document(Path("test.md"), content)
        config = MD044Config(names=["JavaScript"])

        violations = rule.check(doc, config)

        assert len(violations) == 3

    def test_code_blocks_excluded_by_default(self, rule: MD044) -> None:
        """Code blocks and inline code are excluded by default."""
        content = load_fixture("md044", "code_blocks.md")
        doc = Document(Path("code_blocks.md"), content)
        config = MD044Config(names=["JavaScript"])

        violations = rule.check(doc, config)

        # Should not flag javascript in fenced code block or inline code
        assert len(violations) == 0

    @pytest.mark.parametrize(("code_blocks", "expected"), [(False, []), (True, [(4, 6)])])
    def test_code_shortcode(
        self, rule: MD044, code_blocks: bool, expected: list[tuple[int, int]]
    ) -> None:
        """Hugo's shortcodes for code count as code blocks, but their tags are not checked."""
        config = MD044Config(names=["GitHub"], code_blocks=code_blocks)
        content = '# A\n\n{{< highlight sh "github" >}}\necho github\n{{< /highlight >}}\n'

        violations = rule.check(Document(Path("test.md"), content), config)

        assert [(v.line, v.column) for v in violations] == expected

    def test_code_blocks_included(self, rule: MD044) -> None:
        """Code blocks are checked when code_blocks=True."""
        content = load_fixture("md044", "code_blocks.md")
        doc = Document(Path("code_blocks.md"), content)
        config = MD044Config(names=["JavaScript"], code_blocks=True)

        violations = rule.check(doc, config)

        # Should flag javascript in code content and inline code, but not the fence info string
        assert len(violations) == 2

    def test_link_urls_excluded(self, rule: MD044) -> None:
        """URLs in links are not checked."""
        content = "[Click here](https://javascript.info)"
        doc = Document(Path("test.md"), content)
        config = MD044Config(names=["JavaScript"])

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_link_text_checked(self, rule: MD044) -> None:
        """Link text is checked."""
        content = "[javascript guide](https://example.com)"
        doc = Document(Path("test.md"), content)
        config = MD044Config(names=["JavaScript"])

        violations = rule.check(doc, config)

        assert len(violations) == 1

    def test_word_boundary_matching(self, rule: MD044) -> None:
        """Names are matched as whole words."""
        content = "JavaScripting and preJavaScript"
        doc = Document(Path("test.md"), content)
        config = MD044Config(names=["JavaScript"])

        violations = rule.check(doc, config)

        # Should not match "JavaScripting" or "preJavaScript"
        assert len(violations) == 0

    def test_multiple_violations_same_line(self, rule: MD044) -> None:
        """Multiple violations on the same line are detected."""
        content = "Use javascript and github together"
        doc = Document(Path("test.md"), content)
        config = MD044Config(names=["JavaScript", "GitHub"])

        violations = rule.check(doc, config)

        assert len(violations) == 2

    def test_correct_column_positions(self, rule: MD044) -> None:
        """Violation column positions are correct."""
        content = "Use javascript here"
        doc = Document(Path("test.md"), content)
        config = MD044Config(names=["JavaScript"])

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert violations[0].column == 5  # "javascript" starts at column 5

    def test_html_elements_excluded(self, rule: MD044) -> None:
        """HTML elements are excluded when html_elements=False."""
        content = "<div>javascript</div>"
        doc = Document(Path("test.md"), content)
        config = MD044Config(names=["JavaScript"], html_elements=False)

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_html_elements_included(self, rule: MD044) -> None:
        """HTML elements are checked when html_elements=True."""
        content = "<div>javascript</div>"
        doc = Document(Path("test.md"), content)
        config = MD044Config(names=["JavaScript"], html_elements=True)

        violations = rule.check(doc, config)

        assert len(violations) == 1

    def test_default_config(self) -> None:
        """Test default configuration values."""
        config = MD044Config()

        assert config.names == []
        assert config.code_blocks is False
        assert config.html_elements is True

    def test_violation_context(self, rule: MD044) -> None:
        """Violations include the line content as context."""
        content = "Learn javascript today"
        doc = Document(Path("test.md"), content)
        config = MD044Config(names=["JavaScript"])

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert violations[0].context == content

    def test_multiple_correct_forms(self, rule: MD044) -> None:
        """Multiple correct forms of the same name are allowed."""
        content = "Visit github.com or GitHub for more info."
        doc = Document(Path("test.md"), content)
        config = MD044Config(names=["GitHub", "github.com"])

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_names_with_special_characters(self, rule: MD044) -> None:
        """Names with special characters are matched correctly."""
        content = "Visit Github.com for more info."
        doc = Document(Path("test.md"), content)
        config = MD044Config(names=["github.com"])

        violations = rule.check(doc, config)

        assert len(violations) == 1
        assert "Github.com" in violations[0].message

    def test_reference_links_excluded(self, rule: MD044) -> None:
        """Reference link definitions are excluded."""
        content = """\
Check out [javascript][1] for more.

[1]: https://javascript.info "javascript guide"
"""
        doc = Document(Path("test.md"), content)
        config = MD044Config(names=["JavaScript"])

        violations = rule.check(doc, config)

        # Should only flag the link text, not the URL or title
        assert len(violations) == 1
        assert violations[0].line == 1

    def test_fence_info_string_excluded(self, rule: MD044) -> None:
        """Fence info strings are not checked even with code_blocks=True."""
        content = "```javascript\nconsole.log(1);\n```\n"
        doc = Document(Path("test.md"), content)
        config = MD044Config(names=["JavaScript"], code_blocks=True)

        violations = rule.check(doc, config)

        # Should not flag the info string; no violations in this content
        assert len(violations) == 0

    def test_autolink_excluded(self, rule: MD044) -> None:
        """Autolinks are not checked."""
        content = "Visit <https://javascript.info> for more."
        doc = Document(Path("test.md"), content)
        config = MD044Config(names=["JavaScript"])

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_front_matter_excluded(self, rule: MD044) -> None:
        """Front matter content is not checked."""
        content = "---\ntitle: javascript guide\n---\n\n# Hello\n"
        doc = Document(Path("test.md"), content)
        config = MD044Config(names=["JavaScript"])

        violations = rule.check(doc, config)

        assert len(violations) == 0

    def test_fix_corrects_invalid(self, rule: MD044, config: MD044Config) -> None:
        """Fixing invalid content produces valid output."""
        content = load_fixture("md044", "invalid.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is not None
        # Verify the names are corrected
        assert "JavaScript" in result
        assert "GitHub" in result
        assert "Python" in result
        assert "javascript" not in result
        assert "github" not in result
        assert "python" not in result
        # Verify no violations remain
        fixed_doc = Document(Path("test.md"), result)
        assert rule.check(fixed_doc, config) == []

    def test_fix_returns_none_for_valid(self, rule: MD044, config: MD044Config) -> None:
        """Fixing already-valid content returns None."""
        content = load_fixture("md044", "valid.md")
        doc = Document(Path("test.md"), content)
        result = rule.fix(doc, config)
        assert result is None

    def test_fix_multiple_on_same_line(self, rule: MD044) -> None:
        """Fix handles multiple violations on the same line."""
        content = "Use javascript and github together"
        doc = Document(Path("test.md"), content)
        config = MD044Config(names=["JavaScript", "GitHub"])
        result = rule.fix(doc, config)
        assert result == "Use JavaScript and GitHub together"

    def test_fix_case_variants(self, rule: MD044) -> None:
        """Fix handles different case variants."""
        content = "JAVASCRIPT and Javascript and javascript"
        doc = Document(Path("test.md"), content)
        config = MD044Config(names=["JavaScript"])
        result = rule.fix(doc, config)
        assert result == "JavaScript and JavaScript and JavaScript"

    def test_fix_preserves_code_blocks_when_excluded(self, rule: MD044) -> None:
        """Fix does not modify code blocks when code_blocks=False."""
        content = load_fixture("md044", "code_blocks.md")
        doc = Document(Path("test.md"), content)
        config = MD044Config(names=["JavaScript"], code_blocks=False)
        result = rule.fix(doc, config)
        assert result is None

    def test_fix_link_text_not_url(self, rule: MD044) -> None:
        """Fix corrects link text but not URL."""
        content = "[javascript guide](https://javascript.info)"
        doc = Document(Path("test.md"), content)
        config = MD044Config(names=["JavaScript"])
        result = rule.fix(doc, config)
        assert result == "[JavaScript guide](https://javascript.info)"

    def test_fix_no_names_configured(self, rule: MD044) -> None:
        """Fix returns None when no names are configured."""
        content = "This has javascript mentions."
        doc = Document(Path("test.md"), content)
        config = MD044Config()
        result = rule.fix(doc, config)
        assert result is None

    def test_fix_special_characters_in_name(self, rule: MD044) -> None:
        """Fix handles names with special characters."""
        content = "Visit Github.com for more info."
        doc = Document(Path("test.md"), content)
        config = MD044Config(names=["github.com"])
        result = rule.fix(doc, config)
        assert result == "Visit github.com for more info."

    def test_urls_and_files_excluded(self, rule: MD044) -> None:
        """URLs, link destinations, reference labels and file extensions are not checked."""
        content = load_fixture("md044", "urls_and_files.md")
        doc = Document(Path("urls_and_files.md"), content)
        config = MD044Config(names=["GitHub", "TOML"])

        violations = rule.check(doc, config)

        assert [(v.line, v.column) for v in violations] == [(3, 5)]

    def test_fix_leaves_urls_and_files(self, rule: MD044) -> None:
        """Fix corrects prose but leaves URLs, labels and file names alone."""
        content = load_fixture("md044", "urls_and_files.md")
        config = MD044Config(names=["GitHub", "TOML"])

        result = _fix_idempotent(rule, config, content)

        assert result == content.replace("The github project", "The GitHub project")

    def test_fix_leaves_url_with_apostrophe_and_brackets(self, rule: MD044) -> None:
        """A name after an apostrophe or bracket in a bare URL is still part of the URL."""
        content = "See https://a.com/it's-github?tag[]=github and https://a.com/b_(c_(github)).\n"

        assert _fix_idempotent(rule, MD044Config(names=["GitHub"]), content) is None

    def test_fix_code_blocks_untouched_by_default(self, rule: MD044) -> None:
        """Fix does not rewrite code with the default configuration."""
        content = load_fixture("md044", "code_blocks.md")
        config = MD044Config(names=["JavaScript"])

        assert _fix_idempotent(rule, config, content) is None

    @pytest.mark.parametrize(
        ("name", "found"),
        [
            ("Wiki", "w\u0131k\u0130"),  # dotless and dotted i
            ("W\u0130K\u0131", "wiki"),
            ("Kiosks", "\u212aio\u017f\u212as"),  # Kelvin sign and long s
            ("\u00c5ngstr\u00f6m", "\u212bNGSTR\u00d6M"),  # Angstrom sign
            ("\u039f\u0394\u039f\u03a3", "\u03bf\u03b4\u03bf\u03c2"),  # final sigma
            ("Stra\u00dfe", "STRA\u1e9eE"),  # sharp s
        ],
    )
    def test_names_in_other_case_beyond_ascii(self, rule: MD044, name: str, found: str) -> None:
        """Characters with unusual case mappings match like any other letter."""
        config = MD044Config(names=["JavaScript", name])

        assert _fix_idempotent(rule, config, f"The {found} page") == f"The {name} page"

    def test_fold_case_covers_ignorecase(self, rule: MD044) -> None:
        """Characters that re.IGNORECASE treats as equal are the same after folding."""
        chars = map(chr, range(0x110000))
        cased = "".join(c for c in chars if c.lower() != c or c.upper() != c)

        for char in cased:
            equal = re.findall(re.escape(char), cased, re.IGNORECASE)
            assert len({rule._fold_case(c) for c in equal}) == 1, equal

    @pytest.mark.parametrize(
        ("fixture", "names"),
        [
            ("tags_and_comments", ["GitHub", "Python"]),
            ("destinations", ["GitHub", "Python"]),
            ("template_tags", ["GitHub", "Python"]),
            (
                "paths",
                ["Docker", "docker-compose", "macOS", "Node", "Node.js", ".NET", "C++", "API"],
            ),
            ("heading_anchors", ["Docker", "GitHub"]),
            ("wikilinks", ["Docker", "GitHub"]),
            ("html_code", ["Docker"]),
            ("punctuation_names", [".NET", "ASP.NET", "@scope/pkg", "C++", "Node.js"]),
        ],
    )
    def test_fix_changes_only_text(self, rule: MD044, fixture: str, names: list[str]) -> None:
        """Fix corrects the text around tags, comments, destinations and other names."""
        content = load_fixture("md044", f"{fixture}.md")

        result = _fix_idempotent(rule, MD044Config(names=names), content)

        assert result == load_fixture("md044", f"{fixture}_fixed.md")

    def test_tags_excluded_without_html_elements(self, rule: MD044) -> None:
        """With html_elements off, HTML blocks are skipped, but not text between inline tags."""
        content = load_fixture("md044", "tags_and_comments.md")
        doc = Document(Path("tags_and_comments.md"), content)
        config = MD044Config(names=["GitHub", "Python"], html_elements=False)

        violations = rule.check(doc, config)

        assert [v.line for v in violations] == [1, 3, 4, 6, 6, 6, 20]

    def test_template_tags_excluded_in_code(self, rule: MD044) -> None:
        """Code is checked when code_blocks is on, but template tags in it are not."""
        content = """\
Use `github` and `${{ github.ref }}`, [as in github](github.md).

```yaml
name: github # [github](github.md)
ref: ${{ github.ref }}
```
"""
        config = MD044Config(names=["GitHub"], code_blocks=True)

        result = _fix_idempotent(rule, config, content)

        assert (
            result
            == """\
Use `GitHub` and `${{ github.ref }}`, [as in GitHub](github.md).

```yaml
name: GitHub # [GitHub](github.md)
ref: ${{ github.ref }}
```
"""
        )

    def test_html_code_included(self, rule: MD044) -> None:
        """The text in HTML code elements is checked when code_blocks is on."""
        content = "<code>docker</code>\n\n<pre>\ndocker\n</pre>\n"
        config = MD044Config(names=["Docker"], code_blocks=True)

        result = _fix_idempotent(rule, config, content)

        assert result == content.replace("docker", "Docker")

    def test_brackets_in_code(self, rule: MD044) -> None:
        """A test in a shell script is no wikilink, so it is checked when code_blocks is on."""
        content = "`[[ $os == linux ]]`\n\n```bash\n[[ $os == linux ]]\n```\n"
        config = MD044Config(names=["Linux"], code_blocks=True)

        result = _fix_idempotent(rule, config, content)

        assert result == content.replace("linux", "Linux")

    def test_unclosed_template_tags(self, rule: MD044) -> None:
        """Braces that open no tag hide nothing, also if a tag follows."""
        content = "{{ github\n\n}} {{ and {% open github tags, `{{<` in github. See {{ github }}."

        result = _fix_idempotent(rule, MD044Config(names=["GitHub"]), content)

        assert (
            result
            == "{{ GitHub\n\n}} {{ and {% open GitHub tags, `{{<` in GitHub. See {{ github }}."
        )

    def test_destination_with_several_template_tags(self, rule: MD044) -> None:
        """All tags in a destination, and what is between and after them, belong to it."""
        content = "[github]({% if a %}/github/x{% else %}/b{% endif %}/github) github"

        result = _fix_idempotent(rule, MD044Config(names=["GitHub"]), content)

        assert result == "[GitHub]({% if a %}/github/x{% else %}/b{% endif %}/github) GitHub"

    def test_names_that_contain_each_other(self, rule: MD044) -> None:
        """The longest name wins, and names next to symbols and underscores are found."""
        content = "node.js api, NODE.JS, node, .net, c++, c#, __node__ and @Scope/Name"
        names = ["Node", "Node.js", "Node.js API", ".NET", "C", "C++", "C#", "@scope/name"]

        result = _fix_idempotent(rule, MD044Config(names=names), content)

        assert result == "Node.js API, Node.js, Node, .NET, C++, C#, __Node__ and @scope/name"

    def test_only_searches_for_names_in_the_text(self, rule: MD044) -> None:
        """Names cost no pattern where they are absent, and no line is scanned for them."""
        names = [f"Product{i}x" for i in range(200)]
        content = "Some words about a tool.\n\n" * 50 + "Use product7x here.\n"
        doc = Document(Path("test.md"), content)

        with (
            patch("mdlint.rules.md044.re.compile", wraps=re.compile) as compile_pattern,
            patch("mdlint.rules.md044.MD034.find_urls", wraps=MD034.find_urls) as find_urls,
        ):
            violations = rule.check(doc, MD044Config(names=names))

        assert [(v.line, v.column) for v in violations] == [(101, 5)]
        assert compile_pattern.call_count == 1
        assert find_urls.call_count == 1


def _fix_idempotent(rule: MD044, config: MD044Config, content: str) -> str | None:
    """Fix content and assert that fixing the result again changes nothing."""
    result = rule.fix(Document(Path("test.md"), content), config)
    if result is not None:
        assert rule.fix(Document(Path("test.md"), result), config) is None
    return result
