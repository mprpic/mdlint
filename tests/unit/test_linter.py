import contextvars
import multiprocessing
import os
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

import pytest

from mdlint import linter as linter_module
from mdlint.config import Configuration, build_configuration, matches_patterns
from mdlint.linter import (
    FileResult,
    Linter,
    LintResult,
    Mode,
    _batches,
    _max_workers,
    _process_files_worker,
    discover_files,
)
from mdlint.rules.registry import RULE_REGISTRY
from mdlint.violation import Violation
from tests.conftest import fixture_path


class TestFileResult:
    """Tests for FileResult dataclass."""

    def test_empty_result(self) -> None:
        """FileResult with no violations."""
        result = FileResult(path=Path("test.md"))

        assert result.path == Path("test.md")
        assert len(result.violations) == 0
        assert result.error is None

    def test_result_with_error(self) -> None:
        """FileResult with error."""
        result = FileResult(path=Path("missing.md"), error="File not found")

        assert result.error == "File not found"
        assert len(result.violations) == 0


class TestLintResult:
    """Tests for LintResult dataclass."""

    def test_empty_result(self) -> None:
        """LintResult with no files."""
        result = LintResult()

        assert result.files_checked == 0
        assert result.total_violations == 0
        assert result.exit_code == 0

    def test_result_with_violations(self) -> None:
        """LintResult with violations."""
        violation = Violation(
            line=1,
            column=1,
            rule_id="MD001",
            rule_name="heading-increment",
            message="Test violation",
        )
        file_result = FileResult(path=Path("test.md"), violations=[violation])
        result = LintResult(files=[file_result])

        assert result.files_checked == 1
        assert result.files_with_violations == 1
        assert result.total_violations == 1
        assert result.exit_code == 1

    def test_result_with_errors_only(self) -> None:
        """LintResult with errors but no violations."""
        file_result = FileResult(path=Path("test.md"), error="Read error")
        result = LintResult(files=[file_result])

        assert result.files_with_errors == 1
        assert result.total_violations == 0
        assert result.exit_code == 2


