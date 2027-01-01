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

    # The start of a URL (http, https, ftp) that has a host
    URL_START_PATTERN = re.compile(r"(?:https?|ftp)://(?=[^\W_])", re.IGNORECASE)

    # What can end a URL. A bracket does not if the one it belongs to is also in the URL, and an
    # apostrophe before a letter, digit or "_" never does.
    URL_END_PATTERN = re.compile(r"[\s<>\"`()\[\]]|'(?!\w)")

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
    REVERSED_TRAILING_PATTERN = re.compile(r"(?:;[a-z0-9]+#?&|[.,:;?!*_~'\\])*", re.IGNORECASE)

    # After a URL: a bracket or quote with more of an address behind it, or a link. GFM reads all
    # of that as part of the URL.
    UNCLEAR_END_PATTERN = re.compile(r"[.,:;?!*_~\\]*(?:[)\]>'\"`][a-zA-Z0-9/]|\[)")
    # In a URL: GFM parsers disagree on whether it ends at such a bracket, "[^" is meant as a
    # footnote, and a final 's is either part of it or the possessive of the sentence around it
    UNCLEAR_URL_PATTERN = re.compile(r"\](?:[\[(]|\Z)|\[\^|'s\Z")

    # What ends every URL in GFM
    SPACE_PATTERN = re.compile(r"[\s<]")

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
            end = 0
            for match in cls.URL_START_PATTERN.finditer(text):
                start = match.start()
                if start < end:
                    continue
                end = cls._url_end(text, match.end())
                trailing = cls.REVERSED_TRAILING_PATTERN.match(text[start:end][::-1])
                urls.append((start, end - (trailing.end() if trailing else 0)))
        if "@" not in text:
            return urls
        emails = [
            (match.start(), match.end())
            for match in cls.EMAIL_PATTERN.finditer(text)
            if not cls._overlaps_ranges(match.start(), match.end(), urls)
        ]
        return sorted(urls + emails)

    @classmethod
    def _url_end(cls, text: str, start: int) -> int:
        """Return where a URL ends whose host starts at an offset, with any punctuation there."""
        opened: list[str] = []
        for match in cls.URL_END_PATTERN.finditer(text, start):
            char = match.group()
            if char in "([":
                opened.append(char)
            elif opened and opened[-1] + char in ("()", "[]"):
                opened.pop()
            else:
                return match.start()
        return len(text)

    @classmethod
    def _has_clear_end(cls, text: str, start: int, end: int) -> bool:
        """Whether it is clear enough where an address ends to wrap it."""
        url = text[start:end]
        if "://" not in url:
            return True  # what follows an email address is never part of it
        return (
            url.count("(") == url.count(")")
            and url.count("[") == url.count("]")
            and not cls.UNCLEAR_URL_PATTERN.search(url)
            and not cls.UNCLEAR_END_PATTERN.match(text, end)
        )

    def _find_bare_urls(self, document: Document) -> Iterator[tuple[int, int, int, str, bool]]:
        """Yield bare URL/email matches.

        Only inline content is scanned: front matter, code, HTML blocks and reference
        definitions are not rendered as Markdown text, so angle brackets added there
        would show up literally or change a value.

        Yields tuples of (line_num, start, end, bare_text, clear) where start/end are
        0-indexed column positions within the line and clear tells whether the fix
        may wrap the address.
        """
        for text in document.inline_texts:
            content = text.content
            if "://" not in content and "@" not in content:
                continue
            excluded = self._excluded_ranges(text)
            excluded_starts = [start for start, _ in excluded]
            # A URL ends where a link or image starts, and another can follow that
            chars = list(content)
            for start, end in excluded:
                if content[start] in "![":
                    chars[start:end] = " " * (end - start)
            unclear_end: int | None = None
            for start, end in self.find_urls("".join(chars)):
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
                bare_text = document.lines[line_num - 1][column:end_column]
                # Brackets around an address inside a longer one would cut the longer one
                clear = self._has_clear_end(text.content, start, end) and (
                    unclear_end is None
                    or self.SPACE_PATTERN.search(text.content, unclear_end, start) is not None
                )
                unclear_end = None if clear else end
                yield line_num, column, end_column, bare_text, clear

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
            for line_num, start, _, bare_text, _ in self._find_bare_urls(document)
        ]

    def fix(self, document: Document, config: MD034Config) -> str | None:
        """Fix bare URLs and emails by wrapping them in angle brackets.

        GFM links some addresses that are not valid in angle brackets, such as foo@a-.com.
        Those are left alone, because the brackets would show up as text. So are addresses
        after a backslash, which would escape the opening bracket, and those with no clear
        end, because the brackets could change where the link goes.
        """
        matches_by_line: dict[int, list[tuple[int, int, str]]] = {}
        for line_num, start, end, bare_text, clear in self._find_bare_urls(document):
            if not clear or self._is_escaped(document.lines[line_num - 1], start):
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
