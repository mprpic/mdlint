from dataclasses import dataclass, field
from typing import ClassVar, Literal

from markdown_it import MarkdownIt
from markdown_it.rules_inline import emphasis, image
from markdown_it.rules_inline.state_inline import StateInline
from markdown_it.token import Token

from mdlint.document import Document
from mdlint.rules.base import Rule, RuleConfig
from mdlint.violation import Violation

_EMPHASIS_TYPES = ("em_open", "em_close", "strong_open", "strong_close")


def record_delimiter_offsets(state: StateInline, silent: bool) -> bool:
    """Run markdown-it's emphasis tokenizer, tagging each delimiter with its source offset.

    Parsed em/strong tokens carry no position, and searching the text for their markup
    finds ``*`` and ``_`` in code spans, URLs and escapes too. The tokens a delimiter run
    produces are the ones later turned into em/strong tokens, so the tag survives.
    """
    start = state.pos
    if not emphasis.tokenize(state, silent):
        return False
    length = state.pos - start
    for offset, token in enumerate(state.tokens[len(state.tokens) - length :]):
        token.meta["delimiter_offset"] = start + offset
    return True


def flatten_inline(children: list[Token]) -> list[Token]:
    """List inline children with the tokens of each image's alt text after the image.

    markdown-it nests alt text emphasis in the image token, where markdownlint still checks it.
    """
    flat: list[Token] = []
    for child in children:
        flat.append(child)
        if child.type == "image" and child.children:
            flat.extend(flatten_inline(child.children))
    return flat


def _shift_image_offsets(state: StateInline, silent: bool) -> bool:
    """Run markdown-it's image rule, making the delimiter offsets in its alt text absolute.

    The alt text is parsed on its own, so its delimiters are tagged relative to the label.
    """
    start = state.pos
    if not image(state, silent):
        return False
    if not silent:
        for child in flatten_inline(state.tokens[-1].children or []):
            if "delimiter_offset" in child.meta:
                child.meta["delimiter_offset"] += start + 2
    return True


_OFFSET_PARSER = MarkdownIt()
_OFFSET_PARSER.inline.ruler.at("emphasis", record_delimiter_offsets)
_OFFSET_PARSER.inline.ruler.at("image", _shift_image_offsets)


def emphasis_marker_positions(
    document: Document, token: Token, line_cursors: dict[int, int]
) -> dict[int, tuple[int, int]]:
    """Map the em/strong children of an inline token to the raw (line, column) of their markup.

    Children are indexed as in ``flatten_inline()``, which includes image alt text.

    Shared by MD049 and MD050 so that fixes rewrite the markers themselves. The inline
    content is re-parsed with delimiter offsets recorded, and the offsets are trusted only
    when that parse yields the same em/strong sequence as the document and the raw line
    holds the expected markup at the computed column; anything else is left out.

    Each content line is located in its raw line after the container prefix. Table cells
    share a line, so ``line_cursors`` carries the search start from one cell to the next and
    must be shared across all inline tokens of a document, in order.
    """
    if not token.map:
        return {}

    # (offset of the line in the content, 1-indexed line, 0-indexed column or -1)
    content_lines: list[tuple[int, int, int]] = []
    offset = 0
    for index, content_line in enumerate(token.content.split("\n")):
        line_num = token.map[0] + 1 + index
        raw = document.get_line(line_num) or ""
        start = line_cursors.get(line_num, len(document.container_prefix(line_num)))
        column = raw.find(content_line, start)
        if column >= 0:
            line_cursors[line_num] = column + len(content_line)
        content_lines.append((offset, line_num, column))
        offset += len(content_line) + 1

    wanted = [
        (index, child)
        for index, child in enumerate(flatten_inline(token.children or []))
        if child.type in _EMPHASIS_TYPES
    ]
    if not wanted:
        return {}
    # The references decide whether brackets hold a label, whose markers are not emphasis.
    inline = _OFFSET_PARSER.parseInline(token.content, document._parse_env)[0]
    reparsed = [
        child for child in flatten_inline(inline.children or []) if child.type in _EMPHASIS_TYPES
    ]
    if [(c.type, c.markup) for c in reparsed] != [(c.type, c.markup) for _, c in wanted]:
        return {}

    positions: dict[int, tuple[int, int]] = {}
    for (index, child), parsed in zip(wanted, reparsed, strict=True):
        # A strong pair is tagged on its inner delimiter: the second "*" of an opener.
        marker_offset = parsed.meta["delimiter_offset"]
        if child.type == "strong_open":
            marker_offset -= 1
        line_offset, line_num, column = next(
            entry for entry in reversed(content_lines) if entry[0] <= marker_offset
        )
        if column < 0:
            continue
        column += marker_offset - line_offset
        raw = document.get_line(line_num) or ""
        if raw[column : column + len(child.markup)] == child.markup:
            positions[index] = (line_num, column + 1)
    return positions