class TestLinter:
    """Tests for Linter class."""

    def test_lint_clean_file(self) -> None:
        """Lint a file with no violations."""
        linter = Linter()
        path = fixture_path("linter", "clean.md")

        result = linter.lint_file(path)

        assert len(result.violations) == 0
        assert result.error is None

    def test_lint_file_with_violations(self) -> None:
        """Lint a file with violations."""
        linter = Linter()
        path = fixture_path("linter", "with_violations.md")

        result = linter.lint_file(path)

        assert len(result.violations) >= 1

    def test_lint_stdin(self) -> None:
        """Lint content from stdin."""
        linter = Linter()
        content = "# Valid heading\n\nSome content.\n"

        result = linter.lint_stdin(content)

        assert result.path == Path("<stdin>")

    def test_lint_with_disabled_rules(self) -> None:
        """Lint with some rules disabled via enabled_rules."""
        # Enable all rules except MD001
        enabled = set(RULE_REGISTRY.keys()) - {"MD001"}
        linter = Linter(enabled_rules=enabled)
        path = fixture_path("linter", "with_violations.md")

        result = linter.lint_file(path)

        # Should not have MD001 violations
        assert all(v.rule_id != "MD001" for v in result.violations)

    def test_lint_file_not_found(self) -> None:
        """Lint a file that doesn't exist returns error."""
        linter = Linter()
        path = Path("/nonexistent/path/to/file.md")

        result = linter.lint_file(path)

        assert result.error is not None
        assert len(result.violations) == 0

    def test_lint_empty_file(self) -> None:
        """Lint an empty file produces no violations."""
        linter = Linter()
        result = linter.lint_file(Path("empty.md"), content="")

        assert len(result.violations) == 0
        assert result.error is None

    def test_lint_front_matter_only(self) -> None:
        """Lint a file with only front matter."""
        linter = Linter()
        content = "---\ntitle: Test\nauthor: Test Author\n---\n"

        result = linter.lint_file(Path("frontmatter.md"), content=content)

        assert result.error is None

    def test_lint_file_invalid_utf8(self, tmp_path: Path) -> None:
        """An undecodable file is reported as an error, not raised."""
        bad_file = tmp_path / "bad.md"
        bad_file.write_bytes(b"# Title\n\ncaf\xe9\n")

        result = Linter().lint_file(bad_file)

        assert result.error is not None
        assert "utf-8" in result.error
        assert len(result.violations) == 0

    def test_lint_paths_continues_after_invalid_utf8(self, tmp_path: Path) -> None:
        """One undecodable file does not stop the others from being linted."""
        (tmp_path / "bad.md").write_bytes(b"# Title\n\ncaf\xe9\n")
        (tmp_path / "ok.md").write_text("# Title\n\n### Skipped\n")

        result = Linter().lint_paths([tmp_path])

        assert result.files_checked == 2
        assert result.files_with_errors == 1
        assert result.files_with_violations == 1

    def test_lint_file_with_bom(self, tmp_path: Path) -> None:
        """A byte order mark is not treated as content before the first heading."""
        bom_file = tmp_path / "bom.md"
        content = fixture_path("linter", "clean.md").read_text(encoding="utf-8")
        bom_file.write_bytes(("\ufeff" + content).encode("utf-8"))

        result = Linter().lint_file(bom_file)

        assert result.violations == []
        assert result.content == content

    def test_lint_stdin_with_bom(self) -> None:
        """Stdin content with a byte order mark is linted like a file."""
        content = fixture_path("linter", "clean.md").read_text(encoding="utf-8")

        result = Linter().lint_stdin("\ufeff" + content)

        assert result.violations == []

    def test_lint_file_crlf_content_normalized(self, tmp_path: Path) -> None:
        """CRLF files are linted with LF line endings so context lines carry no CR."""
        crlf_file = tmp_path / "crlf.md"
        content = fixture_path("linter", "clean.md").read_text(encoding="utf-8")
        crlf_file.write_bytes(content.replace("\n", "\r\n").encode("utf-8"))

        result = Linter().lint_file(crlf_file)

        assert result.violations == []
        assert result.content == content

    def test_lint_paths_multiple_files(self, tmp_path: Path) -> None:
        """Lint multiple paths at once."""
        # Create test files
        clean_file = tmp_path / "clean.md"
        clean_file.write_text("# Heading\n\n## Section\n")

        violation_file = tmp_path / "violations.md"
        violation_file.write_text("# H1\n\n### H3\n")  # Skips H2

        linter = Linter()
        result = linter.lint_paths([clean_file, violation_file])

        assert result.files_checked == 2
        assert result.files_with_violations >= 1

    def test_lint_paths_directory(self, tmp_path: Path) -> None:
        """Lint a directory discovers all markdown files."""
        # Create nested structure
        subdir = tmp_path / "subdir"
        subdir.mkdir()

        (tmp_path / "root.md").write_text("# Root\n")
        (subdir / "nested.md").write_text("# Nested\n")

        linter = Linter()
        result = linter.lint_paths([tmp_path])

        assert result.files_checked == 2

    def test_violations_sorted_by_line_and_column(self) -> None:
        """Violations are sorted by line then column."""
        linter = Linter()
        # Content with multiple violations on different lines
        content = "# H1\n\n### H3\n\n##### H5\n"

        result = linter.lint_file(Path("test.md"), content=content)

        if len(result.violations) >= 2:
            for i in range(len(result.violations) - 1):
                v1, v2 = result.violations[i], result.violations[i + 1]
                assert (v1.line, v1.column) <= (v2.line, v2.column)


