import html
import os
import posixpath
import re
import unicodedata
from bisect import bisect_right
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from functools import cache, lru_cache, partial
from itertools import pairwise
from pathlib import Path
from typing import NamedTuple
from urllib.parse import unquote

from markdown_it import MarkdownIt
from markdown_it.common.normalize_url import normalizeLink
from markdown_it.helpers import parseLinkDestination
from markdown_it.rules_core import StateCore, inline
from markdown_it.token import Token

from mdlint.document import MARKDOWN_EXTENSIONS, RAW_HTML_PATTERN, Document
from mdlint.rules.base import Rule, RuleConfig
from mdlint.rules.md051 import MD051, MD051Config
from mdlint.violation import Violation

_STDIN = Path("<stdin>")
_MD051 = MD051()

# Sources, by extension, that site generators build a page from
_PAGE_SOURCES = (*sorted(MARKDOWN_EXTENSIONS), ".mdx", ".rst", ".ipynb")

# Names, without extension, of files that site generators and GitHub show for their directory
_INDEX_STEMS = ("index", "_index", "README")

# The same in lowercase, because GitHub shows a README in any case
_DIRECTORY_PAGES = frozenset(stem.lower() for stem in _INDEX_STEMS)

# The opening of a template tag, whose value is not known here
_TEMPLATE_PATTERN = re.compile(r"\{[{%]")


class _Fragments(NamedTuple):
    known: dict[str, int]  # as MD051 collects them
    lowercase: dict[str, str]  # lowercase forms mapped to the known ones
    complete: bool  # False if a heading holds a template tag, so its fragment is not known


class _Target(NamedTuple):
    """What a relative link leads to."""

    path: Path | None  # the existing file or directory, or None if there is none
    is_page: bool = False  # True if the link is the address of a page built from that file
    suggestion: str = ""  # the path with its case corrected, if only that is wrong


# The caches below last as long as the process, because each file checked in a worker process
# gets a new rule instance. The modification time in their keys keeps them from going stale.
@lru_cache(maxsize=1024)
def _read_names(directory: Path, mtime_ns: int) -> frozenset[str]:
    return frozenset(unicodedata.normalize("NFC", name) for name in os.listdir(directory))


def _names_in(directory: Path) -> frozenset[str]:
    """Names of a directory's entries as they are spelled on disk; empty if it has none.

    Looking names up here instead of asking whether a path exists finds links that only work
    on a case-insensitive filesystem, on any platform.
    """
    try:
        return _read_names(directory, directory.stat().st_mtime_ns)
    except OSError:
        return frozenset()


def _index_fragments(document: Document) -> _Fragments:
    known = _MD051.collect_fragments(document)
    return _Fragments(
        known=known,
        lowercase={key.lower(): key for key in known},
        complete=not any(
            token.type == "heading_open" and _TEMPLATE_PATTERN.search(content.content)
            for token, content in pairwise(document.tokens)
        ),
    )


def _parse_anchor_texts(state: StateCore) -> None:
    """Parse inline content only where an anchor can be: headings and text with a "<"."""
    tokens = state.tokens
    state.tokens = [
        token
        for previous, token in pairwise(tokens)
        if token.type == "inline" and (previous.type == "heading_open" or "<" in token.content)
    ]
    inline(state)
    state.tokens = tokens


class _LinkTarget(Document):
    """A document parsed only as far as `_index_fragments()` needs, because parsing is slow.

    The rest of its inline content has no tokens, so other uses would miss links and code spans.
    """

    _parser = None  # Without this, it would use the parser cached on Document

    @staticmethod
    def _new_parser() -> MarkdownIt:
        parser = Document._new_parser()
        parser.core.ruler.at("inline", _parse_anchor_texts)
        return parser


@lru_cache(maxsize=1024)
def _read_fragments(path: Path, mtime_ns: int) -> _Fragments:
    # utf-8-sig drops a BOM, and text mode turns every line ending into "\n"
    content = path.read_text(encoding="utf-8-sig")
    return _index_fragments(_LinkTarget(path, content))


