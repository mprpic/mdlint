import bisect
import re
import unicodedata
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import NamedTuple

from markdown_it import MarkdownIt
from markdown_it.common.utils import escapeHtml, normalizeReference
from markdown_it.rules_block import StateBlock, html_block, table
from markdown_it.rules_core import StateCore, block
from markdown_it.rules_inline import StateInline, autolink, backtick, html_inline, image, link
from markdown_it.token import Token

MARKDOWN_EXTENSIONS = frozenset({".md", ".markdown", ".mdown", ".mkd", ".mkdn"})

_BLANK_LINE_PATTERN = re.compile(r"(?:\s|>|<!--(?:(?!-->).)*-->)*")
_BLOCKQUOTE_MARKER = re.compile(r" {0,3}>[ \t]?")
_LIST_MARKER = re.compile(r" {0,3}(?:[-+*]|\d{1,9}[.)])")
_FOOTNOTE_LABEL = re.compile(r"\[(\^[^ \t\n\[\]]+)\]")
FOOTNOTE_MARKER = re.compile(r"[ \t]*" + _FOOTNOTE_LABEL.pattern + r":[ \t]*")
FOOTNOTE_INDENT = 4  # columns that the lines after a footnote's marker are indented by
_HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
_HTML_TAG_NAME = re.compile(r"<(/?)([a-z][a-z0-9-]*)[\s>]", re.IGNORECASE)
_ATX_MARKERS = re.compile(r"[ \t]*#{1,6}")
# The line that opens a Hugo shortcode whose content is code: `highlight`, `mermaid`, or `tab` with
# a language. Group 1 or 2 is its name.
_CODE_SHORTCODE = re.compile(
    r"\{\{<[ \t]*(?:(highlight|mermaid)|(tab)(?=.*[ \t]codelang=))(?![\w-])"
    r"(?:(?!>\}\}).)*(?<!/)>\}\}[ \t]*"
)
# Opening line of front matter -> lines that close it. YAML also ends a document with "...".
_FRONT_MATTER_DELIMITERS = {"---": ("---", "..."), "+++": ("+++",)}


def is_word_char(char: str) -> bool:
    """Whether a character is part of a word. An empty string, as at the edge of a line, is not.

    Many scripts write vowels as combining marks, which neither isalnum() nor "\\w" includes. The
    underscore is left out because it can be an emphasis marker.
    """
    return char != "" and unicodedata.category(char)[0] in "LMN"


def is_blank_line(line: str) -> bool:
    """Whether a line separates blocks the way an empty line does.

    A line holding only blockquote markers is the blank line of a quote, and HTML comments
    render as nothing, so rules that require blank lines around blocks must accept both.
    Otherwise a directive such as ``<!-- prettier-ignore -->`` above a table would itself
    need a blank line, which detaches it from the block it targets.
    """
    return _BLANK_LINE_PATTERN.fullmatch(line) is not None


def front_matter_end(lines: list[str]) -> int | None:
    """0-indexed line that closes the front matter of a file, or None if it has none."""
    # Whole lines, so a marker inside a container (such as "- ---") is not a delimiter.
    closing = _FRONT_MATTER_DELIMITERS.get(lines[0].rstrip(" \t"))
    if closing is None:
        return None
    return next((i for i, line in enumerate(lines[1:], 1) if line.rstrip(" \t") in closing), None)


def _front_matter_rule(state: StateBlock, start_line: int, end_line: int, silent: bool) -> bool:
    """Parse YAML (``---``) or TOML (``+++``) front matter at the start of a file.

    Replaces the mdit-py-plugins rule, which knows no TOML and also opens front matter on lines
    such as ``----`` or ``---x``, hiding ordinary Markdown from every rule.
    """
    if start_line != 0:
        return False

    lines = state.src.split("\n")
    end = front_matter_end(lines)
    if end is None:
        return False

    token = state.push("front_matter", "", 0)
    token.hidden = True
    token.markup = lines[0].rstrip(" \t")
    token.content = state.src[state.bMarks[1] : state.eMarks[end - 1]]
    token.block = True
    token.map = [0, end + 1]
    state.line = end + 1
    return True


class Parser(MarkdownIt):
    """The CommonMark parser, accepting links to any address as CommonMark does.

    markdown-it leaves links to `javascript:`, `file:` and most `data:` addresses as text, to
    make its HTML safe to show. mdlint only compares that HTML, so never show it to a reader.
    """

    def validateLink(self, url: str) -> bool:  # noqa: N802
        """Accept every address."""
        return True


_BlockRule = Callable[[StateBlock, int, int, bool], bool]


def _measured_from_container(rule: _BlockRule) -> _BlockRule:
    """Wrap a block rule so that it does not end a paragraph at a line that is indented code.

    To see whether a line is indented code, markdown-it measures from the text of the list item
    above even if the line starts left of it. CommonMark measures from the innermost container
    that the line is in.
    """

    def wrapped(state: StateBlock, start_line: int, end_line: int, silent: bool) -> bool:
        # The content columns of the containers around the current one, outermost first
        outer_columns = state.env.setdefault("outer_columns", [])
        if silent:  # the parser asks whether the rule ends the text above the line
            indent = state.sCount[start_line]
            if indent < 0:  # an outer quote already found that the line goes on with its text
                return False
            if indent < state.blkIndent:
                column = next((c for c in reversed(outer_columns) if c <= indent), indent)
                if indent - column >= 4:
                    return False
            return rule(state, start_line, end_line, silent)
        outer_columns.append(state.blkIndent)
        matched = rule(state, start_line, end_line, silent)
        outer_columns.pop()
        return matched

    return wrapped


