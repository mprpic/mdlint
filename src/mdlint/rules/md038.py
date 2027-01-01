import re
from collections.abc import Iterator
from dataclasses import dataclass

from mdlint.document import Document, InlineElement, InlineText, is_word_char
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

        for text, element, raw_content in _code_spans(document):
            start = element.start + len(element.token.markup)
            padding, effective, _ = _split_padding(raw_content)
            has_leading, has_trailing = _extra_spaces(effective, bool(padding))
            effective_start = start + len(padding)
            for found, offset, side in (
                (has_leading, effective_start, "leading"),
                (has_trailing, effective_start + len(effective.rstrip()), "trailing"),
            ):
                if not found:
                    continue
                line_num, column = text.position(offset)
                violations.append(
                    Violation(
                        line=line_num,
                        column=column + 1,
                        rule_id=self.id,
                        rule_name=self.name,
                        message=f"Code span has {side} space(s)",
                        context=document.get_line(line_num),
                    )
                )

        return violations

    def fix(self, document: Document, config: MD038Config) -> str | None:
        """Strip unnecessary whitespace from code spans, or move it out if a word is next to it."""
        # Per line: (start, end, replacement) of the whitespace to replace, as columns
        edits: dict[int, list[tuple[int, int, str]]] = {}

        for text, element, raw_content in _code_spans(document):
            start = element.start + len(element.token.markup)
            padding, effective, _ = _split_padding(raw_content)
            has_leading, has_trailing = _extra_spaces(effective, bool(padding))
            if not has_leading and not has_trailing:
                continue

            # Line endings stay so that each line keeps its container prefix.
            stripped = effective.strip(_SPACES)
            if text.content[start - 3 : start] == "```" and stripped.endswith("\n"):
                continue  # at the start of a line, the delimiter would open a code block

            # A backtick touching the delimiter would become part of it.
            lead = " " if not padding and stripped.startswith("`") else ""
            trail = " " if not padding and stripped.endswith("`") else ""
            code_start = start + len(padding) + len(effective) - len(effective.lstrip(_SPACES))
            code_end = code_start + len(stripped)
            word_before = is_word_char(text.content[element.start - 1 : element.start])
            word_after = is_word_char(text.content[element.end : element.end + 1])
            for first, last, replacement in (
                (element.start, element.start, " " if has_leading and word_before else ""),
                (start + len(padding), code_start, lead),
                (code_end, start + len(padding) + len(effective), trail),
                (element.end, element.end, " " if has_trailing and word_after else ""),
            ):
                line_num, column = text.position(first)
                edits.setdefault(line_num, []).append((column, text.position(last)[1], replacement))

        if not edits:
            return None
        lines = document.content.split("\n")
        for line_num, replacements in edits.items():
            line = lines[line_num - 1]
            for first, last, replacement in sorted(replacements, reverse=True):
                line = line[:first] + replacement + line[last:]
            lines[line_num - 1] = line
        return "\n".join(lines)


def _code_spans(document: Document) -> Iterator[tuple[InlineText, InlineElement, str]]:
    """Yield the text, the element and the source of the code in each code span.

    Code of only whitespace is left out: CommonMark keeps its spaces.
    """
    for text in document.inline_texts:
        for element in text.elements:
            if element.token.type != "code_inline":
                continue
            delimiter = len(element.token.markup)
            raw_content = text.content[element.start + delimiter : element.end - delimiter]
            if raw_content.strip():
                yield text, element, raw_content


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
