import errno
import os
import sys
from pathlib import Path

import pytest
from markdown_it import MarkdownIt
from markdown_it.token import Token

from mdlint.config import build_rule_configs
from mdlint.document import Document
from mdlint.linter import MAX_FIX_PASSES, FileResult, Linter, LintResult
from mdlint.rules.base import Rule, RuleConfig
from mdlint.rules.md001 import MD001, MD001Config
from mdlint.rules.md012 import MD012Config
from mdlint.rules.md013 import MD013
from mdlint.rules.md022 import MD022Config
from mdlint.rules.registry import RULE_REGISTRY
from mdlint.violation import Violation
from tests.conftest import load_fixture


class TestRuleFixDefault:
    """Tests for the default Rule.fix() implementation."""

    def test_fix_returns_none(self) -> None:
        """Default fix() returns None (nothing to fix)."""
        # Use any concrete rule to test the default behavior
        rule = MD001()
        document = Document(Path("test.md"), "# Heading\n")
        result = rule.fix(document, MD001Config())

        assert result is None

    def test_fixable_false_by_default(self) -> None:
        """Rules without fix() override are not fixable."""
        rule = MD013()

        assert rule.fixable is False

    def test_fixable_true_when_overridden(self) -> None:
        """Rules with fix() override are fixable."""

        class FixableRule(Rule):
            id = "TEST"
            name = "test-fixable"
            summary = "Test fixable rule"

            def check(self, document: Document, config: RuleConfig) -> list[Violation]:
                return []

            def fix(self, document: Document, config: RuleConfig) -> str | None:
                return document.content.replace("bad", "good")

        rule = FixableRule()

        assert rule.fixable is True


class TestFileResultWasFixed:
    """Tests for FileResult.was_fixed field."""

    def test_default_was_fixed_is_false(self) -> None:
        """FileResult defaults to was_fixed=False."""
        result = FileResult(path=Path("test.md"))

        assert result.was_fixed is False

    def test_was_fixed_can_be_set(self) -> None:
        """FileResult.was_fixed can be set to True."""
        result = FileResult(path=Path("test.md"), was_fixed=True)

        assert result.was_fixed is True


class TestLintResultFilesFixed:
    """Tests for LintResult.files_fixed property."""

    def test_no_files_fixed(self) -> None:
        """files_fixed is 0 when no files were fixed."""
        result = LintResult(
            files=[
                FileResult(path=Path("a.md")),
                FileResult(path=Path("b.md")),
            ]
        )

        assert result.files_fixed == 0

    def test_some_files_fixed(self) -> None:
        """files_fixed counts files where was_fixed is True."""
        result = LintResult(
            files=[
                FileResult(path=Path("a.md"), was_fixed=True),
                FileResult(path=Path("b.md")),
                FileResult(path=Path("c.md"), was_fixed=True),
            ]
        )

        assert result.files_fixed == 2