def _block_rule(corrected: MarkdownIt) -> Callable[[StateCore], None]:
    """Parse blocks again with another parser if markdown-it ended a paragraph at indented code.

    Indented code cannot follow a paragraph without a blank line, so it shows where that happened.
    Documents rarely have it, and correcting the rules for all of them would slow parsing down.
    """

    def parse_blocks(state: StateCore) -> None:
        block(state)
        text_end = None
        for token in state.tokens:
            if token.type == "paragraph_open" and token.map:
                text_end = token.map[1]
            elif token.type == "code_block" and token.map and token.map[0] == text_end:
                state.tokens = []
                state.env.clear()
                corrected.block.parse(state.src, corrected, state.env, state.tokens)
                return

    return parse_blocks


def _table_rule(state: StateBlock, start_line: int, end_line: int, silent: bool) -> bool:
    """Parse a table, unless its second line has only dashes, which make a Setext heading."""
    if start_line + 1 < end_line:
        second_line = state.src[state.bMarks[start_line + 1] : state.eMarks[start_line + 1]]
        if not second_line.strip(" \t-"):
            return False
    return table(state, start_line, end_line, silent)


def _html_block_rule(state: StateBlock, start_line: int, end_line: int, silent: bool) -> bool:
    """Parse an HTML block, ending the table above it even if it starts with a tag like ``<br>``.

    Such a tag alone on its line cannot end a paragraph. markdown-it also reads it as a table row,
    while in GFM every line that starts another block ends a table.
    """
    if not silent or state.parentType != "table":
        return html_block(state, start_line, end_line, silent)
    line, token_count = state.line, len(state.tokens)
    matched = html_block(state, start_line, end_line, False)
    state.line = line
    del state.tokens[token_count:]
    return matched


def _footnote_rule(state: StateBlock, start_line: int, end_line: int, silent: bool) -> bool:
    """Parse a GFM footnote, a container like a list item with ``[^label]:`` as its marker.

    Without it, a footnote is a paragraph, a link definition or, from its second paragraph on,
    indented code. Its tokens render where it is, so fixes notice when they change a footnote.
    """
    if state.is_code_block(start_line):
        return False
    old = state.bMarks[start_line], state.tShift[start_line], state.sCount[start_line]
    text_start = old[0] + old[1]
    match = FOOTNOTE_MARKER.match(state.src, text_start, state.eMarks[start_line])
    if match is None:
        return False
    if silent:
        return True

    label = normalizeReference(match[1])
    state.env.setdefault("footnotes", set()).add(label)
    token = state.push("footnote_open", "div", 1)
    token.attrs = {"id": label}
    token.map = [start_line, 0]

    old_tabs, old_indent, old_list_indent = (
        state.bsCount[start_line],
        state.blkIndent,
        state.listIndent,
    )
    column = old_tabs + old[2]
    for char in match.group():
        column = _next_column(column, char)
    state.blkIndent += FOOTNOTE_INDENT
    state.listIndent = -1
    # Whatever follows the marker is text at the footnote's own indentation, never indented code
    state.bMarks[start_line] = match.end()
    state.tShift[start_line] = 0
    state.sCount[start_line] = state.blkIndent
    state.bsCount[start_line] = column - state.blkIndent
    state.md.block.tokenize(state, start_line, end_line)
    state.bMarks[start_line], state.tShift[start_line], state.sCount[start_line] = old
    state.bsCount[start_line] = old_tabs
    state.blkIndent, state.listIndent = old_indent, old_list_indent

    token.map[1] = state.line
    state.push("footnote_close", "div", -1)
    return True


def _footnote_reference_rule(state: StateInline, silent: bool) -> bool:
    """Parse ``[^label]``, which is text unless the document has that footnote.

    It comes after the link rule because GitHub reads ``[^label](url)`` as a link. When silent,
    it leaves the brackets to the caller: they are balanced, and a link's text may hold them.
    """
    match = _FOOTNOTE_LABEL.match(state.src, state.pos, state.posMax)
    if silent or not match:
        return False
    label = normalizeReference(match[1])
    if label not in state.env.get("footnotes", ()):
        return False
    state.push("footnote_reference", "sup", 0).attrs = {"id": label}
    state.pos = match.end()
    return True


def _code_shortcode_rule(state: StateBlock, start_line: int, end_line: int, silent: bool) -> bool:
    """Parse a Hugo shortcode that holds code as one block, such as ``{{< highlight yaml >}}``.

    Hugo takes shortcodes out before it parses the Markdown. Read as Markdown, a comment in YAML is
    a heading and a sequence is a list, so fixes would change the code.
    """
    if state.is_code_block(start_line):
        return False
    text_start = state.bMarks[start_line] + state.tShift[start_line]
    match = _CODE_SHORTCODE.fullmatch(state.src, text_start, state.eMarks[start_line])
    if match is None:
        return False
    name = match[1] or match[2]
    # Where the search for an end failed, so that many shortcodes without one do not each repeat it.
    # It depends on the container: a quote ends before the document does.
    unclosed = state.env.setdefault("unclosed_shortcodes", {})
    if start_line >= unclosed.get((name, end_line), end_line):
        return False
    closing = re.compile(
        rf"^[ \t>]*\{{\{{<[ \t]*/[ \t]*{name}[ \t]*>\}}\}}[ \t]*$", re.MULTILINE
    ).search(state.src, state.eMarks[start_line], state.eMarks[end_line - 1])
    if closing is None:
        unclosed[name, end_line] = start_line
        return False
    last_line = bisect.bisect_left(state.eMarks, closing.end())
    if silent:
        return True

    token = state.push("code_shortcode", "", 0)
    token.content = state.getLines(start_line, last_line + 1, state.sCount[start_line], False)
    token.map = [start_line, last_line + 1]
    state.line = last_line + 1
    return True