def _find(base: Path, path: str) -> tuple[Path | None, str]:
    """Look up a relative URL path below (or above) a directory.

    Returns:
        Tuple of (path found or None, the path with its case corrected if only that is wrong).
    """
    found = base
    exact = True
    parts = posixpath.normpath(path).split("/")
    for i, part in enumerate(parts):
        if part == ".":
            continue
        if part == "..":
            found = found.parent
            continue
        names = _names_in(found)
        name = unicodedata.normalize("NFC", part)
        if name not in names:
            similar = sorted(n for n in names if n.casefold() == name.casefold())
            if not similar:
                return None, ""
            exact = False
            parts[i] = part = similar[0]
        found /= part
    return (found, "") if exact else (None, "/".join(parts))


@dataclass
class MDL002Config(RuleConfig):
    """Configuration for MDL002 rule."""

    root: str = field(
        default="",
        metadata={
            "description": (
                "Directory that links starting with `/` are resolved against, relative to the "
                "directory of the configuration file (or to the current directory without one). "
                "Set it to the site's source directory, such as `docs`, for pages published by "
                "a site generator. If empty, the root of the Git repository is used, or the "
                "directory of the configuration file outside a repository."
            ),
        },
    )
    ignored_pattern: str = field(
        default="",
        metadata={
            "regex": True,
            "description": (
                "Regular expression pattern for link destinations to ignore, such as paths of "
                "generated files. It is searched for in the percent-decoded destination."
            ),
        },
    )


