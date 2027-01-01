import re
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import NamedTuple
from urllib.parse import unquote

from mdlint.document import Document
from mdlint.rules.base import Rule, RuleConfig
from mdlint.violation import Violation


@dataclass
class MD051Config(RuleConfig):
    """Configuration for MD051 rule."""

    ignore_case: bool = field(
        default=False,
        metadata={
            "description": "Ignore case when comparing fragments with headings.",
        },
    )
    ignored_pattern: str = field(
        default="",
        metadata={
            "regex": True,
            "description": "Regular expression pattern for fragments to ignore.",
        },
    )


class _FragmentLink(NamedTuple):
    """A link to a fragment that does not exist, or not in this case."""

    line: int  # of the link's opening bracket, 1-indexed like its column
    column: int
    destination_line: int  # 1-indexed; the destination can be on the line after the text
    start: int  # 0-indexed columns of the destination
    end: int
    destination: str
    matching_key: str  # the fragment in the right case, or "" if there is none


class MD051(Rule[MD051Config]):
    """Link fragments should be valid."""

    id = "MD051"
    name = "link-fragments"
    summary = "Link fragments should be valid"
    config_class = MD051Config

    description = (
        "This rule checks that link fragments (internal links starting with `#`) "
        "reference valid anchors in the document. Valid anchors include headings "
        "(converted to fragments using when Markdown is displayed on GitHub), HTML elements with "
        "`id` attributes, and `<a>` elements with `name` attributes. Outside headings, the "
        "lowercase form is valid too, because GitHub lowercases such anchors. A heading with a "
        "`{#Anchor}` suffix can be linked as `#Anchor`, in the same case, by its slug without the "
        "suffix, or by the slug GitHub generates when it shows the suffix as text. The suffix can "
        "also be an attribute list with an ID, such as `{ #anchor .class }` or `{: #anchor }`."
    )

    rationale = (
        "GitHub section links are created automatically for every heading when "
        "Markdown content is displayed. However, section links break if headings "
        "are renamed or removed. This rule helps identify broken section links "
        "within a document before they cause problems for readers."
    )

    example_valid = """\
# Heading One

This [link](#heading-one) is valid.

## Heading Two

This [link](#heading-two) is also valid.

A [link to top](#top) is always valid.

<a id="custom-anchor"></a>

This [link](#custom-anchor) references an HTML anchor.
"""

    example_invalid = """\
# Heading One

This [link](#non-existent) references a non-existent heading.

## Heading Two

Another [bad link](#missing-section) here.
"""

    # The value of an HTML attribute, with or without quotes
    _ATTRIBUTE_VALUE = r"""\s*=\s*(?:"([^"]+)"|'([^']+)'|([^\s"'=<>`]+))"""

    # Pattern to match HTML id attribute (not attributes ending in "id", such as data-id)
    HTML_ID_PATTERN = re.compile(r"(?<!\S)id" + _ATTRIBUTE_VALUE, re.IGNORECASE)

    # Pattern to match HTML name attribute (for <a> tags)
    HTML_NAME_PATTERN = re.compile(r"(?<!\S)name" + _ATTRIBUTE_VALUE, re.IGNORECASE)

    # Pattern to match opening HTML tags, whose quoted attribute values may contain < and >.
    # The name and the space behind it are possessive, because the attributes match the same
    # characters: without a closing ">", each way to split a long run would be tried.
    HTML_TAG_PATTERN = re.compile(
        r"""<\s*([a-zA-Z][a-zA-Z0-9]*+)\s*+((?:[^<>"']|"[^"]*"|'[^']*')*)>""", re.IGNORECASE
    )

    HEADING_TAG_PATTERN = re.compile(r"h[1-6]")

    # Pattern to match custom anchor syntax in headings: {#anchor-name}, or an attribute list
    # with an ID, such as { #anchor-name .class } or {: .class #anchor-name }
    CUSTOM_ANCHOR_PATTERN = re.compile(r"\{:?(?:[^{}#]*\s)?(#[^\s{}]+)(?:\s[^{}]*)?\}")

    # Pattern to match GitHub (#L3-L5) and GitLab (#L3-5) line fragment syntax
    LINE_FRAGMENT_PATTERN = re.compile(r"^#L\d+(?:C\d+)?(?:-L?\d+(?:C\d+)?)?$")

    # Word characters by Unicode's definition (UTS #18) that their category does not identify:
    # the zero-width joiners, and letters in circles and squares
    _WORD_CHAR_PATTERN = re.compile(
        "[\u200c\u200d\u24b6-\u24e9\U0001f130-\U0001f149\U0001f150-\U0001f169\U0001f170-\U0001f189]"
    )

    _SPACE_PATTERN = re.compile(r"\s")

    # Characters that need URL-encoding in fragments
    _UNSAFE_FRAGMENT_RE = re.compile(r"[^a-zA-Z0-9._-]")

    def _find_fragment_links(
        self, document: Document, config: MD051Config
    ) -> Iterator[_FragmentLink]:
        """Find the links whose fragment is invalid."""
        fragments = self.collect_fragments(document)
        fragments_lower: dict[str, str] = {k.lower(): k for k in fragments}

        ignored_pattern_re = None
        if config.ignored_pattern:
            ignored_pattern_re = re.compile(config.ignored_pattern)

        for text in document.inline_texts:
            for element in text.elements:
                # The destination of a reference is in its definition
                if element.text_end is None or "label" in element.token.meta:
                    continue
                start, end = self._destination_span(
                    text.content, element.text_end + 2, element.end - 1
                )
                destination = text.content[start:end]
                result = self.classify_fragment(
                    destination, fragments, fragments_lower, config, ignored_pattern_re
                )
                if result is not None:
                    line_num, column = text.position(
                        element.start + (element.token.type == "image")
                    )
                    destination_line, start_column = text.position(start)
                    end_column = text.position(end)[1]
                    yield _FragmentLink(
                        line_num,
                        column + 1,
                        destination_line,
                        start_column,
                        end_column,
                        destination,
                        result,
                    )

        for definition in document.reference_definition_entries:
            line_num = definition.start_line
            line = document.lines[line_num - 1]
            prefix_len = len(document.container_prefix(line_num))
            ref_match = Document.REFERENCE_DEF_PATTERN.match(line[prefix_len:])
            if ref_match:
                start, end = self._destination_span(
                    line, prefix_len + ref_match.start(2), prefix_len + ref_match.end(2)
                )
                destination = line[start:end]
                result = self.classify_fragment(
                    destination, fragments, fragments_lower, config, ignored_pattern_re
                )
                if result is not None:
                    yield _FragmentLink(
                        line_num, start + 1, line_num, start, end, destination, result
                    )

    @staticmethod
    def _destination_span(line: str, start: int, end: int) -> tuple[int, int]:
        """Narrow a link's parenthesized or definition text to the bare destination.

        The text can hold a title after the destination, and the destination can be
        wrapped in angle brackets; neither belongs to the fragment.
        """
        while start < end and line[start].isspace():
            start += 1
        if start < end and line[start] == "<":
            close = line.find(">", start, end)
            if close >= 0:
                return start + 1, close
        space = MD051._SPACE_PATTERN.search(line, start, end)
        return start, space.start() if space else end

    def classify_fragment(
        self,
        destination: str,
        fragments: dict[str, int],
        fragments_lower: dict[str, str],
        config: MD051Config,
        ignored_pattern_re: re.Pattern | None,
    ) -> str | None:
        """Classify a fragment link destination.

        Returns:
            - None if the fragment is valid or should be skipped (not a violation).
            - The correctly-cased fragment string for case mismatches.
            - Empty string "" if the fragment is not found at all.
        """
        if not destination.startswith("#") or len(destination) <= 1:
            return None
        if self.LINE_FRAGMENT_PATTERN.match(destination):
            return None

        fragment_text = destination[1:]
        if ignored_pattern_re and ignored_pattern_re.search(fragment_text):
            return None

        decoded_fragment = unquote(fragment_text)
        encoded_destination = "#" + self._encode_fragment(decoded_fragment)

        # Heading slugs are stored percent-encoded, but HTML anchors as they are written
        if encoded_destination in fragments or f"#{decoded_fragment}" in fragments:
            return None

        matching_key = fragments_lower.get(destination.lower())
        if matching_key:
            if config.ignore_case:
                return None
            return matching_key

        return ""

    def check(self, document: Document, config: MD051Config) -> list[Violation]:
        """Check for invalid link fragment violations."""
        violations: list[Violation] = []

        for link in self._find_fragment_links(document, config):
            if link.matching_key:
                message = f"Expected: {link.matching_key}; Actual: {link.destination}"
            else:
                message = f"Link fragment {link.destination} not found in document"

            violations.append(
                Violation(
                    line=link.line,
                    column=link.column,
                    rule_id=self.id,
                    rule_name=self.name,
                    message=message,
                    context=document.get_line(link.line),
                )
            )

        return sorted(violations, key=lambda v: (v.line, v.column))

    def fix(self, document: Document, config: MD051Config) -> str | None:
        """Fix case-mismatch link fragments by replacing with the correct casing.

        Only fixes fragments that exist in the document but with different casing.
        Non-existent fragments are left unchanged since intent cannot be determined.
        """
        replacements_by_line: dict[int, list[tuple[int, int, str]]] = {}

        for link in self._find_fragment_links(document, config):
            if link.matching_key:
                replacements_by_line.setdefault(link.destination_line, []).append(
                    (link.start, link.end, link.matching_key)
                )

        if not replacements_by_line:
            return None

        lines = document.content.split("\n")
        for line_num, line_replacements in replacements_by_line.items():
            line = lines[line_num - 1]
            for start, end, new_dest in sorted(line_replacements, reverse=True):
                if r"\|" in line[start:end]:  # in a table cell, where a bare pipe ends the cell
                    new_dest = new_dest.replace("|", r"\|")
                line = line[:start] + new_dest + line[end:]
            lines[line_num - 1] = line

        return "\n".join(lines)

    def collect_fragments(self, document: Document) -> dict[str, int]:
        """Collect all valid fragments from the document.

        MDL002 uses this too, to check fragments of links to other files.

        Returns:
            Dict whose keys are the fragment strings (with #).
        """
        # Renderers number repeated slugs differently if they support {#anchor}: they drop it from
        # the text, and in most of them the anchor is taken too. GitHub renders it literally and
        # slugs it with the rest of the text. Anchors of both kinds are valid.
        github_slugs: dict[str, int] = {}
        anchor_slugs: dict[str, int] = {}

        # Collect fragments from headings
        tokens = document.tokens
        for i, token in enumerate(tokens):
            if token.type == "heading_open" and token.map:
                # The inline token immediately follows heading_open
                if i + 1 < len(tokens) and tokens[i + 1].type == "inline":
                    heading_text = self._extract_heading_text(tokens[i + 1])
                    # GitHub numbers repeats of an empty slug too, but not headings without content
                    if tokens[i + 1].content:
                        slug = self._heading_to_fragment(heading_text)
                        self._add_slug(github_slugs, slug)
                        # Read from the source, because the text lacks underscores that are parsed
                        # as emphasis, as in {#Foo.__init__}. In MDX, the braces are escaped.
                        source = tokens[i + 1].content.replace("\\", "")
                        custom_anchors = self.CUSTOM_ANCHOR_PATTERN.findall(source)
                        if custom_anchors:
                            stripped = self.CUSTOM_ANCHOR_PATTERN.sub("", heading_text).strip()
                            slug = self._heading_to_fragment(stripped)
                        self._add_slug(anchor_slugs, slug)
                        for anchor in custom_anchors:
                            anchor_slugs.setdefault(anchor, 0)

        # Collect fragments from HTML anchors. Tags in code spans and escaped ones are text.
        heading_lines = {
            line_num
            for token in tokens
            if token.type == "heading_open" and token.map
            for line_num in range(token.map[0] + 1, token.map[1] + 1)
        }
        html = [(token.content, False) for token in tokens if token.type == "html_block"]
        for text in document.inline_texts:
            tags = [e.token.content for e in text.elements if e.token.type == "html_inline"]
            html.append(("".join(tags), text.position(0)[0] in heading_lines))
        anchors: list[str] = []
        lowercase: list[str] = []
        for content, in_heading in html:
            heading_end = len(content) if in_heading else 0
            for tag_match in self.HTML_TAG_PATTERN.finditer(content):
                tag_name = tag_match.group(1).lower()
                attrs = tag_match.group(2)
                found = []

                # Check for id attribute on any tag
                id_match = self.HTML_ID_PATTERN.search(attrs)
                if id_match:
                    found.append(f"#{id_match.group(id_match.lastindex or 0)}")

                # Check for name attribute on <a> tags
                if tag_name == "a":
                    name_match = self.HTML_NAME_PATTERN.search(attrs)
                    if name_match:
                        found.append(f"#{name_match.group(name_match.lastindex or 0)}")

                # GitHub lowercases anchors, except those inside a heading
                anchors.extend(found)
                if tag_match.start() >= heading_end:
                    lowercase.extend(anchor.lower() for anchor in found)
                if self.HEADING_TAG_PATTERN.fullmatch(tag_name):
                    heading_end = content.lower().find(f"</{tag_name}", tag_match.end())

        # The form as written comes last, because a link in another case gets the last one
        return {"#top": 0} | github_slugs | anchor_slugs | dict.fromkeys(lowercase + anchors, 0)

    @staticmethod
    def _add_slug(slugs: dict[str, int], slug: str) -> None:
        """Add a heading's slug, with the next free number if another heading has it already.

        Like GitHub, this counts on past numbers that are taken by a heading such as ``# foo-1``,
        and a numbered slug is taken for later headings as well.

        Args:
            slugs: The slugs of the headings so far, with the last number given to each.
            slug: The slug to add.
        """
        unique = slug
        while unique in slugs:
            slugs[slug] += 1
            unique = f"{slug}-{slugs[slug]}"
        slugs[unique] = 0

    @staticmethod
    def _extract_heading_text(inline_token) -> str:
        """Extract text content from a heading's inline token.

        Includes text and code_inline content. Excludes image alt text
        to match the GitHub heading algorithm.
        """
        if not inline_token.children:
            return ""

        parts = []
        for child in inline_token.children:
            if child.type == "image":
                continue
            if child.type in ("text", "code_inline") and child.content:
                parts.append(child.content)
        return "".join(parts)

    def _heading_to_fragment(self, heading_text: str) -> str:
        """Convert heading text to a fragment using the GitHub algorithm.

        The algorithm:
        1. Convert to lowercase
        2. Remove all but word characters (letters, marks, digits, connector punctuation),
           dashes and spaces. Superscripts and fractions are not word characters.
        3. Convert spaces to dashes (only ASCII ones: others, such as U+00A0, are removed)
        4. URL-encode the result

        The text is not trimmed: GitHub keeps the space left next to inline HTML or an
        image, so ``## Alpha <a id="x"></a>`` links as ``#alpha-``.

        Args:
            heading_text: The heading text.

        Returns:
            The fragment string with leading #.
        """
        # Convert to lowercase
        text = heading_text.lower()

        # Remove characters that are not in allowed Unicode categories
        # Allowed: Letter, Mark, Decimal_Number, Letter_Number, Connector_Punctuation, dash, space
        result = []
        for char in text:
            category = unicodedata.category(char)
            if category.startswith(("L", "M")) or category in ("Nd", "Nl", "Pc"):
                result.append(char)
            elif char in "- " or self._WORD_CHAR_PATTERN.match(char):
                result.append(char)
            # Other characters are removed

        text = "".join(result)

        # Convert spaces to dashes
        text = text.replace(" ", "-")

        return "#" + self._encode_fragment(text)

    @classmethod
    def _encode_fragment(cls, text: str) -> str:
        """URL-encode a fragment, similar to encodeURIComponent.

        Args:
            text: The fragment text (without #).

        Returns:
            URL-encoded fragment.
        """
        return cls._UNSAFE_FRAGMENT_RE.sub(
            lambda m: "".join(f"%{b:02X}" for b in m.group().encode("utf-8")), text
        )