class Link(NamedTuple):
    """An inline or reference link, located by the brackets around its text."""

    text: str  # as written, without container prefixes
    opening: tuple[int, int]  # 1-indexed line and 0-indexed column of the "["
    closing: tuple[int, int]  # the same for the "]"
    end: tuple[int, int]  # the same for the character after the link's destination or label


@dataclass
class _Container:
    """A blockquote, list item or footnote, as needed to peel its prefix off each line it spans."""

    kind: str  # "blockquote", "list_item" or "footnote"
    start: int  # 0-indexed line of the opening marker
    width: int = 0  # columns from the outer container's content to a list item's or footnote's


# Inline tokens that carry their place in the source, see _located()
_LOCATED_TYPES = frozenset({"code_inline", "html_inline", "image", "link_open"})
_InlineRule = Callable[[StateInline, bool], bool]


def _located(rule: _InlineRule) -> _InlineRule:
    """Wrap an inline parser rule to record where in the source its tokens come from.

    markdown-it gives inline tokens no position, and searching the source for them again goes
    wrong next to escapes, table cells and unbalanced markers. ``meta["span"]`` holds the start
    and end offsets of the element in the text the parser was given.
    """

    def wrapped(state: StateInline, silent: bool) -> bool:
        start = state.pos
        first_new = len(state.tokens)
        if not rule(state, silent):
            return False
        if not silent:
            for token in state.tokens[first_new:]:
                if token.type in _LOCATED_TYPES:
                    # The elements inside a link already have their own span
                    token.meta.setdefault("span", (start, state.pos))
        return True

    return wrapped


def _link_rule(state: StateInline, silent: bool) -> bool:
    """Run markdown-it's link rule, tagging the link with the offsets of its text's brackets."""
    start = state.pos
    first_new = len(state.tokens)
    if not link(state, silent):
        return False
    if not silent:
        opener = next(token for token in state.tokens[first_new:] if token.type == "link_open")
        opener.meta["text_brackets"] = (start, state.md.helpers.parseLinkLabel(state, start))
    return True


def _next_column(column: int, char: str) -> int:
    return column + 4 - column % 4 if char == "\t" else column + 1


def _list_item_start(line: str, pos: int, column: int) -> tuple[int, int] | None:
    """Return (prefix end index, content width) for a list marker line, per CommonMark."""
    match = _LIST_MARKER.match(line, pos)
    if not match:
        return None
    marker_end = match.end()
    marker_column = column + (marker_end - pos)
    end, space_column = marker_end, marker_column
    while end < len(line) and line[end] in " \t":
        space_column = _next_column(space_column, line[end])
        end += 1
    if end == len(line) or space_column - marker_column >= 5:
        # Blank first line or indented code: content starts one column after the marker.
        return min(marker_end + 1, len(line)), marker_column + 1 - column
    return end, space_column - column


def _peel_containers(line: str, index: int, chain: list[_Container]) -> tuple[str, str]:
    """Split a line's container prefix off, outermost container first.

    Returns the prefix actually present on the line and the prefix a new line inserted
    after it needs. Lazy continuation lines lack some markers, so peeling stops at the
    first container that is not present and the rest is synthesized for the second value.

    A tab can reach past the column where a container's content starts. It cannot be split, so
    all of it is prefix, and `column` can be ahead of `base`.
    """
    pos = 0
    column = 0  # reached by the prefix so far
    base = 0  # where the content of the innermost container starts
    lazy = False
    continuation: list[str] = []
    for container in chain:
        if container.kind == "blockquote":
            match = None if lazy else _BLOCKQUOTE_MARKER.match(line, pos)
            if match is None:
                lazy = True
                continuation.append("> ")
                continue
            marker = match.group()
            # A bare ">" line still needs the marker's space before any new content.
            at_end = match.end() == len(line)
            continuation.append(
                marker + " " if at_end and marker[-1] == ">" else marker.replace("\t", " ")
            )
            base = column + len(marker)  # the quote takes one column of a tab
            for char in marker:
                column = _next_column(column, char)
            pos = match.end()
            continue

        if not lazy and index == container.start and container.kind == "footnote":
            match = FOOTNOTE_MARKER.match(line, pos)
            if match is None:
                lazy = True
            else:
                pos = match.end()
                for char in match.group():
                    column = _next_column(column, char)
                base = column
        elif not lazy and index == container.start:
            start = _list_item_start(line, pos, column)
            if start is None:
                lazy = True
            else:
                pos, width = start
                column += width
                container.width = column - base
                base = column
        elif not lazy:
            end, reached, target = pos, column, base + container.width
            while end < len(line) and line[end] in " \t" and reached < target:
                reached = _next_column(reached, line[end])
                end += 1
            if reached < target and end < len(line):
                lazy = True  # paragraph continuation without the item's indentation
            else:
                pos, column, base = end, reached, target
        continuation.append(" " * container.width)
    return line[:pos], "".join(continuation)


