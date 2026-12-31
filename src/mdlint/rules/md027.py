from dataclasses import dataclass
from pathlib import Path

from mdlint.document import Document
from mdlint.rules.base import Rule, RuleConfig
from mdlint.violation import Violation


@dataclass
class MD027Config(RuleConfig):
    """Configuration for MD027 rule."""


class MD027(Rule[MD027Config]):
    """Multiple spaces after blockquote symbol."""

    id = "MD027"
    name = "no-multiple-space-blockquote"
    summary = "Multiple spaces after blockquote symbol"
    config_class = MD027Config
    preserves_rendering = True

    description = (
        "This rule is triggered when blockquote lines contain more than one "
        "space after the blockquote marker (`>`). The standard format requires "
        "exactly one space between the `>` and the content. Indentation that "
        "belongs to a list inside the blockquote is not flagged (MD005 and "
        "MD007 check it), nor is the indentation of an indented code block. "
        "Extra spaces before a fenced code block or between the markers of "
        "nested blockquotes are flagged but not fixed. The fix also leaves a "
        "line unchanged when removing the spaces would turn it into a "
        "different block, such as a heading underline."
    )

    rationale = (
        "Extra space has no purpose and does not affect the rendering of "
        "content. Using a single space keeps the source clean and consistent."
    )

    example_valid = """\
> This is a blockquote with correct
> indentation.
"""

    example_invalid = """\
>  This is a blockquote with bad indentation
>  there should only be one.
"""

    def _find_multiple_space_lines(
        self, document: Document, expanded: Document
    ) -> list[tuple[int, int, int, int, str]]:
        """Return (line number, column of the `>`, prefix end, spaces end, line) per offender.

        The last three describe the line with the tabs in its indentation expanded.
        """
        fence_indents = _fence_indents(document, expanded)
        skipped = (document.code_block_lines - fence_indents.keys()) | document.html_block_lines
        results: list[tuple[int, int, int, int, str]] = []

        for line_num, line in enumerate(expanded.lines, start=1):
            if line_num in skipped:
                continue
            prefix = expanded.container_prefix(line_num)
            marker = prefix.rfind(">")
            # Only whitespace right after a quote marker counts; a list item opened inside
            # the quote owns the indentation that follows it.
            if marker < 0 or len(prefix) - marker > 2:
                continue
            rest = line[len(prefix) :]
            extra = len(rest) - len(rest.lstrip(" \t"))
            extra = min(extra, fence_indents.get(line_num, extra))
            if extra:
                # Tabs before the marker were expanded, so find it in the original line.
                original = document.lines[line_num - 1]
                column = _nth_index(original, ">", prefix.count(">"))
                results.append((line_num, column + 1, len(prefix), len(prefix) + extra, line))

        return results

    def check(self, document: Document, config: MD027Config) -> list[Violation]:
        """Check for multiple spaces after blockquote marker."""
        if not any(token.type == "blockquote_open" for token in document.tokens):
            return []
        expanded = _expand_indent_tabs(document)
        # Expanding a tab can reveal another marker, and so another tab, in the prefix.
        while (further := _expand_indent_tabs(expanded)) is not expanded:
            expanded = further
        extras = self._find_multiple_space_lines(document, expanded)
        reports = [(line_num, column) for line_num, column, *_ in extras]
        return [
            Violation(
                line=line_num,
                column=marker + 1,
                rule_id=self.id,
                rule_name=self.name,
                message="Multiple spaces after blockquote symbol",
                context=document.get_line(line_num),
            )
            for line_num, marker in sorted(reports + _marker_gaps(document, expanded))
        ]

    def fix(self, document: Document, config: MD027Config) -> str | None:
        """Fix multiple spaces after blockquote marker by collapsing to one."""
        expanded = _expand_indent_tabs(document)
        lines = document.content.split("\n")
        for line_num, _, start, end, line in self._find_multiple_space_lines(document, expanded):
            if line_num in document.code_block_lines or self._changes_block(
                line[start:], line[end:]
            ):
                continue
            # With nothing after the spaces, the one space left behind would be trailing
            # whitespace that MD009 flags.
            prefix = line[:start] if line[end:] else line[:start].rstrip()
            lines[line_num - 1] = prefix + line[end:]
        fixed = "\n".join(lines)
        return fixed if fixed != document.content else None

    @staticmethod
    def _changes_block(indented: str, dedented: str) -> bool:
        """Whether dropping the indentation turns a line into a different kind of block.

        A line indented four or more columns past the quote is paragraph text even when it
        reads like ``---`` or ``# x``; without the indentation it would interrupt the
        paragraph, for example turning it into a setext heading. Both versions are parsed
        after a paragraph line, which is the only context where such a line survives
        outside a code block.
        """

        def shape(line: str) -> list[tuple[str, list[int] | None]]:
            tokens = Document(Path("<stdin>"), f"x\n{line}\n").tokens
            return [(token.type, token.map) for token in tokens]

        return shape(indented) != shape(dedented)


