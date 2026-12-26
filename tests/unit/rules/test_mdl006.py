from pathlib import Path

import pytest

from mdlint.config import build_configuration
from mdlint.document import Document
from mdlint.linter import Linter
from mdlint.rules.mdl006 import MDL006, MDL006Config
from mdlint.violation import Violation
from tests.conftest import load_fixture


def check(content: str, config: MDL006Config) -> list[Violation]:
    return MDL006().check(Document(Path("test.md"), content), config)


def places(violations: list[Violation]) -> list[tuple[int, int, str]]:
    return [(v.line, v.column, v.message) for v in violations]


class TestMDL006:
    @pytest.fixture
    def config(self) -> MDL006Config:
        return MDL006Config(max_lines=6)

    def test_valid_document(self, config: MDL006Config) -> None:
        assert check(load_fixture("mdl006", "valid.md"), config) == []

    def test_invalid_document(self, config: MDL006Config) -> None:
        assert check(load_fixture("mdl006", "invalid.md"), config) == [
            Violation(
                line=7,
                column=1,
                rule_id="MDL006",
                rule_name="max-length",
                message="Expected max 6 lines, found 7",
                context="The team compared it with five other databases.",
            )
        ]

    def test_nothing_reported_without_limit(self) -> None:
        assert check(load_fixture("mdl006", "invalid.md"), MDL006Config()) == []

    @pytest.mark.parametrize(
        ("options", "expected"),
        [
            ({"max_lines": 7}, []),
            ({"max_words": 22}, []),
            ({"max_words": 21}, [(7, 38, "Expected max 21 words, found 22")]),
            # The heading marker is the first word
            ({"max_words": 1}, [(1, 3, "Expected max 1 words, found 22")]),
            (
                {"max_lines": 2, "max_words": 5},
                [
                    (3, 1, "Expected max 2 lines, found 7"),
                    (3, 9, "Expected max 5 words, found 22"),
                ],
            ),
        ],
    )
    def test_limits(self, options: dict, expected: list[tuple[int, int, str]]) -> None:
        """A document as long as the limit is valid, and each limit is reported on its own."""
        violations = check(load_fixture("mdl006", "invalid.md"), MDL006Config(**options))

        assert places(violations) == expected

    @pytest.mark.parametrize(
        ("options", "expected"),
        [
            ({"max_lines": 1}, (5, 1, "Expected max 1 lines, found 10")),
            (
                {"max_lines": 1, "include_front_matter": True},
                (2, 1, "Expected max 1 lines, found 13"),
            ),
            # Code blocks only matter for words
            (
                {"max_lines": 1, "include_code_blocks": False},
                (5, 1, "Expected max 1 lines, found 10"),
            ),
            ({"max_words": 4}, (9, 1, "Expected max 4 words, found 10")),
            (
                {"max_words": 4, "include_front_matter": True},
                (3, 1, "Expected max 4 words, found 15"),
            ),
            (
                {"max_words": 4, "include_code_blocks": False},
                (13, 1, "Expected max 4 words, found 6"),
            ),
        ],
    )
    def test_front_matter_and_code(self, options: dict, expected: tuple[int, int, str]) -> None:
        content = load_fixture("mdl006", "front_matter_and_code.md")

        assert places(check(content, MDL006Config(**options))) == [expected]

    @pytest.mark.parametrize("content", ["", "\n", "Text", "Text\n"])
    def test_final_newline_is_not_a_line(self, content: str) -> None:
        assert check(content, MDL006Config(max_lines=1, max_words=1)) == []

    def test_suppressed_at_the_top(self) -> None:
        linter = Linter({"MDL006": MDL006Config(max_lines=3)}, {"MDL001", "MDL006"})
        content = "<!-- mdlint: disable max-length -->\n\n" + load_fixture("mdl006", "invalid.md")

        assert linter.lint_stdin(content).violations == []

    def test_configured_for_some_files(self) -> None:
        """An override sets a limit, and a later one can lift it again."""
        config = build_configuration(
            {
                "overrides": [
                    {"files": ["adr/*"], "rules": {"max-length": {"max_lines": 1}}},
                    {"files": ["adr/long.md"], "rules": {"max-length": {"max_lines": 0}}},
                ]
            }
        )
        linter = Linter(config.rules, {"MDL006"}, config.for_file)

        def count(path: str) -> int:
            return len(linter.lint_file(Path(path), content="# Title\n\nText\n").violations)

        assert [count("adr/a.md"), count("adr/long.md"), count("a.md")] == [1, 0, 0]