# An attribute of an HTML tag, as CommonMark defines it. Atomic, because a no-break space can both
# separate attributes and be part of a value without quotes. If a failed match went back into an
# attribute, it would try exponentially many ways to split the tag.
_HTML_ATTRIBUTE = (
    r"(?>\s+[a-zA-Z_:][a-zA-Z0-9:._-]*"
    r"""(?:\s*=\s*(?:[^"'=<>`\x00-\x20]+|'[^']*'|"[^"]*"))?)"""
)

# CommonMark's raw HTML, which markdown-it parses as inline HTML: open and closing tags,
# comments, processing instructions, declarations and CDATA. Their whitespace includes line
# breaks, so a tag can wrap onto the next line. Group 1 is the element name of an open tag.
RAW_HTML_PATTERN = re.compile(
    r"<([A-Za-z][A-Za-z0-9-]*)" + _HTML_ATTRIBUTE + r"*+\s*/?>"
    r"|</[A-Za-z][A-Za-z0-9-]*\s*>"
    r"|<!---?>|<!--(?:[^-]|-[^-]|--[^>])*-->"
    r"|<\?[\s\S]*?\?>"
    r"|<![A-Za-z][^>]*>"
    r"|<!\[CDATA\[[\s\S]*?\]\]>"
)


def table_cell_ranges(row: str) -> list[tuple[int, int]]:
    """Return (start, end) offsets of a table row's cells, split as markdown-it splits them.

    Cells end at pipes not preceded by a backslash; the pipes at either end of the row do
    not start a cell.
    """
    start = len(row) - len(row.lstrip())
    end = len(row.rstrip())
    ranges: list[tuple[int, int]] = []
    cell_start = start
    escaped = False
    for pos in range(start, end):
        char = row[pos]
        if char == "|" and not escaped:
            ranges.append((cell_start, pos))
            cell_start = pos + 1
        escaped = char == "\\"
    ranges.append((cell_start, end))
    if ranges[0][0] == ranges[0][1]:
        ranges.pop(0)
    if ranges and ranges[-1][0] == ranges[-1][1]:
        ranges.pop()
    return ranges


def _normalize_space(text: str) -> str:
    return " ".join(text.split())


def normalize_reference_label(label: str) -> str:
    """Normalize a link label so that labels CommonMark treats as equal compare equal.

    Matching is case-insensitive with internal whitespace collapsed, so ``[Foo  Bar]:``
    defines the label that ``[text][foo bar]`` uses.
    """
    return _normalize_space(label).casefold()


class ReferenceDefinition(NamedTuple):
    """A link reference definition the parser recognized.

    The span covers every line the definition occupies, because the destination and title
    may wrap onto following lines and a fix that removes only the first line leaves the rest
    behind as stray text.
    """

    label: str  # normalized with normalize_reference_label()
    destination: str
    start_line: int  # 1-indexed, inclusive
    end_line: int  # 1-indexed, inclusive


class InlineElement(NamedTuple):
    """A code span, piece of raw HTML, image, link or autolink the parser found.

    The offsets are those of the whole element in the content of its `InlineText`.
    """

    token: Token  # of type code_inline, html_inline, image or link_open
    start: int
    end: int

    @property
    def text_end(self) -> int | None:
        """Offset of the "]" that closes the text of a link or image; None for other elements."""
        if self.token.type == "image":
            return self.start + 2 + len(self.token.content)
        if "text_brackets" in self.token.meta:
            opening, closing = self.token.meta["text_brackets"]
            return self.start + closing - opening
        return None  # an autolink has no brackets