def _expand_indent_tabs(document: Document) -> Document:
    """Return the document with tabs in the indentation of quoted lines expanded to spaces.

    A tab can hold both the quote's optional space and indentation for a list item inside
    the quote, or straddle the item's content column. ``container_prefix`` cannot split a
    tab, so list indentation hidden in one would read as extra space after the marker.
    Block structure expands tabs to the next multiple of four columns, so the expanded copy
    parses the same.
    """
    lines = document.content.split("\n")
    changed = False
    for index, line in enumerate(document.lines):
        prefix = document.container_prefix(index + 1)
        indent = len(line) - len(line[len(prefix) :].lstrip(" \t"))
        if ">" in prefix and "\t" in line[:indent]:
            lines[index] = line[:indent].expandtabs(4) + line[indent:]
            changed = True
    return Document(document.path, "\n".join(lines)) if changed else document


def _fence_indents(document: Document, expanded: Document) -> dict[int, int]:
    """Map the lines of fenced code blocks to how much of their indentation is not code.

    The indentation of the opening fence is also stripped from each content line. The
    closing fence can have up to three spaces of its own.
    """
    indents: dict[int, int] = {}
    for token in document.tokens:
        if token.type != "fence" or not token.map:
            continue
        start, end = token.map
        block = range(start + 1, end + 1)
        opening = expanded.lines[start][len(expanded.container_prefix(block[0])) :]
        fence = opening.lstrip(" ")
        depths = {expanded.container_prefix(line_num).count(">") for line_num in block}
        # markdown-it continues a nested quote at a marker indented four or more columns,
        # which CommonMark reads as indented code.
        if len(depths) > 1 or not fence.startswith(token.markup):
            continue
        for line_num in block:
            is_delimiter = line_num in expanded.fence_delimiter_lines
            indents[line_num] = 3 if is_delimiter else len(opening) - len(fence)
    return indents


def _marker_gaps(document: Document, expanded: Document) -> list[tuple[int, int]]:
    """Find extra space between the markers of nested quotes, unless a list is between them.

    Returns (line number, column of the `>`) for each.
    """
    results: list[tuple[int, int]] = []
    parents: list[str] = []
    for token in expanded.tokens:
        if token.nesting != 1:
            continue
        parents[token.level :] = [token.type]
        if parents[-2:] != ["blockquote_open"] * 2 or not token.map:
            continue
        depth = parents.count("blockquote_open")
        for line_num in range(token.map[0] + 1, token.map[1] + 1):
            prefix = expanded.container_prefix(line_num)
            markers = [i for i, char in enumerate(prefix) if char == ">"]
            if len(markers) < depth:  # lazy continuation line
                continue
            if markers[depth - 1] - markers[depth - 2] > 2:
                column = _nth_index(document.lines[line_num - 1], ">", depth - 1) + 1
                results.append((line_num, column))
    return results


def _nth_index(text: str, char: str, count: int) -> int:
    """Index of the `count`-th occurrence of `char` in `text`."""
    index = -1
    for _ in range(count):
        index = text.index(char, index + 1)
    return index
