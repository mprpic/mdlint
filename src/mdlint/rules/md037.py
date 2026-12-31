import re
from dataclasses import dataclass

from markdown_it.common.utils import normalizeReference
from markdown_it.token import Token

from mdlint.document import Document, Parser
from mdlint.rules.base import Rule, RuleConfig
from mdlint.rules.md049 import record_delimiter_offsets
from mdlint.violation import Violation

# Without fragments_join, each marker that is not part of emphasis stays its own text token.
_PARSER = Parser().disable("fragments_join")
_PARSER.inline.ruler.at("emphasis", record_delimiter_offsets)


@dataclass
class MD037Config(RuleConfig):
    """Configuration for MD037 rule."""


class MD037(Rule[MD037Config]):
    """Spaces inside emphasis markers."""

    id = "MD037"
    name = "no-space-in-emphasis"
    summary = "Spaces inside emphasis markers"
    config_class = MD037Config

    description = (
        "This rule is triggered when emphasis markers (bold, italic) are used, "
        "but they have spaces between the markers and the text. For example, "
        "`** bold **` instead of `**bold**`. Escaped markers such as `\\*` and "
        "`\\_` are literal text and are not flagged. This rule is not auto-fixable: "
        "spaced asterisks are often literal, as in `2 * 3 * 4`, and removing the "
        "spaces would turn them into emphasis the author never intended."
    )

    rationale = (
        "Emphasis is only parsed as such when the asterisks or underscores are "
        "not surrounded by spaces. Extra spaces inside emphasis markers prevent "
        "the text from being properly rendered as bold or italic, and likely "
        "indicate the author intended to use emphasis formatting."
    )

    example_valid = """\
# Proper Emphasis

This text has **bold** and *italic* formatting.

You can also use __bold__ and _italic_ with underscores.

Multiple **bold words** in a sentence are *perfectly fine*.

Even ***bold and italic*** together works properly.
"""

    example_invalid = """\
# Improper Emphasis

This text has ** bold ** with spaces inside.

Here is * italic * with spaces too.

Underscores also fail: __ bold __ and _ italic _.
"""

    # A marker next to a line break has no space on that side.
    _LEADING_SPACE = re.compile(r"[^\S\n]+\S")
    _TRAILING_SPACE = re.compile(r"\S[^\S\n]+\Z")
    # What either of these needs in the source, where a marker can also be next to one that is
    # not literal. A closer cannot be followed by a letter or digit.
    _SPACED_MARKER = re.compile(r"[*_][^\S\n]+\S|\S[^\S\n]+[*_](?![^\W_])")
    # A bullet indented too far to start a list continues the paragraph above it.
    _BULLET = re.compile(r"(\n[ \t]*)\*(?=[ \t])")

    def check(self, document: Document, config: MD037Config) -> list[Violation]:
        """Check for spaces inside emphasis markers."""
        violations: list[Violation] = []
        references = {
            normalizeReference(label): {"href": destination, "title": ""}
            for label, destination in document.reference_definitions.items()
        }

        # Only markers left as text can be spaced ones, so most blocks need no second parse
        lines_with_markers = {
            token.map[0] + 1
            for token in document.tokens
            if token.map
            and any(
                child.type == "text" and ("*" in child.content or "_" in child.content)
                for child in token.children or []
            )
        }

        for first_line, source in document.inline_sources():
            if first_line not in lines_with_markers or not self._SPACED_MARKER.search(source):
                continue
            found: list[tuple[int, str]] = []
            text, groups = self._literal_markers(source, references)
            openers: dict[tuple[int, str], re.Match[str]] = {}
            for run in re.finditer(r"\*+|_+", text):
                marker = run[0]
                after_word = re.match(r"\w", text[run.start() - 1 : run.start()])
                before_word = re.match(r"\w", text[run.end() : run.end() + 1])
                if len(marker) > 3 or (after_word and before_word):
                    continue
                key = (groups[run.start()], marker)
                opener = openers.pop(key, None)
                if opener is None:
                    if not after_word:
                        openers[key] = run
                    continue
                if before_word:
                    continue
                if self._LEADING_SPACE.match(text, opener.end()):
                    message = f"Spaces after opening emphasis marker: {marker}"
                    found.append((opener.start(), message))
                if self._TRAILING_SPACE.search(text, opener.start(), run.start()):
                    message = f"Spaces before closing emphasis marker: {marker}"
                    found.append((run.start(), message))

            for offset, message in found:
                line_num = first_line + source.count("\n", 0, offset)
                violations.append(
                    Violation(
                        line=line_num,
                        column=offset - source.rfind("\n", 0, offset),
                        rule_id=self.id,
                        rule_name=self.name,
                        message=message,
                        context=document.get_line(line_num),
                    )
                )

        return violations

    def _literal_markers(
        self, source: str, references: dict[str, dict[str, str]]
    ) -> tuple[str, dict[int, int]]:
        """Blank out the markers that are escaped, in code or URLs, or already emphasis.

        Also map the offset of each marker left to a number for the link text or emphasis
        it is in: a marker can only pair with another one there.
        """
        tokens: list[Token] = []
        _PARSER.inline.parse(source, _PARSER, {"references": references}, tokens)

        groups: dict[int, int] = {}
        enclosing = [-1]
        for index, token in enumerate(tokens):
            if token.nesting == 1:
                enclosing.append(index)
            elif token.nesting == -1:
                enclosing.pop()
            elif token.content and "delimiter_offset" in token.meta:
                groups[token.meta["delimiter_offset"]] = enclosing[-1]

        text = self._BULLET.sub("\\1\0", source)
        text = "".join(
            "\0" if char in "*_" and offset not in groups else char
            for offset, char in enumerate(text)
        )
        return text, groups