class MDL002(Rule[MDL002Config]):
    """Relative links should point to existing files and headings."""

    id = "MDL002"
    name = "relative-links"
    summary = "Relative links should point to existing files and headings"
    config_class = MDL002Config
    needs_path = True
    reads_other_files = True

    description = (
        "This rule checks that links and images with a relative destination point to a file or "
        "directory that exists, and that a fragment on a link to another Markdown file "
        "(`guide.md#installation`) matches an anchor in that file. Anchors are the ones "
        "[MD051](md051.md) accepts by default for links within a document. Inline links and "
        "images, reference definitions, and `href` and `src` attributes in HTML are checked.\n\n"
        "Destinations are resolved against the directory of the file that holds the link, or "
        "against the `root` option if they start with `/`. They are percent-decoded, and query "
        "strings are ignored. Upper and lower case must match the name on disk, even on "
        "systems that ignore case.\n\n"
        "A link to a page that a site generator builds from another file is accepted: "
        "`guide.html`, `guide/` and `guide` are all valid if `guide.md` exists, or the same "
        "name with an `.mdx`, `.rst` or `.ipynb` extension. Such a link can also be relative to "
        "the address of the published page: `../setup/` in `guide.md` is valid if `setup.md` is "
        "next to it. Fragments on such links, and on links to directories, are not checked.\n\n"
        "A destination that starts with `/` and has no file extension, or `.html`, is often an "
        "address on a published site, such as `/docs/setup/`. It is checked only if the `root` "
        "option is set, or if a file with the same name in a different case exists. The same goes "
        "for any destination that starts with `/` and a directory that does not exist, such as "
        "`/images/logo.png` on a site that keeps its images in `static/images`.\n\n"
        "URLs with a scheme or a host and destinations that hold template tags (`{{ ... }}` or "
        "`{% ... %}`) are skipped, and so are fragments that match no anchor in a file with such "
        "tags in its headings. Nothing is ever fetched from the "
        "network. Links that are only a fragment are left to MD051. Input read from stdin has "
        "no location to resolve links against, so it is not checked."
    )

    rationale = (
        "Renaming or moving a page, or rewording a heading that other pages link to, breaks "
        "links without any sign of it in the file that was changed. A link whose case does not "
        "match the file name works on macOS and Windows but breaks on Linux and on most web "
        "hosts."
    )

    example_valid = """\
# Project

Read the [guide](guide.md) or go straight to [installation](guide.md#installation).

![Architecture](img/architecture.svg)

See also the [setup notes][setup].

[setup]: nested/setup.md
"""

    example_invalid = """\
# Project

Read the [guide](giude.md) or go straight to [installation](guide.md#instalation).

![Architecture](img/architecture.png)

See also the [setup notes][setup].

[setup]: setup.md
"""

    # A URL with a scheme or, as in "//example.com", only a host
    EXTERNAL_PATTERN = re.compile(r"[a-zA-Z][a-zA-Z0-9+.-]*:|//")

    # A script or style element with content, which is code rather than HTML
    SCRIPT_PATTERN = re.compile(
        r"(<(script|style)\b[^>]*>)(.*?)(?=</\2|\Z)", re.IGNORECASE | re.DOTALL
    )

    # An attribute of an HTML tag: name, then the value with any quotes
    ATTRIBUTE_PATTERN = re.compile(
        r"""\s([a-zA-Z_:][a-zA-Z0-9:._-]*)(?:\s*=\s*("[^"]*"|'[^']*'|[^\s"'=<>`]+))?"""
    )

    def check(self, document: Document, config: MDL002Config) -> list[Violation]:
        """Check for links to files or headings that do not exist."""
        if document.path == _STDIN:
            return []

        violations: list[Violation] = []
        ignored = re.compile(config.ignored_pattern) if config.ignored_pattern else None
        base_of = cache(partial(self._base, document.path, config.root, config.config_dir))
        own_fragments = cache(partial(_index_fragments, document))
        for line_num, column, destination in self._links(document):
            decoded = unquote(destination)
            if _TEMPLATE_PATTERN.search(decoded) or (ignored and ignored.search(decoded)):
                continue
            message = self._problem(document, destination, config, base_of, own_fragments)
            if message:
                violations.append(
                    Violation(
                        line=line_num,
                        column=column,
                        rule_id=self.id,
                        rule_name=self.name,
                        message=message,
                        context=document.get_line(line_num),
                    )
                )
        return violations

    def _problem(
        self,
        document: Document,
        destination: str,
        config: MDL002Config,
        base_of: Callable[[bool], Path | None],
        own_fragments: Callable[[], _Fragments],
    ) -> str | None:
        """Describe what is wrong with a relative destination, or return None if it is valid."""
        path = self._url_path(destination)
        if not path:
            return None  # a link within the document

        base = base_of(path.startswith("/"))
        if base is None:
            return None
        target, is_page, suggestion = self._resolve(base, path, document.path.stem)
        if target is None:
            if path.startswith("/") and not config.root:
                top, nested, _ = path.lstrip("/").partition("/")
                if nested and _find(base, top) == (None, ""):
                    # An address on the published site, or a file it serves from elsewhere
                    return None
                if self._may_be_page(path) and not suggestion:
                    return None
            hint = f" (did you mean {suggestion}?)" if suggestion else ""
            return f"Linked file not found: {path}{hint}"

        fragment = destination.partition("#")[2]
        if is_page or not fragment or target.suffix.lower() not in MARKDOWN_EXTENSIONS:
            return None
        if target == Path(os.path.abspath(document.path)):
            fragments = own_fragments()
        else:
            try:
                fragments = _read_fragments(target, target.stat().st_mtime_ns)
            except (OSError, UnicodeDecodeError):
                return None  # a directory, or a file whose anchors cannot be known
        match = _MD051.classify_fragment(
            f"#{fragment}", fragments.known, fragments.lowercase, MD051Config(), None
        )
        if match is None or (not match and not fragments.complete):
            return None
        hint = f" (did you mean {match}?)" if match else ""
        return f"Link fragment #{fragment} not found in {path}{hint}"

    def linked_files(
        self, document: Document, root: str, config_dir: Path | None
    ) -> Iterator[Path]:
        """Yield the files that the relative links in the document lead to.

        For rules that need to know what is linked, so that they agree with this one on it. A
        link to a directory leads to the files that can be the page at its address.

        Args:
            document: The document with the links, which must have a path.
            root: Value of the `root` option.
            config_dir: Directory of the config file in use, if any.
        """
        base_of = cache(partial(self._base, document.path, root, config_dir))
        for _, _, destination in self._links(document):
            path = self._url_path(destination)
            base = base_of(path.startswith("/"))
            if not path or base is None:
                continue
            target = self._resolve(base, path, document.path.stem).path
            if target is None:
                continue
            if not os.path.isdir(target):  # Path.is_dir() can raise an error before Python 3.14
                yield target
                continue
            for name in _names_in(target):
                if posixpath.splitext(name)[0].lower() in _DIRECTORY_PAGES:
                    yield target / name
            source = self._page_source(target.parent, target.name)
            if source is not None:
                yield source

    @staticmethod
    def _url_path(destination: str) -> str:
        """The decoded path of a relative destination; empty for a link within the document."""
        return unquote(destination.partition("#")[0].partition("?")[0])

    @staticmethod
    def _base(
        document_path: Path, root: str, config_dir: Path | None, from_root: bool
    ) -> Path | None:
        """Directory that a link's path starts from, or None if there is nothing to tell.

        Args:
            document_path: Path of the document with the link.
            root: Value of the `root` option.
            config_dir: Directory of the config file in use, if any.
            from_root: Whether the link's path starts with a slash.
        """
        directory = Path(os.path.abspath(document_path.parent))
        if not from_root:
            return directory
        if root:
            return Path(os.path.abspath((config_dir or Path.cwd()) / root))
        for parent in (directory, *directory.parents):
            # A file instead of a directory in worktrees and submodules
            if (parent / ".git").exists():
                return parent
        return config_dir

    @classmethod
    def _resolve(cls, base: Path, path: str, stem: str) -> _Target:
        """Find what the path of a link leads to.

        Args:
            base: Directory that the path starts from.
            path: Decoded path, which may start with a slash.
            stem: Name of the document with the link, without its extension.
        """
        relative = path.lstrip("/")
        target, suggestion = _find(base, relative)
        if target is not None and (not path.endswith("/") or target.is_dir()):
            return _Target(target)
        source = cls._page_source(base, relative)
        if (
            source is None
            and not path.startswith("/")
            and cls._may_be_page(path)
            and stem not in _INDEX_STEMS
        ):
            # guide.md can be published as guide/, which its links are then relative to
            page = base / stem
            source = _find(page, relative)[0] or cls._page_source(page, relative)
        return _Target(source, is_page=source is not None, suggestion=suggestion)

    @staticmethod
    def _may_be_page(path: str) -> bool:
        """Whether a path can be the address of a page on the published site."""
        return path.endswith("/") or posixpath.splitext(path)[1] in ("", ".html")

    @staticmethod
    def _page_source(base: Path, path: str) -> Path | None:
        """The file, or directory, that a site generator would build the page at a path from."""
        directory, _, name = path.rpartition("/")
        if name == "index.html":
            # The same page as the directory, which needs no index file to be a valid target
            target, _ = _find(base, directory)
            if target is not None and target.is_dir():
                return target
            path = directory
        page = path.rstrip("/").removesuffix(".html")
        directory, _, name = page.rpartition("/")
        parent, _ = _find(base, directory)
        if parent is None:
            return None
        names = _names_in(parent)
        normalized = unicodedata.normalize("NFC", name)
        return next(
            (parent / (name + ext) for ext in _PAGE_SOURCES if normalized + ext in names), None
        )

    def _links(self, document: Document) -> Iterator[tuple[int, int, str]]:
        """Yield (line, column, destination) of each link that is not an external URL."""
        # Table cells share the lines of their row, so tokens are grouped by the lines they span
        blocks: dict[tuple[int, int], list[Token]] = {}
        for token in document.tokens:
            if token.type in ("inline", "html_block") and token.map:
                blocks.setdefault((token.map[0], token.map[1]), []).append(token)
        for (start, end), tokens in blocks.items():
            yield from self._block_links(document, start, end, tokens)

        for definition in document.reference_definition_entries:
            if self._is_external(definition.destination):
                continue
            line_num = definition.start_line
            prefix = document.container_prefix(line_num)
            content = document.lines[line_num - 1][len(prefix) :]
            column = len(prefix) + len(content) - len(content.lstrip()) + 1
            yield line_num, column, definition.destination

    def _block_links(
        self, document: Document, start: int, end: int, tokens: list[Token]
    ) -> Iterator[tuple[int, int, str]]:
        """Yield the links written in a block that spans the given 0-indexed lines.

        The parser knows which links are real but not where they are, so the source is
        scanned for text that looks like a link and kept if the parser found the same one.
        """
        destinations: Counter[str] = Counter()
        tags: Counter[str] = Counter()
        is_html_block = False
        for token in tokens:
            is_html_block = is_html_block or token.type == "html_block"
            for child in token.children or []:
                if child.type in ("link_open", "image"):
                    href = str(child.attrs.get("href" if child.type == "link_open" else "src"))
                    if not self._is_external(href):
                        destinations[href] += 1
                elif child.type == "html_inline":
                    tags[" ".join(child.content.split())] += 1
        if not destinations and not tags and not is_html_block:
            return

        offsets: list[int] = []
        text = ""
        for line_num in range(start + 1, min(end, len(document.lines)) + 1):
            offsets.append(len(text))
            # Code spans and comments hold no links, and brackets or "<!--" in a code span
            # would mislead the scan, so they are blanked out without moving other text
            blank = document.code_span_positions.get(
                line_num, set()
            ) | document.html_comment_positions.get(line_num, set())
            line = document.lines[line_num - 1]
            if blank:
                line = "".join(
                    " " if column in blank else char for column, char in enumerate(line, start=1)
                )
            text += line[len(document.container_prefix(line_num)) :] + "\n"
        if is_html_block:
            text = self.SCRIPT_PATTERN.sub(lambda match: match[1] + " " * len(match[3]), text)

        def position(offset: int) -> tuple[int, int]:
            index = bisect_right(offsets, offset) - 1
            line_num = start + index + 1
            prefix = document.container_prefix(line_num)
            return line_num, len(prefix) + offset - offsets[index] + 1

        if destinations:
            for offset, destination in self._inline_destinations(text):
                if destinations[destination] > 0:
                    destinations[destination] -= 1
                    yield (*position(offset), destination)

        if tags or is_html_block:
            for match in RAW_HTML_PATTERN.finditer(text):
                if not is_html_block:
                    tag = " ".join(match.group().split())
                    if tags[tag] == 0:
                        continue
                    tags[tag] -= 1
                for destination in self._html_destinations(match.group()):
                    if not self._is_external(destination):
                        yield (*position(match.start()), destination)

    @classmethod
    def _is_external(cls, destination: str) -> bool:
        return cls.EXTERNAL_PATTERN.match(destination) is not None

    @staticmethod
    def _inline_destinations(text: str) -> Iterator[tuple[int, str]]:
        """Yield (offset, destination) of text shaped like an inline link or image.

        Destinations are normalized as in the parser's tokens.
        """
        openings: list[int] = []
        # Escaped characters are matched so that an escaped bracket is passed over
        for match in re.finditer(r"\\.|!?\[|\]", text, re.DOTALL):
            if match.group().endswith("["):
                openings.append(match.start())
            elif match.group() == "]" and openings:
                opening = openings.pop()
                if text.startswith("(", match.end()):
                    pos = match.end() + 1
                    while text[pos : pos + 1].isspace():
                        pos += 1
                    destination = parseLinkDestination(text, pos, len(text))
                    if destination.ok:
                        yield opening, normalizeLink(destination.str)

    @classmethod
    def _html_destinations(cls, tag: str) -> Iterator[str]:
        """Yield the values of an HTML tag's href and src attributes."""
        if tag.startswith(("<!", "<?")):
            return
        for name, value in cls.ATTRIBUTE_PATTERN.findall(tag):
            if name.lower() in ("href", "src"):
                yield html.unescape(value.strip("\"'")).strip()
