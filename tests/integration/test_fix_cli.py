import json
import shutil
import subprocess
from pathlib import Path

import pytest
from click.testing import CliRunner

from mdlint.cli import cli
from tests.conftest import fixture_path, load_fixture


class TestCLIFix:
    """Integration tests for --fix flag on the check command."""

    @pytest.fixture(autouse=True)
    def _no_project_config(self, monkeypatch) -> None:
        """Prevent tests from picking up the project's .mdlint.toml."""
        monkeypatch.setattr("mdlint.config.find_config_file", lambda start_dir=None: None)

    def test_fix_flag_accepted(self) -> None:
        """--fix flag is accepted without error."""
        runner = CliRunner()
        path = fixture_path("cli", "clean.md")

        result = runner.invoke(cli, ["check", "--fix", str(path)])

        assert result.exit_code == 0

    def test_fix_unfixable_violations_still_reported(self, tmp_path) -> None:
        """--fix still reports unfixable violations."""
        runner = CliRunner()
        test_file = tmp_path / "test.md"
        test_file.write_text("# Heading\n\n# Heading\n")

        result = runner.invoke(cli, ["check", "--fix", str(test_file)])

        assert result.exit_code == 1

    def test_fix_stdin_outputs_content(self) -> None:
        """--fix with stdin outputs the (unchanged) content to stdout."""
        runner = CliRunner()
        content = "# Valid heading\n\nSome content.\n"

        result = runner.invoke(cli, ["check", "--fix", "-"], input=content)

        assert result.exit_code == 0
        assert result.output == content

    def test_fix_stdin_with_violations(self) -> None:
        """Remaining violations go to stderr, so that stdout holds only the text."""
        args = ["check", "--fix", "--ignore", "MD024", "-"]

        result = CliRunner().invoke(cli, args, input="# Heading \n\n# Heading\n")

        assert result.exit_code == 1
        assert result.stdout == "# Heading\n\n# Heading\n"
        assert result.stderr.splitlines() == [
            "<stdin> (1)",
            "3:1  MD025  Multiple h1 headings found",
            "",
            "✓ Fixed 1 file. 1 violation remaining in 1 file (1 file checked)",
        ]

    def test_fix_stdin_without_remaining_violations(self) -> None:
        """Nothing is printed on stderr, which editors can show as an error."""
        result = CliRunner().invoke(cli, ["check", "--fix", "-"], input="# Heading \n")

        assert (result.exit_code, result.stdout, result.stderr) == (0, "# Heading\n", "")

    def test_fix_stdin_show_context(self) -> None:
        args = ["check", "--fix", "--show-context", "-"]

        result = CliRunner().invoke(cli, args, input="# Heading \n\n<b>x</b>\n")

        assert result.stdout == "# Heading\n\n<b>x</b>\n"
        assert "    1: # Heading\n    2: \n    3: <b>x</b>\n       ^\n" in result.stderr

    def test_fix_stdin_long_line(self) -> None:
        """Each violation stays on one line, however narrow the terminal is."""
        args = ["check", "--fix", "--select", "MD051", "-"]

        result = CliRunner().invoke(cli, args, input=f"# Heading\n\n[a](#{'b' * 200})\n")

        assert "b" * 200 in result.stderr
        assert len(result.stderr.splitlines()) == 4

    def test_fix_stdin_refused_fix(self) -> None:
        content = load_fixture("linter", "rendering_lazy_line.md")
        args = ["check", "--fix", "--select", "MD007", "-"]

        result = CliRunner().invoke(cli, args, input=content)

        assert (result.exit_code, result.stdout) == (1, content)
        assert "MD007 fix not applied: it would change how the document renders" in result.stderr

    @pytest.mark.parametrize("output_format", ["json", "junit"])
    def test_fix_stdin_rejects_structured_output(self, output_format: str) -> None:
        args = ["check", "--fix", "--format", output_format, "-"]

        result = CliRunner().invoke(cli, args, input="# Heading \n")

        assert (result.exit_code, result.stdout) == (2, "")
        assert f"--fix - cannot be used with --format {output_format}" in result.stderr

    def test_fix_json_output_includes_files_fixed(self) -> None:
        """JSON output includes files_fixed in summary."""
        runner = CliRunner()
        path = fixture_path("cli", "clean.md")

        result = runner.invoke(cli, ["check", "--fix", "--format", "json", str(path)])

        assert result.exit_code == 0
        output = json.loads(result.output)
        assert "files_fixed" in output["summary"]
        assert output["summary"]["files_fixed"] == 0

    def test_fix_file_not_modified_when_no_fixable_rules(self, tmp_path) -> None:
        """--fix does not modify files when no rules are fixable."""
        runner = CliRunner()
        test_file = tmp_path / "test.md"
        original = "# Heading\n\nSome content.\n"
        test_file.write_text(original)

        result = runner.invoke(cli, ["check", "--fix", str(test_file)])

        assert result.exit_code == 0
        assert test_file.read_text() == original


