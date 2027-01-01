import io
import json
import os
import re
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from xml.etree import ElementTree

import pytest
from click.testing import CliRunner

from mdlint import linter
from mdlint.cli import cli
from mdlint.linter import Linter
from tests.conftest import fixture_path, load_fixture


class TestCLICheck:
    """Integration tests for mdlint check command."""

    @pytest.fixture(autouse=True)
    def _no_project_config(self, monkeypatch) -> None:
        """Prevent tests from picking up the project's .mdlint.toml."""
        monkeypatch.setattr("mdlint.config.find_config_file", lambda start_dir=None: None)

    def test_check_clean_file(self) -> None:
        """Check a file with no violations."""
        runner = CliRunner()
        path = fixture_path("cli", "clean.md")

        result = runner.invoke(cli, ["check", str(path)])

        assert result.exit_code == 0

    def test_check_file_with_violations(self) -> None:
        """Check a file with violations."""
        runner = CliRunner()
        path = fixture_path("cli", "with_violations.md")

        result = runner.invoke(cli, ["check", str(path)])

        assert result.exit_code == 1
        assert "MD001" in result.output or "MD004" in result.output

    def test_check_stdin(self) -> None:
        """Check content from stdin."""
        runner = CliRunner()
        content = "# Valid heading\n\nSome content.\n"

        result = runner.invoke(cli, ["check", "-"], input=content)

        assert result.exit_code == 0

    def test_check_stdin_with_violations(self) -> None:
        """Check stdin content with violations."""
        runner = CliRunner()
        content = "# H1\n\n### H3\n"  # Skips h2

        result = runner.invoke(cli, ["check", "-"], input=content)

        assert result.exit_code == 1
        assert "MD001" in result.output

    @pytest.mark.parametrize(
        ("args", "reported"),
        [
            ([], True),
            (["--ignore", "MDL001"], False),
            (["--extend-ignore", "unused-suppression"], False),
            # MD033 is checked, but MDL001 itself is not selected
            (["--select", "MD033"], False),
        ],
    )
    def test_check_unused_directive(self, args: list[str], reported: bool) -> None:
        """MDL001 reports unused directives by default and is selected like any rule."""
        runner = CliRunner()
        content = load_fixture("mdl001", "invalid.md")

        result = runner.invoke(cli, ["check", *args, "-"], input=content)

        assert ("MDL001" in result.output) is reported

    def test_check_json_output(self) -> None:
        """Check with JSON output format."""
        runner = CliRunner()
        path = fixture_path("cli", "with_violations.md")

        result = runner.invoke(cli, ["check", "--format", "json", str(path)])

        assert result.exit_code == 1
        output = json.loads(result.output)
        assert "files" in output
        assert "summary" in output
        assert output["summary"]["total_violations"] >= 1

    def test_check_json_clean_file(self) -> None:
        """Check clean file with JSON output."""
        runner = CliRunner()
        path = fixture_path("cli", "clean.md")

        result = runner.invoke(cli, ["check", "--format", "json", str(path)])

        assert result.exit_code == 0
        output = json.loads(result.output)
        assert output["summary"]["total_violations"] == 0

    def test_junit_reports_one_case_per_file(self, tmp_path: Path, monkeypatch) -> None:
        monkeypatch.chdir(tmp_path)
        Path("clean.md").write_text("# Title\n")
        Path("a & b.md").write_text("# One\n\n### Three\n\n##### Five\n")
        Path("東京.md").write_text("# One\n\n### Three\n")
        Path("broken.md").write_bytes(b"\xff")

        args = ["check", "--format", "junit", "--select", "MD001", str(tmp_path)]
        result = CliRunner().invoke(cli, args)

        assert result.exit_code == 1
        assert result.stdout_bytes.isascii()
        root = ElementTree.fromstring(result.stdout_bytes)
        assert root.tag == "testsuites"
        suite = root.find("testsuite")
        assert suite is not None
        assert suite.attrib == {"name": "mdlint", "tests": "4", "failures": "2", "errors": "1"}
        cases = {case.attrib["name"]: case for case in suite.findall("testcase")}
        assert set(cases) == {"clean.md", "a & b.md", "broken.md", "東京.md"}
        for name, case in cases.items():
            assert case.attrib["file"] == name
        assert cases["東京.md"].find("failure") is not None
        assert len(cases["clean.md"]) == 0
        error = cases["broken.md"].find("error")
        assert error is not None
        assert "utf-8" in error.attrib["message"]
        (failure,) = cases["a & b.md"].findall("failure")
        assert failure.attrib["message"].startswith("a & b.md:3:1 MD001 Heading")
        assert failure.text is not None
        assert failure.text.splitlines() == [
            failure.attrib["message"],
            "a & b.md:5:1 MD001 Heading level increased from h3 to h5, expected h4",
        ]

    def test_junit_respects_stdout_encoding(self, tmp_path: Path) -> None:
        path = tmp_path / "clean.md"
        path.write_text("# Title\n")
        result = CliRunner(charset="utf-16").invoke(cli, ["check", "--format", "junit", str(path)])

        assert result.exit_code == 0
        assert ElementTree.fromstring(result.stdout_bytes.decode("utf-16")).tag == "testsuites"

    def test_junit_only_read_errors(self, tmp_path: Path) -> None:
        path = tmp_path / "invalid.md"
        path.write_bytes(b"\xff")
        result = CliRunner().invoke(cli, ["check", "--format", "junit", str(path)])

        assert result.exit_code == 2
        assert ElementTree.fromstring(result.stdout_bytes).find(".//error") is not None

    def test_junit_clean_stdin(self) -> None:
        result = CliRunner().invoke(cli, ["check", "-f", "junit", "-"], input="# Title\n")

        assert result.exit_code == 0
        case = ElementTree.fromstring(result.stdout_bytes).find("testsuite/testcase")
        assert case is not None
        assert case.attrib["name"] == "<stdin>"
        assert len(case) == 0

    def test_check_multiple_files(self) -> None:
        """Check multiple files."""
        runner = CliRunner()
        clean_path = fixture_path("cli", "clean.md")
        violations_path = fixture_path("cli", "with_violations.md")

        result = runner.invoke(cli, ["check", str(clean_path), str(violations_path)])

        assert result.exit_code == 1

    def test_check_nonexistent_file(self) -> None:
        """Check nonexistent file."""
        runner = CliRunner()

        result = runner.invoke(cli, ["check", "nonexistent.md"])

        assert result.exit_code == 2

    def test_check_directory(self) -> None:
        """Check a directory with multiple files."""
        runner = CliRunner()
        path = fixture_path("multifile", "")

        result = runner.invoke(cli, ["check", str(path)])

        # Should find violations in with_violations.md
        assert result.exit_code == 1
        assert "MD001" in result.output

    def test_check_directory_with_json(self) -> None:
        """Check directory with JSON output."""
        runner = CliRunner()
        path = fixture_path("multifile", "")

        result = runner.invoke(cli, ["check", "--format", "json", str(path)])

        assert result.exit_code == 1
        output = json.loads(result.output)
        assert output["summary"]["files_checked"] >= 3

    def test_check_verbose_flag(self) -> None:
        """Test --verbose flag."""
        runner = CliRunner()
        path = fixture_path("multifile", "")

        result = runner.invoke(cli, ["check", "-v", str(path)])

        # Verbose output goes to stderr, captured in result.output with mix_stderr=True
        assert result.exit_code == 1

    def test_check_no_ignore_flag(self) -> None:
        """Test --no-ignore flag."""
        runner = CliRunner()
        path = fixture_path("multifile", "")

        result = runner.invoke(cli, ["check", "--no-ignore", str(path)])

        assert result.exit_code == 1

    def test_check_select_single_rule(self) -> None:
        """Select only a single rule to run."""
        runner = CliRunner()
        path = fixture_path("cli", "with_violations.md")

        result = runner.invoke(cli, ["check", "--select", "MD001", str(path)])

        assert result.exit_code == 1
        assert "MD001" in result.output

    def test_check_unknown_rule(self) -> None:
        """Error when selecting unknown rule."""
        runner = CliRunner()
        path = fixture_path("cli", "clean.md")

        result = runner.invoke(cli, ["check", "--select", "MD999", str(path)])

        assert result.exit_code == 2
        assert "Unknown rule" in result.output
        assert "MD999" in result.output

    def test_check_show_files(self) -> None:
        """Test --show-files flag lists files without linting."""
        runner = CliRunner()
        path = fixture_path("multifile", "")

        result = runner.invoke(cli, ["check", "--show-files", str(path)])

        assert result.exit_code == 0
        assert ".md" in result.output
        # Should not contain violation output
        assert "MD001" not in result.output

    def test_check_select_multiple_rules(self) -> None:
        """Select multiple rules with repeated --select options."""
        runner = CliRunner()
        # Content that triggers MD001 (h1->h3) and MD041 (first heading not h1)
        content = "## H2 First\n\n#### H4\n"

        result = runner.invoke(
            cli, ["check", "--select", "MD001", "--select", "MD041", "-"], input=content
        )

        assert result.exit_code == 1
        assert "MD001" in result.output
        assert "MD041" in result.output
        # Should not have other rules
        assert "MD003" not in result.output
        assert "MD004" not in result.output

    def test_check_ignore_single_rule(self) -> None:
        """Ignore a single rule with --ignore."""
        runner = CliRunner()
        # Content that triggers MD001 (h1->h3)
        content = "# H1\n\n### H3\n"

        result = runner.invoke(cli, ["check", "--ignore", "MD001", "-"], input=content)

        assert result.exit_code == 0
        assert "MD001" not in result.output

    def test_check_ignore_multiple_rules(self) -> None:
        """Ignore multiple rules with repeated --ignore options."""
        runner = CliRunner()
        # Content that triggers MD001 and MD041
        content = "## H2 First\n\n#### H4\n"

        result = runner.invoke(
            cli,
            ["check", "--ignore", "MD001", "--ignore", "MD041", "-"],
            input=content,
        )

        assert result.exit_code == 0
        assert "MD001" not in result.output
        assert "MD041" not in result.output

    def test_check_select_and_ignore_same_rule(self) -> None:
        """When same rule is in both --select and --ignore, ignore wins."""
        runner = CliRunner()
        # Content that triggers MD001 and MD041
        content = "## H2 First\n\n#### H4\n"

        result = runner.invoke(
            cli,
            ["check", "--select", "MD001", "--select", "MD041", "--ignore", "MD041", "-"],
            input=content,
        )

        assert result.exit_code == 1
        assert "MD001" in result.output
        assert "MD041" not in result.output

    def test_check_ignore_unknown_rule(self) -> None:
        """Error when ignoring unknown rule."""
        runner = CliRunner()
        path = fixture_path("cli", "clean.md")

        result = runner.invoke(cli, ["check", "--ignore", "MD999", str(path)])

        assert result.exit_code == 2
        assert "Unknown rule" in result.output
        assert "MD999" in result.output

    def test_check_extend_select_unknown_rule(self) -> None:
        """Error when extend-selecting unknown rule."""
        runner = CliRunner()
        path = fixture_path("cli", "clean.md")

        result = runner.invoke(cli, ["check", "--extend-select", "MD999", str(path)])

        assert result.exit_code == 2
        assert "Unknown rule" in result.output
        assert "MD999" in result.output

    def test_check_extend_ignore_unknown_rule(self) -> None:
        """Error when extend-ignoring unknown rule."""
        runner = CliRunner()
        path = fixture_path("cli", "clean.md")

        result = runner.invoke(cli, ["check", "--extend-ignore", "MD999", str(path)])

        assert result.exit_code == 2
        assert "Unknown rule" in result.output
        assert "MD999" in result.output

    def test_check_ignore_all_rules_clean_exit(self) -> None:
        """Ignoring all rules results in clean exit."""
        runner = CliRunner()
        # Content that would trigger violations (MD001, MD041)
        content = "## H2 First\n\n#### H4\n"

        result = runner.invoke(
            cli,
            [
                "check",
                "--ignore",
                "MD001",
                "--ignore",
                "MD041",
                "-",
            ],
            input=content,
        )

        assert result.exit_code == 0

    def test_check_exclude_file(self, tmp_path) -> None:
        """--exclude omits matching files from results."""
        runner = CliRunner()

        (tmp_path / "keep.md").write_text("# Keep\n")
        (tmp_path / "skip.tmp.md").write_text("# H1\n\n### H3\n")  # Would trigger MD001

        result = runner.invoke(cli, ["check", "--exclude", "*.tmp.md", str(tmp_path)])

        assert result.exit_code == 0
        assert "MD001" not in result.output

    def test_check_exclude_with_show_files(self, tmp_path) -> None:
        """--exclude works with --show-files."""
        runner = CliRunner()

        (tmp_path / "keep.md").write_text("# Keep\n")
        (tmp_path / "skip.tmp.md").write_text("# Skip\n")

        result = runner.invoke(
            cli, ["check", "--show-files", "--exclude", "*.tmp.md", str(tmp_path)]
        )

        assert result.exit_code == 0
        assert "keep.md" in result.output
        assert "skip.tmp.md" not in result.output


