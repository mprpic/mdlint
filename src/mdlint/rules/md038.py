import re
from dataclasses import dataclass

from mdlint.document import Document
from mdlint.rules.base import Rule, RuleConfig
from mdlint.violation import Violation

# Tab and every Unicode space separator, but no line endings.
_SPACES = (
    " \t\u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a"
    "\u202f\u205f\u3000"
)

# Code that starts and ends with a space or line break, one of which the parser strips from
# each side. All spaces after the first line break count as its padding: without them, the text
# behind them could start a heading or list. The possessive "*+" avoids slow backtracking.
_PADDED_CODE = re.compile(rf"( |\n[{_SPACES}]*+)(.*?)( |\n[ \t]*)", re.DOTALL)


@dataclass
class MD038Config(RuleConfig):
    """Configuration for MD038 rule."""


class MD038(Rule[MD038Config]):
    """Spaces inside code span elements."""

    id = "MD038"
    name = "no-space-in-code"
    summary = "Spaces inside code span elements"
    config_class = MD038Config

    description = (
        "This rule is triggered when inline code spans have unnecessary spaces "
        "adjacent to the backticks. For example: `` `  some code  ` `` "
        "instead of `` `some code` ``. Per the CommonMark specification, symmetric "
        "single-space padding (e.g., `` ` code ` ``) is valid because the parser "
        "strips one space from each side, so it is not flagged by this rule. Neither is "
        "a single space that separates a backtick in the code from the delimiter. "
        "Tabs and Unicode spaces such as the non-breaking space count as spaces too."
    )

    rationale = (
        "Spaces inside code spans are usually unintentional and can lead to "
        "inconsistent formatting. The extra whitespace adds no value and may "
        "cause confusion about where the code actually starts or ends."
    )

    example_valid = """\
# Valid Code Spans

This document has `properly formatted` code spans.

Multiple code spans: `one` and `two` and `three`.

Code span with backticks inside: `` `backticks` ``.

Symmetric space padding: ` code ` is valid per CommonMark.
"""

    example_invalid = """\
# Invalid Code Spans

This has ` leading space` in code.

This has `trailing space ` in code.

This has `  spaces on both sides  ` in code.
"""

    def check(self, document: Document, config: MD038Config) -> list[Violation]:
        """Check for spaces inside code span elements."""
        violations: list[Violation] = []

        for index, token in enumerate(document.tokens):
            if token.type != "inline" or not token.children or not token.map:
                continue

            start_line_1 = token.map[0] + 1
            end_line_1 = token.map[1]
            raw_lines = [document.get_line(ln) or "" for ln in range(start_line_1, end_line_1 + 1)]
            prefixes, source_lines = _strip_container_prefixes(document, raw_lines, start_line_1)
            source = "\n".join(source_lines)

            search_pos, search_end = document.table_cell_offsets.get(index, (0, len(source)))
            for child in token.children:
                if child.type != "code_inline":
                    continue

                markup = child.markup
                mlen = len(markup)

                open_idx = _find_backtick_string(source, markup, search_pos, search_end)
                if open_idx is None:
                    continue

                content_start = open_idx + mlen
                close_idx = _find_backtick_string(source, markup, content_start, search_end)
                if close_idx is None:
                    continue

                raw_content = source[content_start:close_idx]
                search_pos = close_idx + mlen

                # Skip if content is only whitespace (valid per CommonMark spec)
                if not raw_content.strip():
                    continue

                padding, effective, _ = _split_padding(raw_content)
                padding_offset = len(padding)
                has_leading, has_trailing = _extra_spaces(effective, bool(padding))

                if has_leading:
                    char_offset = content_start + padding_offset
                    line_num, column = _offset_to_position(source_lines, char_offset, start_line_1)
                    column += len(prefixes[line_num - start_line_1])
                    violations.append(
                        Violation(
                            line=line_num,
                            column=column,
                            rule_id=self.id,
                            rule_name=self.name,
                            message="Code span has leading space(s)",
                            context=document.get_line(line_num),
                        )
                    )

                if has_trailing:
                    trailing_spaces = len(effective) - len(effective.rstrip())
                    char_offset = content_start + padding_offset + len(effective) - trailing_spaces
                    line_num, column = _offset_to_position(source_lines, char_offset, start_line_1)
                    column += len(prefixes[line_num - start_line_1])
                    violations.append(
                        Violation(
                            line=line_num,
                            column=column,
                            rule_id=self.id,
                            rule_name=self.name,
                            message="Code span has trailing space(s)",
                            context=document.get_line(line_num),
                        )
                    )

        return violations

    def fix(self, document: Document, config: MD038Config) -> str | None:
        """Fix spaces inside code span elements by stripping unnecessary whitespace."""
        lines = document.content.split("\n")
        changed = False
        # Fixing a table cell moves the cells after it in the same row.
        row_shifts: dict[int, int] = {}

        for index, token in enumerate(document.tokens):
            if token.type != "inline" or not token.children or not token.map:
                continue

            start_line_0 = token.map[0]
            end_line_0 = token.map[1] - 1
            prefixes, source_lines = _strip_container_prefixes(
                document, lines[start_line_0 : end_line_0 + 1], start_line_0 + 1
            )
            source = "\n".join(source_lines)

            new_source = source
            offset_adj = 0

            row_shift = row_shifts.get(start_line_0, 0)
            search_pos, search_end = document.table_cell_offsets.get(index, (0, len(source)))
            search_pos += row_shift
            search_end += row_shift
            for child in token.children:
                if child.type != "code_inline":
                    continue

                markup = child.markup
                mlen = len(markup)

                open_idx = _find_backtick_string(source, markup, search_pos, search_end)
                if open_idx is None:
                    continue

                content_start = open_idx + mlen
                close_idx = _find_backtick_string(source, markup, content_start, search_end)
                if close_idx is None:
                    continue

                raw_content = source[content_start:close_idx]
                search_pos = close_idx + mlen

                if not raw_content.strip():
                    continue

                lead, effective, trail = _split_padding(raw_content)
                had_padding = bool(lead)
                has_leading, has_trailing = _extra_spaces(effective, had_padding)

                if not has_leading and not has_trailing:
                    continue

                # Line endings stay so that each line keeps its container prefix.
                stripped = effective.strip(_SPACES)
                if not had_padding:
                    # A backtick touching the delimiter would become part of it.
                    lead = " " if stripped.startswith("`") else ""
                    trail = " " if stripped.endswith("`") else ""
                new_span = f"{markup}{lead}{stripped}{trail}{markup}"

                if mlen >= 3 and stripped.endswith("\n"):
                    continue  # at the start of a line, the delimiter would open a code block

                old_span_len = close_idx + mlen - open_idx
                adj_start = open_idx + offset_adj
                adj_end = adj_start + old_span_len
                new_source = new_source[:adj_start] + new_span + new_source[adj_end:]
                offset_adj += len(new_span) - old_span_len
                changed = True

            row_shifts[start_line_0] = row_shift + offset_adj

            if new_source != source:
                new_lines = [
                    prefix + line
                    for prefix, line in zip(prefixes, new_source.split("\n"), strict=True)
                ]
                lines[start_line_0 : end_line_0 + 1] = new_lines

        if not changed:
            return None
        return "\n".join(lines)