def _is_word_char(char: str) -> bool:
    # markdownlint's intraword test is ``\w``, which includes "_": a new "_" next to one
    # merges into a longer delimiter run. isalnum() also covers non-ASCII letters, next to
    # which "_" cannot open or close emphasis either.
    return char.isalnum() or char == "_"


def is_intraword(
    document: Document,
    children: list[Token],
    positions: dict[int, tuple[int, int]],
    open_index: int,
) -> bool:
    """Tell whether an em/strong touches a word character before its opener or after its closer.

    Shared by MD049 and MD050: underscores cannot replace asterisks there without changing
    what renders, so CommonMark restricts intraword emphasis to asterisks. The raw source
    is used when both markers have positions, as it also shows characters that are not in an
    adjacent text token (the markup of an enclosing em/strong, for one).
    """
    open_type = children[open_index].type
    close_type = open_type.replace("_open", "_close")
    close_index = None
    depth = 0
    for index in range(open_index, len(children)):
        if children[index].type == open_type:
            depth += 1
        elif children[index].type == close_type:
            depth -= 1
            if depth == 0:
                close_index = index
                break

    if open_index in positions and close_index in positions:
        open_line, open_column = positions[open_index]
        close_line, close_column = positions[close_index]
        open_raw = document.get_line(open_line) or ""
        close_raw = document.get_line(close_line) or ""
        before = open_raw[open_column - 2] if open_column > 1 else ""
        after_column = close_column - 1 + len(children[close_index].markup)
        after = close_raw[after_column : after_column + 1]
    else:
        prev = children[open_index - 1] if open_index > 0 else None
        before = prev.content[-1:] if prev is not None and prev.type == "text" else ""
        following = (
            children[close_index + 1]
            if close_index is not None and close_index + 1 < len(children)
            else None
        )
        after = following.content[:1] if following is not None and following.type == "text" else ""

    return any(_is_word_char(char) for char in (before, after) if char)


def replace_markers(content: str, positions: list[tuple[int, int]], marker: str) -> str:
    """Overwrite the markup at each 1-indexed (line, column) with a marker of the same length."""
    lines = content.split("\n")
    for line_num, column in positions:
        line = lines[line_num - 1]
        lines[line_num - 1] = line[: column - 1] + marker + line[column - 1 + len(marker) :]
    return "\n".join(lines)


def convertible_markers(
    document: Document, token: Token, pairs: list[tuple[tuple[int, int], ...]], marker: str
) -> list[tuple[int, int]]:
    """List the marker positions of the em/strong pairs that can change to another marker.

    Shared by MD049 and MD050: a marker next to the same character merges into a longer
    delimiter run, which can pair up differently (``**_a_**`` is not ``___a___``). If that
    changes what renders, pairs with such a marker are left alone, which keeps the fix engine
    from discarding the fixes in the rest of the file. So are pairs in brackets, which may hold
    the label of a reference (``[__a__]``) that would no longer match its definition.
    """
    if not pairs or not token.map:
        return []
    start, end = token.map
    # Quote markers inside a wrapped label would keep it from matching its definition.
    content = "\n".join(document._block_source(start, end))

    def convert(positions: list[tuple[int, int]]) -> str:
        return replace_markers(content, [(line - start, col) for line, col in positions], marker)

    lines = convert([position for pair in pairs for position in pair]).split("\n")

    def touches_marker(line_num: int, column: int) -> bool:
        line = lines[line_num - start - 1]
        after = column - 1 + len(marker)
        return marker[0] in (line[column - 2 : column - 1], line[after : after + 1])

    def in_brackets(line_num: int, column: int) -> bool:
        before = lines[line_num - start - 1][: column - 1]
        return before.rfind("[") > before.rfind("]")

    separate = [pair for pair in pairs if not any(touches_marker(*pos) for pos in pair)]
    outside = [pair for pair in pairs if not in_brackets(*pair[0])]
    both = [pair for pair in separate if not in_brackets(*pair[0])]
    env = document._parse_env
    rendering = _OFFSET_PARSER.renderInline(content, env)
    for candidates in filter(None, (pairs, separate, outside, both)):
        positions = [position for pair in candidates for position in pair]
        if _OFFSET_PARSER.renderInline(convert(positions), env) == rendering:
            return positions
    return []


@dataclass
class MD049Config(RuleConfig):
    """Configuration for MD049 rule."""

    EmphasisStyle = Literal["asterisk", "consistent", "underscore"]

    style: EmphasisStyle = field(
        default="consistent",
        metadata={
            "description": "Required emphasis style.",
            "option_descriptions": {
                "consistent": "All emphasis markers must match the first one used",
                "asterisk": "All emphasis markers must be `*`",
                "underscore": "All emphasis markers must be `_`",
            },
        },
    )