class TestLinterFixFile:
    """Tests for Linter.fix_file() method."""

    def test_fix_file_no_fixable_rules(self) -> None:
        """fix_file with no fixable rules returns unfixed result."""
        linter = Linter()
        content = "# Heading\n\nSome content.\n"

        result = linter.fix_file(Path("test.md"), content=content)

        assert result.was_fixed is False
        assert result.content == content

    def test_fix_file_preserves_violations(self) -> None:
        """fix_file still reports remaining violations."""
        linter = Linter()
        content = "# Heading\n\n# Heading\n"

        result = linter.fix_file(Path("test.md"), content=content)

        assert result.was_fixed is False
        md024_violations = [v for v in result.violations if v.rule_id == "MD024"]
        assert len(md024_violations) >= 1

    def test_fix_file_with_line_separators_in_text(self, tmp_path) -> None:
        """Characters that str.splitlines() treats as line breaks do not shift fixes."""
        content = load_fixture("document", "line_separators.md")
        test_file = tmp_path / "test.md"
        test_file.write_text(content, encoding="utf-8")

        result = Linter().fix_file(test_file)

        expected = content.replace("separator   \n", "separator\n")
        assert result.content == expected
        assert test_file.read_text(encoding="utf-8") == expected

    def test_fix_file_writes_back(self, tmp_path) -> None:
        """fix_file writes fixed content back to disk."""
        linter = Linter()
        test_file = tmp_path / "test.md"
        test_file.write_text("# Heading\n\nSome content.\n")

        result = linter.fix_file(test_file)

        # No fixable rules, so file should be unchanged
        assert result.was_fixed is False
        assert test_file.read_text() == "# Heading\n\nSome content.\n"

    def test_fix_file_respects_suppression(self) -> None:
        """fix_file skips fixes for rules suppressed by inline directives."""
        linter = Linter(enabled_rules={"MD047"})
        content = load_fixture("suppression", "fix_suppressed.md")

        result = linter.fix_file(Path("test.md"), content=content)

        assert result.was_fixed is False
        assert result.content == content

    def test_fix_file_applies_non_suppressed(self, tmp_path) -> None:
        """fix_file still applies fixes for rules that are not suppressed."""
        linter = Linter(enabled_rules={"MD047"})
        content = load_fixture("md047", "invalid.md")
        test_file = tmp_path / "test.md"
        test_file.write_text(content)

        result = linter.fix_file(test_file, content=content)

        assert result.was_fixed is True
        assert result.content is not None
        assert result.content.endswith("\n")

    def test_fix_stdin(self) -> None:
        """fix_stdin returns result and fixed content."""
        linter = Linter()
        content = "# Heading\n\nSome content.\n"

        result, fixed_content = linter.fix_stdin(content)

        assert result.path == Path("<stdin>")
        assert fixed_content == content
        assert result.was_fixed is False


class TestFixPreservesEncoding:
    """Fixes keep the file's line endings and byte order mark."""

    def test_crlf_preserved_on_write(self, tmp_path) -> None:
        """CRLF files are written back with CRLF line endings."""
        content = load_fixture("linter", "trailing_spaces.md").replace("\n", "\r\n")
        test_file = tmp_path / "test.md"
        test_file.write_bytes(content.encode("utf-8"))

        result = Linter(enabled_rules={"MD009"}).fix_file(test_file)

        assert result.was_fixed is True
        assert test_file.read_bytes() == b"# Title\r\n\r\nTrailing\r\nText\r\n"

    def test_crlf_preserved_on_stdin(self) -> None:
        """Fixed stdin content keeps CRLF line endings."""
        content = load_fixture("linter", "trailing_spaces.md").replace("\n", "\r\n")

        result, fixed = Linter(enabled_rules={"MD009"}).fix_stdin(content)

        assert result.violations == []
        assert fixed == "# Title\r\n\r\nTrailing\r\nText\r\n"

    def test_bom_preserved_on_write(self, tmp_path) -> None:
        """A leading byte order mark is kept and not reported as content."""
        content = "\ufeff" + load_fixture("linter", "trailing_spaces.md")
        test_file = tmp_path / "test.md"
        test_file.write_bytes(content.encode("utf-8"))

        result = Linter().fix_file(test_file)

        assert result.was_fixed is True
        assert result.violations == []
        assert test_file.read_bytes() == "\ufeff# Title\n\nTrailing\nText\n".encode()

    def test_unchanged_file_not_rewritten(self, tmp_path) -> None:
        """A file with nothing to fix keeps its exact bytes."""
        content = "\ufeff" + load_fixture("linter", "clean.md").replace("\n", "\r\n")
        test_file = tmp_path / "test.md"
        test_file.write_bytes(content.encode("utf-8"))

        result = Linter().fix_file(test_file)

        assert result.was_fixed is False
        assert test_file.read_bytes() == content.encode("utf-8")

    def test_invalid_utf8_reported_as_error(self, tmp_path) -> None:
        """Undecodable files become a per-file error instead of an exception."""
        test_file = tmp_path / "bad.md"
        test_file.write_bytes(b"# Title\n\ncaf\xe9 trailing   \n")

        result = Linter().fix_file(test_file)

        assert result.error is not None
        assert "utf-8" in result.error
        assert test_file.read_bytes() == b"# Title\n\ncaf\xe9 trailing   \n"


