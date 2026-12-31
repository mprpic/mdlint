import os
import unicodedata
from pathlib import Path

import pytest
from markdown_it.parser_inline import ParserInline

from mdlint.config import ConfigError, build_configuration, load_config
from mdlint.document import Document
from mdlint.linter import Linter
from mdlint.rules import mdl002
from mdlint.rules.md051 import MD051
from mdlint.rules.mdl002 import MDL002, MDL002Config
from mdlint.violation import Violation
from tests.conftest import fixture_path, load_fixture


def check_fixture(filename: str, config: MDL002Config | None = None) -> list[Violation]:
    path = fixture_path("mdl002", filename)
    document = Document(path, load_fixture("mdl002", filename))
    return MDL002().check(document, config or MDL002Config())


def check_file(path: Path, content: str, config: MDL002Config | None = None) -> list[str]:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    violations = MDL002().check(Document(path, content), config or MDL002Config())
    return [violation.message for violation in violations]


def summarize(violations: list[Violation]) -> list[tuple[int, int, str]]:
    return [(v.line, v.column, v.message) for v in violations]


class TestMDL002:
    @pytest.mark.parametrize(
        "filename", ["valid.md", "destinations_valid.md", "skipped.md", "templates.md"]
    )
    def test_valid(self, filename: str) -> None:
        assert summarize(check_fixture(filename)) == []

    def test_invalid_document(self) -> None:
        violations = check_fixture("invalid.md")

        assert summarize(violations) == [
            (3, 10, "Linked file not found: giude.md"),
            (3, 46, "Link fragment #instalation not found in guide.md"),
            (5, 1, "Linked file not found: img/architecture.png"),
            (9, 1, "Linked file not found: setup.md"),
        ]
        assert violations[0].rule_id == "MDL002"
        assert violations[0].rule_name == "relative-links"

    def test_invalid_destinations(self) -> None:
        """Links are found in every kind of block, at the position where each one starts."""
        missing = "Linked file not found: missing.md"
        assert summarize(check_fixture("destinations_invalid.md")) == [
            (3, 1, "Linked file not found: no file.md"),
            (3, 29, missing),
            (5, 15, missing),
            (6, 12, "Linked file not found: img/missing.png"),
            (8, 16, missing),
            (9, 16, missing),
            (14, 23, missing),
            (16, 2, "Linked file not found: img/missing.svg"),
            (16, 1, missing),
            (18, 24, missing),
            (20, 1, "Linked file not found: missing.html"),
            (20, 24, "Linked file not found: missing/"),
            (20, 47, "Linked file not found: guide.md/"),
            (22, 3, missing),
            (24, 1, missing),
        ]

    def test_invalid_fragments(self) -> None:
        assert summarize(check_fixture("fragments_invalid.md")) == [
            (3, 1, "Link fragment #missing not found in guide.md"),
            (
                3,
                30,
                "Link fragment #Installation not found in guide.md (did you mean #installation?)",
            ),
            (3, 61, "Link fragment #missing not found in guide.md"),
            (5, 1, "Link fragment #missing not found in fragments_invalid.md"),
        ]

    def test_html_attributes(self) -> None:
        assert summarize(check_fixture("html.md")) == [
            (6, 3, "Linked file not found: img/missing.png"),
            (10, 8, "Linked file not found: missing.md"),
            (10, 54, "Linked file not found: missing.md"),
        ]

    def test_html_comments_and_scripts(self) -> None:
        """A comment goes on past a blank line even if the HTML block around it does not."""
        assert summarize(check_fixture("html_comments_and_scripts.md")) == [
            (9, 1, "Linked file not found: missing.png"),
            (12, 1, "Linked file not found: missing.js"),
            (20, 1, "Linked file not found: missing.md"),
        ]

    def test_code_spans_and_escapes(self) -> None:
        """Brackets and tags that are literal text do not hide or misplace real links."""
        assert summarize(check_fixture("code_spans_and_escapes.md")) == [
            (3, 1, "Linked file not found: missing.md"),
            (3, 29, "Linked file not found: missing.md"),
            (5, 8, "Linked file not found: missing.png"),
            (7, 1, "Linked file not found: missing.md"),
            (9, 1, "Linked file not found: missing.md"),
            (11, 1, "Linked file not found: missing.png"),
        ]

    def test_built_pages(self) -> None:
        assert summarize(check_fixture("built_pages.md")) == [
            (3, 67, "Linked file not found: guide.md/index.html")
        ]

    def test_page_addresses(self) -> None:
        """Only links to pages can be relative to the published page, not ones to files."""
        assert summarize(check_fixture("page_addresses.md")) == [
            (5, 1, "Linked file not found: ../missing/"),
            (5, 25, "Linked file not found: ../guide.md"),
            (5, 46, "Linked file not found: ../img/architecture.svg"),
        ]

    @pytest.mark.parametrize("name", ["index.md", "_index.md", "README.md"])
    def test_index_page_address(self, tmp_path: Path, name: str) -> None:
        """An index page is published at its directory, so nothing changes for its links."""
        (tmp_path / "docs").mkdir()
        (tmp_path / "docs" / "guide.md").write_text("# Guide\n")

        assert check_file(tmp_path / "docs" / name, "[a](../guide/) [b](guide/)\n") == [
            "Linked file not found: ../guide/"
        ]

    def test_templated_headings(self) -> None:
        """A fragment may come from a heading whose text is only known to the template."""
        assert summarize(check_fixture("templated_headings.md")) == [
            (
                7,
                55,
                "Link fragment #SETUP not found in templated_headings.md (did you mean #setup?)",
            )
        ]

    def test_resolved_against_linking_file(self) -> None:
        assert summarize(check_fixture("nested/setup.md")) == [
            (5, 3, "Linked file not found: guide.md")
        ]

    def test_relative_document_path(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.chdir(fixture_path("mdl002", "nested"))
        document = Document(Path("setup.md"), "[up](../guide.md) [down](../giude.md)\n")

        assert len(MDL002().check(document, MDL002Config())) == 1

    def test_ignored_pattern(self) -> None:
        config = MDL002Config(ignored_pattern=r"^(no file|img/|missing)|/$")

        assert check_fixture("destinations_invalid.md", config) == []

    def test_stdin_is_skipped(self) -> None:
        result = Linter(enabled_rules={"MDL002"}).lint_stdin("[link](missing.md)\n")

        assert result.violations == []

    def test_suppression_is_not_judged_on_stdin(self) -> None:
        """The rule does not run on stdin, so its directives cannot be called unused there."""
        content = "<!-- mdlint: disable-next-line MDL002 -->\n[link](guide.md)\n"
        linter = Linter(enabled_rules={"MDL001", "MDL002"})

        assert linter.lint_stdin(content).violations == []
        on_disk = linter.lint_file(fixture_path("mdl002", "valid.md"), content=content)
        assert [v.rule_id for v in on_disk.violations] == ["MDL001"]

    def test_own_fragments(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """Links to the file itself use the content being checked, collected only once."""
        path = tmp_path / "a.md"
        path.write_text("# On Disk\n")
        calls = []
        collect = MD051.collect_fragments
        monkeypatch.setattr(
            MD051, "collect_fragments", lambda *args: calls.append(1) or collect(*args)
        )
        content = "# Edited\n\n[a](a.md#edited) [b](a.md#edited) [c](a.md#on-disk)\n"

        violations = MDL002().check(Document(path, content), MDL002Config())

        assert [v.message for v in violations] == ["Link fragment #on-disk not found in a.md"]
        assert len(calls) == 1

    def test_repeated_heading_numbers(self, tmp_path: Path) -> None:
        """A repeated heading in the target gets the next number that no heading has."""
        (tmp_path / "guide.md").write_text("# foo-1\n\n# foo\n\n# foo\n")

        assert check_file(tmp_path / "a.md", "[a](guide.md#foo-2) [b](guide.md#foo-3)\n") == [
            "Link fragment #foo-3 not found in guide.md"
        ]

    def test_anchors_of_target(self) -> None:
        """Anchors are found in every kind of block of the target, but not in code and escapes."""
        assert summarize(check_fixture("anchor_links.md")) == [
            (6, 1, "Link fragment #in-code not found in anchors.md"),
            (6, 31, "Link fragment #escaped not found in anchors.md"),
            (6, 61, "Link fragment #in-fence not found in anchors.md"),
        ]

    def test_target_text_is_not_parsed(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Only headings and text with HTML are parsed in a target, since only they hold anchors."""
        (tmp_path / "guide.md").write_text(
            "# Guide\n\nSome *text*.\n\n- [link](a.md)\n\n<a id='x'></a> HTML\n"
        )
        path = tmp_path / "a.md"
        document = Document(path, "[a](guide.md#guide) [b](guide.md#x) [c](guide.md#y)\n")
        parsed = []
        parse = ParserInline.parse
        monkeypatch.setattr(
            ParserInline, "parse", lambda *args: parsed.append(args[1]) or parse(*args)
        )

        violations = MDL002().check(document, MDL002Config())

        assert [v.message for v in violations] == ["Link fragment #y not found in guide.md"]
        assert parsed == ["Guide", "<a id='x'></a> HTML"]

    def test_wrong_case(self, tmp_path: Path) -> None:
        """Reported on case-insensitive filesystems too, where the file can be opened."""
        (tmp_path / "docs").mkdir()
        (tmp_path / "docs" / "guide.md").write_text("# Guide\n")

        assert check_file(tmp_path / "a.md", "[a](Docs/Guide.md) [b](docs/guide.md)\n") == [
            "Linked file not found: Docs/Guide.md (did you mean docs/guide.md?)"
        ]

    def test_target_changes_are_seen(self, tmp_path: Path) -> None:
        """Cached anchors are dropped when the target file is modified."""
        guide = tmp_path / "guide.md"
        guide.write_text("# Old\n")
        assert check_file(tmp_path / "a.md", "[a](guide.md#old)\n") == []

        guide.write_text("# New\n")
        os.utime(guide, (1, 1))

        assert len(check_file(tmp_path / "a.md", "[a](guide.md#old)\n")) == 1

    def test_new_files_are_seen(self, tmp_path: Path) -> None:
        """Cached directory listings are dropped when the directory changes."""
        docs = tmp_path / "docs"
        docs.mkdir()
        assert len(check_file(tmp_path / "a.md", "[a](docs/guide.md)\n")) == 1

        (docs / "guide.md").write_text("# Guide\n")
        os.utime(docs, (1, 1))

        assert check_file(tmp_path / "a.md", "[a](docs/guide.md)\n") == []

    def test_unicode_normalization(self, tmp_path: Path) -> None:
        """macOS stores and types accented names in different forms."""
        (tmp_path / unicodedata.normalize("NFC", "café.md")).write_text("# Menu\n")
        link = unicodedata.normalize("NFD", "[a](café.md)\n")

        assert check_file(tmp_path / "a.md", link) == []

    def test_unicode_normalization_of_page(self, tmp_path: Path) -> None:
        (tmp_path / unicodedata.normalize("NFC", "café.md")).write_text("# Menu\n")
        link = unicodedata.normalize("NFD", "[a](café) [b](café.html) [c](missing/café)\n")

        assert check_file(tmp_path / "a.md", link) == [
            unicodedata.normalize("NFD", "Linked file not found: missing/café")
        ]

    def test_bom_and_crlf_target(self, tmp_path: Path) -> None:
        (tmp_path / "guide.md").write_bytes(b"\xef\xbb\xbf# Guide\r\n\r\n## Setup\r\n")

        assert check_file(tmp_path / "a.md", "[a](guide.md#guide) [b](guide.md#setup)\n") == []

    def test_undecodable_target(self, tmp_path: Path) -> None:
        (tmp_path / "guide.md").write_bytes(b"# \xff\n")

        assert check_file(tmp_path / "a.md", "[a](guide.md#guide)\n") == []

    def test_ignored_files_exist(self, tmp_path: Path) -> None:
        """A target that is not linted itself still counts as existing."""
        (tmp_path / ".gitignore").write_text("generated.md\n")
        (tmp_path / "generated.md").write_text("# Generated\n")
        (tmp_path / "a.md").write_text("[a](generated.md) [b](missing.md)\n")

        result = Linter(enabled_rules={"MDL002"}).lint_paths([tmp_path])

        assert result.total_violations == 1


class TestRoot:
    CONTENT = "[a](/docs/guide.md) [b](/guide.md)\n"

    @pytest.fixture
    def project(self, tmp_path: Path) -> Path:
        (tmp_path / "docs" / "sub").mkdir(parents=True)
        (tmp_path / "docs" / "guide.md").write_text("# Guide\n")
        return tmp_path

    @pytest.mark.parametrize("is_worktree", [False, True])
    def test_git_repository(self, project: Path, is_worktree: bool) -> None:
        if is_worktree:
            (project / ".git").write_text("gitdir: elsewhere\n")
        else:
            (project / ".git").mkdir()

        assert check_file(project / "docs" / "sub" / "a.md", self.CONTENT) == [
            "Linked file not found: /guide.md"
        ]

    def test_first_source_of_a_page(self, tmp_path: Path) -> None:
        """If several files could be the source of a page, the same one is always preferred."""
        for extension in (".ipynb", ".rst", ".mdx", ".md"):
            (tmp_path / f"guide{extension}").write_text("")
        document = Document(tmp_path / "a.md", "[a](guide)\n")

        assert list(MDL002().linked_files(document, "", None)) == [tmp_path / "guide.md"]

    def test_new_repository_is_seen(self, project: Path) -> None:
        path = project / "docs" / "sub" / "a.md"
        assert check_file(path, self.CONTENT) == []

        (project / ".git").mkdir()

        assert check_file(path, self.CONTENT) == ["Linked file not found: /guide.md"]

    def test_lookups_are_not_repeated(self, project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """The repository is looked up once per file, a page's directory once for all extensions."""
        (project / ".git").mkdir()
        (project / "docs" / "notebook.ipynb").write_text("{}")
        repository_lookups = []
        listings = []
        exists = Path.exists
        names_in = mdl002._names_in
        monkeypatch.setattr(
            Path, "exists", lambda path: repository_lookups.append(path) or exists(path)
        )
        monkeypatch.setattr(
            mdl002, "_names_in", lambda path: listings.append(path) or names_in(path)
        )

        assert check_file(project / "a.md", "[a](/docs/notebook)\n\n" * 10) == []

        assert repository_lookups == [project / ".git"]
        # Per link, both directories for the path itself and again for a source of the page
        assert listings == [project, project / "docs"] * 2 * 10

    def test_config_directory(self, project: Path) -> None:
        config_file = project / ".mdlint.toml"
        config_file.write_text("")
        config = load_config(str(config_file)).rules["MDL002"]
        assert isinstance(config, MDL002Config)

        assert check_file(project / "docs" / "sub" / "a.md", self.CONTENT, config) == [
            "Linked file not found: /guide.md"
        ]

    def test_no_known_root(self, project: Path) -> None:
        assert check_file(project / "docs" / "sub" / "a.md", self.CONTENT) == []

    def test_root_option(self, project: Path) -> None:
        """The option is relative to the config file and wins over the Git repository."""
        (project / ".git").mkdir()
        config_file = project / ".mdlint.toml"
        config_file.write_text('[rules.MDL002]\nroot = "docs"\n')
        config = load_config(str(config_file)).rules["MDL002"]
        assert isinstance(config, MDL002Config)

        assert check_file(project / "docs" / "sub" / "a.md", self.CONTENT, config) == [
            "Linked file not found: /docs/guide.md"
        ]

    def test_root_option_without_config_file(
        self, project: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(project)

        assert check_file(project / "a.md", self.CONTENT, MDL002Config(root="docs")) == [
            "Linked file not found: /docs/guide.md"
        ]

    def test_config_dir_is_not_an_option(self) -> None:
        with pytest.raises(ConfigError, match="Unknown option"):
            build_configuration({"rules": {"MDL002": {"config_dir": "docs"}}})

    @pytest.mark.parametrize("link", ["/setup/", "/setup", "/setup.html", "/docs/v1.2/"])
    def test_site_address(self, project: Path, link: str) -> None:
        """A page address on a published site is only checked against a configured root."""
        (project / ".git").mkdir()
        content = f"[a]({link})\n"

        assert check_file(project / "a.md", content) == []
        config = MDL002Config(root=str(project))
        assert check_file(project / "a.md", content, config) == [f"Linked file not found: {link}"]

    def test_site_address_in_wrong_case(self, project: Path) -> None:
        (project / ".git").mkdir()

        assert check_file(project / "a.md", "[a](/Docs/)\n") == [
            "Linked file not found: /Docs/ (did you mean docs?)"
        ]

    @pytest.mark.parametrize("link", ["/en-US/Symbol.iterator", "/images/logo.png", "/en/a.json"])
    def test_first_directory_missing(self, project: Path, link: str) -> None:
        """Such a path is an address on a site, or a file served from another directory."""
        (project / ".git").mkdir()
        content = f"[a]({link})\n"

        assert check_file(project / "a.md", content) == []
        config = MDL002Config(root=str(project))
        assert check_file(project / "a.md", content, config) == [f"Linked file not found: {link}"]

    @pytest.mark.parametrize("link", ["/docs/missing.md", "/Docs/missing.md", "/missing.md"])
    def test_first_directory_exists(self, project: Path, link: str) -> None:
        (project / ".git").mkdir()

        assert check_file(project / "a.md", f"[a]({link})\n") == [f"Linked file not found: {link}"]