class TestParallelProcessing:
    """Files are divided among worker processes if there are enough of them."""

    @pytest.fixture
    def files(self, tmp_path: Path) -> list[Path]:
        """Files of different sizes, some of which cannot be read."""
        files = [tmp_path / f"{i:02}.md" for i in range(40)]
        for i, path in enumerate(files):
            path.write_text(f"# Title {i}\n\n" + "Text \n" * (i * 7 % 40) ** 2)
        files[3].unlink()
        files[20].write_bytes(b"# \xe9\n")
        return files

    @pytest.mark.parametrize("mode", ["lint", "diff", "fix"])
    def test_same_results_as_in_one_process(
        self, files: list[Path], monkeypatch: pytest.MonkeyPatch, mode: Mode
    ) -> None:
        monkeypatch.setattr(linter_module, "_max_workers", lambda: 2)
        linter = Linter(enabled_rules={"MD009"})
        contents = {path: path.read_bytes() for path in files if path.exists()}
        monkeypatch.setattr(Linter, "_in_parallel", lambda *_: False)
        expected = linter._process_files(files, mode=mode)
        for path, content in contents.items():
            path.write_bytes(content)
        monkeypatch.setattr(Linter, "_in_parallel", lambda *_: True)

        result = linter._process_files(files, mode=mode)

        assert [file_result.path for file_result in result.files] == files
        assert result == expected

    @pytest.mark.parametrize(
        ("start_method", "threshold"), [("fork", 16), ("forkserver", 32), ("spawn", 64)]
    )
    def test_threshold(
        self, monkeypatch: pytest.MonkeyPatch, start_method: str, threshold: int
    ) -> None:
        monkeypatch.setattr(multiprocessing, "get_start_method", lambda: start_method)

        assert not Linter()._in_parallel(threshold - 1)
        assert Linter()._in_parallel(threshold)

    @pytest.mark.skipif(not hasattr(os, "sched_setaffinity"), reason="Needs CPU affinity")
    def test_cpu_affinity(self) -> None:
        """A process limited to one CPU does not start a worker for each CPU of the machine."""
        script = (
            "import os; from mdlint.linter import _max_workers; "
            "os.sched_setaffinity(0, {min(os.sched_getaffinity(0))}); print(_max_workers())"
        )
        env = {name: value for name, value in os.environ.items() if name != "PYTHON_CPU_COUNT"}

        output = subprocess.check_output([sys.executable, "-c", script], env=env)

        assert int(output) == 1

    @pytest.mark.skipif(sys.version_info < (3, 13), reason="Python ignores the variable")
    def test_cpu_count_from_environment(self) -> None:
        script = "from mdlint.linter import _max_workers; print(_max_workers())"
        env = {**os.environ, "PYTHON_CPU_COUNT": "3"}

        assert int(subprocess.check_output([sys.executable, "-c", script], env=env)) == 3

    def test_one_cpu(self, files: list[Path], monkeypatch: pytest.MonkeyPatch) -> None:
        """Worker processes would only compete for the CPU."""
        monkeypatch.setattr(linter_module, "_max_workers", lambda: 1)
        monkeypatch.setattr(linter_module, "ProcessPoolExecutor", None)
        monkeypatch.setattr(Linter, "_in_parallel", lambda *_: True)

        assert len(Linter()._process_files(files, mode="lint").files) == len(files)
        assert list(Linter()._map(str, files)) == [str(path) for path in files]

    def test_small_files_are_sent_together(self, tmp_path: Path) -> None:
        """Sending 2,000 files one by one took longer than checking them."""
        files = [tmp_path / f"{i}.md" for i in range(2000)]
        for path in files:
            path.write_text("# Title\n")

        batches = _batches(files, 4)

        assert 20 < len(batches) < 100
        assert [path for batch in batches for path in batch] == files

    def test_batches_keep_all_workers_busy(self, files: list[Path]) -> None:
        """Large files come first and alone, and a few small files are not all in one batch."""
        batches = _batches(files, 4)

        largest = sorted(files, key=lambda path: -path.stat().st_size if path.exists() else 0)
        assert batches[:3] == [[path] for path in largest[:3]]
        assert sorted(path for batch in batches for path in batch) == files
        assert len(_batches(files[:2] * 8, 8)) >= 8
        # Files that cannot be read, which count as empty
        assert len(_batches([files[0].with_name(f"missing-{i}") for i in range(16)], 8)) >= 8

    def test_fix_writes_after_all_files_are_processed(
        self, files: list[Path], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A worker that checks a link could otherwise read a file that is only partly written."""
        before = {path: path.read_bytes() for path in files if path.exists()}
        after_workers: dict[Path, bytes] = {}

        class Executor(ProcessPoolExecutor):
            def shutdown(self, wait: bool = True, *, cancel_futures: bool = False) -> None:
                super().shutdown(wait, cancel_futures=cancel_futures)
                after_workers.update({path: path.read_bytes() for path in before})

        monkeypatch.setattr(linter_module, "ProcessPoolExecutor", Executor)
        monkeypatch.setattr(linter_module, "_max_workers", lambda: 2)
        monkeypatch.setattr(Linter, "_in_parallel", lambda *_: True)

        result = Linter(enabled_rules={"MD009"})._process_files(files, mode="fix")

        assert after_workers == before
        fixed = [file_result for file_result in result.files if file_result.was_fixed]
        assert len(fixed) > 30
        for file_result in fixed:
            assert file_result.content == file_result.path.read_text()
            assert file_result.content.encode() != before[file_result.path]

    @pytest.mark.parametrize("parallel", [False, True])
    @pytest.mark.parametrize("target", ["a.md", "z.md"])
    def test_link_that_a_fix_makes_valid(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, target: str, parallel: bool
    ) -> None:
        """The result does not depend on whether the link or its target is processed first."""
        (tmp_path / target).write_text("# Target\n\n##Setup\n")
        # Else the fix could come so soon that the modification time stays the same
        os.utime(tmp_path / target, (0, 0))
        page = tmp_path / "page.md"
        page.write_text(f"# Page\n\n[a]({target}#setup) [b]({target}#missing)\n")
        monkeypatch.setattr(linter_module, "_max_workers", lambda: 2)
        monkeypatch.setattr(Linter, "_in_parallel", lambda *_: parallel)

        result = Linter(enabled_rules={"MD018", "MDL002"}).fix_paths([tmp_path])

        assert result.files_fixed == 1
        assert [(v.rule_id, v.message) for file in result.files for v in file.violations] == [
            ("MDL002", f"Link fragment #missing not found in {target}")
        ]

    @pytest.mark.parametrize("parallel", [False, True])
    @pytest.mark.parametrize("target", ["a.md", "z.md"])
    def test_link_that_a_fix_breaks(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, target: str, parallel: bool
    ) -> None:
        (tmp_path / target).write_text("# Target\n\n## Set up ...\n")
        os.utime(tmp_path / target, (0, 0))
        (tmp_path / "page.md").write_text(f"# Page\n\n[a]({target}#set-up-)\n")
        monkeypatch.setattr(linter_module, "_max_workers", lambda: 2)
        monkeypatch.setattr(Linter, "_in_parallel", lambda *_: parallel)

        result = Linter(enabled_rules={"MD026", "MDL002"}).fix_paths([tmp_path])

        assert [(file.path.name, file.was_fixed) for file in result.files if file.violations] == [
            ("page.md", False)
        ]
        assert result.files_fixed == 1

    def test_fix_keeps_what_was_saved_during_the_run(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        page = tmp_path / "page.md"
        page.write_text("# Title \n")
        write_fixes = Linter._write_fixes

        def save_first(*args: Any) -> None:
            page.write_text("# Title \n\nJust saved. \n")
            write_fixes(*args)

        monkeypatch.setattr(Linter, "_write_fixes", save_first)

        result = Linter(enabled_rules={"MD009"}).fix_paths([tmp_path])

        assert page.read_text() == "# Title\n\nJust saved.\n"
        assert result.files[0].content == page.read_text()

    def test_fix_file_with_two_paths(self, tmp_path: Path) -> None:
        """Each path can have its own rules, so the fixes for one must not undo the other's."""
        page = tmp_path / "a.md"
        page.write_text("# Title \n\n*a* _b_\n")
        os.utime(page, (0, 0))
        link = tmp_path / "b.md"
        try:
            link.symlink_to(page.name)
        except OSError:
            pytest.skip("Cannot create symlinks")

        def config_for_file(path: Path) -> Configuration:
            rule = "MD009" if path.name == "a.md" else "MD049"
            return Configuration(select=[rule])

        Linter(config_for_file=config_for_file).fix_paths([page, link])

        assert page.read_text() == "# Title\n\n*a* *b*\n"

    @pytest.mark.parametrize("parallel", [False, True])
    def test_fix_reports_files_it_cannot_write(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, parallel: bool
    ) -> None:
        for name in ("a.md", "b.md", "c.md"):
            (tmp_path / name).write_text("# Title \n")
        read_only = tmp_path / "b.md"
        read_only.chmod(0o444)
        if os.access(read_only, os.W_OK):
            pytest.skip("This user can write to read-only files")
        monkeypatch.setattr(linter_module, "_max_workers", lambda: 2)
        monkeypatch.setattr(Linter, "_in_parallel", lambda *_: parallel)

        result = Linter(enabled_rules={"MD009"}).fix_paths([tmp_path])

        assert [(file.was_fixed, file.error is None) for file in result.files] == [
            (True, True),
            (False, False),
            (True, True),
        ]
        assert read_only.read_text() == "# Title \n"

    @pytest.mark.parametrize(("platform", "expected"), [("win32", 61), ("linux", 100)])
    def test_worker_limit(
        self, monkeypatch: pytest.MonkeyPatch, platform: str, expected: int
    ) -> None:
        """ProcessPoolExecutor raises an error for more than 61 workers on Windows."""
        monkeypatch.setattr(os, "process_cpu_count", lambda: 100, raising=False)
        monkeypatch.setattr(os, "sched_getaffinity", lambda _: range(100), raising=False)
        monkeypatch.setattr(sys, "platform", platform)

        assert _max_workers() == expected


class TestLinterSuppression:
    """Tests for inline suppression through the linter."""

    def test_disable_range_suppresses_violations(self) -> None:
        """Violations in a disable/enable range are suppressed."""
        linter = Linter()
        path = fixture_path("suppression", "disable_range.md")

        result = linter.lint_file(path)

        md001_violations = [v for v in result.violations if v.rule_id == "MD001"]
        assert len(md001_violations) == 0

    def test_disable_next_line_suppresses_one_line(self) -> None:
        """disable-next-line only suppresses the next line."""
        linter = Linter()
        path = fixture_path("suppression", "disable_next_line.md")

        result = linter.lint_file(path)

        md001_violations = [v for v in result.violations if v.rule_id == "MD001"]
        # Line 4 (### Skipped heading) is suppressed, but line 6 (##### Should still trigger) is not
        assert len(md001_violations) == 1
        assert md001_violations[0].line == 6

    def test_blanket_disable_suppresses_all(self) -> None:
        """Blanket disable suppresses all rules."""
        linter = Linter()
        path = fixture_path("suppression", "blanket_disable.md")

        result = linter.lint_file(path)

        # Lines 6 and 8 are inside the blanket disable region
        suppressed_lines = {6, 8}
        for v in result.violations:
            assert v.line not in suppressed_lines

    def test_directive_in_code_block_ignored(self) -> None:
        """Directives inside code blocks have no effect."""
        linter = Linter()
        path = fixture_path("suppression", "code_block.md")

        result = linter.lint_file(path)

        md001_violations = [v for v in result.violations if v.rule_id == "MD001"]
        assert len(md001_violations) == 1

    def test_suppression_comments_exempt_from_md033(self) -> None:
        """Suppression comments should not trigger MD033."""
        linter = Linter()
        content = "# Heading\n\n<!-- mdlint: disable MD001 -->\n\n### Skip\n"

        result = linter.lint_file(Path("test.md"), content=content)

        md033_on_directive = [v for v in result.violations if v.rule_id == "MD033" and v.line == 3]
        assert len(md033_on_directive) == 0


class TestDiscoverFiles:
    """Tests for discover_files function."""

    def test_discover_single_md_file(self, tmp_path: Path) -> None:
        """Single .md file is discovered."""
        md_file = tmp_path / "test.md"
        md_file.write_text("# Test")

        files = discover_files([md_file])

        assert len(files) == 1
        assert files[0] == md_file

    def test_discover_explicit_file_any_extension(self, tmp_path: Path) -> None:
        """Files named explicitly are included whatever their extension."""
        txt_file = tmp_path / "test.txt"
        txt_file.write_text("# Test")

        files = discover_files([txt_file])

        assert files == [txt_file]

    def test_discover_markdown_extensions(self, tmp_path: Path) -> None:
        """Directory discovery includes every common Markdown extension."""
        for name in ("a.md", "b.markdown", "c.mdown", "d.mkd", "e.mkdn", "f.MARKDOWN", "g.txt"):
            (tmp_path / name).write_text("# Test")

        files = discover_files([tmp_path])

        filenames = {f.name for f in files}
        assert filenames == {"a.md", "b.markdown", "c.mdown", "d.mkd", "e.mkdn", "f.MARKDOWN"}

    def test_discover_directory_only_md_files(self, tmp_path: Path) -> None:
        """Directory discovery only includes .md files."""
        (tmp_path / "doc.md").write_text("# Doc")
        (tmp_path / "readme.MD").write_text("# Readme")  # Uppercase extension
        (tmp_path / "notes.txt").write_text("Notes")
        (tmp_path / "script.py").write_text("print('hi')")

        files = discover_files([tmp_path])

        assert len(files) == 2
        filenames = {f.name for f in files}
        assert filenames == {"doc.md", "readme.MD"}

    def test_discover_nested_directories(self, tmp_path: Path) -> None:
        """Nested directories are traversed."""
        (tmp_path / "root.md").write_text("# Root")

        level1 = tmp_path / "level1"
        level1.mkdir()
        (level1 / "l1.md").write_text("# Level 1")

        level2 = level1 / "level2"
        level2.mkdir()
        (level2 / "l2.md").write_text("# Level 2")

        files = discover_files([tmp_path])

        assert len(files) == 3

    def test_discover_empty_directory(self, tmp_path: Path) -> None:
        """Empty directory returns no files."""
        empty_dir = tmp_path / "empty"
        empty_dir.mkdir()

        files = discover_files([empty_dir])

        assert len(files) == 0

    def test_discover_multiple_paths(self, tmp_path: Path) -> None:
        """Multiple paths can be specified."""
        dir1 = tmp_path / "dir1"
        dir1.mkdir()
        (dir1 / "a.md").write_text("# A")

        dir2 = tmp_path / "dir2"
        dir2.mkdir()
        (dir2 / "b.md").write_text("# B")

        files = discover_files([dir1, dir2])

        assert len(files) == 2

    def test_discover_deduplicates_files(self, tmp_path: Path) -> None:
        """Same file specified multiple times is deduplicated."""
        md_file = tmp_path / "test.md"
        md_file.write_text("# Test")

        files = discover_files([md_file, md_file, tmp_path])

        assert len(files) == 1

    def test_discover_returns_sorted_files(self, tmp_path: Path) -> None:
        """Files are returned in sorted order."""
        (tmp_path / "z.md").write_text("# Z")
        (tmp_path / "a.md").write_text("# A")
        (tmp_path / "m.md").write_text("# M")

        files = discover_files([tmp_path])

        filenames = [f.name for f in files]
        assert filenames == sorted(filenames)

    def test_discover_respects_gitignore(self, tmp_path: Path) -> None:
        """Files in .gitignore are excluded by default."""
        # Initialize git repo and create .gitignore
        os.system(f"git init {tmp_path} --quiet")
        (tmp_path / ".gitignore").write_text("ignored/\n")

        (tmp_path / "included.md").write_text("# Included")

        ignored_dir = tmp_path / "ignored"
        ignored_dir.mkdir()
        (ignored_dir / "excluded.md").write_text("# Excluded")

        files = discover_files([tmp_path], respect_gitignore=True)

        filenames = {f.name for f in files}
        assert "included.md" in filenames
        assert "excluded.md" not in filenames

    def test_discover_exclude_file_pattern(self, tmp_path: Path) -> None:
        """Exclude files matching a filename glob pattern."""
        (tmp_path / "keep.md").write_text("# Keep")
        (tmp_path / "draft.tmp.md").write_text("# Draft")

        files = discover_files([tmp_path], is_excluded=lambda f: matches_patterns(f, ["*.tmp.md"]))

        filenames = {f.name for f in files}
        assert "keep.md" in filenames
        assert "draft.tmp.md" not in filenames

    def test_discover_exclude_directory_path(self, tmp_path: Path) -> None:
        """Exclude files inside a directory by path."""
        (tmp_path / "root.md").write_text("# Root")
        vendor = tmp_path / "vendor"
        vendor.mkdir()
        (vendor / "lib.md").write_text("# Lib")

        files = discover_files([tmp_path], is_excluded=lambda f: matches_patterns(f, [str(vendor)]))

        filenames = {f.name for f in files}
        assert "root.md" in filenames
        assert "lib.md" not in filenames

    def test_discover_exclude_multiple_patterns(self, tmp_path: Path) -> None:
        """Multiple exclude patterns are all applied."""
        (tmp_path / "keep.md").write_text("# Keep")
        (tmp_path / "draft.tmp.md").write_text("# Draft")
        vendor = tmp_path / "vendor"
        vendor.mkdir()
        (vendor / "lib.md").write_text("# Lib")

        patterns = ["*.tmp.md", str(vendor)]
        files = discover_files([tmp_path], is_excluded=lambda f: matches_patterns(f, patterns))

        filenames = {f.name for f in files}
        assert filenames == {"keep.md"}

    def test_discover_no_ignore_includes_gitignored(self, tmp_path: Path) -> None:
        """With respect_gitignore=False, gitignored files are included."""
        # Initialize git repo and create .gitignore
        os.system(f"git init {tmp_path} --quiet")
        (tmp_path / ".gitignore").write_text("ignored/\n")

        (tmp_path / "included.md").write_text("# Included")

        ignored_dir = tmp_path / "ignored"
        ignored_dir.mkdir()
        (ignored_dir / "excluded.md").write_text("# Excluded")

        files = discover_files([tmp_path], respect_gitignore=False)

        filenames = {f.name for f in files}
        assert "included.md" in filenames
        assert "excluded.md" in filenames


class TestPatternLookups:
    """What patterns name is looked up once per run, however many files there are."""

    @pytest.fixture
    def lookups(self, monkeypatch: pytest.MonkeyPatch) -> list[Path]:
        """The paths that os.path.isdir() is called for."""
        called: list[Path] = []
        isdir = os.path.isdir

        def record(path: Path) -> bool:
            called.append(path)
            return isdir(path)

        monkeypatch.setattr(os.path, "isdir", record)
        return called

    @pytest.fixture
    def files(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[Path]:
        monkeypatch.chdir(tmp_path)
        (tmp_path / "docs").mkdir()
        files = [tmp_path / "docs" / f"{i}.md" for i in range(10)]
        for file in files:
            file.write_text("# Title\n\n### Part\n")
        return files

    @staticmethod
    def config(**settings: object) -> Configuration:
        overrides = [{"files": [name], "ignore": ["MD001"]} for name in ("api", "*.txt")]
        return build_configuration({"select": ["MD001"], "overrides": overrides, **settings})

    def test_discovery(self, files: list[Path], lookups: list[Path]) -> None:
        config = self.config(exclude=["api", "*.txt"])

        assert discover_files([Path("docs")], is_excluded=config.excludes) == [
            Path("docs", file.name) for file in files
        ]
        assert sorted(path.name for path in lookups) == ["*.txt", "api"]

    def test_overrides(self, files: list[Path], lookups: list[Path]) -> None:
        config = self.config()
        linter = Linter(config.rules, config.enabled_rules, config.for_file)

        assert linter.lint_paths([Path("docs")]).total_violations == len(files)
        assert sorted(path.name for path in lookups) == ["*.txt", "api"]

    def test_worker_process(self, files: list[Path], lookups: list[Path]) -> None:
        config = self.config()

        def work() -> None:
            for file in files:
                _process_files_worker(
                    [file], config.rules, config.enabled_rules, config.for_file, mode="lint"
                )

        contextvars.copy_context().run(work)

        assert sorted(path.name for path in lookups) == ["*.txt", "api"]

    def test_next_run_sees_changes(self, files: list[Path]) -> None:
        # As globs, these patterns do not match the files below the directories that they name
        overrides = [{"files": ["docs/api"], "ignore": ["MD001"]}]
        config = build_configuration(
            {"select": ["MD001"], "exclude": ["docs/old"], "overrides": overrides}
        )
        linter = Linter(config.rules, config.enabled_rules, config.for_file)

        def run() -> tuple[int, int]:
            result = linter.lint_paths([Path()], is_excluded=config.excludes)
            return result.files_checked, result.total_violations

        Path("docs").rename("new")
        Path("docs").mkdir()
        Path("new").rename("docs/new")
        assert run() == (len(files), len(files))
        Path("docs/new").rename("docs/api")
        assert run() == (len(files), 0)
        Path("docs/api").rename("docs/old")
        assert run() == (0, 0)
