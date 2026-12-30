import bisect
import re
from collections.abc import Iterator
from dataclasses import dataclass

from markdown_it.rules_inline.autolink import AUTOLINK_RE, EMAIL_RE

from mdlint.document import Document, InlineText
from mdlint.rules.base import Rule, RuleConfig
from mdlint.violation import Violation


@dataclass
class MD034Config(RuleConfig):
    """Configuration for MD034 rule."""


class MD034(Rule[MD034Config]):
    """Bare URL used."""

    id = "MD034"
    name = "no-bare-urls"
    summary = "Bare URL used"
    config_class = MD034Config

    description = (
        "This rule is triggered when a URL or email address appears in the "
        "document without being enclosed in angle brackets, link syntax, or "
        "code spans. URLs using `http`, `https`, and `ftp` protocols are checked, "
        "as are email addresses with or without a `mailto:` scheme.\n\n"
        "Text that is not rendered as Markdown (front matter, HTML blocks, HTML "
        "tag attributes, Hugo shortcodes, and reference definitions) is ignored, "
        "as are URLs that are already part of a link's text or an `<a>` element."
    )

    rationale = (
        "Without angle brackets, a bare URL or email address is not converted "
        "into a clickable link by some Markdown parsers. Wrapping URLs in "
        "angle brackets (`<url>`) or using proper link syntax ensures consistent "
        "rendering across different Markdown processors."
    )

    example_valid = """\
# Document with Proper URLs

Visit <https://www.example.com/> for more information.

Contact us at <user@example.com> for support.

You can also use [example](https://www.example.com/) link syntax.

Not a clickable link: `https://www.example.com`

Reference: [https://example.com]

[example.com]: https://example.com
"""

    example_invalid = """\
# Document with Bare URLs

Visit https://www.example.com/ for more information.

Contact us at user@example.com for support.
"""

    # URLs (http, https, ftp) that have a host, with balanced parentheses support
    URL_PATTERN = re.compile(
        r"(?:https?|ftp)://"
        r"(?=[^\W_])"
        r"[^\s<>\[\]()\"'`]+"
        r"(?:\([^\s<>\[\]()\"'`]*\)[^\s<>\[\]()\"'`]*)*",
        re.IGNORECASE,
    )

    # Email addresses with an optional mailto: scheme. An address right after "/" is
    # the user part of a URL such as ssh://git@github.com/, so it is not matched.
    # As in GFM, the domain runs on through letters, digits, "-" and every "." followed
    # by a letter or digit, needs a ".", and must end in a letter; one that ends
    # otherwise (foo@a.b-, foo@a.b.1) is not an address at all, not a shorter one. GFM
    # also links a domain with "_" or one starting with "." (foo@.service), but those
    # are not autolinks in angle brackets, so such addresses are not matched.
    EMAIL_PATTERN = re.compile(
        r"(?<![a-zA-Z0-9._%+/-])(?:mailto:)?[a-zA-Z0-9._%+-]+"
        r"@[a-zA-Z0-9][a-zA-Z0-9-]*(?:\.[a-zA-Z0-9][a-zA-Z0-9-]*)+"
        r"(?<=[a-zA-Z])(?![a-zA-Z0-9_-]|\.[a-zA-Z0-9])",
        re.IGNORECASE,
    )

    ANCHOR_OPEN_PATTERN = re.compile(r"<a[\s>]", re.IGNORECASE)
    ANCHOR_CLOSE_PATTERN = re.compile(r"</a[\s>]", re.IGNORECASE)

    # Hugo shortcodes, whose quoted arguments break if a URL in them gets angle brackets
    SHORTCODE_PATTERN = re.compile(r"\{\{<.*?>\}\}|\{\{%.*?%\}\}", re.DOTALL)

    # GFM does not count these as part of a URL's end, e.g. a sentence's period, "**" or
    # "&nbsp;". Numeric entities are left out too, and so is a backslash, which escapes the
    # character after it or breaks the line. This matches the reversed URL, because searching
    # for the end is slow on long runs of these.
    REVERSED_TRAILING_PATTERN = re.compile(r"(?:;[a-z0-9]+#?&|[.,:;?!*_~\\])*", re.IGNORECASE)

    @classmethod
    def find_urls(cls, text: str) -> list[tuple[int, int]]:
        """Return (start, end) offsets of URLs and email addresses in text, in order.

        Context is ignored so that MD044 can use this to keep proper-name fixes out of
        URLs wherever they appear. An address inside a URL (``https://user@host/``)
        belongs to the URL, because two overlapping matches make the fix duplicate text.
        """
        urls = []
        # Most text has neither, and finding that out with the patterns is slow
        if "://" in text:
            for match in cls.URL_PATTERN.finditer(text):
                trailing = cls.REVERSED_TRAILING_PATTERN.match(match.group()[::-1])
                urls.append((match.start(), match.end() - (trailing.end() if trailing else 0)))
        if "@" not in text:
            return urls
        emails = [
            (match.start(), match.end())
            for match in cls.EMAIL_PATTERN.finditer(text)
            if not cls._overlaps_ranges(match.start(), match.end(), urls)
        ]
        return sorted(urls + emails)

    def _find_bare_urls(self, document: Document) -> Iterator[tuple[int, int, int, str]]:
        """Yield bare URL/email matches.

        Only inline content is scanned: front matter, code, HTML blocks and reference
        definitions are not rendered as Markdown text, so angle brackets added there
        would show up literally or change a value.

        Yields tuples of (line_num, start, end, bare_text) where start/end are
        0-indexed column positions within the line.
        """
        for text in document.inline_texts:
            urls = self.find_urls(text.content)
            if not urls:
                continue
            excluded = self._excluded_ranges(text)
            excluded_starts = [start for start, _ in excluded]
            for start, end in urls:
                before = text.content[start - 1 : start]
                if before == "[" or (
                    before == "<" and not self._is_escaped(text.content, start - 1)
                ):
                    continue
                index = bisect.bisect_left(excluded_starts, end) - 1
                if index >= 0 and excluded[index][1] > start:
                    continue
                line_num, column = text.position(start)
                end_column = text.position(end)[1]
                yield line_num, column, end_column, document.lines[line_num - 1][column:end_column]

    def _excluded_ranges(self, text: InlineText) -> list[tuple[int, int]]:
        """Return offset ranges of a text whose URLs must not be wrapped, sorted and disjoint.

        Code is literal text. URLs in tag attributes and Hugo shortcodes are quoted
        arguments. URLs in a link, an image or an ``<a>`` element are already linked or
        would nest a link inside a link.
        """
        ranges = [(m.start(), m.end()) for m in self.SHORTCODE_PATTERN.finditer(text.content)]
        ranges.extend((start, end) for _, start, end in text.elements)
        anchor_start: int | None = None
        for token, start, end in text.elements:
            if token.type != "html_inline":
                continue
            if anchor_start is None:
                if self.ANCHOR_OPEN_PATTERN.match(token.content):
                    anchor_start = start
            elif self.ANCHOR_CLOSE_PATTERN.match(token.content):
                ranges.append((anchor_start, end))
                anchor_start = None

        disjoint: list[tuple[int, int]] = []
        for start, end in sorted(ranges):
            if disjoint and start < disjoint[-1][1]:
                disjoint[-1] = (disjoint[-1][0], max(end, disjoint[-1][1]))
            else:
                disjoint.append((start, end))
        return disjoint

    @staticmethod
    def _is_escaped(text: str, index: int) -> bool:
        """Return whether an odd number of backslashes precedes the character at index."""
        start = index
        while start > 0 and text[start - 1] == "\\":
            start -= 1
        return (index - start) % 2 == 1

    def check(self, document: Document, config: MD034Config) -> list[Violation]:
        """Check for bare URLs in the document."""
        return [
            Violation(
                line=line_num,
                column=start + 1,
                rule_id=self.id,
                rule_name=self.name,
                message=f"Bare URL used: {bare_text}",
                context=document.get_line(line_num),
            )
            for line_num, start, _, bare_text in self._find_bare_urls(document)
        ]

    def fix(self, document: Document, config: MD034Config) -> str | None:
        """Fix bare URLs and emails by wrapping them in angle brackets.

        GFM links some addresses that are not valid in angle brackets, such as foo@a-.com.
        Those are left alone, because the brackets would show up as text. So are addresses
        after a backslash, which would escape the opening bracket.
        """
        matches_by_line: dict[int, list[tuple[int, int, str]]] = {}
        for line_num, start, end, bare_text in self._find_bare_urls(document):
            if self._is_escaped(document.lines[line_num - 1], start):
                continue
            if AUTOLINK_RE.match(bare_text) or EMAIL_RE.match(bare_text):
                matches_by_line.setdefault(line_num, []).append((start, end, bare_text))

        if not matches_by_line:
            return None

        lines = document.content.split("\n")
        for line_num, replacements in matches_by_line.items():
            line = lines[line_num - 1]
            for start, end, bare_text in sorted(replacements, key=lambda r: r[0], reverse=True):
                line = line[:start] + f"<{bare_text}>" + line[end:]
            lines[line_num - 1] = line

        return "\n".join(lines)
