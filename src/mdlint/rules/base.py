from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import ClassVar, Generic, TypeVar

from mdlint.document import Document
from mdlint.violation import Violation


@dataclass
class RuleConfig:
    """Base configuration for rules."""

    # Directory of the config file in use, as a Path, for options that hold a path. Not annotated,
    # because an annotation would make it a dataclass field, and every field is a user option.
    config_dir = None

    # Options of which at least one must be set for the rule to check anything. A configuration that
    # names the rule must then set one of them to something other than its default. A negative limit
    # does not count.
    needs_one_of: ClassVar[tuple[str, ...]] = ()


ConfigT = TypeVar("ConfigT", bound=RuleConfig)


class Rule(ABC, Generic[ConfigT]):
    """Base class for all linting rules."""

    id: str  # e.g., "MD001"
    name: str  # e.g., "heading-increment"
    summary: str  # Short one-line description
    config_class: type[RuleConfig] = RuleConfig

    # Whether fix() only changes how the Markdown is written, not what it renders. The fix
    # engine leaves out the parts of such a fix that change the rendered HTML, and their
    # violations are still reported.
    preserves_rendering: bool = False

    # Whether the rule needs the document's own path, for its name or to find files around it, so
    # that it reports nothing for stdin.
    # Suppressions of such a rule are then not judged as unused.
    needs_path: bool = False

    # Whether check() reads other files, such as the target of a link. After --fix has changed
    # files, the others are then checked again.
    reads_other_files: bool = False

    # Extended documentation
    description: str | None = None  # Detailed explanation of what the rule checks
    rationale: str | None = None  # Why this rule matters

    # Examples for documentation (should match tests/fixtures/<id>/valid.md and invalid.md)
    example_valid: str | None = None
    example_invalid: str | None = None

    @property
    def fixable(self) -> bool:
        return type(self).fix is not Rule.fix

    @abstractmethod
    def check(self, document: Document, config: ConfigT) -> list[Violation]:
        """Check document for violations.

        Args:
            document: The parsed document to check.
            config: Rule-specific configuration.

        Returns:
            List of violations found.
        """

    def fix(self, document: Document, config: ConfigT) -> str | None:
        """Fix violations in the document. Override in fixable rules.

        Returns fixed content string, or None if nothing was fixed.
        """
        return None

    @staticmethod
    def _overlaps_ranges(start: int, end: int, ranges: list[tuple[int, int]]) -> bool:
        """Check if a position range overlaps with any existing ranges.

        Args:
            start: Start position (0-indexed).
            end: End position (0-indexed, exclusive).
            ranges: List of (start, end) tuples.

        Returns:
            True if the range overlaps with any existing range.
        """
        for range_start, range_end in ranges:
            if start < range_end and end > range_start:
                return True
        return False
