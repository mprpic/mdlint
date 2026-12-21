import re
import string
from collections.abc import Iterator
from dataclasses import dataclass

from mdlint.document import Document, normalize_reference_label
from mdlint.rules.base import Rule, RuleConfig
from mdlint.violation import Violation


@dataclass
class MD039Config(RuleConfig):
    """Configuration for MD039 rule."""


class MD039(Rule[MD039Config]):
    """Spaces inside link text."""

    id = "MD039"
    name = "no-space-in-links"
    summary = "Spaces inside link text"
    config_class = MD039Config

    description = (
        "This rule is triggered when a link contains spaces or tabs at the "
        "beginning or end of the link text. The link text is the portion inside the "
        "square brackets."
    )

    rationale = (
        "Consistent formatting makes it easier to understand a document. "
        "Spaces at the beginning or end of link text are usually accidental "
        "and can look awkward when rendered."
    )

    example_valid = """\
# Valid Links

This is a [properly formatted link](https://www.example.com/).

Here is [another link](https://example.org/page) in a sentence.

Links with inline code [`TextArea` documentation](https://example.com/) are fine.

Reference links [like this][ref] are also fine.

[ref]: https://example.com/reference
"""

    example_invalid = """\
# Links with Spaces

This is a [ link with leading space](https://www.example.com/).

Here is [link with trailing space ](https://example.org/page) in a sentence.

And [ spaces on both sides ](https://example.net/) is also wrong.
"""

    def _find_spaced_links(self, document: Document) -> Iterator[tuple[int, int, str, bool, bool]]:
        """Find links with leading/trailing spaces in link text.

        Yields tuples of (line_num, column, source_text, has_leading, has_trailing)
        for each link with spacing issues, where source_text is the link text as
        written in the source, backslash escapes included.
        """
        for token in document.tokens:
            if token.type != "inline" or not token.children or not token.map:
                continue

            source_lines: list[tuple[int, str]] = []
            for ln in range(token.map[0] + 1, token.map[1] + 1):
                source_lines.append((ln, document.get_line(ln) or ""))
            source = "\n".join(line for _, line in source_lines)
            search_offset = 0

            children = token.children
            i = 0
            while i < len(children):
                if children[i].type == "link_open":
                    i += 1
                    raw_parts: list[str] = []

                    while i < len(children) and children[i].type != "link_close":
                        child = children[i]
                        if child.type == "text":
                            raw_parts.append(child.content)
                        elif child.type in (
                            "em_open",
                            "em_close",
                            "strong_open",
                            "strong_close",
                        ):
                            raw_parts.append(child.markup)
                        elif child.type == "code_inline":
                            raw_parts.append(child.markup + child.content + child.markup)
                        elif child.type == "softbreak":
                            raw_parts.append("\n")
                        elif child.type == "html_inline":
                            raw_parts.append(child.content)
                        elif child.type == "image":
                            alt = child.content or ""
                            src = child.attrGet("src") or ""
                            title = child.attrGet("title")
                            if title:
                                raw_parts.append(f'![{alt}]({src} "{title}")')
                            else:
                                raw_parts.append(f"![{alt}]({src})")
                        i += 1

                    raw_text = "".join(raw_parts)
                    target = self._source_pattern(raw_text)
                    match = target.search(source, search_offset)
                    while match and not self._is_link_at(document, source, match, source_lines):
                        match = target.search(source, match.start() + 1)

                    if not match:
                        i += 1
                        continue

                    idx = match.start()
                    line_num, column = self._source_idx_to_position(idx, source_lines)
                    search_offset = match.end()

                    if raw_text:
                        has_leading = raw_text != raw_text.lstrip(" \t")
                        has_trailing = raw_text != raw_text.rstrip(" \t")

                        if has_leading or has_trailing:
                            yield line_num, column, match[1], has_leading, has_trailing

                i += 1

    def check(self, document: Document, config: MD039Config) -> list[Violation]:
        """Check for spaces inside link text."""
        violations: list[Violation] = []

        for line_num, column, _, has_leading, has_trailing in self._find_spaced_links(document):
            context = document.get_line(line_num)

            if has_leading:
                violations.append(
                    Violation(
                        line=line_num,
                        column=column,
                        rule_id=self.id,
                        rule_name=self.name,
                        message="Link text has leading space(s)",
                        context=context,
                    )
                )

            if has_trailing:
                violations.append(
                    Violation(
                        line=line_num,
                        column=column,
                        rule_id=self.id,
                        rule_name=self.name,
                        message="Link text has trailing space(s)",
                        context=context,
                    )
                )

        return violations

    def fix(self, document: Document, config: MD039Config) -> str | None:
        """Fix spaces inside link text by stripping leading/trailing spaces."""
        content = document.content
        line_starts = [0]
        for line in content.split("\n"):
            line_starts.append(line_starts[-1] + len(line) + 1)

        edits: list[tuple[int, str, str]] = []
        for line_num, column, source_text, _, _ in self._find_spaced_links(document):
            start = line_starts[line_num - 1] + column - 1
            edits.append((start, "[" + source_text + "]", "[" + source_text.strip() + "]"))

        changed = False
        for start, old, new in sorted(edits, reverse=True):
            # Line endings other than "\n" shift multi-line text, so confirm before editing.
            if content[start : start + len(old)] != old:
                continue
            content = content[:start] + new + content[start + len(old) :]
            changed = True

        return content if changed else None

    @staticmethod
    def _source_pattern(raw_text: str) -> re.Pattern[str]:
        """Pattern matching ``[raw_text]`` as it may be written in the source.

        The parser resolves backslash escapes in link text, so ``\\*foo\\*`` arrives as
        ``*foo*``; any ASCII punctuation character may therefore have been escaped.
        """
        parts = [
            "\\\\?" + re.escape(char) if char in string.punctuation else re.escape(char)
            for char in raw_text
        ]
        return re.compile(r"\[(" + "".join(parts) + r")\]")

    @staticmethod
    def _is_link_at(
        document: Document,
        source: str,
        match: re.Match[str],
        source_lines: list[tuple[int, str]],
    ) -> bool:
        """Whether the bracketed text ``match`` found is the link itself.

        The same bracketed text can appear earlier as plain text, in a code span, escaped or
        as an image, and editing that occurrence instead would leave the link unfixed.
        """
        idx = match.start()
        if idx > 0 and source[idx - 1] == "!":
            return False
        backslashes = idx - len(source[:idx].rstrip("\\"))
        if backslashes % 2:
            return False
        line_num, column = MD039._source_idx_to_position(idx, source_lines)
        if column in document.code_span_positions.get(line_num, set()):
            return False
        following = source[match.end() : match.end() + 1]
        if following in ("(", "["):
            return True
        # Shortcut reference link: only a link when its label is defined.
        return normalize_reference_label(match[1]) in document.reference_definitions

    @staticmethod
    def _source_idx_to_position(idx: int, source_lines: list[tuple[int, str]]) -> tuple[int, int]:
        """Convert a 0-indexed position in concatenated source to (line_num, column).

        Args:
            idx: 0-indexed position in the concatenated source string.
            source_lines: List of (1-indexed line number, line content) tuples.

        Returns:
            Tuple of (1-indexed line number, 1-indexed column).
        """
        current = 0
        for line_num, line in source_lines:
            line_end = current + len(line)
            if idx < line_end:
                return line_num, idx - current + 1
            current = line_end + 1  # +1 for the \n separator
        return source_lines[-1][0], 1
