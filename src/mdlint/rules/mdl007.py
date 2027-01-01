import os
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from mdlint.document import Document
from mdlint.paths import matches_patterns, relative_path
from mdlint.rules.base import Rule, RuleConfig
from mdlint.rules.mdl002 import MDL002
from mdlint.violation import Violation

_STDIN = Path("<stdin>")
_MDL002 = MDL002()


@dataclass
class MDL007Config(RuleConfig):
    """Configuration for MDL007 rule."""

    needs_one_of = ("index", "exclude")

    index: str = field(
        default="",
        metadata={
            "description": (
                "File that must link to every page, relative to the directory of the "
                "configuration file (or to the current directory without one). If empty, a link "
                "from any other page is enough."
            ),
        },
    )
    exclude: list[str] = field(
        default_factory=list,
        metadata={
            "description": (
                "Paths and glob patterns of pages that need no link, such as the home page. They "
                "work as in the [`exclude` list](../configuration.md#excluding-files) of the "
                "configuration file."
            ),
        },
    )
    root: str = field(
        default="",
        metadata={
            "description": (
                "Directory that links starting with `/` are resolved against, as in "
                "[MDL002](mdl002.md)."
            ),
        },
    )

    @property
    def compares_files(self) -> bool:
        """Whether a link from any page is enough, so that the linter has to look at all pages."""
        return bool(self.exclude) and not self.index


def page_identity(path: Path) -> str:
    """A form of a page's path that is the same for every path that leads to the page."""
    # macOS finds a file by any Unicode form of its name, and a link may use another than the disk.
    # Before Python 3.13, Path.resolve() raises an error for a symlink to itself.
    return unicodedata.normalize("NFC", os.path.realpath(path))


def linked_pages(document: Document, root: str, config_dir: Path | None) -> frozenset[str]:
    """Identities of the other files that a document links to."""
    files = set(_MDL002.linked_files(document, root, config_dir))
    return frozenset(map(page_identity, files)) - {page_identity(document.path)}


def read_linked_pages(path: Path, root: str, config_dir: Path | None) -> frozenset[str]:
    """Identities of the other files that a file links to.

    Raises:
        OSError: If the file cannot be read.
        UnicodeDecodeError: If it is not encoded in UTF-8.
    """
    # utf-8-sig drops a BOM, and text mode turns every line ending into "\n"
    content = path.read_text(encoding="utf-8-sig")
    return linked_pages(Document(path, content), root, config_dir)


@lru_cache(maxsize=64)
def _read_index(path: Path, mtime_ns: int, root: str, config_dir: Path | None) -> frozenset[str]:
    """Like read_linked_pages(), for a file that is needed again for each page.

    The modification time keeps the cache from going stale.
    """
    return read_linked_pages(path, root, config_dir)


class MDL007(Rule[MDL007Config]):
    """Pages should be linked from another page."""

    id = "MDL007"
    name = "orphan-pages"
    summary = "Pages should be linked from another page"
    config_class = MDL007Config
    needs_path = True
    reads_other_files = True

    description = (
        "This rule reports files that are not linked from where readers would look for them. It "
        "reports nothing until `index` or `exclude` is set.\n\n"
        "With `index`, that file must link to every page that the setting applies to. Set it in an "
        "[override](../configuration.md#settings-for-some-files-only). For example, for a "
        "directory of decision records with a list of them:\n\n"
        "```toml\n"
        "[[overrides]]\n"
        'files = ["docs/adr"]\n'
        'rules.orphan-pages.index = "docs/adr/README.md"\n'
        "```\n\n"
        "Without `index`, a link from any other page is enough. List the pages where readers "
        "start in `exclude`, since nothing has to link to them:\n\n"
        "```toml\n"
        "[rules.orphan-pages]\n"
        'exclude = ["README.md", "docs/index.md"]\n'
        "```\n\n"
        "An override that sets `exclude = []` turns this off for its files.\n\n"
        "Links are found and resolved as in [MDL002](mdl002.md), so links to the address of a "
        "published page (`guide.html` or `guide/` for `guide.md`) count too. A link to a "
        "directory counts as a link to its `README.md`, `index.md` or `_index.md`. If links that "
        "start with `/` are relative to a site's source directory, set `root` as for MDL002. A "
        "page's links to itself do not count, nor do links in other places, such as template "
        "tags or the navigation in the settings of a site generator.\n\n"
        "The rule also works in a pre-commit hook that only gets the changed files. The index is "
        "always read, even if it is excluded from linting. Without `index`, if a page is not "
        "linked from the linted files, mdlint also reads the other Markdown files in the directory "
        "of the configuration file, and in the current directory if that is somewhere else. It "
        "skips excluded, ignored and hidden files, so links from them only count if they are "
        "linted by name.\n\n"
        "The violation is reported at line 1. To exempt a page, add it to `exclude`, or put "
        "`<!-- mdlint: disable orphan-pages -->` on its first line if it has no front matter. "
        "Without `index`, [MDL001](mdl001.md) does not report such a comment if it is unused. "
        "Input from stdin has no path, so it is not checked.\n\n"
        "It is an error to turn on this rule by name without `index` or `exclude`: in a section "
        "of its options, in `select`, or with `--select` or `--extend-select`.\n\n"
        "The examples below show the index of a directory that holds "
        "`0001-record-decisions.md` and `0002-use-postgresql.md`. The violation is reported in the "
        "file that the index does not link to."
    )

    rationale = (
        "A page that nothing links to is hard to find. It is easy to add a decision record and "
        "forget the list of records, or to write a guide that no other page mentions."
    )

    example_valid = """\
# Decision records

- [Record decisions](0001-record-decisions.md)
- [Use PostgreSQL](0002-use-postgresql.md)
"""

    example_invalid = """\
# Decision records

- [Record decisions](0001-record-decisions.md)
"""

    def check(self, document: Document, config: MDL007Config) -> list[Violation]:
        """Check that the configured index links to the document.

        Without an index, the linter compares all files; see unlinked().
        """
        if not config.index or self._is_exempt(document, config):
            return []

        index = Path(os.path.abspath((config.config_dir or Path.cwd()) / config.index))
        page = page_identity(document.path)
        if page == page_identity(index):
            return []
        try:
            links = _read_index(index, index.stat().st_mtime_ns, config.root, config.config_dir)
        except (OSError, UnicodeDecodeError):
            return [self._violation(document, f"Index {config.index} cannot be read")]
        if page in links:
            return []
        return [self._violation(document, f"Page is not linked from {config.index}")]

    def unlinked(self, document: Document, config: MDL007Config) -> list[Violation]:
        """What to report if no other page links to the document; empty if it needs no link.

        A rule sees one document at a time, so the linter looks for the links.
        """
        if not config.compares_files or self._is_exempt(document, config):
            return []
        return [self._violation(document, "Page is not linked from any other page")]

    @staticmethod
    def _is_exempt(document: Document, config: MDL007Config) -> bool:
        if document.path == _STDIN:
            return True
        base = config.config_dir or Path.cwd().resolve()
        return matches_patterns(relative_path(document.path, base), config.exclude, base)

    def _violation(self, document: Document, message: str) -> Violation:
        return Violation(
            line=1,
            column=1,
            rule_id=self.id,
            rule_name=self.name,
            message=message,
            context=document.get_line(1),
        )
