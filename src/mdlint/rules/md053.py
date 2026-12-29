from dataclasses import dataclass, field
from itertools import chain

from mdlint.document import (
    Document,
    ReferenceDefinition,
    is_blank_line,
    normalize_reference_label,
)
from mdlint.edits import safe_edits
from mdlint.rules.base import Rule, RuleConfig
from mdlint.violation import Violation


@dataclass
class MD053Config(RuleConfig):
    """Configuration for MD053 rule."""

    ignored_definitions: list[str] = field(
        default_factory=lambda: ["//"],
        metadata={
            "description": "List of definition labels to ignore.",
        },
    )


class MD053(Rule[MD053Config]):
    """Link and image reference definitions should be needed."""

    id = "MD053"
    name = "link-image-reference-definitions"
    summary = "Link and image reference definitions should be needed"
    config_class = MD053Config
    preserves_rendering = True

    description = (
        "This rule checks for link and image reference definitions that are "
        "either unused (not referenced by any link or image) or duplicated "
        "(the same label defined multiple times)."
    )

    rationale = (
        "Unused reference definitions clutter the document and may indicate "
        "incomplete editing. Duplicate definitions are confusing because only "
        "the first one is used by Markdown parsers. Removing unnecessary "
        "definitions keeps the document clean and maintainable."
    )

    example_valid = """\
# Valid Reference Links

All reference definitions below are used.

This is a [full reference link][example].

This is a [collapsed reference][].

This is a [shortcut reference].

An image: ![alt text][image]

[example]: https://example.com
[collapsed reference]: https://collapsed.example.com
[shortcut reference]: https://shortcut.example.com
[image]: https://example.com/image.png

[//]: # (This is an ignored comment-style definition)
"""

    example_invalid = """\
# Invalid Reference Links

This document has unused and duplicate reference definitions.

Here is a [used link][example].

[example]: https://example.com
[unused]: https://unused.example.com
[example]: https://duplicate.example.com
"""

    def _unused_labels(
        self, document: Document, config: MD053Config
    ) -> tuple[dict[str, list[ReferenceDefinition]], set[str]]:
        """Return the definitions by label, in source order, and the labels nothing uses."""
        ignored = {normalize_reference_label(label) for label in config.ignored_definitions}
        definitions: dict[str, list[ReferenceDefinition]] = {}
        for definition in document.reference_definition_entries:
            if definition.label not in ignored:
                definitions.setdefault(definition.label, []).append(definition)

        used = {
            normalize_reference_label(element.token.meta["label"])
            for text in document.inline_texts
            for element in text.elements
            if "label" in element.token.meta
        }
        return definitions, definitions.keys() - used

    def check(self, document: Document, config: MD053Config) -> list[Violation]:
        """Check for unused or duplicate link/image reference definitions."""
        violations: list[Violation] = []
        definitions, unused = self._unused_labels(document, config)

        for label, label_definitions in definitions.items():
            line_nums = [definition.start_line for definition in label_definitions]
            if label in unused:
                line_num = line_nums[0]
                violations.append(
                    Violation(
                        line=line_num,
                        column=1,
                        rule_id=self.id,
                        rule_name=self.name,
                        message=f'Unused link or image reference definition: "{label}"',
                        context=document.get_line(line_num),
                    )
                )

            for dup_line_num in line_nums[1:]:
                violations.append(
                    Violation(
                        line=dup_line_num,
                        column=1,
                        rule_id=self.id,
                        rule_name=self.name,
                        message=f'Duplicate link or image reference definition: "{label}"',
                        context=document.get_line(dup_line_num),
                    )
                )

        return violations

    def fix(self, document: Document, config: MD053Config) -> str | None:
        """Fix by removing unused and duplicate reference definitions.

        A definition that starts on a list item's marker line is left alone, because
        removing that line would remove the marker and detach the rest of the item. Each
        removal is kept only if the rendered page stays the same, so a definition that
        separates two lists or code blocks (which would merge without it) is kept.
        """
        definitions, unused = self._unused_labels(document, config)
        rendered = Document.render_html(document.content)

        # If one of several definitions in a row has to stay, it is the last one tried. Going by
        # label tries a duplicate before a definition first seen next to it, so it is removed.
        removable = [
            range(definition.start_line, definition.end_line + 1)
            for label, label_definitions in definitions.items()
            for definition in (label_definitions if label in unused else label_definitions[1:])
            if not document.container_prefix(definition.start_line).replace(">", "").strip()
        ]

        def keeps_rendering(removed: list[range]) -> bool:
            without = self._remove_lines(document, set(chain.from_iterable(removed)))
            return Document.render_html(without) == rendered

        lines_to_remove = set(chain.from_iterable(safe_edits(removable, keeps_rendering)))
        if not lines_to_remove:
            return None
        return self._remove_lines(document, lines_to_remove)

    @staticmethod
    def _remove_lines(document: Document, lines_to_remove: set[int]) -> str:
        """Content without the given 1-indexed lines.

        Consecutive blank lines are collapsed only where the removal created them.
        """
        lines = document.content.split("\n")
        result: list[str] = []
        prev_blank = False
        just_removed = False
        for line_num, line in enumerate(lines, start=1):
            if line_num in lines_to_remove:
                just_removed = True
                continue
            # A comment separates blocks like a blank line does, but it is content to keep.
            is_blank = is_blank_line(line) and "<!--" not in line
            if is_blank and prev_blank and just_removed:
                # Keep the shallower of the two blank lines so a quote does not end on ">".
                if line.count(">") < result[-1].count(">"):
                    result[-1] = line
                continue
            result.append(line)
            prev_blank = is_blank
            just_removed = False

        return "\n".join(result)