class MD049(Rule[MD049Config]):
    """Emphasis style should be consistent."""

    id = "MD049"
    name = "emphasis-style"
    summary = "Emphasis style should be consistent"
    config_class = MD049Config
    preserves_rendering = True

    description = (
        "This rule ensures that emphasis markers (for italic text) throughout "
        "a document follow a consistent style. It validates that emphasis uses "
        "matching symbols (asterisks or underscores) according to the configured "
        "preference."
    )

    rationale = (
        "Consistent formatting makes it easier to understand a document. "
        "Uniform emphasis styling promotes readability."
    )

    example_valid = """\
# Consistent Emphasis Style

This text has *italic* words using asterisks.

Here is *more italic* text that is consistent.

Multiple *words* in *a* sentence are *fine*.
"""

    example_invalid = """\
# Inconsistent Emphasis Style

This text has *italic* with asterisks.

But this uses _italic_ with underscores.
"""

    MARKER_TO_STYLE: ClassVar[dict[str, str]] = {
        "*": "asterisk",
        "_": "underscore",
    }

    def check(self, document: Document, config: MD049Config) -> list[Violation]:
        """Check for emphasis style consistency."""
        violations: list[Violation] = []

        expected_style: str | None = None
        if config.style in ("asterisk", "underscore"):
            expected_style = config.style

        code_block_lines = document.code_block_lines
        line_cursors: dict[int, int] = {}

        for token in document.tokens:
            if token.type != "inline" or not token.children or not token.map:
                continue

            positions = emphasis_marker_positions(document, token, line_cursors)
            children = flatten_inline(token.children)

            for i, child in enumerate(children):
                if child.type != "em_open":
                    continue

                marker = child.markup
                if marker not in self.MARKER_TO_STYLE:
                    continue

                line, column = positions.get(i, (token.map[0] + 1, 1))

                if line in code_block_lines:
                    continue

                current_style = self.MARKER_TO_STYLE[marker]

                if expected_style is None:
                    expected_style = current_style
                elif current_style != expected_style:
                    # Intraword emphasis can only use asterisks per
                    # CommonMark spec, so don't flag it when expecting
                    # underscores.
                    if expected_style == "underscore" and is_intraword(
                        document, children, positions, i
                    ):
                        continue

                    violations.append(
                        Violation(
                            line=line,
                            column=column,
                            rule_id=self.id,
                            rule_name=self.name,
                            message=(
                                f"Emphasis style: expected {expected_style}, found {current_style}"
                            ),
                            context=document.get_line(line),
                        )
                    )

        return violations

    def fix(self, document: Document, config: MD049Config) -> str | None:
        """Fix emphasis style by replacing markers to match expected style."""
        expected_style: str | None = None
        if config.style in ("asterisk", "underscore"):
            expected_style = config.style

        code_block_lines = document.code_block_lines

        # For "consistent" mode, determine style from first emphasis marker
        if expected_style is None:
            for token in document.tokens:
                if token.type != "inline" or not token.children:
                    continue
                for child in flatten_inline(token.children):
                    if child.type == "em_open" and child.markup in self.MARKER_TO_STYLE:
                        expected_style = self.MARKER_TO_STYLE[child.markup]
                        break
                if expected_style:
                    break

        if expected_style is None:
            return None

        target_marker = "*" if expected_style == "asterisk" else "_"

        # Collect (line_1indexed, column_1indexed) positions to replace
        replacements: list[tuple[int, int]] = []
        line_cursors: dict[int, int] = {}

        for token in document.tokens:
            if token.type != "inline" or not token.children or not token.map:
                continue

            positions = emphasis_marker_positions(document, token, line_cursors)
            children = flatten_inline(token.children)
            # Opener position of each open em if it should be fixed, None otherwise
            fix_stack: list[tuple[int, int] | None] = []
            pairs: list[tuple[tuple[int, int], ...]] = []

            for i, child in enumerate(children):
                if child.type == "em_open":
                    marker = child.markup
                    if marker not in self.MARKER_TO_STYLE:
                        continue

                    position = positions.get(i)
                    current_style = self.MARKER_TO_STYLE[marker]
                    should_fix = (
                        position is not None
                        and current_style != expected_style
                        and position[0] not in code_block_lines
                        and not (
                            expected_style == "underscore"
                            and is_intraword(document, children, positions, i)
                        )
                    )
                    fix_stack.append(position if should_fix else None)
                    continue

                if child.type == "em_close":
                    marker = child.markup
                    if marker not in self.MARKER_TO_STYLE:
                        continue

                    open_position = fix_stack.pop() if fix_stack else None
                    close_position = positions.get(i)
                    # Rewrite both markers or neither, so a pair is never left mismatched
                    if open_position is not None and close_position is not None:
                        pairs.append((open_position, close_position))
                    continue

            replacements.extend(convertible_markers(document, token, pairs, target_marker))

        if not replacements:
            return None

        return replace_markers(document.content, replacements, target_marker)