class TestFixReplacesFile:
    """A fixed file replaces the original, so that no other process reads a part of it."""

    ORIGINAL = b"# Title\n\nText \n"
    FIXED = b"# Title\n\nText\n"

    # Modes and directory permissions that the tests rely on
    needs_permissions = pytest.mark.skipif(
        sys.platform == "win32" or os.geteuid() == 0, reason="Requires enforced permissions"
    )

    @pytest.fixture
    def page(self, tmp_path: Path) -> Path:
        page = tmp_path / "docs" / "page.md"
        page.parent.mkdir()
        page.write_bytes(self.ORIGINAL)
        return page

    @staticmethod
    def fix(path: Path) -> FileResult:
        return Linter(enabled_rules={"MD009"}).fix_file(path)

    def test_replaced_in_one_step(self, page: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """The original is complete until the new file, also complete, takes its place."""
        contents = []
        replace = os.replace

        def spy(source: str, target: Path) -> None:
            contents.append((Path(target).read_bytes(), Path(source).read_bytes()))
            replace(source, target)

        monkeypatch.setattr(os, "replace", spy)

        assert self.fix(page).error is None
        assert contents == [(self.ORIGINAL, self.FIXED)]
        assert page.read_bytes() == self.FIXED
        assert list(page.parent.iterdir()) == [page]

    @needs_permissions
    @pytest.mark.parametrize("mode", [0o600, 0o644, 0o755])
    def test_permissions_kept(self, page: Path, mode: int) -> None:
        page.chmod(mode)

        self.fix(page)

        assert page.read_bytes() == self.FIXED
        assert page.stat().st_mode & 0o777 == mode

    @needs_permissions
    def test_group_kept(self, page: Path) -> None:
        others = set(os.getgroups()) - {page.stat().st_gid}
        if not others:
            pytest.skip("Requires a user in several groups")
        group = min(others)
        os.chown(page, -1, group)

        self.fix(page)

        assert page.read_bytes() == self.FIXED
        assert page.stat().st_gid == group

    def test_modification_time_updated(self, page: Path) -> None:
        os.utime(page, (0, 0))

        self.fix(page)

        assert page.stat().st_mtime > 0

    def test_symlink_kept(self, page: Path, tmp_path: Path) -> None:
        link = tmp_path / "link.md"
        link.symlink_to(Path("docs", "page.md"))

        self.fix(link)

        assert link.is_symlink()
        assert page.read_bytes() == self.FIXED

    @needs_permissions
    def test_read_only_file_not_replaced(self, page: Path) -> None:
        """Replacing it would work, since that only takes write access to the directory."""
        page.chmod(0o444)

        result = self.fix(page)

        assert "Permission denied" in (result.error or "")
        assert page.read_bytes() == self.ORIGINAL

    @needs_permissions
    def test_written_in_place_in_read_only_directory(self, page: Path) -> None:
        page.parent.chmod(0o500)
        try:
            result = self.fix(page)
        finally:
            page.parent.chmod(0o700)

        assert result.error is None
        assert page.read_bytes() == self.FIXED

    @pytest.mark.parametrize("code", [errno.EACCES, errno.EBUSY])
    def test_written_in_place_if_not_replaceable(
        self, page: Path, monkeypatch: pytest.MonkeyPatch, code: int
    ) -> None:
        """Windows refuses to replace an open file, and Linux one that is a mount point."""
        self.fail_to_replace(monkeypatch, code)

        assert self.fix(page).error is None
        assert page.read_bytes() == self.FIXED
        assert list(page.parent.iterdir()) == [page]

    def test_original_kept_on_other_errors(
        self, page: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        self.fail_to_replace(monkeypatch, errno.ENOSPC)

        assert os.strerror(errno.ENOSPC) in (self.fix(page).error or "")
        assert page.read_bytes() == self.ORIGINAL
        assert list(page.parent.iterdir()) == [page]

    @staticmethod
    def fail_to_replace(monkeypatch: pytest.MonkeyPatch, code: int) -> None:
        def fail(source: str, target: Path) -> None:
            raise OSError(code, os.strerror(code))

        monkeypatch.setattr(os, "replace", fail)


class TestFixSuppression:
    """A rule with a suppressed violation is not fixed in that file, but still reported."""

    @pytest.mark.parametrize(
        ("rule_id", "fixture", "remaining"),
        [
            ("MD009", "fix_suppressed_range.md", [6]),
            ("MD022", "fix_suppressed_insertion.md", [1]),
            # Fixing the other fences would rewrite one fence of the suppressed block
            ("MD048", "fix_suppressed_fences.md", [12]),
            ("MD022", "fix_suppressed_heading_nearby.md", [5, 5]),
        ],
    )
    def test_rule_with_suppression_is_not_fixed(
        self, rule_id: str, fixture: str, remaining: list[int]
    ) -> None:
        linter = Linter(enabled_rules={rule_id})
        content = load_fixture("linter", fixture)

        result, fixed = linter.fix_stdin(content)

        assert fixed == content
        assert [v.line for v in result.violations] == remaining


class TestFixPreservesRendering:
    """Formatting fixes with no part that keeps the rendered document are discarded."""

    @pytest.mark.parametrize(
        ("rule_id", "options", "fixture"),
        [
            ("MD007", {}, "rendering_list_paragraph.md"),  # would pull the paragraph in
            ("MD007", {}, "rendering_lazy_line.md"),  # would make a lazy line a list
            ("MD027", {}, "rendering_quote_lazy_line.md"),  # lazy line would become a list
            ("MD003", {"style": "atx"}, "rendering_setext_hash.md"),  # "#" would close the ATX
            ("MD029", {"style": "ordered"}, "rendering_wide_numbers.md"),  # code would lose a space
            ("MD030", {"ol_multi": 2}, "rendering_code_indent.md"),  # code would lose a space
            ("MD012", {}, "rendering_html_pre.md"),  # <pre> would lose a blank line
        ],
    )
    def test_fix_changing_rendering_is_discarded(
        self, rule_id: str, options: dict, fixture: str
    ) -> None:
        configs = build_rule_configs({"rules": {rule_id: options}})
        linter = Linter(rule_configs=configs, enabled_rules={rule_id})
        content = load_fixture("linter", fixture)
        assert RULE_REGISTRY[rule_id]().fix(Document(Path("t.md"), content), configs[rule_id])

        result, fixed = linter.fix_stdin(content)

        assert fixed == content
        assert result.violations
        assert result.refused_fixes == [rule_id]

    @pytest.mark.parametrize(
        ("rule_id", "before", "after"),
        [("MD009", "one   \n", "one\n"), ("MD010", "two\tthree", "two three")],
    )
    def test_code_whitespace_fixed_when_enabled(
        self, rule_id: str, before: str, after: str
    ) -> None:
        """`code_blocks = true` asks for whitespace in code to be changed."""
        configs = build_rule_configs({"rules": {rule_id: {"code_blocks": True}}})
        linter = Linter(rule_configs=configs, enabled_rules={rule_id})
        content = load_fixture("linter", "code_whitespace.md")

        result, fixed = linter.fix_stdin(content)

        assert fixed == content.replace(before, after)
        assert fixed != content
        assert result.refused_fixes == []

    @pytest.mark.parametrize(
        ("rule_id", "fixture"),
        [
            ("MD030", "code_trailing_space.md"),  # the blank code line gains a trailing space
            ("MD010", "pre_like_tag.md"),  # <pre-commit> does not start a <pre>
        ],
    )
    def test_fix_keeping_displayed_code_is_applied(self, rule_id: str, fixture: str) -> None:
        result, _ = Linter(enabled_rules={rule_id}).fix_stdin(load_fixture("linter", fixture))

        assert result.violations == []
        assert result.refused_fixes == []

    def test_final_newline_added_to_unclosed_fence(self) -> None:
        """The newline becomes part of the code, but ends its last line without showing."""
        result, fixed = Linter(enabled_rules={"MD047"}).fix_stdin("```text\ncode")

        assert fixed == "```text\ncode\n"
        assert result.refused_fixes == []

    def test_unterminated_whitespace_line_ends_as_single_newline(self) -> None:
        """MD047 ends the whitespace-only last line, which MD012 then removes."""
        result, fixed = Linter(enabled_rules={"MD012", "MD047"}).fix_stdin("Text\n   ")

        assert fixed == "Text\n"
        assert result.violations == []

    def test_blank_lines_after_last_heading_are_removed(self) -> None:
        """MD022 does not put back the blank lines that MD012 removes at the end of a file."""
        configs: dict[str, RuleConfig] = {
            "MD012": MD012Config(maximum=2),
            "MD022": MD022Config(lines_above=2, lines_below=2),
        }
        linter = Linter(rule_configs=configs, enabled_rules={"MD012", "MD022"})

        result, fixed = linter.fix_stdin("# A\n\n\n## B\n\n\n")

        assert fixed == "# A\n\n\n## B\n\n"
        assert result.violations == []

    def test_rule_meant_to_change_rendering_still_fixes(self) -> None:
        """MD034 turns a bare URL into a link, which is a rendering change it is meant to make."""
        result, fixed = Linter(enabled_rules={"MD034"}).fix_stdin("Visit https://example.com\n")

        assert fixed == "Visit <https://example.com>\n"
        assert result.refused_fixes == []

    def test_each_version_is_parsed_once(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Checking the rendering of a fix must not parse a text that is parsed anyway."""
        parsed: list[str] = []
        parse = MarkdownIt.parse

        def counting_parse(self: MarkdownIt, src: str, env: dict | None = None) -> list[Token]:
            parsed.append(src)
            return parse(self, src, env)

        monkeypatch.setattr(MarkdownIt, "parse", counting_parse)
        configs = build_rule_configs({"rules": {"MD003": {"style": "atx"}}})
        linter = Linter(rule_configs=configs, enabled_rules={"MD003", "MD012", "MD022", "MD034"})
        refused = load_fixture("linter", "rendering_setext_hash.md")

        result, fixed = linter.fix_stdin(f"{refused}\n\n\n## A\nhttps://example.com\n")

        assert fixed == f"{refused}\n## A\n\n<https://example.com>\n"
        assert result.refused_fixes == ["MD003"]
        assert len(parsed) == len(set(parsed))

    @pytest.mark.parametrize(
        ("rule_id", "content"),
        [("MD029", "1. a\n3. b\n"), ("MD030", "-   a\n"), ("MD053", "a\n\n[x]: /u\n")],
    )
    def test_rule_uses_parsed_document(
        self, monkeypatch: pytest.MonkeyPatch, rule_id: str, content: str
    ) -> None:
        """A rule that compares renderings itself does not parse its document again."""
        rendered: list[str] = []
        render_html = Document.render_html

        def recording_render_html(text: str) -> str:
            rendered.append(text)
            return render_html(text)

        monkeypatch.setattr(Document, "render_html", recording_render_html)
        rule_class = RULE_REGISTRY[rule_id]
        doc = Document(Path("test.md"), content)

        assert rule_class().fix(doc, rule_class.config_class()) not in (None, content)
        assert content not in rendered

    def test_refused_fix_reported_next_to_applied_fix(self) -> None:
        """Only the rule whose fix was withheld is reported, not one that fixed the file."""
        configs = build_rule_configs({"rules": {"MD003": {"style": "atx"}}})
        linter = Linter(rule_configs=configs, enabled_rules={"MD003", "MD034"})
        content = load_fixture("linter", "rendering_setext_hash.md") + "\nhttps://example.com\n"

        result, fixed = linter.fix_stdin(content)

        assert "<https://example.com>" in fixed
        assert result.refused_fixes == ["MD003"]


class _UselessPart(Rule):
    """Its fix also removes the trailing space, which does not resolve any violation."""

    id = "TEST5"
    name = "test-useless-part"
    summary = "Flags '*' and replaces it with '-'"
    preserves_rendering = True

    def check(self, document: Document, config: RuleConfig) -> list[Violation]:
        return _char_violations(self, document, "*")

    def fix(self, document: Document, config: RuleConfig) -> str | None:
        return document.content.replace("*", "-").replace(" \n", "\n")


class _RemoveDefinitions(Rule):
    """Its fix changes the link that uses the definition, however far away that is."""

    id = "TEST6"
    name = "test-remove-definitions"
    summary = "Flags ':' and removes reference definitions"
    preserves_rendering = True

    def check(self, document: Document, config: RuleConfig) -> list[Violation]:
        return _char_violations(self, document, ":")

    def fix(self, document: Document, config: RuleConfig) -> str | None:
        return document.content.replace("[a]: /url\n", "")


class TestPartialFix:
    """Only the parts of a formatting fix that would change the rendering are left out."""

    @pytest.mark.parametrize(
        ("rule_id", "options", "fixture", "changes", "remaining"),
        [
            (
                "MD022",
                {},
                "partial_md022_tight_list.md",
                [("notes\n##", "notes\n\n##"), ("Added\n", "Added\n\n")],
                [7, 9, 9],
            ),
            (
                "MD031",
                {},
                "partial_md031_tight_list.md",
                [("server:\n", "server:\n\n"), ("```\nIt", "```\n\nIt")],
                [4, 6, 8],
            ),
            (
                "MD004",
                {},
                "partial_md004_adjacent_lists.md",
                [("- Install", "* Install"), ("- Start", "* Start"), ("- Stop", "* Stop")],
                [5],
            ),
            # Either of the first two lists can get the marker, but both would then be one list
            (
                "MD004",
                {"style": "plus"},
                "partial_md004_merging_lists.md",
                [("- Read", "+ Read"), ("- Merge", "+ Merge"), ("- Tag", "+ Tag")],
                [2],
            ),
            (
                "MD007",
                {},
                "partial_md007_list_paragraph.md",
                [("    - Python", "  - Python"), ("    - Node", "  - Node")],
                [9, 10],
            ),
            (
                "MD010",
                {"code_blocks": True},
                "partial_md010_link.md",
                [("\tbuild", "    build")],
                [1],
            ),
            # The lines around the first list are not front matter, although "---" encloses them
            (
                "MD007",
                {},
                "partial_md007_thematic_breaks.md",
                [("    - Three", "  - Three")],
                [7],
            ),
        ],
    )
    def test_safe_parts_are_applied(
        self,
        rule_id: str,
        options: dict,
        fixture: str,
        changes: list[tuple[str, str]],
        remaining: list[int],
    ) -> None:
        configs = build_rule_configs({"rules": {rule_id: options}})
        linter = Linter(rule_configs=configs, enabled_rules={rule_id})
        content = expected = load_fixture("linter", fixture)
        for before, after in changes:
            assert expected.count(before) == 1
            expected = expected.replace(before, after)

        result, fixed = linter.fix_stdin(content)

        assert fixed == expected
        assert [v.line for v in result.violations] == remaining
        assert result.refused_fixes == [rule_id]
        assert linter.fix_stdin(fixed)[1] == fixed

    @pytest.mark.parametrize(
        ("rule_class", "content"),
        [
            (_UselessPart, "- One\n* Two\n\n## Heading \n"),
            (_RemoveDefinitions, "[a]\n\nOne\n\nTwo\n\nThree\n\n[a]: /url\n"),
        ],
    )
    def test_nothing_is_applied(self, monkeypatch, rule_class: type[Rule], content: str) -> None:
        """A part is not applied if it resolves nothing or changes the rendering elsewhere."""
        monkeypatch.setitem(RULE_REGISTRY, rule_class.id, rule_class)

        result, fixed = Linter(enabled_rules={rule_class.id}).fix_stdin(content)

        assert fixed == content
        assert len(result.violations) == 1
        assert result.refused_fixes == [rule_class.id]

    def test_long_document(self) -> None:
        """Changes are found in documents longer than what is compared at a time."""
        fence = "Run:\n```sh\nstart\n```\nThen wait.\n\n"
        content = "- One\n  ```sh\n  start\n  ```\n- Two\n\n" + fence * 100
        fixed_fence = "Run:\n\n```sh\nstart\n```\n\nThen wait.\n\n"

        _, fixed = Linter(enabled_rules={"MD031"}).fix_stdin(content)

        assert fixed == content.replace(fence, fixed_fence)

    def test_long_run_of_changed_lines(self) -> None:
        """Changes are found if no line is the same in all that is compared at a time."""
        content = "[Guide](<my\tguide.md>)\n\n" + "Some\ttext\n" * 300

        _, fixed = Linter(enabled_rules={"MD010"}).fix_stdin(content)

        assert fixed == content.replace("Some\t", "Some    ")


def _char_violations(rule: Rule, document: Document, char: str) -> list[Violation]:
    return [
        Violation(line=1, column=i + 1, rule_id=rule.id, rule_name=rule.name, message=char)
        for i, c in enumerate(document.content)
        if c == char
    ]


class _ReplaceAWithB(Rule):
    id = "TEST1"
    name = "test-a-to-b"
    summary = "Flags 'a' and replaces it with 'b'"

    def check(self, document: Document, config: RuleConfig) -> list[Violation]:
        return _char_violations(self, document, "a")

    def fix(self, document: Document, config: RuleConfig) -> str | None:
        return document.content.replace("a", "b")


class _ReplaceCWithA(Rule):
    """Runs after TEST1, so every 'a' it creates needs another pass."""

    id = "TEST2"
    name = "test-c-to-a"
    summary = "Flags 'c' and replaces it with 'a'"

    def check(self, document: Document, config: RuleConfig) -> list[Violation]:
        return _char_violations(self, document, "c")

    def fix(self, document: Document, config: RuleConfig) -> str | None:
        return document.content.replace("c", "a")


class _AlwaysAppend(Rule):
    """Mimics a fix that never resolves its violation and grows the file."""

    id = "TEST3"
    name = "test-append"
    summary = "Always flags line 1 and appends a line"

    def check(self, document: Document, config: RuleConfig) -> list[Violation]:
        return [Violation(line=1, column=1, rule_id=self.id, rule_name=self.name, message="x")]

    def fix(self, document: Document, config: RuleConfig) -> str | None:
        return document.content + "more\n"


class _RemoveOneX(Rule):
    """Makes progress on every pass but needs one pass per 'x'."""

    id = "TEST4"
    name = "test-remove-x"
    summary = "Flags 'x' and removes one per fix"

    def check(self, document: Document, config: RuleConfig) -> list[Violation]:
        return _char_violations(self, document, "x")

    def fix(self, document: Document, config: RuleConfig) -> str | None:
        return document.content.replace("x", "", 1)


class TestFixConvergence:
    """Fixable rules run repeatedly until the content stops improving."""

    @pytest.fixture(autouse=True)
    def _fake_rules(self, monkeypatch) -> None:
        for rule_class in (_ReplaceAWithB, _ReplaceCWithA, _AlwaysAppend, _RemoveOneX):
            monkeypatch.setitem(RULE_REGISTRY, rule_class.id, rule_class)

    def test_fix_repeats_until_clean(self) -> None:
        """A violation created by a later rule is fixed in a second pass."""
        linter = Linter(enabled_rules={"TEST1", "TEST2"})

        result, fixed = linter.fix_stdin("a c\n")

        assert fixed == "b b\n"
        assert result.was_fixed is True
        assert result.violations == []

    def test_fix_stops_when_pass_makes_no_progress(self) -> None:
        """A pass that does not reduce the remaining violations is discarded."""
        linter = Linter(enabled_rules={"TEST3"})

        result, fixed = linter.fix_stdin("text\n")

        assert fixed == "text\nmore\n"
        assert len(result.violations) == 1

    def test_fix_stops_after_max_passes(self) -> None:
        """The number of passes is capped even while each one makes progress."""
        linter = Linter(enabled_rules={"TEST4"})

        result, fixed = linter.fix_stdin("x" * 15 + "\n")

        assert fixed == "x" * (15 - MAX_FIX_PASSES) + "\n"
        assert len(result.violations) == 15 - MAX_FIX_PASSES


class TestFixGrowthBounded:
    """Real fixes that grow the file on every run are applied once per run, not per pass."""

    @pytest.mark.parametrize(
        "filename", ["fix_grows_list_in_quote.md", "fix_grows_heading_in_quote.md"]
    )
    def test_growing_fix_is_bounded(self, filename: str) -> None:
        """Fixes that add a line on every run are not repeated within one run."""
        content = load_fixture("linter", filename)

        _, fixed = Linter().fix_stdin(content)

        assert fixed.count("\n") <= content.count("\n") + 1


class TestLinterDiffFile:
    """Linter.diff_file() reports the changes fix_file() would make without writing them."""

    def test_diff_file_does_not_write(self, tmp_path) -> None:
        """The file keeps its content and mtime, and the diff shows the fix."""
        content = load_fixture("linter", "trailing_spaces.md")
        test_file = tmp_path / "test.md"
        test_file.write_bytes(content.encode("utf-8"))
        mtime = test_file.stat().st_mtime_ns

        result = Linter(enabled_rules={"MD009"}).diff_file(test_file)

        assert test_file.read_bytes() == content.encode("utf-8")
        assert test_file.stat().st_mtime_ns == mtime
        assert result.was_fixed is False
        assert result.violations == []
        assert result.diff == (
            f"--- {test_file}\n+++ {test_file}\n"
            "@@ -1,4 +1,4 @@\n # Title\n \n Trailing\n-Text   \n+Text\n"
        )

    def test_diff_keeps_crlf_and_bom(self) -> None:
        """Lines diff with the endings and BOM fixes keep, so only real changes show."""
        content = "\ufeff" + load_fixture("linter", "trailing_spaces.md").replace("\n", "\r\n")

        result = Linter(enabled_rules={"MD009"}).diff_file(Path("test.md"), content=content)

        assert result.diff == (
            "--- test.md\n+++ test.md\n"
            "@@ -1,4 +1,4 @@\n \ufeff# Title\r\n \r\n Trailing\r\n-Text   \r\n+Text\r\n"
        )

    def test_diff_marks_missing_final_newline(self) -> None:
        """A last line without a newline gets the marker patch needs."""
        content = load_fixture("md047", "invalid.md")

        result = Linter(enabled_rules={"MD047"}).diff_file(Path("test.md"), content=content)

        last_line = content.rsplit("\n", 1)[-1]
        assert result.diff.endswith(f"-{last_line}\n\\ No newline at end of file\n+{last_line}\n")

    def test_diff_empty_when_nothing_to_fix(self) -> None:
        """A file fixes would not change has no diff."""
        content = load_fixture("linter", "clean.md")

        result = Linter().diff_file(Path("test.md"), content=content)

        assert result.diff == ""
        assert LintResult(files=[result]).exit_code == 0

    def test_diff_without_violations_exits_one(self) -> None:
        """A file fixes would change fails the run even when no violation remains."""
        content = load_fixture("linter", "trailing_spaces.md")

        result = Linter(enabled_rules={"MD009"}).diff_file(Path("test.md"), content=content)

        lint_result = LintResult(files=[result])
        assert lint_result.files_with_diff == 1
        assert lint_result.total_violations == 0
        assert lint_result.exit_code == 1