class TestCLIDiff:
    """Integration tests for --diff on the check command."""

    @pytest.fixture(autouse=True)
    def _no_project_config(self, monkeypatch) -> None:
        """Prevent tests from picking up the project's .mdlint.toml."""
        monkeypatch.setattr("mdlint.config.find_config_file", lambda start_dir=None: None)

    @pytest.fixture
    def fixable_file(self, tmp_path, monkeypatch) -> Path:
        """A copy of the fixable fixture, named relative to the working directory."""
        monkeypatch.chdir(tmp_path)
        path = Path("doc.md")
        path.write_bytes(fixture_path("cli", "fixable.md").read_bytes())
        return path

    def test_diff_does_not_modify_files(self, fixable_file) -> None:
        """--diff leaves file contents and mtimes untouched."""
        original = fixable_file.read_bytes()
        mtime = fixable_file.stat().st_mtime_ns

        result = CliRunner().invoke(cli, ["check", "--diff", str(fixable_file)])

        assert result.exit_code == 1
        assert fixable_file.read_bytes() == original
        assert fixable_file.stat().st_mtime_ns == mtime

    def test_diff_rejects_fix(self, fixable_file) -> None:
        """--diff with --fix is a usage error, and the file is left alone."""
        original = fixable_file.read_bytes()

        result = CliRunner().invoke(cli, ["check", "--fix", "--diff", str(fixable_file)])

        assert result.exit_code == 2
        assert "--diff cannot be used with --fix" in result.output
        assert fixable_file.read_bytes() == original

    @pytest.mark.parametrize("newline", ["\n", "\r\n", "\r"])
    @pytest.mark.parametrize("name", ["doc.md", "my dir/my doc.md"])
    @pytest.mark.skipif(shutil.which("patch") is None, reason="patch is not installed")
    def test_patch_applies_same_result_as_fix(self, tmp_path, monkeypatch, newline, name) -> None:
        """The whole --diff output, report included, applied with patch matches --fix."""
        monkeypatch.chdir(tmp_path)
        content = fixture_path("cli", "fixable.md").read_bytes().replace(b"\n", newline.encode())
        path = Path(name)
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(content)
        fixed_copy = Path("fixed.md")
        fixed_copy.write_bytes(content)
        runner = CliRunner()

        diff_result = runner.invoke(cli, ["check", "--diff", name])
        runner.invoke(cli, ["check", "--fix", str(fixed_copy)])
        # --binary stops patch on Windows from writing LF lines back as CRLF
        subprocess.run(
            ["patch", "-p0", "--binary"],
            input=diff_result.output_bytes,
            check=True,
            capture_output=True,
        )

        assert path.read_bytes() == fixed_copy.read_bytes()

    def test_diff_reports_remaining_violations(self, fixable_file) -> None:
        """Violations no fix covers are reported after the diff."""
        result = CliRunner().invoke(cli, ["check", "--diff", str(fixable_file)])

        diff_end = result.output.index("+end\n")
        assert result.output.index("MD025", diff_end) > diff_end
        assert "Would fix 1 file. 1 violation remaining in 1 file" in result.output

    def test_diff_clean_file(self) -> None:
        """A file with nothing to fix or report exits 0 with no diff."""
        path = fixture_path("cli", "clean.md")

        result = CliRunner().invoke(cli, ["check", "--diff", str(path)])

        assert result.exit_code == 0
        assert "---" not in result.output
        assert "All files valid" in result.output

    def test_diff_stdin(self) -> None:
        """--diff on stdin prints the diff of the input against its fixed version."""
        content = load_fixture("linter", "trailing_spaces.md")

        result = CliRunner().invoke(cli, ["check", "--diff", "-"], input=content)

        assert result.exit_code == 1
        assert result.output.startswith("--- <stdin>\n+++ <stdin>\n")
        assert "-Text   \n+Text\n" in result.output

    @pytest.mark.parametrize("output_format", ["json", "junit"])
    def test_diff_rejects_structured_output(self, output_format: str) -> None:
        """A diff and a machine-readable report cannot share stdout."""
        path = fixture_path("cli", "clean.md")

        result = CliRunner().invoke(cli, ["check", "--diff", "--format", output_format, str(path)])

        assert result.exit_code == 2
        assert f"--diff cannot be used with --format {output_format}" in result.output
