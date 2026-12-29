import os
from pathlib import Path

import pytest

from mdlint.document import Document
from mdlint.linter import Linter
from mdlint.rules.mdl007 import MDL007, MDL007Config, linked_pages, page_identity
from mdlint.violation import Violation
from tests.conftest import fixture_path, load_fixture

PAGE = "0002-use-postgresql.md"


def make_config(directory: Path, **options: str | list[str]) -> MDL007Config:
    """A config from a file in the given directory."""
    config = MDL007Config(**options)  # ty: ignore[invalid-argument-type]
    config.config_dir = directory
    return config


def check(name: str, **options: str | list[str]) -> list[Violation]:
    """Check one of the fixtures, whose directory is the one of the config file."""
    path = fixture_path("mdl007", name)
    document = Document(path, load_fixture("mdl007", name))
    return MDL007().check(document, make_config(path.parent, **options))


class TestIndex:
    """With the `index` option, a page has to be linked from that file."""

    def test_valid_index(self) -> None:
        assert check(PAGE, index="valid.md") == []

    def test_invalid_index(self) -> None:
        assert check("0001-record-decisions.md", index="invalid.md") == []
        assert check(PAGE, index="invalid.md") == [
            Violation(
                line=1,
                column=1,
                rule_id="MDL007",
                rule_name="orphan-pages",
                message="Page is not linked from invalid.md",
                context="# Use PostgreSQL",
            )
        ]

    def test_examples_match_fixtures(self) -> None:
        assert MDL007.example_valid == load_fixture("mdl007", "valid.md")
        assert MDL007.example_invalid == load_fixture("mdl007", "invalid.md")

    def test_index_needs_no_link(self) -> None:
        assert check("invalid.md", index="invalid.md") == []

    @pytest.mark.parametrize("exclude", [PAGE, "0002-*"])
    def test_excluded_page(self, exclude: str) -> None:
        assert check(PAGE, index="invalid.md", exclude=[exclude]) == []

    @pytest.mark.parametrize("index", ["missing.md", "nested"])
    def test_index_that_cannot_be_read(self, index: str) -> None:
        [violation] = check(PAGE, index=index)

        assert violation.message == f"Index {index} cannot be read"

    def test_changed_index_is_read_again(self, tmp_path: Path) -> None:
        """An index is kept in memory, which must not outlive a change to it."""
        config = make_config(tmp_path, index="index.md")
        page = tmp_path / "page.md"
        page.write_text("# Page\n")
        reported = []
        for time, content in enumerate(("", "[page](page.md)", "")):
            (tmp_path / "index.md").write_text(content)
            os.utime(tmp_path / "index.md", (time, time))  # Clocks can be too coarse for a test
            reported.append(len(MDL007().check(Document(page, "# Page\n"), config)))

        assert reported == [1, 0, 1]

    def test_nothing_reported_without_options(self) -> None:
        assert check(PAGE) == []


class TestLinkedPages:
    """What counts as a link to a page."""

    @staticmethod
    def links_to(content: str, target: str, **options: str) -> bool:
        directory = fixture_path("mdl007", "")
        document = Document(directory / "test.md", content)
        links = linked_pages(document, options.get("root", ""), directory)
        return page_identity(directory / target) in links

    @pytest.mark.parametrize(
        "content",
        [
            f"[page]({PAGE})",
            f"[page](./{PAGE}?raw=1#use-postgresql)",
            f"[page](nested/../{PAGE})",
            "[page](%30002-use-postgresql.md)",
            f"[page][ref]\n\n[ref]: {PAGE}",
            f'<a href="{PAGE}">page</a>',
            f"> - [page]({PAGE})",
            # The address of the published page, from an index page and from this one
            "[page](0002-use-postgresql.html)",
            "[page](0002-use-postgresql/)",
            "[page](../0002-use-postgresql/)",
        ],
    )
    def test_links_to_a_page(self, content: str) -> None:
        assert self.links_to(content, PAGE)

    @pytest.mark.parametrize("destination", ["nested", "nested/", "nested/index.html"])
    def test_link_to_a_directory(self, destination: str) -> None:
        assert self.links_to(f"[page]({destination})", "nested/README.md")

    def test_page_next_to_its_directory(self, tmp_path: Path) -> None:
        """guide/ can be the address of guide.md even if there is a directory of that name."""
        (tmp_path / "guide").mkdir()
        (tmp_path / "guide.md").write_text("# Guide\n")
        document = Document(tmp_path / "index.md", "[guide](guide/)")

        assert linked_pages(document, "", None) == {page_identity(tmp_path / "guide.md")}

    def test_root(self) -> None:
        assert self.links_to("[page](/README.md)", "nested/README.md", root="nested")
        assert not self.links_to("[page](/README.md)", "nested/README.md")

    def test_not_links(self) -> None:
        assert not self.links_to(load_fixture("mdl007", "not_links.md"), PAGE)

    def test_link_to_itself(self) -> None:
        assert not self.links_to("[here](test.md) [top](#top)", "test.md")

    def test_other_unicode_form(self, tmp_path: Path) -> None:
        """macOS may keep a name in another form than the link to it."""
        document = Document(tmp_path / "index.md", "[page](caf\u00e9.md)")
        page = tmp_path / "cafe\u0301.md"
        page.write_text("# Page\n")

        assert linked_pages(document, "", None) == {page_identity(page)}


class TestAnyPage:
    """Without an index, the linter collects the links of each file and compares them."""

    def test_check_reports_nothing(self) -> None:
        assert check(PAGE, exclude=["README.md"]) == []

    def test_collected(self) -> None:
        config = make_config(fixture_path("mdl007", ""), exclude=["valid.md"])
        linter = Linter({"MDL007": config}, {"MDL007"})

        result = linter.lint_file(fixture_path("mdl007", "invalid.md"))
        excluded = linter.lint_file(fixture_path("mdl007", "valid.md"))

        assert result.links == {page_identity(fixture_path("mdl007", "0001-record-decisions.md"))}
        assert [v.message for v in result.orphan] == ["Page is not linked from any other page"]
        assert result.violations == []
        assert excluded.links is not None
        assert len(excluded.links) == 2
        assert excluded.orphan == []