class InlineText:
    """Text parsed as inline content, such as a paragraph or a table cell, and where it is.

    Rules should look for inline constructs here instead of searching the lines of the file,
    where escapes, code and table cells would have to be told apart again.

    Attributes:
        token: The parser's token of type "inline".
        content: The text as written, but without container prefixes and without the backslash
            of an escaped pipe in a table cell.
        elements: The elements in it, in order, with those in an image's alt text after the image.
    """

    def __init__(
        self, token: Token, first_line: int, columns: list[tuple[int, int]], in_cell: bool
    ) -> None:
        """Initialize from an inline token.

        Args:
            token: The parser's token of type "inline".
            first_line: The 1-indexed line its content starts on.
            columns: Per line of its content, two 0-indexed columns in the file: where the
                container prefix ends, and the first character that is not whitespace.
            in_cell: Whether the text is a table cell.
        """
        self.token = token
        self.content = token.content
        self.elements = list(self._find_elements(token.children or [], 0))
        self._first_line = first_line
        self._columns = columns
        # Each pipe in a cell had a backslash, which the parser drops
        self._pipes = [i for i, c in enumerate(self.content) if c == "|"] if in_cell else []
        self._line_starts: list[int] = []
        self._text_starts: list[int] = []  # of the text behind each line's indentation
        start = 0
        for line in self.content.split("\n"):
            self._line_starts.append(start)
            indent = len(line) - len(line.lstrip()) if line.strip() else 0
            self._text_starts.append(start + indent)
            start += len(line) + 1

    @classmethod
    def _find_elements(cls, tokens: list[Token], offset: int) -> Iterator[InlineElement]:
        for token in tokens:
            if "span" not in token.meta:
                continue
            start, end = token.meta["span"]
            yield InlineElement(token, offset + start, offset + end)
            if token.type == "image":
                # The alt text is parsed on its own, from after the "!["
                yield from cls._find_elements(token.children or [], offset + start + 2)

    @property
    def rendered_elements(self) -> Iterator[InlineElement]:
        """The elements without those in the alt text of an image, which only shows as text."""
        alt_end = 0
        for element in self.elements:
            if element.start >= alt_end:
                yield element
                if element.token.type == "image":
                    alt_end = element.end

    def html_element_ranges(self, *names: str) -> Iterator[tuple[int, int]]:
        """Yield the offsets of each HTML element with one of the given lowercase tag names.

        The parser only finds the tags, so it reads the text between them as Markdown. A range
        includes both tags. An element that is not closed in this text is left out. Ranges of
        different names can overlap.
        """
        opened: dict[str, int] = {}
        for token, start, end in self.elements:
            if token.type != "html_inline" or not (tag := _HTML_TAG_NAME.match(token.content)):
                continue
            name = tag[2].lower()
            if name not in names:
                continue
            if not tag[1]:
                opened.setdefault(name, start)
            elif name in opened:
                yield opened.pop(name), end

    def position(self, offset: int) -> tuple[int, int]:
        """Return the 1-indexed line and 0-indexed column in the file of an offset in content."""
        row = bisect.bisect_right(self._line_starts, offset) - 1
        prefix_end, text_column = self._columns[row]
        column = text_column + offset - self._text_starts[row]
        column += bisect.bisect_left(self._pipes, offset)
        # The parser expands a tab that is partly in the prefix, so the indentation can be
        # longer in the content than in the file
        return self._first_line + row, max(column, prefix_end)

    def line_spans(self, start: int, end: int) -> Iterator[tuple[int, int, int]]:
        """Yield (line, start, end) in the file for each line of content[start:end].

        Lines are 1-indexed and columns 0-indexed.
        """
        for index, part in enumerate(self.content[start:end].split("\n")):
            line_num, column = self.position(start)
            if index:
                # The parser may have dropped some of the indentation, so count from the prefix
                column = min(column, self._columns[line_num - self._first_line][0])
            yield line_num, column, self.position(start + len(part))[1]
            start += len(part) + 1