@pytest.mark.skipif(sys.platform != "linux", reason="Requires non-UTF-8 bytes in file names")
class TestNonUtf8Filenames:
    @pytest.fixture(autouse=True)
    def _files(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.chdir(tmp_path)
        for name in ("a-\udce9.md", "z.md"):
            Path(name).write_text("---\nnumber: 1\n---\n\n# Title")

    def test_report_replaces_invalid_bytes_in_paths_and_messages(self) -> None:
        args = ["check", "-c", "MDL005.unique=['number']", "--select", "MDL005", "."]
        result = CliRunner().invoke(cli, args)

        assert result.exit_code == 1
        report = result.output_bytes.decode("utf-8")
        assert "a-\ufffd.md (1)" in report
        assert "z.md (1)" in report
        assert "also used by a-\ufffd.md" in report

    def test_show_files_preserves_bytes(self) -> None:
        result = CliRunner().invoke(cli, ["check", "--show-files", "."])

        assert result.exit_code == 0
        assert result.output_bytes == b"a-\xe9.md\nz.md\n"

    def test_diff_preserves_bytes_in_headers(self) -> None:
        result = CliRunner().invoke(cli, ["check", "--diff", "--select", "MD047", "."])

        assert result.exit_code == 1
        assert result.output_bytes.startswith(b"--- a-\xe9.md\n+++ a-\xe9.md\n")
        assert b"--- z.md\n+++ z.md\n" in result.output_bytes

    def test_json_preserves_path(self) -> None:
        result = CliRunner().invoke(cli, ["check", "--format", "json", "--select", "MD047", "."])

        assert result.exit_code == 1
        assert json.loads(result.output)["files"][0]["path"] == "a-\udce9.md"


class TestCLICheckWithConfig:
    """Integration tests for CLI options interacting with config files."""

    def test_extend_select_adds_to_config(self, tmp_path) -> None:
        """--extend-select adds to config file's select list."""
        runner = CliRunner()

        # Create config with select = ["MD001"]
        config = tmp_path / ".mdlint.toml"
        config.write_text('select = ["MD001"]\n')

        # Create test file that triggers MD001 and MD041
        test_file = tmp_path / "test.md"
        test_file.write_text("## H2 First\n\n#### H4\n")

        result = runner.invoke(
            cli,
            ["check", "--config", str(config), "--extend-select", "MD041", str(test_file)],
        )

        assert result.exit_code == 1
        assert "MD001" in result.output
        assert "MD041" in result.output

    @pytest.mark.parametrize(
        ("config", "flags", "expected"),
        [
            # Without a select list, all rules run
            ("", ["--extend-select", "MD034"], {"MD034", "MD041"}),
            ("ignore = ['MD034']", ["--extend-select", "MD034"], {"MD041"}),
            ("", ["--select", "MD001", "--extend-select", "MD034"], {"MD034"}),
            # Overrides apply before the flags
            (
                "select = ['MD001']\n[[overrides]]\nfiles = ['test.md']\nreplace_selection = true",
                ["--extend-select", "MD034"],
                {"MD034", "MD041"},
            ),
        ],
    )
    def test_extend_select_keeps_other_rules(
        self, tmp_path: Path, config: str, flags: list[str], expected: set[str]
    ) -> None:
        config_file = tmp_path / ".mdlint.toml"
        config_file.write_text(config)
        test_file = tmp_path / "test.md"
        test_file.write_text("## Changes\n\nSee https://example.com for details.\n")
        args = ["check", "--config", str(config_file), "--format", "json", *flags, str(test_file)]

        result = CliRunner().invoke(cli, args)

        violations = json.loads(result.stdout)["files"][0]["violations"]
        assert {violation["rule_id"] for violation in violations} == expected

    def test_extend_ignore_adds_to_config(self, tmp_path) -> None:
        """--extend-ignore adds to config file's ignore list."""
        runner = CliRunner()

        # Create config with ignore = ["MD001"]
        config = tmp_path / ".mdlint.toml"
        config.write_text('ignore = ["MD001"]\n')

        # Create test file that triggers MD001 and MD041
        test_file = tmp_path / "test.md"
        test_file.write_text("## H2 First\n\n#### H4\n")

        result = runner.invoke(
            cli,
            ["check", "--config", str(config), "--extend-ignore", "MD041", str(test_file)],
        )

        assert result.exit_code == 0
        assert "MD001" not in result.output
        assert "MD041" not in result.output

    def test_extend_ignore_removes_from_selection(self, tmp_path) -> None:
        """--extend-ignore removes rule from config's select list."""
        runner = CliRunner()

        # Create config with select = ["MD001", "MD041"]
        config = tmp_path / ".mdlint.toml"
        config.write_text('select = ["MD001", "MD041"]\n')

        # Create test file that triggers MD001 and MD041
        test_file = tmp_path / "test.md"
        test_file.write_text("## H2 First\n\n#### H4\n")

        result = runner.invoke(
            cli,
            ["check", "--config", str(config), "--extend-ignore", "MD041", str(test_file)],
        )

        assert result.exit_code == 1
        assert "MD001" in result.output
        assert "MD041" not in result.output

    def test_cli_select_overrides_config_select(self, tmp_path) -> None:
        """--select completely replaces config file's select list."""
        runner = CliRunner()

        # Create config with select = ["MD001", "MD041"]
        config = tmp_path / ".mdlint.toml"
        config.write_text('select = ["MD001", "MD041"]\n')

        # Create test file that triggers MD001, MD041, MD003
        test_file = tmp_path / "test.md"
        test_file.write_text("## H2 First\n\n#### H4\n\nHeading\n======\n")

        result = runner.invoke(
            cli, ["check", "--config", str(config), "--select", "MD003", str(test_file)]
        )

        assert result.exit_code == 1
        assert "MD003" in result.output
        assert "MD001" not in result.output
        assert "MD041" not in result.output

    def test_cli_select_with_config_ignore(self, tmp_path) -> None:
        """CLI --select replaces config select, but config ignore still applies."""
        runner = CliRunner()

        # Create config with select = ["MD001"] and ignore = ["MD041"]
        config = tmp_path / ".mdlint.toml"
        config.write_text('select = ["MD001"]\nignore = ["MD041"]\n')

        # Create test file that triggers MD041 and MD003
        test_file = tmp_path / "test.md"
        test_file.write_text("## H2 First\n\nHeading\n======\n")

        # CLI select overrides config select, but config ignore still applies
        result = runner.invoke(
            cli,
            [
                "check",
                "--config",
                str(config),
                "--select",
                "MD041",
                "--select",
                "MD003",
                str(test_file),
            ],
        )

        assert result.exit_code == 1
        assert "MD003" in result.output
        assert "MD041" not in result.output  # Still ignored by config

    def test_config_exclude_omits_files(self, tmp_path) -> None:
        """Config exclude list omits matching files from results."""
        runner = CliRunner()

        config = tmp_path / ".mdlint.toml"
        config.write_text('exclude = ["*.tmp.md"]\n')

        (tmp_path / "keep.md").write_text("# Keep\n")
        (tmp_path / "skip.tmp.md").write_text("# H1\n\n### H3\n")  # Would trigger MD001

        result = runner.invoke(cli, ["check", "--config", str(config), str(tmp_path)])

        assert result.exit_code == 0
        assert "MD001" not in result.output

    def test_config_exclude_directory(self, tmp_path) -> None:
        """Config exclude list omits directory contents."""
        runner = CliRunner()

        subdir = tmp_path / "generated"
        subdir.mkdir()
        (subdir / "out.md").write_text("# H1\n\n### H3\n")  # Would trigger MD001
        (tmp_path / "keep.md").write_text("# Keep\n")

        config = tmp_path / ".mdlint.toml"
        config.write_text(f"exclude = ['{subdir}']\n")

        result = runner.invoke(cli, ["check", "--config", str(config), str(tmp_path)])

        assert result.exit_code == 0
        assert "MD001" not in result.output

    def test_cli_exclude_overrides_config_exclude(self, tmp_path) -> None:
        """--exclude replaces config exclude list entirely."""
        runner = CliRunner()

        subdir = tmp_path / "generated"
        subdir.mkdir()
        (subdir / "out.md").write_text("# H1\n\n### H3\n")  # Would trigger MD001
        (tmp_path / "keep.md").write_text("# Keep\n")
        (tmp_path / "skip.tmp.md").write_text("# H1\n\n### H3\n")  # Would trigger MD001

        # Config excludes the directory, CLI --exclude replaces with glob pattern
        config = tmp_path / ".mdlint.toml"
        config.write_text(f"exclude = ['{subdir}']\n")

        result = runner.invoke(
            cli, ["check", "--config", str(config), "--exclude", "*.tmp.md", str(tmp_path)]
        )

        # skip.tmp.md excluded by CLI, but generated/out.md is NOT excluded
        # (CLI replaced config exclude)
        assert result.exit_code == 1
        assert "MD001" in result.output

    def test_extend_exclude_adds_to_config(self, tmp_path) -> None:
        """--extend-exclude adds to config exclude list."""
        runner = CliRunner()

        subdir = tmp_path / "generated"
        subdir.mkdir()
        (subdir / "out.md").write_text("# H1\n\n### H3\n")  # Would trigger MD001
        (tmp_path / "keep.md").write_text("# Keep\n")
        (tmp_path / "skip.tmp.md").write_text("# H1\n\n### H3\n")  # Would trigger MD001

        # Config excludes the directory
        config = tmp_path / ".mdlint.toml"
        config.write_text(f"exclude = ['{subdir}']\n")

        # --extend-exclude adds glob pattern on top
        result = runner.invoke(
            cli,
            [
                "check",
                "--config",
                str(config),
                "--extend-exclude",
                "*.tmp.md",
                str(tmp_path),
            ],
        )

        # Both generated/out.md and skip.tmp.md are excluded
        assert result.exit_code == 0
        assert "MD001" not in result.output

    def test_extend_exclude_without_config(self, tmp_path) -> None:
        """--extend-exclude works when config has no exclude list."""
        runner = CliRunner()

        (tmp_path / "keep.md").write_text("# Keep\n")
        (tmp_path / "skip.tmp.md").write_text("# H1\n\n### H3\n")  # Would trigger MD001

        result = runner.invoke(cli, ["check", "--extend-exclude", "*.tmp.md", str(tmp_path)])

        assert result.exit_code == 0
        assert "MD001" not in result.output


@pytest.mark.skipif(
    sys.platform == "win32" or os.geteuid() == 0, reason="Requires enforced directory permissions"
)
class TestUnreadableDirectories:
    @pytest.fixture(autouse=True)
    def locked(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
        monkeypatch.chdir(tmp_path)
        Path("a.md").write_text("# A\n")
        Path("z.md").write_text("# Z\n")
        locked = tmp_path / "locked"
        locked.mkdir()
        (locked / "b.md").write_text("# B\n")
        locked.chmod(0)
        yield locked
        locked.chmod(0o700)

    def check(self, *args: str) -> tuple[int, dict[str, str | None]]:
        """The exit code and the error of each reported file."""
        result = CliRunner().invoke(cli, ["check", "--format", "json", *args])
        files = json.loads(result.stdout)["files"]
        return result.exit_code, {file["path"]: file["error"] for file in files}

    @pytest.mark.parametrize("flags", [[], ["--fix"]])
    def test_reported_as_error(self, flags: list[str]) -> None:
        exit_code, errors = self.check(*flags, ".")

        assert exit_code == 2
        assert list(errors) == ["locked"]
        assert "Permission denied" in (errors["locked"] or "")

    def test_other_files_are_linted(self) -> None:
        Path("z.md").write_text("# Z\n# Z\n")

        exit_code, errors = self.check(".")

        assert exit_code == 1
        assert list(errors) == ["locked", "z.md"]

    def test_reported_once_for_overlapping_paths(self) -> None:
        result = CliRunner().invoke(cli, ["check", ".", "."])

        assert result.exit_code == 2
        assert "errors in 1 file (3 files checked)" in result.stdout

    @pytest.mark.parametrize("pattern", ["locked", "lock*"])
    def test_excluded(self, pattern: str) -> None:
        assert self.check("--exclude", pattern, ".") == (0, {})

    def test_exclude_pattern_below_it(self) -> None:
        exit_code, errors = self.check("--exclude", "locked/*", ".")

        assert exit_code == 2
        assert list(errors) == ["locked"]

    def test_file_below_it(self) -> None:
        result = CliRunner().invoke(cli, ["check", "locked/b.md"])

        assert result.exit_code == 2
        assert result.stderr == "Error: no such file or directory: locked/b.md\n"

    def test_show_files(self) -> None:
        result = CliRunner().invoke(cli, ["check", "--show-files", "."])

        assert result.exit_code == 2
        assert result.stdout == "a.md\nz.md\n"
        assert "Permission denied" in result.stderr

    def test_directory_that_can_only_be_listed(self, locked: Path) -> None:
        """Its files are found, but nothing about them can be read, not even their type."""
        locked.chmod(0o700)
        (locked / "notes.txt").touch()
        locked.chmod(0o400)

        exit_code, errors = self.check(".")

        assert exit_code == 2
        assert list(errors) == ["locked/b.md"]
        assert "Permission denied" in (errors["locked/b.md"] or "")


class TestCLIConfigErrors:
    """Invalid configuration exits 2 with a one-line message instead of a traceback."""

    @pytest.mark.parametrize(
        ("toml", "message"),
        [
            ("[rules.MD013]\nstern = true\n", "rules.MD013.stern: Unknown option"),
            ("[rules.MD013]\nline-length = 100\n", "did you mean line_length?"),
            ("[rules]\nMD013 = false\n", "rules.MD013: Expected a table of options"),
            ("[rules.MD022]\nlines_above = [1,2,1,1,1,1]\n", "Expected an integer"),
            (
                '[rules.MD033]\nallowed_elements = "br, img"\n',
                'write it as allowed_elements = ["br", "img"]',
            ),
            ('[rules.MD029]\nstyle = "one-or-ordered"\n', "rules.MD029.style: Expected one of"),
            ('[rules.MD060]\nstyle = "aligned-no-space"\n', "rules.MD060.style: Expected one of"),
            ("[rules.MD999]\nfoo = 1\n", "rules.MD999: Unknown rule"),
            ('select = ["line-lenght"]\n', "select: Unknown rule(s): line-lenght"),
            ('selct = ["MD001"]\n', "selct: Unknown option"),
            ("[rules.MD013\n", "Invalid TOML"),
        ],
    )
    def test_config_file_error(self, tmp_path, toml: str, message: str) -> None:
        runner = CliRunner()
        config = tmp_path / ".mdlint.toml"
        config.write_text(toml)
        path = fixture_path("cli", "clean.md")

        result = runner.invoke(cli, ["check", "--config", str(config), str(path)])

        assert result.exit_code == 2
        assert result.output.startswith(f"Error: {config}: ")
        assert message in result.output
        assert len(result.output.splitlines()) == 1

    def test_discovered_config_error(self, tmp_path, monkeypatch) -> None:
        """Errors in an automatically discovered config file are reported the same way."""
        runner = CliRunner()
        (tmp_path / ".mdlint.toml").write_text("[rules.MD013]\nstern = true\n")
        monkeypatch.chdir(tmp_path)
        path = fixture_path("cli", "clean.md")

        result = runner.invoke(cli, ["check", str(path)])

        assert result.exit_code == 2
        assert "rules.MD013.stern: Unknown option" in result.output

    def test_inline_config_error(self) -> None:
        runner = CliRunner()
        path = fixture_path("cli", "clean.md")

        result = runner.invoke(cli, ["check", "--config", "MD013.line_length=[", str(path)])

        assert result.exit_code == 2
        assert result.output.startswith("Error: <inline>: Invalid TOML")

    def test_missing_config_file(self) -> None:
        """A --config value without '=' that is not a file is a missing file, not inline TOML."""
        runner = CliRunner()
        path = fixture_path("cli", "clean.md")

        result = runner.invoke(cli, ["check", "--config", "missing.toml", str(path)])

        assert result.exit_code == 2
        assert result.output == "Error: Config file not found: missing.toml\n"

    def test_inline_config_still_applies(self) -> None:
        runner = CliRunner()

        result = runner.invoke(
            cli,
            ["check", "--config", "MD013.line_length=10", "-"],
            input="# T\n\nA long paragraph of text.\n",
        )

        assert result.exit_code == 1
        assert "MD013" in result.output

    def test_repeated_inline_configs_merge(self) -> None:
        runner = CliRunner()
        options = ["-c", "MD051.ignore_case=true", "-c", "MD051.ignored_pattern='^zzz'"]

        result = runner.invoke(
            cli,
            ["check", "--select", "MD051", *options, "-"],
            input="# Missing\n\n[a](#MISSING)\n[b](#zzz)\n",
        )

        assert result.exit_code == 0, result.output


class TestCLIInvalidPyproject:
    """A pyproject.toml found by the search that is not valid TOML."""

    @pytest.fixture(autouse=True)
    def _project(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        (tmp_path / ".mdlint.toml").write_text("select = ['MD034']\n")
        (tmp_path / "project").mkdir()
        monkeypatch.chdir(tmp_path / "project")
        Path("test.md").write_text("## Changes\n\nSee https://example.com for details.\n")

    @pytest.mark.parametrize(
        ("content", "message"),
        [
            (b"[tool.mdlint]\nignore = [MD041]\n", "Invalid value (at line 2, column 11)"),
            (b"[tool.mdlint]\n[tool.other]\nkey = x\n", "Invalid value (at line 3, column 7)"),
            (b"# caf\xe9\n[tool.mdlint]\n", "'utf-8' codec can't decode byte 0xe9"),
        ],
    )
    def test_with_mdlint_section(self, content: bytes, message: str) -> None:
        pyproject = Path("pyproject.toml").resolve()
        pyproject.write_bytes(content)

        result = CliRunner().invoke(cli, ["check", "test.md"])

        assert result.exit_code == 2
        assert result.stdout == ""
        assert result.stderr.startswith(f"Error: {pyproject}: Invalid TOML: {message}")

    @pytest.mark.parametrize("content", [b"[tool.other]\nkey = x\n", b"# caf\xe9\n"])
    def test_without_mdlint_section(self, content: bytes) -> None:
        """The config file above it is used."""
        Path("pyproject.toml").write_bytes(content)

        result = CliRunner().invoke(cli, ["check", "test.md"])

        assert result.exit_code == 1
        assert "MD034" in result.output
        assert "MD041" not in result.output


class TestCLILimits:
    """Turning on a rule that needs a limit with a flag is an error if no limit is set."""

    @pytest.mark.parametrize("flag", ["--select", "--extend-select"])
    def test_missing_limit(self, flag: str) -> None:
        args = ["check", "--config", "exclude=[]", flag, "max-length", "-"]

        result = CliRunner().invoke(cli, args, input="# Title\n\nText\n")

        assert result.exit_code == 2
        assert result.stderr.startswith("Error: MDL006 (max-length): Set at least one of")

    def test_ignored_rule_needs_no_limit(self) -> None:
        args = ["check", "--config", "exclude=[]", "--select", "MDL006", "--ignore", "MDL006", "-"]

        result = CliRunner().invoke(cli, args, input="# Title\n\nText\n")

        assert result.exit_code == 0

    def test_with_limit(self) -> None:
        args = ["check", "--config", "max-length.max_lines=2", "--select", "max-length", "-"]

        result = CliRunner().invoke(cli, args, input="# Title\n\nText\n")

        assert result.exit_code == 1
        assert "MDL006" in result.output


class TestCLIRuleNames:
    """Rules can be referred to by ID or name, in any case."""

    @pytest.fixture(autouse=True)
    def _no_project_config(self, monkeypatch) -> None:
        monkeypatch.setattr("mdlint.config.find_config_file", lambda start_dir=None: None)

    @pytest.mark.parametrize("flag", ["--select", "--extend-select"])
    @pytest.mark.parametrize("name", ["heading-increment", "md001", "HEADING-INCREMENT"])
    def test_select_by_name(self, flag: str, name: str) -> None:
        runner = CliRunner()

        result = runner.invoke(cli, ["check", flag, name, "-"], input="## H2\n\n#### H4\n")

        assert result.exit_code == 1
        assert "MD001" in result.output

    @pytest.mark.parametrize("flag", ["--ignore", "--extend-ignore"])
    def test_ignore_by_name(self, flag: str) -> None:
        runner = CliRunner()

        result = runner.invoke(
            cli,
            ["check", "--select", "MD001", flag, "heading-increment", "-"],
            input="# H1\n\n### H3\n",
        )

        assert result.exit_code == 0

    def test_config_select_by_name(self, tmp_path) -> None:
        runner = CliRunner()
        config = tmp_path / ".mdlint.toml"
        config.write_text('select = ["line-length"]\n\n[rules.line-length]\nline_length = 10\n')

        result = runner.invoke(
            cli, ["check", "--config", str(config), "-"], input="# T\n\nA long paragraph of text.\n"
        )

        assert result.exit_code == 1
        assert "MD013" in result.output

    def test_config_rule_section_lowercase(self, tmp_path) -> None:
        runner = CliRunner()
        config = tmp_path / ".mdlint.toml"
        config.write_text("[rules.md013]\nline_length = 10\n")

        result = runner.invoke(
            cli, ["check", "--config", str(config), "-"], input="# T\n\nA long paragraph of text.\n"
        )

        assert result.exit_code == 1
        assert "MD013" in result.output


class TestCLIStdin:
    """Tests for reading content from stdin."""

    @pytest.fixture(autouse=True)
    def _no_project_config(self, monkeypatch) -> None:
        monkeypatch.setattr("mdlint.config.find_config_file", lambda start_dir=None: None)

    @pytest.mark.parametrize("fix", [False, True])
    def test_invalid_utf8(self, fix: bool) -> None:
        runner = CliRunner()
        args = ["check", "--fix", "-"] if fix else ["check", "-"]

        result = runner.invoke(cli, args, input=b"# Title\n\ncaf\xe9\n")

        assert result.exit_code == 2
        assert result.stdout == ""
        assert result.stderr.startswith("Error: <stdin>: ")
        assert len(result.stderr.splitlines()) == 1

    def test_fix_keeps_crlf_when_stdout_translates_newlines(self, monkeypatch) -> None:
        """Fixed output is written as bytes, so a text-mode stdout cannot double the CRs."""
        content = fixture_path("cli", "clean.md").read_bytes().replace(b"\n", b"\r\n")
        output = io.BytesIO()
        # Text-mode stdout on Windows writes every "\n" as "\r\n".
        stdout = io.TextIOWrapper(output, encoding="utf-8", newline="\r\n", write_through=True)
        monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(content), encoding="utf-8"))
        monkeypatch.setattr(sys, "stdout", stdout)

        with pytest.raises(SystemExit) as exit_info:
            cli.main(["check", "--fix", "-"])

        assert exit_info.value.code == 0
        assert output.getvalue() == content


class TestCLIRule:
    """Integration tests for mdlint rule command."""

    def test_rule_list_all(self) -> None:
        """List all available rules."""
        runner = CliRunner()

        result = runner.invoke(cli, ["rule"])

        assert result.exit_code == 0
        assert "MD001" in result.output
        assert "MD005" in result.output
        assert "heading-increment" in result.output

    def test_rule_single_rule(self) -> None:
        """Show documentation for a single rule."""
        runner = CliRunner()

        result = runner.invoke(cli, ["rule", "MD001"])

        assert result.exit_code == 0
        assert "MD001" in result.output
        assert "heading-increment" in result.output

    def test_rule_single_rule_lowercase(self) -> None:
        """Show documentation for a rule with lowercase ID."""
        runner = CliRunner()

        result = runner.invoke(cli, ["rule", "md001"])

        assert result.exit_code == 0
        assert "MD001" in result.output

    def test_rule_numeric_id(self) -> None:
        """Show documentation for a rule using numeric ID."""
        runner = CliRunner()

        result = runner.invoke(cli, ["rule", "1"])

        assert result.exit_code == 0
        assert "MD001" in result.output
        assert "heading-increment" in result.output

    def test_rule_invalid_id(self) -> None:
        """Error for unknown rule ID."""
        runner = CliRunner()

        result = runner.invoke(cli, ["rule", "MD999"])

        assert result.exit_code == 2
        assert "Unknown rule" in result.output

    def test_rule_unknown_name(self) -> None:
        """Error for a name that matches no rule ID or name."""
        runner = CliRunner()

        result = runner.invoke(cli, ["rule", "foobar"])

        assert result.exit_code == 2
        assert "Unknown rule 'foobar'" in result.output

    @pytest.mark.parametrize("name", ["line-length", "Line-Length"])
    def test_rule_by_name(self, name: str) -> None:
        """Show documentation for a rule looked up by name."""
        runner = CliRunner()

        result = runner.invoke(cli, ["rule", name])

        assert result.exit_code == 0
        assert "MD013: line-length" in result.output

    @pytest.mark.parametrize(
        ("rule_id", "expected"),
        [
            ("md1", "MD001: heading-increment"),
            ("MD01", "MD001: heading-increment"),
            ("mdl1", "MDL001: unused-suppression"),
            ("MDL0001", "MDL001: unused-suppression"),
            ("2", "MDL002: relative-links"),  # There is no MD002
            ("INCREMENT", "MD001: heading-increment"),
        ],
    )
    def test_rule_loose_reference(self, rule_id: str, expected: str) -> None:
        """Show a rule for a loose ID, a number that only an MDL rule has, or part of a name."""
        runner = CliRunner()

        result = runner.invoke(cli, ["rule", rule_id])

        assert result.exit_code == 0
        assert result.output.startswith(expected)
        assert "Also:" not in result.output

    @pytest.mark.parametrize("args", [["1"], ["001"], ["1", "--show-examples"]])
    def test_rule_number_of_two_rules(self, args: list[str]) -> None:
        """A number shared by an MD and an MDL rule shows the MD rule and points to the other."""
        runner = CliRunner()

        result = runner.invoke(cli, ["rule", *args])

        assert result.exit_code == 0
        assert result.output.startswith("MD001: heading-increment")
        assert result.output.endswith("Also: MDL001 unused-suppression (mdlint rule mdl001)\n")
        assert ("─ Invalid ─" in result.output) == ("--show-examples" in args)

    def test_rule_partial_name_of_several_rules(self) -> None:
        """List the rules whose names contain the argument."""
        runner = CliRunner()

        result = runner.invoke(cli, ["rule", "table"])

        assert result.exit_code == 0
        assert result.output.startswith("Rules matching 'table':\n")
        assert re.findall(r"^  (MDL?\d+)", result.output, re.MULTILINE) == [
            "MD055",
            "MD056",
            "MD058",
            "MD060",
        ]
        assert "table-pipe-style      Table pipe style should be consistent" in result.output

    def test_rule_suggests_close_names(self) -> None:
        """An unknown name is still an error, with the closest names as a hint."""
        runner = CliRunner()

        result = runner.invoke(cli, ["rule", "line-lenght"])

        assert result.exit_code == 2
        assert result.stdout == ""
        assert "Unknown rule 'line-lenght'" in result.stderr
        assert "Did you mean: line-length" in result.stderr

    @pytest.mark.parametrize("rule_id", ["", "  "])
    def test_rule_empty_reference(self, rule_id: str) -> None:
        """An empty argument, such as an unset shell variable, does not match every rule."""
        runner = CliRunner()

        result = runner.invoke(cli, ["rule", rule_id])

        assert result.exit_code == 2
        assert f"Unknown rule '{rule_id}'" in result.stderr

    def test_rule_with_parameters(self) -> None:
        """Show rule with configurable parameters."""
        runner = CliRunner()

        result = runner.invoke(cli, ["rule", "MD003"])

        assert result.exit_code == 0
        assert "MD003" in result.output
        assert "style" in result.output

    def test_rule_shows_parameter_options(self) -> None:
        """Show available options for Literal-typed parameters with descriptions."""
        runner = CliRunner()

        result = runner.invoke(cli, ["rule", "MD003"])

        assert result.exit_code == 0
        assert "default: consistent" in result.output
        # When option_descriptions are provided, options are shown with descriptions
        assert "options:" in result.output
        assert "atx" in result.output
        assert "atx_closed" in result.output
        assert "setext" in result.output
        assert "consistent" in result.output


class TestCLIOutputWidth:
    """Integration tests for how output adapts to the terminal width."""

    @pytest.fixture(autouse=True)
    def _no_project_config(self, monkeypatch) -> None:
        """Prevent tests from picking up the project's .mdlint.toml."""
        monkeypatch.setattr("mdlint.config.find_config_file", lambda start_dir=None: None)

    @pytest.mark.parametrize(
        "args",
        [
            ["--help"],
            ["check", "--help"],
            ["rule", "--help"],
            ["check", "--no-such-option"],
            ["rule", "MD001", "--show-examples"],
        ],
    )
    @pytest.mark.parametrize(("columns", "expected_width"), [(60, 60), (200, 120)])
    def test_boxed_output_fits_terminal_up_to_max_width(
        self, args: list[str], columns: int, expected_width: int
    ) -> None:
        """Help, usage errors and rule docs fit narrow terminals but stop at 120 columns."""
        runner = CliRunner(env={"COLUMNS": str(columns)})

        result = runner.invoke(cli, args)

        widest = max(len(line) for line in result.output.splitlines())
        # Rich draws one column narrower on legacy Windows consoles, to avoid their auto-wrap
        assert expected_width - 1 <= widest <= expected_width

    def test_check_results_never_wrapped(self, tmp_path) -> None:
        """Each result stays on one line, so long paths survive narrow terminals and pipes."""
        test_file = tmp_path / ("a-long-directory-name-" * 3) / "document.md"
        test_file.parent.mkdir()
        test_file.write_text(load_fixture("cli", "with_violations.md"))
        runner = CliRunner(env={"COLUMNS": "40"})

        result = runner.invoke(cli, ["check", str(test_file)])

        lines = result.output.splitlines()
        assert f"{test_file} (2)" in lines
        assert "6:1  MD004  List marker style: expected dash, found asterisk" in lines
        assert "✘ Found 2 violations in 1 file (1 file checked)" in lines


class TestCLIEncoding:
    """Output in an encoding that lacks characters to print, as in a pipe on Windows.

    CliRunner captures output as UTF-8, so these tests start a process.
    """

    CONFIG = "MDL003.patterns=[{pattern='日本', hint='请 hint'}]"

    @pytest.fixture(autouse=True)
    def _files(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.chdir(tmp_path)
        Path("clean.md").write_text("# Title\n")
        Path("中文.md").write_bytes("# Title\n\nA 日本 \n".encode())

    @staticmethod
    def run(encoding: str, *args: str, stdin: bytes = b"") -> subprocess.CompletedProcess[bytes]:
        """Run the installed command with an encoding for its output."""
        script = (
            "from importlib.metadata import entry_points\n"
            "entry_points(group='console_scripts', name='mdlint')['mdlint'].load()()\n"
        )
        return subprocess.run(
            [sys.executable, "-c", script, *args],
            input=stdin,
            capture_output=True,
            env={**os.environ, "PYTHONIOENCODING": encoding},
        )

    def check(
        self, encoding: str, *args: str, stdin: bytes = b""
    ) -> subprocess.CompletedProcess[bytes]:
        return self.run(encoding, "check", "--config", self.CONFIG, *args, stdin=stdin)

    @pytest.mark.parametrize("encoding", ["cp1252", "cp932", "ascii:surrogateescape"])
    @pytest.mark.parametrize(
        ("args", "exit_code"),
        [
            (["check", "clean.md"], 0),
            (["check", "中文.md"], 1),
            (["check", "--show-context", "中文.md"], 1),
            (["check", "--diff", "中文.md"], 1),
            (["check", "--fix", "中文.md"], 0),
            (["rule", "MD026", "--show-examples"], 0),
        ],
    )
    def test_exit_code(self, encoding: str, args: list[str], exit_code: int) -> None:
        result = self.run(encoding, *args)

        assert (result.returncode, result.stderr) == (exit_code, b"")

    def test_report(self) -> None:
        """A character that the encoding lacks is escaped, and the summary has no symbol."""
        result = self.check("cp1252", "--select", "MDL003", ".")

        assert result.stdout.decode("cp1252").splitlines() == [
            r"\u4e2d\u6587.md (1)",
            r"3:3  MDL003  Text matches the forbidden pattern '\u65e5\u672c'",
            r"             \u8bf7 hint",
            "",
            "Found 1 violation in 1 file (2 files checked)",
        ]

    @pytest.mark.parametrize(
        "args", [["--format", "json", "."], ["--format", "junit", "."], ["--show-files", "."]]
    )
    def test_output_for_programs(self, args: list[str]) -> None:
        """Output that other programs read does not depend on the encoding."""
        result = self.check("cp1252", *args)

        assert result.stdout == self.check("utf-8", *args).stdout

    def test_diff(self) -> None:
        result = self.check("cp1252", "--diff", "中文.md")

        expected = "--- 中文.md\n+++ 中文.md\n@@ -1,3 +1,3 @@\n # Title\n \n-A 日本 \n+A 日本\n"
        assert result.stdout.startswith(expected.encode())

    def test_fix_stdin(self) -> None:
        result = self.check("cp1252", "--fix", "-", stdin="# Title\n\n中文 \n".encode())

        assert (result.returncode, result.stdout) == (0, "# Title\n\n中文\n".encode())

    def test_no_stdout(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """sys.stdout is None if the process starts with stdout closed."""
        monkeypatch.setattr(sys, "stdout", None)

        with pytest.raises(SystemExit) as error:
            cli.main(["check", "clean.md"])

        assert error.value.code == 0


@pytest.mark.skipif(sys.version_info < (3, 15), reason="lazy imports need Python 3.15")
class TestCLIStartup:
    """Tests for CLI startup imports."""

    @pytest.mark.parametrize(
        "module", ["rich.markdown", "rich.syntax", "concurrent.futures", "difflib"]
    )
    def test_check_single_file_skips_unused_imports(self, module: str) -> None:
        """Checking one file does not load modules it has no use for."""
        path = fixture_path("cli", "clean.md")
        script = (
            "import sys\n"
            "from mdlint.cli import cli\n"
            "try:\n"
            "    cli(sys.argv[2:])\n"
            "except SystemExit as e:\n"
            "    print(e.code, sys.argv[1] in sys.modules)\n"
        )

        result = subprocess.run(
            [sys.executable, "-c", script, module, "check", "--config", "ignore = []", str(path)],
            capture_output=True,
            text=True,
        )

        assert result.stdout.splitlines()[-1:] == ["0 False"], result.stderr


class TestOverrides:
    """Settings that apply to some paths only."""

    @pytest.fixture
    def project(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
        """Both directories hold a line longer than 80 characters and a trailing space."""
        for name in ("docs", "generated"):
            (tmp_path / name).mkdir()
            (tmp_path / name / "a.md").write_text(f"# Title\n\n{'word ' * 18}\n")
        (tmp_path / ".mdlint.toml").write_text(
            "select = ['MD009', 'MD013']\n\n"
            "[[overrides]]\nfiles = ['docs/*.md']\n"
            "[overrides.rules.MD013]\nline_length = 100\n\n"
            "[[overrides]]\nfiles = ['generated']\nignore = ['MD009']\n"
        )
        monkeypatch.chdir(tmp_path)
        return tmp_path

    @staticmethod
    def check(*args: str, stdin: str | None = None) -> dict[str, list[str]]:
        """The IDs of the rules reported for each file that has violations."""
        result = CliRunner().invoke(cli, ["check", "--format", "json", *args], input=stdin)
        return {
            Path(f["path"]).as_posix(): [v["rule_id"] for v in f["violations"]]
            for f in json.loads(result.output)["files"]
        }

    def test_check(self, project: Path) -> None:
        assert self.check("docs", "generated") == {
            "docs/a.md": ["MD009"],
            "generated/a.md": ["MD013"],
        }

    def test_flags_apply_last(self, project: Path) -> None:
        assert self.check("--ignore", "MD013", "docs", "generated") == {
            "docs/a.md": ["MD009"],
            "generated/a.md": ["MD009"],
        }

    def test_stdin_uses_top_level_settings(self, project: Path) -> None:
        content = (project / "docs" / "a.md").read_text()
        config = "select=['MD009', 'MD013']\noverrides=[{files=['*'], ignore=['MD013']}]"

        reported = self.check("--config", config, "-", stdin=content)

        assert sorted(reported["<stdin>"]) == ["MD009", "MD013"]

    @pytest.mark.parametrize("mode", [[], ["--fix"]])
    def test_unused_directives(self, project: Path, mode: list[str]) -> None:
        """A directive is only judged by the rules that run on its file."""
        for name in ("docs", "generated"):
            (project / name / "a.md").write_text("<!-- mdlint: disable MD009 -->\n\n# Title\n")

        reported = self.check(*mode, "--extend-select", "MDL001", "docs", "generated")

        assert reported == {"docs/a.md": ["MDL001"]}

    def test_verbose_mentions_overrides(self, project: Path) -> None:
        result = CliRunner().invoke(cli, ["check", "--verbose", "docs"])

        assert "Linting with these rules enabled (before overrides): MD009, MD013" in result.output

    def test_fix(self, project: Path) -> None:
        before = (project / "generated" / "a.md").read_text()

        self.check("--fix", "docs", "generated")

        assert (project / "docs" / "a.md").read_text() == before.replace(" \n", "\n")
        assert (project / "generated" / "a.md").read_text() == before

    def test_worker_processes(self, project: Path) -> None:
        """Enough files to be checked in parallel, where the settings are pickled."""
        for i in range(Linter._PARALLEL_THRESHOLD):
            (project / "docs" / f"{i}.md").write_text(f"# Title\n\n{'word' * 22}\n")

        reported = self.check("--extend-ignore", "MD009", "docs", "generated")

        assert reported == {"generated/a.md": ["MD013"]}

    def test_invalid_override(self, project: Path) -> None:
        (project / ".mdlint.toml").write_text("[[overrides]]\nignore = ['MD009']\n")

        result = CliRunner().invoke(cli, ["check", "docs"])

        assert result.exit_code == 2
        assert "overrides[0].files: Expected at least one" in result.output


class TestExcludePaths:
    """What `exclude` patterns that contain a path are relative to."""

    @pytest.fixture
    def project(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
        for name in ("a.md", "docs/a.md", "docs/drafts/b.md", "docs/old/c.md"):
            (tmp_path / name).parent.mkdir(exist_ok=True)
            (tmp_path / name).write_text("# Title\n")
        (tmp_path / ".mdlint.toml").write_text("exclude = ['docs/drafts', 'docs/old/*.md']\n")
        monkeypatch.chdir(tmp_path / "docs")
        return tmp_path

    @staticmethod
    def files(*args: str) -> list[str]:
        """The files that would be linted."""
        result = CliRunner().invoke(cli, ["check", "--show-files", *args])
        assert result.exit_code == 0, result.output
        return [Path(line).as_posix() for line in result.output.splitlines()]

    def test_config_from_root(self, project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.chdir(project)

        assert self.files() == ["a.md", "docs/a.md"]

    @pytest.mark.parametrize(
        ("path", "expected"),
        [
            (".", ["a.md"]),
            ("..", ["../a.md", "../docs/a.md"]),
            ("drafts/b.md", []),
            ("old/c.md", []),
        ],
    )
    def test_config_from_a_subdirectory(
        self, project: Path, path: str, expected: list[str]
    ) -> None:
        assert self.files(path) == expected

    def test_config_with_absolute_path(self, project: Path) -> None:
        assert self.files(str(project / "docs")) == [(project / "docs" / "a.md").as_posix()]

    def test_inline_config_is_relative_to_current_directory(self, project: Path) -> None:
        assert self.files("--config", "exclude=['drafts', 'old/*.md']") == ["a.md"]

    @pytest.mark.parametrize("pattern", ["drafts", "drafts/*.md"])
    def test_flags_are_relative_to_current_directory(self, project: Path, pattern: str) -> None:
        assert self.files("--exclude", pattern) == ["a.md", "old/c.md"]
        assert self.files("--exclude", f"docs/{pattern}") == ["a.md", "drafts/b.md", "old/c.md"]

    def test_extend_exclude_keeps_config_patterns(self, project: Path) -> None:
        assert self.files("--extend-exclude", "a.md") == []
        assert self.files("--extend-exclude", "docs/a.md") == ["a.md"]

    def test_both_flags(self, project: Path) -> None:
        assert self.files("--exclude", "drafts", "--extend-exclude", "a.md") == ["old/c.md"]

    @pytest.mark.parametrize("path", ["drafts/b.md", "."])
    def test_no_exclude_lints_config_excluded_files(self, project: Path, path: str) -> None:
        (project / "docs/drafts/b.md").write_text("# H1\n\n### H3\n")
        runner = CliRunner()
        assert runner.invoke(cli, ["check", path]).exit_code == 0

        result = runner.invoke(cli, ["check", "--no-exclude", path])
        assert result.exit_code == 1
        assert "MD001" in result.output

    @pytest.mark.parametrize("flag", ["--exclude", "--extend-exclude"])
    def test_no_exclude_keeps_cli_patterns(self, project: Path, flag: str) -> None:
        assert self.files("--no-exclude", flag, "a.md") == ["drafts/b.md", "old/c.md"]

    def test_no_exclude_respects_gitignore(self, project: Path) -> None:
        (project / ".git").mkdir()
        (project / ".gitignore").write_text("old/\n")

        assert self.files("--no-exclude") == ["a.md", "drafts/b.md"]
        assert self.files("--no-exclude", "--no-ignore") == ["a.md", "drafts/b.md", "old/c.md"]


class TestUniqueFrontMatter:
    """The `unique` option of MDL005, which compares files with each other."""

    @pytest.fixture
    def project(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
        """ADRs 1 and 1 collide. The RFC has its own numbers, and notes have no setting."""
        (tmp_path / ".mdlint.toml").write_text(
            "select = ['MDL005']\nexclude = ['adr/drafts']\n\n"
            "[[overrides]]\nfiles = ['adr']\n"
            "rules.MDL005 = { unique = ['number'], keys.number.type = 'int' }\n\n"
            "[[overrides]]\nfiles = ['rfc']\nrules.MDL005.unique = ['number']\n"
        )
        self.write(tmp_path / "adr" / "a.md", "1")
        self.write(tmp_path / "adr" / "b.md", "0001")
        self.write(tmp_path / "adr" / "c.md", "2")
        self.write(tmp_path / "rfc" / "a.md", "1")
        self.write(tmp_path / "notes" / "a.md", "1")
        monkeypatch.chdir(tmp_path)
        return tmp_path

    @staticmethod
    def write(path: Path, number: str) -> None:
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(f"---\nnumber: {number}\n---\n\n# Title\n")

    @staticmethod
    def check(*args: str) -> dict[str, list[str]]:
        """The messages for each file that has violations."""
        result = CliRunner().invoke(cli, ["check", "--format", "json", *args])
        return {
            Path(f["path"]).as_posix(): [v["message"].replace("\\", "/") for v in f["violations"]]
            for f in json.loads(result.output)["files"]
        }

    @pytest.mark.parametrize("mode", [[], ["--fix"]])
    def test_every_duplicate_is_reported(self, project: Path, mode: list[str]) -> None:
        assert self.check(*mode) == {
            "adr/a.md": ["number `1` is also used by adr/b.md"],
            "adr/b.md": ["number `0001` is also used by adr/a.md"],
        }

    def test_collision_with_file_that_is_not_linted(self, project: Path) -> None:
        assert self.check("adr/a.md", "adr/c.md", "rfc/a.md", "notes/a.md") == {
            "adr/a.md": ["number `1` is also used by adr/b.md"]
        }

    def test_from_a_subdirectory(self, project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.write(project / "adr" / "sub" / "d.md", "2")
        monkeypatch.chdir(project / "adr" / "sub")

        assert self.check() == {"d.md": ["number `2` is also used by ../../adr/c.md"]}

    def test_excluded_files_from_a_subdirectory(
        self, project: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """`exclude` patterns are relative to the config file, as the compared files are."""
        self.write(project / "adr" / "drafts" / "a.md", "2")
        monkeypatch.chdir(project / "adr")

        assert self.check("c.md") == {}

    @pytest.mark.parametrize("pattern", ["new", "new/*.md"])
    def test_exclude_flag_from_a_subdirectory(
        self, project: Path, monkeypatch: pytest.MonkeyPatch, pattern: str
    ) -> None:
        """Patterns of the flag are relative to the current directory for compared files too."""
        self.write(project / "adr" / "new" / "a.md", "2")
        monkeypatch.chdir(project / "adr")

        assert self.check("--extend-exclude", pattern, "c.md") == {}

    def test_unreadable_directory_is_skipped(self, project: Path) -> None:
        locked = project / "locked"
        locked.mkdir(mode=0)
        try:
            reported = self.check("adr/a.md")
        finally:
            locked.chmod(0o700)

        assert reported == {"adr/a.md": ["number `1` is also used by adr/b.md"]}

    def test_exempt_files(self, project: Path) -> None:
        """Files that are excluded, ignored by Git, or for which the rule is off."""
        (project / ".git").mkdir()
        (project / ".gitignore").write_text("build\n")
        self.write(project / "adr" / "drafts" / "a.md", "2")
        self.write(project / "adr" / "build" / "a.md", "2")
        self.write(project / "adr" / "template.md", "2")
        with (project / ".mdlint.toml").open("a") as config:
            config.write("\n[[overrides]]\nfiles = ['adr/template.md']\nignore = ['MDL005']\n")

        assert self.check("adr/c.md") == {}
        assert self.check("--no-ignore", "adr/c.md") == {
            "adr/c.md": ["number `2` is also used by adr/build/a.md"]
        }
        assert self.check("--no-exclude", "adr/c.md") == {
            "adr/c.md": ["number `2` is also used by adr/drafts/a.md"]
        }

    def test_unreadable_files_are_skipped(self, project: Path) -> None:
        (project / "adr" / "latin1.md").write_bytes(b"---\nnumber: 2\n---\n\xe9\n")
        (project / "adr" / "invalid.md").write_text("---\nnumber: [\n---\n")

        assert self.check("adr/c.md") == {}

    def test_byte_order_mark_and_line_endings(self, project: Path) -> None:
        content = b"\xef\xbb\xbf---\r\nnumber: 2\r\n---\r\n"
        (project / "adr" / "windows.md").write_bytes(content)

        assert self.check("adr/c.md") == {"adr/c.md": ["number `2` is also used by adr/windows.md"]}

    def test_yaml_and_toml(self, project: Path) -> None:
        (project / "adr" / "toml.md").write_text("+++\ntitle = 'A'\nnumber = 2\n+++\n")

        assert self.check("adr/c.md", "adr/toml.md") == {
            "adr/c.md": ["number `2` is also used by adr/toml.md"],
            "adr/toml.md": ["number `2` is also used by adr/c.md"],
        }

    def test_symlink_is_not_a_duplicate(self, project: Path) -> None:
        (project / "adr" / "link.md").symlink_to(project / "adr" / "c.md")

        assert self.check("adr/c.md") == {}
        assert self.check("adr/c.md", "adr/link.md") == {}

    def test_worker_processes(self, project: Path) -> None:
        """Enough files to be checked in parallel, where the settings are pickled."""
        for i in range(Linter._PARALLEL_THRESHOLD):
            self.write(project / "adr" / f"{i}.md", str(i + 100))

        assert list(self.check()) == ["adr/a.md", "adr/b.md"]

    def test_other_files_are_read_in_worker_processes(
        self, project: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The front matter of a large project takes seconds to read in one process."""
        monkeypatch.setattr(Linter, "_PARALLEL_THRESHOLD", 4)
        for i in range(64):
            self.write(project / "adr" / f"{i}.md", str(i // 2 + 100))
            self.write(project / "rfc" / f"{i}.md", str(i // 2 + 100))
        read_here: list[Path] = []
        monkeypatch.setattr(linter, "_max_workers", lambda: 2)
        read = linter._read_front_matter
        monkeypatch.setattr(
            linter, "_read_front_matter", lambda path: read_here.append(path) or read(path)
        )

        assert self.check("adr/63.md", "adr/40.md", "rfc/8.md", "rfc/a.md") == {
            "adr/40.md": ["number `120` is also used by adr/41.md"],
            "adr/63.md": ["number `131` is also used by adr/62.md"],
            "rfc/8.md": ["number `104` is also used by rfc/9.md"],
        }
        assert read_here == []

    def test_top_level_setting(self, project: Path) -> None:
        reported = self.check("--config", "MDL005.unique=['number']", "--select", "MDL005", "rfc")

        assert reported == {"rfc/a.md": ["number `1` is also used by adr/a.md, notes/a.md"]}

    def test_stdin_is_not_compared(self, project: Path) -> None:
        args = ["check", "--config", "MDL005.unique=['number']", "--select", "MDL005", "-"]

        result = CliRunner().invoke(cli, args, input="---\nnumber: 1\n---\n")

        assert result.exit_code == 0


class TestOrphanPages:
    """MDL007, which looks for links to a file in other files."""

    UNLINKED = "Page is not linked from any other page"
    NOT_IN_INDEX = "Page is not linked from docs/adr/README.md"

    @pytest.fixture
    def project(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
        """Nothing links to docs/orphan.md but itself, and the index lacks ADR 2."""
        (tmp_path / ".mdlint.toml").write_text(
            "select = ['MDL001', 'MDL007']\nexclude = ['drafts']\n"
            "rules.orphan-pages.exclude = ['README.md']\n\n"
            "[[overrides]]\nfiles = ['docs/adr']\n"
            "rules.orphan-pages.index = 'docs/adr/README.md'\n\n"
            "[[overrides]]\nfiles = ['CHANGELOG.md']\nignore = ['orphan-pages']\n"
        )
        self.write(tmp_path / "README.md", "[a](docs/a.md)")
        self.write(tmp_path / "CHANGELOG.md", "[c](docs/c.md)")
        self.write(tmp_path / "docs" / "a.md", "[b](b.md#title)")
        self.write(tmp_path / "docs" / "b.md", "Text")
        self.write(tmp_path / "docs" / "c.md", "Text")
        self.write(tmp_path / "docs" / "d.md", "Text")
        self.write(tmp_path / "docs" / "orphan.md", "[Up](orphan.md)")
        self.write(tmp_path / "docs" / "adr" / "README.md", "[1](1.md)")
        self.write(tmp_path / "docs" / "adr" / "1.md", "[2](2.md)")
        self.write(tmp_path / "docs" / "adr" / "2.md", "[d](../d.md)")
        self.write(tmp_path / "drafts" / "a.md", "[orphan](../docs/orphan.md)")
        monkeypatch.chdir(tmp_path)
        return tmp_path

    @staticmethod
    def write(path: Path, text: str) -> None:
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(f"# Title\n\n{text}\n")

    @staticmethod
    def check(*args: str) -> dict[str, list[str]]:
        """The messages for each file that has violations."""
        result = CliRunner().invoke(cli, ["check", "--format", "json", *args])
        return {
            Path(f["path"]).as_posix(): [v["message"] for v in f["violations"]]
            for f in json.loads(result.output)["files"]
        }

    @pytest.mark.parametrize("mode", [[], ["--fix"]])
    def test_all_files(self, project: Path, mode: list[str]) -> None:
        """Links count from pages that need an index, or for which the rule is off."""
        assert self.check(*mode) == {
            "docs/adr/2.md": [self.NOT_IN_INDEX],
            "docs/orphan.md": [self.UNLINKED],
        }

    @pytest.mark.parametrize(
        ("name", "expected"),
        [
            ("README.md", []),
            ("docs/a.md", []),
            ("docs/b.md", []),
            ("docs/c.md", []),
            ("docs/d.md", []),
            ("docs/orphan.md", [UNLINKED]),
            ("docs/adr/README.md", []),
            ("docs/adr/1.md", []),
            ("docs/adr/2.md", [NOT_IN_INDEX]),
        ],
    )
    def test_single_file(self, project: Path, name: str, expected: list[str]) -> None:
        """The result is the same as if all files were linted."""
        assert self.check(name) == ({name: expected} if expected else {})

    def test_from_a_subdirectory(self, project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.chdir(project / "docs" / "adr")

        assert self.check() == {"2.md": [self.NOT_IN_INDEX]}
        assert self.check("..") == {
            "../adr/2.md": [self.NOT_IN_INDEX],
            "../orphan.md": [self.UNLINKED],
        }

    def test_links_from_ignored_files(self, project: Path) -> None:
        (project / ".git").mkdir()
        (project / ".gitignore").write_text("build\n")
        self.write(project / "build" / "index.md", "[orphan](../docs/orphan.md)")

        assert self.check("docs/orphan.md") == {"docs/orphan.md": [self.UNLINKED]}
        assert self.check("--no-ignore", "docs/orphan.md") == {}

    def test_excluded_index(self, project: Path) -> None:
        reported = self.check("--extend-exclude", "docs/adr/README.md", "docs/adr")

        assert reported == {"docs/adr/2.md": [self.NOT_IN_INDEX]}

    def test_unreadable_files(self, project: Path) -> None:
        (project / "docs" / "latin1.md").write_bytes(b"[orphan](orphan.md) \xe9\n")

        assert self.check("docs/orphan.md") == {"docs/orphan.md": [self.UNLINKED]}
        assert self.check("docs/orphan.md", "docs/latin1.md") == {
            "docs/latin1.md": [],
            "docs/orphan.md": [self.UNLINKED],
        }

    def test_symlink(self, project: Path) -> None:
        """A link to a symlink is a link to the page."""
        (project / "docs" / "link.md").symlink_to("orphan.md")
        self.write(project / "docs" / "b.md", "[link](link.md)")

        assert self.check("docs") == {"docs/adr/2.md": [self.NOT_IN_INDEX]}

    def test_links_from_a_symlink(self, project: Path) -> None:
        """Its links start from its own directory, so they differ from those of its target."""
        self.write(project / "docs" / "home.md", "[orphan](docs/orphan.md)")
        (project / "README.md").unlink()
        # Windows does not follow a target with forward slashes, which a Path avoids
        (project / "README.md").symlink_to(Path("docs/home.md"))

        assert self.check("docs/home.md", "docs/orphan.md") == {}

    def test_config_in_a_directory_of_its_own(self, project: Path) -> None:
        (project / "ci").mkdir()
        config = project / "ci" / "mdlint.toml"
        config.write_text("rules.orphan-pages.exclude = ['../README.md']\n")
        args = ("--config", str(config), "--select", "orphan-pages")

        assert self.check(*args, "docs/a.md") == {}
        assert self.check(*args, "docs/orphan.md", "--extend-exclude", "drafts") == {
            "docs/orphan.md": [self.UNLINKED]
        }

    def test_links_that_cannot_be_followed(self, project: Path) -> None:
        """A symlink to itself, and a file in a directory that can be listed but not entered."""
        (project / "loop.md").symlink_to("loop.md")
        locked = project / "locked"
        self.write(locked / "a.md", "Text")
        self.write(project / "README.md", "[l](loop.md) [s](locked/a.md) [a](docs/a.md)")
        locked.chmod(0o444)
        try:
            reported = self.check("README.md", "docs/a.md")
        finally:
            locked.chmod(0o700)

        assert reported == {}

    @pytest.mark.parametrize("name", ["docs/orphan.md", "docs/adr/2.md"])
    def test_suppressed(self, project: Path, name: str) -> None:
        path = project / name
        path.write_text(f"<!-- mdlint: disable orphan-pages -->\n\n{path.read_text()}")

        assert self.check(name) == {}

    def test_unused_suppression(self, project: Path) -> None:
        """It is only known to be unused if one index decides."""
        for name in ("docs/b.md", "docs/adr/1.md"):
            path = project / name
            path.write_text(f"<!-- mdlint: disable orphan-pages -->\n\n{path.read_text()}")

        assert self.check("docs/b.md", "docs/adr/1.md") == {
            "docs/adr/1.md": ["Unused suppression: MDL007"]
        }

    def test_worker_processes(self, project: Path) -> None:
        """Enough files to be read in parallel, both linted ones and others."""
        for i in range(Linter._PARALLEL_THRESHOLD):
            self.write(project / "docs" / f"{i}.md", f"[next]({i + 1}.md)")

        assert self.check("docs/orphan.md") == {"docs/orphan.md": [self.UNLINKED]}
        assert list(self.check()) == ["docs/0.md", "docs/adr/2.md", "docs/orphan.md"]

    def test_stdin(self, project: Path) -> None:
        for option in ("exclude=['a.md']", "index='README.md'"):
            args = ["check", "-c", f"MDL007.{option}", "--select", "MDL007", "-"]

            result = CliRunner().invoke(cli, args, input="# Title\n")

            assert result.exit_code == 0, result.output
