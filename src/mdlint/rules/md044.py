import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from itertools import accumulate

from markdown_it.helpers import parseLinkDestination

from mdlint.document import Document, InlineElement, InlineText
from mdlint.rules.base import Rule, RuleConfig
from mdlint.rules.md034 import MD034
from mdlint.violation import Violation


@dataclass
class MD044Config(RuleConfig):
    """Configuration for MD044 rule."""

    names: list[str] = field(
        default_factory=list,
        metadata={"description": "List of proper names with correct capitalization."},
    )
    code_blocks: bool = field(
        default=False,
        metadata={
            "description": "Whether to check inside code blocks, inline code, and HTML `<code>` "
            "and `<pre>` elements."
        },
    )
    html_elements: bool = field(
        default=True,
        metadata={"description": "Whether to check the text in HTML blocks."},
    )


class MD044(Rule[MD044Config]):
    """Proper names should have correct capitalization."""

    id = "MD044"
    name = "proper-names"
    summary = "Proper names should have correct capitalization"
    config_class = MD044Config

    description = (
        "This rule checks that proper names (like product or project names) "
        "are capitalized consistently throughout the document. The expected "
        "capitalization is specified in the `names` configuration option. For example:\n\n"
        "```\n"
        'names = ["JavaScript", "Github", "Python"]\n'
        "```\n\n"
        "Code blocks, inline code, and the text in HTML `<code>` and `<pre>` elements are "
        "skipped unless `code_blocks` is enabled. "
        "URLs, email addresses, link destinations, reference labels, HTML tags "
        "with their attributes, HTML comments, template tags (`{{ ... }}` or "
        "`{% ... %}`), icons such as `:simple-github:`, heading anchors such as "
        "`{#use-docker}`, and the targets of wikilinks such as `[[docker]]` are never "
        "checked, so that fixes do not break them. The same goes for names right after a dot "
        "(as in `config.toml` or `www.github.com`), for names next to a slash (as in "
        "`/etc/docker` or `docker/cli`, so names in text such as `Git/GitHub` are not "
        "checked either), and for names that start with punctuation right after a word "
        "(`.NET` in `octokit.net`). To check `ASP.NET` too, add it to `names`."
    )

    rationale = (
        "Inconsistent capitalization of proper names looks unprofessional and "
        "can confuse readers. Using the correct capitalization shows attention "
        "to detail and respect for the named entity."
    )

    example_valid = """\
# Valid Document

This document uses JavaScript correctly.

We also use GitHub and Python with proper capitalization.

- JavaScript is great
- GitHub is useful
- Python is powerful
"""

    example_invalid = """\
# Invalid Document

This document uses javascript incorrectly.

We also use github and python with improper capitalization.

- javascript is great
- github is useful
- python is powerful
"""

    # A tag in an HTML block, read as browsers do: a ">" in a quoted value does not end it. Each
    # part is atomic, so a tag without an end costs no more than one pass over it.
    HTML_TAG_PATTERN = re.compile(
        r"""<[a-zA-Z/!?](?>=\s*"[^"]*"|=\s*'[^']*'|[^>])*+>?""",
    )

    # A <code> or <pre> element in an HTML block. An opening tag without a closing one in the same
    # block is not matched. The search for that ends at the next opening tag, which keeps it fast.
    HTML_CODE_PATTERN = re.compile(
        r"<(code|pre)[\s>](?:(?!</?\1[\s>]).)*+</\1\s*>", re.IGNORECASE | re.DOTALL
    )

    # Hugo shortcodes, Liquid and Jinja tags, and variables such as {{ site.github }}. No tag runs
    # over a blank line or the start of another one of its kind, which also keeps the search fast
    # when many are not closed. Link destinations are matched too: with a space in a tag they are
    # no link to the parser, and it finds none in code.
    TEMPLATE_TAG = r"\{\{(?:(?!\{\{|\}\}|\n\n).)*+\}\}|\{%(?:(?!\{%|%\}|\n\n).)*+%\}"
    TEMPLATE_TAG_PATTERN = re.compile(rf"\]\((?:{TEMPLATE_TAG}|[^\s)])*+|{TEMPLATE_TAG}", re.DOTALL)

    # GitHub's link for a URL runs on even after an unbalanced ")"
    URL_REST_PATTERN = re.compile(r"[^\s<>\"`|]*")

    # Icons and emoji such as :fontawesome-brands-github:, but not "Python:github:"
    ICON_PATTERN = re.compile(r"(?<![\w:]):[\w-]+:(?![\w:])")

    # The anchor of a heading, such as {#use-docker .note} or {: #use-docker }. Other text
    # rarely ends like that, so this does not look for the heading.
    ANCHOR_PATTERN = re.compile(r"\{:?[ \t]*#[^{}\n]*\}(?=[ \t#]*$)", re.MULTILINE)

    # The target of [[target]], ![[target]] or [[target|text]], but not the text of a link such as
    # [[1]](url), nor a test in a shell script such as [[ $os == linux ]]
    WIKILINK_TARGET_PATTERN = re.compile(r"\[\[[^\s\[\]|][^\[\]|\n]*+(?=\||\]\](?!\())")

    def _find_name_mismatches(
        self, document: Document, config: MD044Config
    ) -> Iterator[tuple[int, int, str, str]]:
        """Yield name capitalization mismatches.

        Yields tuples of (line_num, column, expected_name, found_name) where
        column is 1-indexed.
        """
        if not config.names:
            return

        # Sort names by length (longest first) to match longer names before shorter ones
        names = sorted(config.names, key=lambda x: (-len(x), x))
        names_set = set(config.names)

        # Pre-compile regex patterns for each name in the document. Searching for the folded name
        # is much faster than running its pattern, and most names are not in most documents.
        folded_content = self._fold_case(document.content)
        name_patterns: list[tuple[str, str, re.Pattern[str]]] = []
        for name in names:
            folded_name = self._fold_case(name)
            if folded_name not in folded_content:
                continue
            escaped_name = re.escape(name)
            # Not right after a dot, where the name is a file extension or part of a domain. A name
            # that starts with punctuation is not one right after a word, as in "octokit.net". Only
            # ASCII counts there, because Chinese and Japanese text has no spaces around names.
            start = r"(?<!\.)\b_*" if re.match(r"^\w", name) else r"(?<![a-zA-Z0-9_])_*"
            end = r"_*\b" if re.match(r".*\w$", name) else ""
            # Groups 1 and 3 hold a slash directly before or after the name
            pattern = f"(?:(?<=(/))|){start}({escaped_name}){end}(?=(/?))"
            name_patterns.append((name, folded_name, re.compile(pattern, re.IGNORECASE)))

        if not name_patterns:
            return

        # The blocks to search, as 0-indexed lines [start, end). Front matter, fence markers (with
        # the info string) and reference definitions are in none of them.
        blocks: set[tuple[int, int]] = set()
        for token in document.tokens:
            if not token.map:
                continue
            start_line, end_line = token.map
            if token.type == "inline" or (token.type == "html_block" and config.html_elements):
                blocks.add((start_line, end_line))  # the cells of a table row share their lines
            elif token.type == "code_block" and config.code_blocks:
                blocks.add((start_line, end_line))
            elif token.type in ("fence", "code_shortcode") and config.code_blocks:
                blocks.add((start_line + 1, end_line - 1))

        # The names on each line that has any, and the blocks with such a line
        line_patterns: dict[int, list[tuple[str, re.Pattern[str]]]] = {}
        named_blocks: set[tuple[int, int]] = set()
        for start_line, end_line in sorted(blocks):
            for index in range(start_line, end_line):
                folded_line = self._fold_case(document.lines[index])
                found = [
                    (name, regex) for name, folded, regex in name_patterns if folded in folded_line
                ]
                if found:
                    line_patterns[index + 1] = found
                    named_blocks.add((start_line, end_line))

        if not line_patterns:
            return

        line_starts = list(accumulate((len(line) + 1 for line in document.lines), initial=0))
        hidden = self._hidden_characters(document, config, named_blocks, line_starts)

        # Scan each line for name violations
        for line_num, patterns in line_patterns.items():
            line = document.lines[line_num - 1]
            line_hidden = hidden[line_starts[line_num - 1] : line_starts[line_num]]
            for start, end in MD034.find_urls(line):
                # The text after a URL in a tag or destination is not part of it
                if line_hidden[start]:
                    continue
                if "://" in line[start:end]:
                    next_hidden = line_hidden.find(1, end)
                    rest_end = len(line) if next_hidden < 0 else next_hidden
                    if rest := self.URL_REST_PATTERN.match(line, end, rest_end):
                        end = rest.end()
                line_hidden[start:end] = b"\1" * (end - start)
            line_matched: list[tuple[int, int]] = []

            for name, name_re in patterns:
                for match in name_re.finditer(line):
                    matched_name = match.group(2)
                    column = match.start(2) + 1

                    # Next to a slash, the name is part of a path. Names in it are left alone too,
                    # such as "node" in "node.js/lib".
                    if match.group(1) or match.group(3) or matched_name in names_set:
                        line_matched.append((column, column + len(matched_name)))
                        continue

                    if self._overlaps_ranges(column, column + len(matched_name), line_matched):
                        continue

                    if any(line_hidden[match.start(2) : match.end(2)]):
                        continue

                    yield line_num, column, name, matched_name
                    line_matched.append((column, column + len(matched_name)))

    def _hidden_characters(
        self,
        document: Document,
        config: MD044Config,
        blocks: set[tuple[int, int]],
        line_starts: list[int],
    ) -> bytearray:
        """Mark each character in the blocks that is not text, with a 1.

        Readers do not see tags, comments and link targets, and other software reads them, so
        a different spelling can break a link, an anchor or the build of a site.
        """
        hidden = bytearray(line_starts[-1])

        def hide(start: int, end: int) -> None:
            hidden[start:end] = b"\1" * (end - start)

        for text in document.inline_texts:
            if tuple(text.token.map or ()) not in blocks:
                continue
            parts = [
                self._hidden_part(text, element)
                for element in text.elements
                if element.token.type != "code_inline" or not config.code_blocks
            ]
            if not config.code_blocks:
                parts.extend(text.html_element_ranges("code", "pre"))
            for part in parts:
                (first, start), (last, end) = map(text.position, part)
                hide(line_starts[first - 1] + start, line_starts[last - 1] + end)

        for line_num, source in document.html_block_sources():
            matches = list(self.HTML_TAG_PATTERN.finditer(source))
            if not config.code_blocks:
                matches.extend(self.HTML_CODE_PATTERN.finditer(source))
            for match in matches:
                hide(*(line_starts[line_num - 1] + offset for offset in match.span()))

        for line_num, columns in document.html_comment_positions.items():
            for column in columns:
                hidden[line_starts[line_num - 1] + column - 1] = 1

        for pattern in (
            self.TEMPLATE_TAG_PATTERN,
            self.ICON_PATTERN,
            self.ANCHOR_PATTERN,
            self.WIKILINK_TARGET_PATTERN,
        ):
            for match in pattern.finditer(document.content):
                hide(*match.span())
        return hidden

    @staticmethod
    def _hidden_part(text: InlineText, element: InlineElement) -> tuple[int, int]:
        """Return the offsets of the part of an element that is not text.

        For a link or image, that is its destination or reference label, but not its title.
        """
        if element.text_end is None:
            return element.start, element.end
        if "label" in element.token.meta:
            return element.text_end, element.end
        start = element.text_end + len("](")
        while text.content[start].isspace():
            start += 1
        return start, parseLinkDestination(text.content, start, element.end).pos

    def check(self, document: Document, config: MD044Config) -> list[Violation]:
        """Check for proper-names violations."""
        return [
            Violation(
                line=line_num,
                column=column,
                rule_id=self.id,
                rule_name=self.name,
                message=f"Expected '{expected}' but found '{found}'",
                context=document.get_line(line_num),
            )
            for line_num, column, expected, found in self._find_name_mismatches(document, config)
        ]

    def fix(self, document: Document, config: MD044Config) -> str | None:
        """Fix proper-name capitalization violations."""
        matches_by_line: dict[int, list[tuple[int, str, str]]] = {}
        for line_num, column, expected, found in self._find_name_mismatches(document, config):
            matches_by_line.setdefault(line_num, []).append((column, expected, found))

        if not matches_by_line:
            return None

        lines = document.content.split("\n")
        for line_num, replacements in matches_by_line.items():
            line = lines[line_num - 1]
            # Process right-to-left to preserve column positions
            for col, expected, found in sorted(replacements, key=lambda r: r[0], reverse=True):
                idx = col - 1  # 0-indexed
                if line[idx : idx + len(found)] == found:
                    line = line[:idx] + expected + line[idx + len(found) :]
            lines[line_num - 1] = line

        return "\n".join(lines)

    @staticmethod
    def _fold_case(text: str) -> str:
        """Fold text so that whatever re.IGNORECASE treats as equal becomes the same.

        A name can then only match where its folded form is in the folded text. str.casefold()
        does this for everything but the dotted and dotless i. str.lower() misses more, such as
        the long s and the final sigma.
        """
        return text.replace("\u0130", "i").replace("\u0131", "i").casefold()
