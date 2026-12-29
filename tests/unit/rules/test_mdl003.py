from pathlib import Path

import pytest

from mdlint.config import build_configuration
from mdlint.document import Document
from mdlint.linter import Linter
from mdlint.rules.mdl003 import MDL003, ForbiddenPattern, MDL003Config
from mdlint.violation import Violation
from tests.conftest import load_fixture

TODO = ForbiddenPattern(r"\bTODO\b", message="resolve TODOs")


def check(content: str, config: MDL003Config) -> list[Violation]:
    return MDL003().check(Document(Path("test.md"), content), config)


def positions(violations: list[Violation]) -> list[tuple[int, int]]:
    return [(v.line, v.column) for v in violations]


class TestMDL003:
    @pytest.fixture
    def config(self) -> MDL003Config:
        return MDL003Config(
            patterns=[
                TODO,
                ForbiddenPattern(r"https?://wiki\.internal\b"),
                ForbiddenPattern("acme cloud", message="now Acme Platform", ignore_case=True),
            ]
        )

    def test_valid_document(self, config: MDL003Config) -> None:
        assert check(load_fixture("mdl003", "valid.md"), config) == []

    def test_invalid_document(self, config: MDL003Config) -> None:
        violations = check(load_fixture("mdl003", "invalid.md"), config)

        matches = "Text matches the forbidden pattern"
        assert [(v.line, v.column, v.message, v.hint) for v in violations] == [
            (3, 43, rf"{matches} 'https?://wiki\.internal\b'", None),
            (3, 9, f"{matches} 'acme cloud'", "now Acme Platform"),
            (5, 1, rf"{matches} '\bTODO\b'", "resolve TODOs"),
        ]
        assert violations[0].rule_id == "MDL003"
        assert violations[0].rule_name == "forbidden-text"
        assert violations[2].context == "TODO: describe the settings."

    def test_nothing_reported_without_patterns(self) -> None:
        assert check(load_fixture("mdl003", "invalid.md"), MDL003Config()) == []

    def test_case_sensitive_by_default(self) -> None:
        config = MDL003Config(patterns=[ForbiddenPattern("acme cloud")])

        assert check("Acme Cloud", config) == []

    @pytest.mark.parametrize(
        ("options", "expected"),
        [
            ({}, []),
            ({"front_matter": True}, [(2, 8)]),
            ({"code_blocks": True}, [(7, 9), (8, 1), (10, 16), (11, 1), (14, 5), (22, 6)]),
            ({"html_comments": True}, [(16, 13), (19, 1)]),
        ],
    )
    def test_skipped_text(self, options: dict[str, bool], expected: list[tuple[int, int]]) -> None:
        """Each option includes only its own kind of text."""
        config = MDL003Config(patterns=[TODO], **options)

        assert positions(check(load_fixture("mdl003", "skipped_text.md"), config)) == expected

    @pytest.mark.parametrize(
        ("pattern", "expected"),
        [
            ("TODO.*", [(3, 21), (5, 20)]),
            (r"https://wiki\.internal\S*", [(7, 37)]),
        ],
    )
    def test_match_running_past_skipped_text(
        self, pattern: str, expected: list[tuple[int, int]]
    ) -> None:
        """A match starting in skipped text is not reported and does not hide a later one."""
        config = MDL003Config(patterns=[ForbiddenPattern(pattern)])

        violations = check(load_fixture("mdl003", "next_to_skipped_text.md"), config)

        assert positions(violations) == expected

    def test_prose_locations(self) -> None:
        """Every match counts, also in tables, link destinations and HTML."""
        config = MDL003Config(patterns=[TODO])

        violations = check(load_fixture("mdl003", "prose_locations.md"), config)

        assert positions(violations) == [
            (1, 3),
            (3, 5),
            (3, 33),
            (5, 12),
            (7, 12),
            (9, 28),
            (9, 51),
            (11, 30),
        ]

    @pytest.mark.parametrize("pattern", ["", "z*", "$"])
    def test_empty_matches_are_ignored(self, pattern: str) -> None:
        config = MDL003Config(patterns=[ForbiddenPattern(pattern)])

        assert check("Some text\n", config) == []

    def test_configured_from_settings(self) -> None:
        """Settings written as in a config file reach the rule, and directives suppress it."""
        config = build_configuration(
            {
                "select": ["forbidden-text"],
                "rules": {"forbidden-text": {"patterns": [{"pattern": "TODO"}]}},
            }
        )
        linter = Linter(rule_configs=config.rules, enabled_rules=config.enabled_rules)

        result = linter.lint_stdin("TODO\n\n<!-- mdlint: disable-next-line MDL003 -->\nTODO\n")

        assert positions(result.violations) == [(1, 1)]