class Document:
    """A parsed Markdown file.

    Attributes:
        path: File path (or Path("<stdin>") for stdin input).
        content: Raw file content.
        tokens: Parsed markdown-it-py tokens.
        lines: Content split by lines for source analysis.
        front_matter: Extracted front matter content if present.
    """

    _parser: MarkdownIt | None = None

    @classmethod
    def _get_parser(cls) -> MarkdownIt:
        if cls._parser is None:
            corrected = cls._new_parser()
            for rule in corrected.block.ruler.__rules__:
                rule.fn = _measured_from_container(rule.fn)
            cls._parser = cls._new_parser()
            cls._parser.core.ruler.at("block", _block_rule(corrected))
        return cls._parser

    @staticmethod
    def _new_parser() -> MarkdownIt:
        # store_labels: links and images by reference get their label in meta["label"].
        # maxNesting: at the preset's 20 levels, the parser drops the rest of a document that
        # has ten nested lists. 100 is what markdown-it's other preset has.
        parser = Parser(options_update={"store_labels": True, "maxNesting": 100}).enable("table")
        parser.block.ruler.before("table", "front_matter", _front_matter_rule)
        parser.block.ruler.before(
            "table",
            "footnote",
            _footnote_rule,
            {"alt": ["paragraph", "reference", "blockquote"]},
        )
        parser.block.ruler.before(
            "table",
            "code_shortcode",
            _code_shortcode_rule,
            {"alt": ["paragraph", "reference", "blockquote"]},
        )
        # Shown as code, so that fixes notice when they change it
        parser.add_render_rule(
            "code_shortcode",
            lambda _, tokens, index, *args: f"<pre>{escapeHtml(tokens[index].content)}</pre>\n",
        )
        parser.block.ruler.at(
            "html_block", _html_block_rule, {"alt": ["paragraph", "reference", "blockquote"]}
        )
        parser.block.ruler.at("table", _table_rule, {"alt": ["paragraph", "reference"]})
        # markdown-it tries a table first, but in GFM a header row is a line that would be a
        # paragraph on its own: "# | Step" is a heading and "- a | b" starts a list item.
        after_other_blocks = {"table", "reference", "lheading", "paragraph"}
        parser.block.ruler.__rules__.sort(key=lambda rule: rule.name in after_other_blocks)
        parser.inline.ruler.after("link", "footnote_reference", _footnote_reference_rule)
        for name, rule in {
            "autolink": autolink,
            "backticks": backtick,
            "html_inline": html_inline,
            "image": image,
            "link": _link_rule,
        }.items():
            parser.inline.ruler.at(name, _located(rule))
        return parser

    @classmethod
    def render_html(cls, content: str) -> str:
        """Render Markdown as HTML with the parser documents use.

        Fixes compare the rendering before and after an edit to make sure it keeps what a
        reader sees.
        """
        return cls._get_parser().render(content)

    def __init__(self, path: Path, content: str) -> None:
        """Initialize document with path and content.

        Args:
            path: File path or Path("<stdin>") for stdin.
            content: Raw Markdown content.
        """
        self.path = path
        self.content = content
        # Only "\n" ends a line here, as in markdown-it's line numbers and in fixes, which
        # split on it (the linter has already turned "\r\n" and "\r" into "\n").
        # str.splitlines() would also split on form feeds and Unicode line separators.
        self.lines = content.split("\n")
        if self.lines[-1] == "":
            self.lines.pop()  # the final line ending does not start another line

        # markdown-it records the reference definitions it recognizes here, not in the tokens.
        self._parse_env: dict = {}
        self.tokens: list[Token] = self._get_parser().parse(content, self._parse_env)

        # Extract front matter if present
        self.front_matter: str | None = None
        for token in self.tokens:
            if token.type == "front_matter":
                self.front_matter = token.content
                break

    @cached_property
    def html(self) -> str:
        """What render_html() returns for the content, without parsing it again."""
        parser = self._get_parser()
        return parser.renderer.render(self.tokens, parser.options, self._parse_env)

    def get_line(self, line_number: int) -> str | None:
        """Get line content by 1-indexed line number.

        Args:
            line_number: 1-indexed line number.

        Returns:
            Line content or None if out of range.
        """
        if 1 <= line_number <= len(self.lines):
            return self.lines[line_number - 1]
        return None

    @cached_property
    def code_block_lines(self) -> set[int]:
        """1-indexed line numbers inside code blocks and Hugo shortcodes that hold code."""
        code_lines: set[int] = set()
        for token in self.tokens:
            if token.type in ("fence", "code_block", "code_shortcode") and token.map:
                for line_num in range(token.map[0] + 1, token.map[1] + 1):
                    code_lines.add(line_num)
        return code_lines

    @cached_property
    def fence_delimiter_lines(self) -> frozenset[int]:
        """1-indexed opening and closing lines of fenced code blocks.

        They are part of `code_block_lines`, but their whitespace is not code content:
        CommonMark strips it from the info string and allows it after a closing fence.
        """
        lines: set[int] = set()
        for token in self.tokens:
            if token.type != "fence" or not token.map:
                continue
            lines.add(token.map[0] + 1)
            # A closing fence is the one line at the end that is not in the parser's code. Its text
            # alone does not tell, because a fence indented too far is code. The parser also leaves
            # out a blank last line without a line break, so check the text as well.
            start, last = token.map
            code_lines = token.content.removesuffix("\n").split("\n") if token.content else []
            line = self.get_line(last) or ""
            if last - start - 1 > len(code_lines) and line.rstrip(" \t").endswith(token.markup):
                lines.add(last)
        return frozenset(lines)

    @cached_property
    def comment_block_lines(self) -> frozenset[int]:
        """1-indexed line numbers of HTML blocks that hold nothing but comments.

        A comment spanning several lines renders as nothing, like a one-line comment, but
        its opening and closing lines are not blank to `is_blank_line()` on their own.
        """
        lines: set[int] = set()
        for token in self.tokens:
            if (
                token.type == "html_block"
                and token.map
                and not _HTML_COMMENT.sub("", token.content).strip()
            ):
                lines.update(range(token.map[0] + 1, token.map[1] + 1))
        return frozenset(lines)

    @cached_property
    def html_block_lines(self) -> set[int]:
        """1-indexed line numbers inside HTML blocks."""
        html_lines: set[int] = set()
        for token in self.tokens:
            if token.type == "html_block" and token.map:
                for line_num in range(token.map[0] + 1, token.map[1] + 1):
                    html_lines.add(line_num)
        return html_lines

    @cached_property
    def html_comment_positions(self) -> dict[int, set[int]]:
        """Map 1-indexed line numbers to the 1-indexed columns inside HTML comments.

        A browser ends a comment only at its ``-->``, while the parser ends an HTML block such
        as ``<div>`` at a blank line, even one inside a comment. In a paragraph, a comment is
        what the parser takes for one, so it ends with the paragraph.
        """
        positions: dict[int, set[int]] = {}
        for text in self.inline_texts:
            for token, start, end in text.elements:
                if token.type == "html_inline" and token.content.startswith("<!--"):
                    for line_num, first, last in text.line_spans(start, end):
                        positions.setdefault(line_num, set()).update(range(first + 1, last + 1))

        line_starts = [0]
        for line in self.lines:
            line_starts.append(line_starts[-1] + len(line) + 1)
        pos = 0
        start = -1  # of the next comment, kept so that no text is searched twice
        for token in self.tokens:
            if token.type != "html_block" or not token.map:
                continue
            block_start, block_end = (line_starts[index] for index in token.map)
            pos = max(pos, block_start)
            while True:
                if start < pos:
                    start = self.content.find("<!--", pos)
                if start >= block_end:
                    break
                # "<!-->" and "<!--->" are whole comments, so the closing can overlap the opener
                end = self.content.find("-->", start + 2)
                if start < 0 or end < 0:
                    return positions
                pos = end + 3
                first_line = bisect.bisect_right(line_starts, start)
                last_line = bisect.bisect_right(line_starts, end)
                for line_num in range(first_line, last_line + 1):
                    offset = line_starts[line_num - 1]
                    line_end = offset + len(self.lines[line_num - 1])
                    positions.setdefault(line_num, set()).update(
                        range(max(start, offset) - offset + 1, min(pos, line_end) - offset + 1)
                    )
        return positions

    @cached_property
    def front_matter_lines(self) -> frozenset[int]:
        """1-indexed line numbers of the front matter block, delimiters included.

        Frozen so a rule cannot add to it and change what later rules see.
        """
        for token in self.tokens:
            if token.type == "front_matter" and token.map:
                return frozenset(range(token.map[0] + 1, token.map[1] + 1))
        return frozenset()

    @cached_property
    def _container_prefixes(self) -> list[tuple[str, str]]:
        """Per 0-indexed line: (prefix present on the line, prefix for an inserted line)."""
        chains: list[list[_Container]] = [[] for _ in self.lines]
        for token in self.tokens:
            kind = token.type.removesuffix("_open")
            if kind not in ("blockquote", "list_item", "footnote") or not token.map:
                continue
            container = _Container(kind=kind, start=token.map[0])
            if kind == "footnote":
                container.width = FOOTNOTE_INDENT
            for index in range(token.map[0], min(token.map[1], len(self.lines))):
                chains[index].append(container)
        return [
            _peel_containers(line, index, chain)
            for index, (line, chain) in enumerate(zip(self.lines, chains, strict=True))
        ]

    def container_prefix(self, line_number: int) -> str:
        """Leading text of a line that belongs to enclosing blockquotes and list items.

        Rules that inspect or rewrite a line's own content must skip this prefix and put it
        back, otherwise ``> `` markers and list indentation get measured as content or lost.
        Lazy continuation lines only carry the markers actually present.
        """
        if 1 <= line_number <= len(self.lines):
            return self._container_prefixes[line_number - 1][0]
        return ""

    def continuation_prefix(self, line_number: int) -> str:
        """Prefix a new non-blank line inserted after this line needs to stay in its containers.

        List markers become spaces of the same width, and blockquote markers missing from a
        lazy line are restored.
        """
        if 1 <= line_number <= len(self.lines):
            return self._container_prefixes[line_number - 1][1]
        return ""

    def blank_container_line(self, line_number: int) -> str:
        """Text to insert as a blank line after this line without leaving its containers.

        A bare empty line would end an enclosing blockquote, so inside quotes this is the
        quote marker (for example ``>``), and an empty string elsewhere.
        """
        return self.continuation_prefix(line_number).rstrip()

    def blank_line_between(self, above: int, below: int) -> str:
        """Blank line to insert between two 1-indexed lines without splitting a blockquote.

        An empty line would end a quote that both lines are in, so inside one this is the
        ``>`` marker. The shallower side wins, so a blank line next to a quote that starts or
        ends there is not itself quoted.
        """
        candidates = (self.blank_container_line(above), self.blank_container_line(below))
        return min(candidates, key=lambda text: text.count(">"))

    def follows_bare_list_marker(self, start: int) -> bool:
        """Whether a block starting at 0-indexed line `start` opens a bare list item.

        A list item can begin with at most one blank line, so after a marker that sits alone
        on its line a blank line would end the item and push the block out of the list.
        """
        marker_line = self.get_line(start)
        if marker_line is None or marker_line[len(self.container_prefix(start)) :].strip():
            return False
        return self._list_item_ends.get(start - 1, 0) > start

    @cached_property
    def _list_item_ends(self) -> dict[int, int]:
        """Furthest end line of the list items opening on each 0-indexed line.

        Rules ask about every heading, fence and table, so this is built once instead of
        scanning all tokens per question.
        """
        ends: dict[int, int] = {}
        for token in self.tokens:
            if token.type == "list_item_open" and token.map is not None:
                ends[token.map[0]] = max(ends.get(token.map[0], 0), token.map[1])
        return ends

    def _own_text(self, index: int) -> str:
        """A 0-indexed line without its container prefix."""
        return self.lines[index][len(self._container_prefixes[index][0]) :]

    @cached_property
    def inline_texts(self) -> list[InlineText]:
        """The document's paragraphs, headings and table cells, in order."""
        texts: list[InlineText] = []
        cells: Iterator[tuple[int, int]] = iter(())
        for index, token in enumerate(self.tokens):
            if token.type == "tr_open" and token.map:
                row = token.map[0]
                skip = len(self._container_prefixes[row][0])
                cells = iter(table_cell_ranges(self.lines[row][skip:]))
            if token.type != "inline" or not token.map:
                continue

            opening = self.tokens[index - 1]
            in_cell = opening.type in ("th_open", "td_open")
            parts = token.content.split("\n")
            first = token.map[0]
            # Some versions of the parser strip Unicode whitespace, and with it whole lines
            while parts[0].strip() and not self._own_text(first).strip():
                first += 1
            columns: list[tuple[int, int]] = []
            for line_index, part in enumerate(parts, start=first):
                # The parser replaces NUL characters.
                line = self.lines[line_index].replace("\0", "\ufffd")
                prefix_end = start = len(self._container_prefixes[line_index][0])
                end = len(line)
                if in_cell:
                    # The parser adds empty cells to a row that has fewer than the header.
                    cell_start, cell_end = next(cells, (0, 0))
                    start, end = prefix_end + cell_start, prefix_end + cell_end
                    part = part.replace("|", "\\|")
                elif opening.markup.startswith("#") and (
                    markers := _ATX_MARKERS.match(line, start)
                ):
                    start = markers.end()
                # The parser may have changed the indentation, but not what follows it.
                column = line.find(part.strip(), start, end)
                if column < 0:
                    # It reads a list marker as text after some tabs in nested quotes, and takes
                    # control characters at the edges of a row for a cell
                    column = max(line.find(part.strip()), 0)
                    prefix_end = min(prefix_end, column)
                columns.append((prefix_end, column))
            texts.append(InlineText(token, first + 1, columns, in_cell))
        return texts

    @cached_property
    def code_span_positions(self) -> dict[int, set[int]]:
        """Column positions inside inline code spans, delimiters included.

        Returns:
            Dict mapping 1-indexed line numbers to sets of 1-indexed column
            positions that are inside inline code spans.
        """
        positions: dict[int, set[int]] = {}
        for text in self.inline_texts:
            for token, start, end in text.elements:
                if token.type == "code_inline":
                    for line_num, first, last in text.line_spans(start, end):
                        positions.setdefault(line_num, set()).update(range(first + 1, last + 1))
        return positions

    def inline_sources(self) -> Iterator[tuple[int, str]]:
        """Yield the 1-indexed first line and the source of each text parsed as inline content.

        A link or code span can wrap onto the next line but not into another block or table
        cell. Container prefixes and the cells before a cell are replaced by spaces, so a
        column in the text is the column in the file.
        """
        seen_rows: set[int] = set()
        for index, token in enumerate(self.tokens):
            if token.type != "inline" or not token.map:
                continue
            start, end = token.map
            lines = self._block_source(start, end)
            if self.tokens[index - 1].type not in ("th_open", "td_open"):
                yield start + 1, "\n".join(lines)
            elif start not in seen_rows:  # the cells of a row share its map
                seen_rows.add(start)
                for cell_start, cell_end in table_cell_ranges(lines[0]):
                    yield start + 1, " " * cell_start + lines[0][cell_start:cell_end]

    @cached_property
    def links(self) -> list[Link]:
        """The inline and reference links, in document order, without autolinks and HTML links.

        Links in the alt text of an image are left out, because they do not render as links.
        """
        links: list[Link] = []
        for text in self.inline_texts:
            for token, _, end in text.rendered_elements:
                if "text_brackets" in token.meta:
                    opening, closing = token.meta["text_brackets"]
                    links.append(
                        Link(
                            text.content[opening + 1 : closing],
                            text.position(opening),
                            text.position(closing),
                            text.position(end),
                        )
                    )
        return links

    def html_block_sources(self) -> Iterator[tuple[int, str]]:
        """Yield the 1-indexed first line and the source of each HTML block.

        Container prefixes are replaced by spaces, as in `inline_sources`.
        """
        for token in self.tokens:
            if token.type == "html_block" and token.map:
                yield token.map[0] + 1, "\n".join(self._block_source(*token.map))

    def _block_source(self, start: int, end: int) -> list[str]:
        """The 0-indexed lines [start, end) with their container prefixes replaced by spaces."""
        prefixes = [len(prefix) for prefix, _ in self._container_prefixes[start:end]]
        return [
            " " * skip + line[skip:]
            for skip, line in zip(prefixes, self.lines[start:end], strict=True)
        ]

    # Pattern to match reference definitions: [ref]: destination [optional title]
    # It only approximates the syntax on a single line without container prefixes; use
    # reference_definition_lines to know whether a line really is a definition.
    REFERENCE_DEF_PATTERN = re.compile(
        r"^\s*\[([^\]]+)\]:\s*"
        r"([^\s\"'(]+|<[^>]*>)"  # destination (bare or angle-bracketed)
        r"(?:\s+[\"'(].*)?\s*$"  # optional title
    )

    @cached_property
    def footnotes(self) -> frozenset[str]:
        """Labels of the footnotes, normalized with normalize_reference_label(), as in "^1"."""
        return frozenset(map(normalize_reference_label, self._parse_env.get("footnotes", ())))

    @cached_property
    def reference_definition_entries(self) -> list[ReferenceDefinition]:
        """Every reference definition in source order, duplicate labels included.

        Taken from the parser rather than a line regex so that definitions inside code
        blocks or ending in prose are excluded, ones inside blockquotes and list items are
        included, and wrapped definitions keep all their lines.
        """
        first = [
            (label, ref["href"], ref["map"])
            for label, ref in self._parse_env.get("references", {}).items()
        ]
        duplicates = [
            (ref["label"], ref["href"], ref["map"])
            for ref in self._parse_env.get("duplicate_refs", [])
        ]
        definitions = [
            ReferenceDefinition(
                label=normalize_reference_label(label),
                destination=href,
                start_line=line_map[0] + 1,
                end_line=line_map[1],
            )
            for label, href, line_map in first + duplicates
        ]
        return sorted(definitions, key=lambda definition: definition.start_line)

    @cached_property
    def reference_definition_lines(self) -> frozenset[int]:
        """1-indexed line numbers occupied by reference definitions."""
        return frozenset(
            line
            for definition in self.reference_definition_entries
            for line in range(definition.start_line, definition.end_line + 1)
        )

    @cached_property
    def reference_definitions(self) -> dict[str, str]:
        """Reference definitions mapping normalized labels to destinations.

        Labels are normalized with normalize_reference_label(); the first definition of a
        label wins, as it does when the document is rendered.
        """
        definitions: dict[str, str] = {}
        for definition in self.reference_definition_entries:
            definitions.setdefault(definition.label, definition.destination)
        return definitions