def _split_padding(content: str) -> tuple[str, str, str]:
    """Split a code span's source into its leading padding, its code and its trailing padding.

    Per CommonMark spec §6.1, line breaks count as spaces, and one space is stripped from each
    side if the content both begins and ends with one. Otherwise there is no padding.
    """
    if match := _PADDED_CODE.fullmatch(content):
        return match[1], match[2], match[3]
    return "", content, ""


def _extra_spaces(content: str, padded: bool) -> tuple[bool, bool]:
    """Return whether content has unnecessary leading and trailing spaces.

    Without padding on both sides, a single space next to a backtick is what separates it
    from the delimiter, so that space is necessary.
    """
    leading = content[0] in _SPACES and (padded or not content.startswith(" `"))
    trailing = content[-1] in _SPACES and (padded or not content.endswith("` "))
    return leading, trailing


def _strip_container_prefixes(
    document: Document, raw_lines: list[str], start_line_1: int
) -> tuple[list[str], list[str]]:
    """Split each line of an inline block into its container prefix and its content.

    A code span that wraps inside a blockquote or list item would otherwise count the
    ``> `` marker or indentation of its continuation line as span content.
    """
    prefixes: list[str] = []
    contents: list[str] = []
    for offset, line in enumerate(raw_lines):
        prefix = document.container_prefix(start_line_1 + offset)
        prefixes.append(prefix)
        contents.append(line[len(prefix) :])
    return prefixes, contents


def _find_backtick_string(source: str, markup: str, start: int, end: int) -> int | None:
    """Find the next backtick string in source[start:end] that is not part of a longer run.

    Per CommonMark spec, a backtick string is a string of one or more backtick
    characters that is neither preceded nor followed by a backtick character.
    """
    mlen = len(markup)
    pos = start
    while pos <= end - mlen:
        idx = source.find(markup, pos, end)
        if idx < 0:
            return None
        # Must not be preceded by a backtick
        if idx > 0 and source[idx - 1] == "`":
            pos = idx + 1
            continue
        # Must not be followed by a backtick
        after = idx + mlen
        if after < len(source) and source[after] == "`":
            pos = idx + 1
            continue
        return idx
    return None


def _offset_to_position(source_lines: list[str], offset: int, start_line_1: int) -> tuple[int, int]:
    """Convert a character offset in joined source to (line_number, column)."""
    current_offset = 0
    for i, line in enumerate(source_lines):
        line_end = current_offset + len(line)
        if offset <= line_end:
            column = offset - current_offset + 1
            return start_line_1 + i, column
        current_offset = line_end + 1  # +1 for newline
    return start_line_1 + len(source_lines) - 1, 1
