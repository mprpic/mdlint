import re
from dataclasses import dataclass, field

from markdown_it.common.utils import normalizeReference
from markdown_it.rules_inline.state_inline import StateInline
from markdown_it.utils import EnvType

from mdlint.document import Document, Parser, normalize_reference_label
from mdlint.rules.base import Rule, RuleConfig
from mdlint.violation import Violation

# A link label: brackets inside it must be escaped
_LABEL_PATTERN = re.compile(r"\[((?:\\.|[^\\\[\]])*)\]")


def _is_footnote(label: re.Match[str] | None, env: EnvType) -> bool:
    return label is not None and normalize_reference_label(label[1]) in env["footnotes"]


def _record_reference(state: StateInline, silent: bool) -> bool:
    """Record the reference syntax at a bracket, leaving the parsing to the next rules.

    The parser drops references it cannot resolve. As one of its rules, this sees only the
    brackets that could open a link, not those in code, HTML, escapes or link destinations.
    """
    env, src, start = state.env, state.src, state.pos
    is_image = src.startswith("![", start)
    if silent or not (is_image or src[start] == "["):
        return False
    # Image alt text is parsed on its own, so its offsets start at the alt text.
    base = env["bases"][src]
    if base + start in env["skip"]:
        return False
    opening = start + is_image
    end = state.md.helpers.parseLinkLabel(state, opening, not is_image) + 1
    if not end:
        return False
    if is_image:
        env["skip"].add(base + opening)
        env["bases"][src[opening + 1 : end - 1]] = base + opening + 1
    label = _LABEL_PATTERN.fullmatch(src, opening, end)
    following = _LABEL_PATTERN.match(src, end)
    if _is_footnote(label, env):
        return False
    if following and label and not label[1].strip() and src.startswith("(", following.end()):
        # Empty brackets have no text to link, so the next pair is read as an inline link.
        return False
    if _is_footnote(following, env):
        following = None
    elif following:
        env["skip"].add(base + end)
        if following[1]:
            label = following
    elif src[end : end + 1] in ("[", "(", ":"):
        return False
    if label and label[1].strip():
        env["found"].append((base + start, " ".join(label[1].split()), following is None))
    return False


_PARSER = Parser()
_PARSER.inline.ruler.before("link", "record_reference", _record_reference)


@dataclass
class MD052Config(RuleConfig):
    """Configuration for MD052 rule."""

    shortcut_syntax: bool = field(
        default=False,
        metadata={
            "description": "Whether to check shortcut syntax (e.g., `[label]`).",
        },
    )
    ignored_labels: list[str] = field(
        default_factory=lambda: ["x"],
        metadata={
            "description": "List of labels to ignore (e.g., `x` for task lists).",
        },
    )


class MD052(Rule[MD052Config]):
    """Reference links and images should use a label that is defined."""

    id = "MD052"
    name = "reference-links-images"
    summary = "Reference links and images should use a label that is defined"
    config_class = MD052Config

    description = (
        "This rule checks that all reference-style links and images use labels "
        "that are actually defined in the document. Reference links use the format "
        "`[text][label]` (full) or `[label][]` (collapsed), and must have a corresponding "
        "`[label]: URL` definition. Shortcut syntax (`[label]`) is not checked by default "
        "because it is ambiguous — the text `[example]` could be a shortcut link or simply "
        'the word "example" in brackets. To include shortcut syntax, set the '
        "`shortcut_syntax` option to `true`. Brackets can be escaped with `\\` to avoid "
        "false positives: `\\[example\\]`."
    )

    rationale = (
        "When a reference link or image uses a label that is not defined, the link "
        "will not render correctly and will display as literal text with brackets. "
    )

    example_valid = """\
# Document with Defined References

This is a [full reference][label] link.

This is a [collapsed][] link.

This is an image: ![alt text][image]

[label]: https://example.com/label
[collapsed]: https://example.com/collapsed
[image]: https://example.com/image.png
"""

    example_invalid = """\
# Document with Undefined References

This is a [full reference][undefined] link.

This is a [missing][] collapsed link.

This is an image: ![alt text][no-image]
"""

    def check(self, document: Document, config: MD052Config) -> list[Violation]:
        """Check for undefined reference link/image violations."""
        violations: list[Violation] = []

        # Labels are normalized like CommonMark matches them
        ignored = {normalize_reference_label(label) for label in config.ignored_labels}
        accepted = ignored | document.reference_definitions.keys()

        # Defined references, so that the parser resolves them and skips over them
        references = {
            normalizeReference(label): {"href": href, "title": ""}
            for label, href in document.reference_definitions.items()
        }
        for first_line, source in document.inline_sources():
            if "][" not in source and not config.shortcut_syntax:
                continue
            env = {
                "references": references,
                "footnotes": document.footnotes,
                "bases": {source: 0},
                "skip": set(),
                "found": [],
            }
            _PARSER.inline.parse(source, _PARSER, env, [])
            for start, label, is_shortcut in env["found"]:
                if is_shortcut and not config.shortcut_syntax:
                    continue
                if normalize_reference_label(label) in accepted:
                    continue
                line_num = first_line + source.count("\n", 0, start)
                violations.append(
                    Violation(
                        line=line_num,
                        column=start - source.rfind("\n", 0, start),
                        rule_id=self.id,
                        rule_name=self.name,
                        message=f'Missing link/image reference definition: "{label}"',
                        context=document.get_line(line_num),
                    )
                )

        return violations
