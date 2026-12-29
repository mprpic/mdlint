from pathlib import Path

import pytest

from mdlint.config import ConfigError, build_configuration
from mdlint.document import Document
from mdlint.linter import Linter
from mdlint.rules.mdl004 import MDL004, MDL004Config
from mdlint.violation import Violation
from tests.conftest import load_fixture

PATTERN = r"README\.md|\d{4}-[a-z0-9-]+\.md"


def check(path: str, config: MDL004Config, content: str = "# Title\n") -> list[Violation]:
    return MDL004().check(Document(Path(path), content), config)


class TestMDL004:
    @pytest.fixture
    def config(self) -> MDL004Config:
        return MDL004Config(pattern=PATTERN)

    def test_valid_document(self, config: MDL004Config) -> None:
        content = load_fixture("mdl004", "valid.md")

        assert check("docs/adr/0042-use-postgresql.md", config, content) == []

    def test_invalid_document(self, config: MDL004Config) -> None:
        content = load_fixture("mdl004", "invalid.md")

        assert check("docs/adr/42_Use PostgreSQL.md", config, content) == [
            Violation(
                line=1,
                column=1,
                rule_id="MDL004",
                rule_name="file-name",
                message=f"File name '42_Use PostgreSQL.md' does not match the pattern '{PATTERN}'",
                context="<!-- File: 42_Use PostgreSQL.md -->",
            )
        ]

    def test_configured_message_is_the_hint(self) -> None:
        config = MDL004Config(pattern=PATTERN, message="use NNNN-short-title.md")

        (violation,) = check("notes.md", config)
        assert violation.message == f"File name 'notes.md' does not match the pattern '{PATTERN}'"
        assert violation.hint == "use NNNN-short-title.md"

    def test_nothing_reported_without_pattern(self) -> None:
        assert check("Any Name.md", MDL004Config()) == []

    @pytest.mark.parametrize(
        ("pattern", "path", "matches"),
        [
            # The whole name has to match, for every alternative
            (PATTERN, "README.md", True),
            (PATTERN, "README.md.md", False),
            (PATTERN, "old-0042-title.md", False),
            ("[a-z]+", "guide.md", False),
            # Anchors are redundant but allowed
            (r"^[a-z]+\.md$", "guide.md", True),
            # Only the name counts, not its directories
            (r"[a-z]+\.md", "Some Docs/guide.md", True),
            (r"docs/[a-z]+\.md", "docs/guide.md", False),
            (r"[a-z]+\.md", "Guide.md", False),
            (r"(?i)[a-z]+\.md", "Guide.md", True),
        ],
    )
    def test_matching(self, pattern: str, path: str, matches: bool) -> None:
        assert (check(path, MDL004Config(pattern=pattern)) == []) is matches

    def test_empty_file(self, config: MDL004Config) -> None:
        assert [(v.line, v.column) for v in check("notes.md", config, "")] == [(1, 1)]

    def test_stdin_is_skipped(self, config: MDL004Config) -> None:
        """Stdin has no file name, so a directive for the rule is not called unused either."""
        linter = Linter({"MDL004": config}, {"MDL001", "MDL004"})
        content = "<!-- mdlint: disable MDL004 -->\n\n# Title\n"

        assert linter.lint_stdin("# Title\n").violations == []
        assert linter.lint_stdin(content).violations == []

    def test_suppressed_on_first_line(self, config: MDL004Config) -> None:
        linter = Linter({"MDL004": config}, {"MDL001", "MDL004"})
        content = "<!-- mdlint: disable MDL004 -->\n\n# Title\n"

        assert linter.lint_file(Path("notes.md"), content=content).violations == []

    def test_configured_for_one_directory(self) -> None:
        """An override can turn the check off again for files below the directory."""
        config = build_configuration(
            {
                "overrides": [
                    {"files": ["adr/*"], "rules": {"file-name": {"pattern": PATTERN}}},
                    {"files": ["adr/drafts/*"], "rules": {"file-name": {"pattern": ""}}},
                ]
            }
        )
        linter = Linter(config.rules, {"MDL004"}, config.for_file)

        def count(path: str) -> int:
            return len(linter.lint_file(Path(path), content="# Title\n").violations)

        assert [count("adr/a.md"), count("adr/drafts/a.md"), count("a.md")] == [1, 0, 0]

    def test_invalid_pattern_is_a_config_error(self) -> None:
        with pytest.raises(ConfigError, match=r"rules\.file-name\.pattern: Invalid regular"):
            build_configuration({"rules": {"file-name": {"pattern": "["}}})
