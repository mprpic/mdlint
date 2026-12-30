import io
import json
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

import pytest
from rich.console import Console

from mdlint.linter import FileResult, LintResult
from mdlint.output.json import format_json
from mdlint.output.junit import format_junit
from mdlint.output.terminal import print_results
from mdlint.violation import Violation

HINT_FILE = FileResult(
    path=Path("test.md"),
    violations=[
        Violation(3, 1, "MDL005", "test", "Bad key", hint="use `parents`"),
        Violation(12, 1, "MD001", "test", "Bad level"),
    ],
    content="---\ntitle: A\nparent: B\n---\n",
)


# As patterns and hints in multi-line strings of the configuration can be
MULTILINE_FILE = FileResult(
    path=Path("test.md"),
    violations=[
        Violation(1, 1, "MDL003", "test", "Matches '(?x)\n  a  b\n'", hint="\nFirst\n  second.\n"),
        Violation(2, 1, "MDL003", "test", "Bad", hint=" \n"),
    ],
)


class TestJSONFormatter:
    """Tests for JSON output formatter."""

    def test_format_empty_result(self) -> None:
        """Format empty result."""
        result = LintResult()

        output = format_json(result)
        parsed = json.loads(output)

        assert parsed["files"] == []
        assert parsed["summary"]["files_checked"] == 0
        assert parsed["summary"]["total_violations"] == 0
        assert parsed["summary"]["exit_code"] == 0

    def test_format_with_violations(self) -> None:
        """Format result with violations."""
        violation = Violation(
            line=10,
            column=1,
            rule_id="MD001",
            rule_name="heading-increment",
            message="Test message",
            context="### Heading",
        )
        file_result = FileResult(path=Path("test.md"), violations=[violation])
        result = LintResult(files=[file_result])

        output = format_json(result)
        parsed = json.loads(output)

        assert len(parsed["files"]) == 1
        assert len(parsed["files"][0]["violations"]) == 1
        assert parsed["files"][0]["violations"][0]["rule_id"] == "MD001"
        assert parsed["summary"]["total_violations"] == 1
        assert parsed["summary"]["exit_code"] == 1

    def test_format_with_error(self) -> None:
        """Format result with file error."""
        file_result = FileResult(path=Path("missing.md"), error="File not found")
        result = LintResult(files=[file_result])

        output = format_json(result)
        parsed = json.loads(output)

        assert parsed["files"][0]["error"] == "File not found"
        assert parsed["summary"]["files_with_errors"] == 1

    def test_format_with_refused_fix(self) -> None:
        """Rules whose fix was not applied are listed with the file."""
        violation = Violation(line=1, column=1, rule_id="MD055", rule_name="test", message="Test")
        file_result = FileResult(
            path=Path("test.md"), violations=[violation], refused_fixes=["MD055"]
        )

        parsed = json.loads(format_json(LintResult(files=[file_result])))

        assert parsed["files"][0]["refused_fixes"] == ["MD055"]

    def test_hint(self) -> None:
        """A violation without a hint has null, so that consumers can rely on the field."""
        parsed = json.loads(format_json(LintResult(files=[HINT_FILE])))

        hints = [v["hint"] for v in parsed["files"][0]["violations"]]
        assert hints == ["use `parents`", None]


class TestJUnitFormatter:
    def test_hint(self) -> None:
        """The hint is only in the details, below its violation."""
        root = ElementTree.fromstring(format_junit(LintResult(files=[HINT_FILE])))

        failure = root.find("testsuite/testcase/failure")
        assert failure is not None
        assert failure.attrib["message"] == "test.md:3:1 MDL005 Bad key"
        assert failure.text is not None
        assert failure.text.splitlines() == [
            "test.md:3:1 MDL005 Bad key",
            "    use `parents`",
            "test.md:12:1 MD001 Bad level",
        ]

    def test_line_breaks_in_message_and_hint(self) -> None:
        root = ElementTree.fromstring(format_junit(LintResult(files=[MULTILINE_FILE])))

        assert (root.findtext("testsuite/testcase/failure") or "").split("\n") == [
            "test.md:1:1 MDL003 Matches '(?x) a  b '",
            "    First second.",
            "test.md:2:1 MDL003 Bad",
        ]

    def test_empty_suite(self) -> None:
        suite = ElementTree.fromstring(format_junit(LintResult())).find("testsuite")
        assert suite is not None
        assert suite.attrib == {"name": "mdlint", "tests": "0", "failures": "0", "errors": "0"}
        assert len(suite) == 0

    @pytest.mark.parametrize(
        "char", ["\x00", "\x08", "\x0b", "\x0c", "\x0e", "\x1f", "\ufffe", "\uffff"]
    )
    def test_characters_forbidden_in_xml(self, char: str) -> None:
        file = FileResult(path=Path("a-\udce9.md"), error=f"invalid <name> & {char}")
        xml = format_junit(LintResult(files=[file]))
        assert xml.isascii()
        root = ElementTree.fromstring(xml)
        case = root.find("testsuite/testcase")
        assert case is not None
        assert case.attrib["name"] == "a-\ufffd.md"
        assert case.findtext("error") == "invalid <name> & \ufffd"


def _capture_terminal_output(result: LintResult, show_context: bool = False) -> str:
    """Helper to capture terminal output as plain text (no ANSI codes)."""
    console = Console(no_color=True, highlight=False, width=120)
    with console.capture() as capture:
        print_results(result, console=console, show_context=show_context)
    return capture.get()


class TestTerminalRefusedFix:
    """Tests for the note on fixes that were not applied."""

    def test_refused_fix_is_noted(self) -> None:
        """A refused fix is named under the file's violations."""
        violation = Violation(line=1, column=1, rule_id="MD055", rule_name="test", message="Test")
        file_result = FileResult(
            path=Path("test.md"), violations=[violation], refused_fixes=["MD055"]
        )

        output = _capture_terminal_output(LintResult(files=[file_result]))

        assert "MD055 fix not applied: it would change how the document renders" in output


class TestTerminalViolations:
    """Tests for the violation lines in terminal output."""

    @pytest.mark.parametrize(
        "path", ["[slug]/a.md", "b[red].md", "[/x]/a.md", r"docs\[slug]\a.md", ":x:.md"]
    )
    def test_paths_are_not_markup(self, path: str) -> None:
        """Paths and read errors appear as they are, whatever Rich would make of them."""
        violation = Violation(line=1, column=1, rule_id="MD001", rule_name="test", message="Bad")
        name = str(Path(path))  # with backslashes on Windows
        result = LintResult(
            files=[
                FileResult(path=Path(path), violations=[violation]),
                FileResult(path=Path(path), error=f"No such file: '{path}'"),
            ]
        )

        lines = _capture_terminal_output(result).splitlines()

        assert f"{name} (1)" in lines
        assert f"{name}: Error: No such file: '{path}'" in lines

    def test_messages_aligned_across_rule_id_lengths(self) -> None:
        """MDLxxx IDs are longer than MDxxx IDs; messages still start in one column."""
        violations = [
            Violation(line=3, column=1, rule_id="MDL001", rule_name="test", message="First"),
            Violation(line=7, column=7, rule_id="MD033", rule_name="test", message="Second"),
        ]
        file_result = FileResult(path=Path("test.md"), violations=violations)

        output = _capture_terminal_output(LintResult(files=[file_result]))

        assert "3:1  MDL001  First" in output
        assert "7:7  MD033   Second" in output

    def test_hint_is_on_the_next_line(self) -> None:
        """The violation stays on one line, and the hint lines up with its message."""
        lines = _capture_terminal_output(LintResult(files=[HINT_FILE])).splitlines()

        assert lines[1:5] == [
            " 3:1  MDL005  Bad key",
            "              use `parents`",
            "12:1  MD001   Bad level",
            "",
        ]

    def test_line_breaks_in_message_and_hint(self) -> None:
        lines = _capture_terminal_output(LintResult(files=[MULTILINE_FILE])).splitlines()

        assert lines[1:5] == [
            "1:1  MDL003  Matches '(?x) a  b '",
            "             First second.",
            "2:1  MDL003  Bad",
            "",
        ]

    def test_hint_is_dimmed(self) -> None:
        console = Console(force_terminal=True, color_system="standard", width=120)
        with console.capture() as capture:
            print_results(LintResult(files=[HINT_FILE]), console=console)

        assert "\x1b[2m              use `parents`\x1b[0m" in capture.get().splitlines()

    def test_hint_is_not_markup(self) -> None:
        violation = Violation(1, 1, "MD001", "test", "Bad", hint="use [red] or :x:")
        result = LintResult(files=[FileResult(path=Path("test.md"), violations=[violation])])

        assert "use [red] or :x:" in _capture_terminal_output(result)

    @staticmethod
    def _result(*messages: str) -> LintResult:
        violations = [Violation(1, 1, "MD001", "test", message) for message in messages]
        return LintResult(files=[FileResult(path=Path("test.md"), violations=violations)])

    @pytest.mark.parametrize("color", [True, False])
    def test_lines_keep_order_and_style(self, color: bool) -> None:
        """Lines printed together and lines laid out by Rich look the same and stay in order."""
        messages = {
            "Plain": "Plain",
            "[red]not markup[/red] :x:": "[red]not markup[/red] :x:",
            "Tab\there": "Tab here",
            "Bell\a": "Bell",
            "日本語": "日本語",
            "long " * 50 + "end": "long " * 50 + "end",
        }
        console = Console(
            force_terminal=color,
            color_system="standard" if color else None,
            soft_wrap=True,
            width=40,
        )
        with console.capture() as capture:
            print_results(self._result(*messages), console=console)

        prefix = "\x1b[2m1:1  \x1b[0m\x1b[33mMD001  \x1b[0m" if color else "1:1  MD001  "
        lines = capture.get().split("\n")
        assert lines[1:7] == [prefix + message for message in messages.values()]

    def test_console_without_soft_wrap_wraps_lines(self) -> None:
        console = Console(width=20)
        with console.capture() as capture:
            print_results(self._result("one two three four"), console=console)

        assert capture.get().splitlines()[1:3] == ["1:1  MD001  one two ", "three four"]

    def test_lines_before_an_unencodable_message_are_printed(self) -> None:
        raw = io.BytesIO()
        console = Console(file=io.TextIOWrapper(raw, encoding="ascii"), soft_wrap=True)

        with pytest.raises(UnicodeEncodeError):
            print_results(self._result("First", "日本語"), console=console)

        assert b"MD001  First" in raw.getvalue()

    def test_hint_and_context_follow_their_line(self) -> None:
        """Only lines with nothing below them can be printed together."""
        violations = [
            Violation(1, 1, "MD001", "test", "First", hint="Do this"),
            Violation(1, 1, "MD001", "test", "Second"),
        ]
        file_result = FileResult(path=Path("test.md"), violations=violations, content="Text")
        result = LintResult(files=[file_result])
        console = Console(soft_wrap=True)
        with console.capture() as capture:
            print_results(result, console=console)
            print_results(result, console=console, show_context=True)

        lines = [line.strip() for line in capture.get().splitlines() if line.strip()]
        first, second, context = "1:1  MD001  First", "1:1  MD001  Second", ["1: Text", "^"]
        assert lines[1:4] == [first, "Do this", second]
        assert lines[6:13] == [first, "Do this", *context, second, *context]

    def test_plain_lines_are_printed_together(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Rich takes too long to print each violation of a large run on its own."""
        calls = 0
        original = Console.print

        def counting_print(self: Console, *args: Any, **kwargs: Any) -> None:
            nonlocal calls
            calls += 1
            original(self, *args, **kwargs)

        monkeypatch.setattr(Console, "print", counting_print)
        console = Console(soft_wrap=True)
        with console.capture() as capture:
            print_results(self._result(*map(str, range(2500))), console=console)

        lines = capture.get().splitlines()
        assert [line.split()[-1] for line in lines[1:2501]] == [str(i) for i in range(2500)]
        assert calls < 20


class TestTerminalContext:
    """Tests for terminal output with --show-context."""

    SAMPLE_CONTENT = "# Heading\n\nSome text here.\n\nAnother paragraph.\n\nFinal line.\n"

    def test_hint_comes_before_context(self) -> None:
        violation = HINT_FILE.violations[0]
        file_result = FileResult(
            path=Path("test.md"), violations=[violation], content=HINT_FILE.content
        )

        output = _capture_terminal_output(LintResult(files=[file_result]), show_context=True)

        assert output.splitlines()[1:8] == [
            "3:1  MDL005  Bad key",
            "             use `parents`",
            "",
            "    1: ---",
            "    2: title: A",
            "    3: parent: B",
            "       ^",
        ]

    def test_context_shows_surrounding_lines(self) -> None:
        """Context shows ±2 surrounding lines with line numbers."""
        violation = Violation(line=4, column=1, rule_id="MD001", rule_name="test", message="Test")
        file_result = FileResult(
            path=Path("test.md"),
            violations=[violation],
            content=self.SAMPLE_CONTENT,
        )
        result = LintResult(files=[file_result])

        output = _capture_terminal_output(result, show_context=True)

        assert "2: " in output
        assert "3: Some text here." in output
        assert "4: " in output  # violation line (blank in content)
        assert "5: Another paragraph." in output
        assert "6: " in output
        assert "^" in output

    def test_context_at_first_line(self) -> None:
        """Context at line 1 doesn't go negative."""
        violation = Violation(line=1, column=1, rule_id="MD001", rule_name="test", message="Test")
        file_result = FileResult(
            path=Path("test.md"),
            violations=[violation],
            content=self.SAMPLE_CONTENT,
        )
        result = LintResult(files=[file_result])

        output = _capture_terminal_output(result, show_context=True)

        assert "1: # Heading" in output
        assert "2: " in output
        assert "3: Some text here." in output
        assert "^" in output

    def test_context_at_last_line(self) -> None:
        """Context at last line doesn't exceed total lines."""
        content = "Line 1\nLine 2\nLine 3\n"
        violation = Violation(line=3, column=1, rule_id="MD001", rule_name="test", message="Test")
        file_result = FileResult(
            path=Path("test.md"),
            violations=[violation],
            content=content,
        )
        result = LintResult(files=[file_result])

        output = _capture_terminal_output(result, show_context=True)

        assert "1: Line 1" in output
        assert "2: Line 2" in output
        assert "3: Line 3" in output
        assert "^" in output

    def test_context_caret_at_column(self) -> None:
        """Caret appears at the correct column."""
        content = "Some text here\n"
        violation = Violation(line=1, column=6, rule_id="MD001", rule_name="test", message="Test")
        file_result = FileResult(
            path=Path("test.md"),
            violations=[violation],
            content=content,
        )
        result = LintResult(files=[file_result])

        output = _capture_terminal_output(result, show_context=True)

        lines = output.split("\n")
        caret_lines = [line for line in lines if line.strip() == "^"]
        assert len(caret_lines) == 1
        # Caret position: indent(4) + line_num_width(1) + ": "(2) + column-1(5) = 12
        assert caret_lines[0].index("^") == 12

    def test_no_context_without_flag(self) -> None:
        """Context is not shown when show_context is False."""
        violation = Violation(line=1, column=1, rule_id="MD001", rule_name="test", message="Test")
        file_result = FileResult(
            path=Path("test.md"),
            violations=[violation],
            content="# Heading\n",
        )
        result = LintResult(files=[file_result])

        output = _capture_terminal_output(result, show_context=False)

        assert "# Heading" not in output
        assert "^" not in output

    def test_no_context_without_content(self) -> None:
        """Context is not shown when content is None."""
        violation = Violation(line=1, column=1, rule_id="MD001", rule_name="test", message="Test")
        file_result = FileResult(
            path=Path("test.md"),
            violations=[violation],
        )
        result = LintResult(files=[file_result])

        output = _capture_terminal_output(result, show_context=True)

        assert "^" not in output

    def test_content_is_split_once(self) -> None:
        """Splitting a large file again for each of its violations takes too long."""
        splits = 0

        class CountingStr(str):
            def split(self, *args: Any, **kwargs: Any) -> list[str]:
                nonlocal splits
                splits += 1
                return super().split(*args, **kwargs)

        violations = [Violation(line, 1, "MD001", "test", "Bad") for line in (1, 3, 5)]
        file_result = FileResult(
            path=Path("test.md"), violations=violations, content=CountingStr(self.SAMPLE_CONTENT)
        )

        output = _capture_terminal_output(LintResult(files=[file_result]), show_context=True)

        assert output.count("^") == 3
        assert splits == 1

    def test_context_with_stdin(self) -> None:
        """Context works with stdin path."""
        content = "# Heading\nBad line\n"
        violation = Violation(line=2, column=1, rule_id="MD001", rule_name="test", message="Test")
        file_result = FileResult(
            path=Path("<stdin>"),
            violations=[violation],
            content=content,
        )
        result = LintResult(files=[file_result])

        output = _capture_terminal_output(result, show_context=True)

        assert "stdin" in output
        assert "1: # Heading" in output
        assert "2: Bad line" in output
        assert "^" in output


class TestTerminalSummary:
    """The summary line accounts for every file, including ones that could not be read."""

    VIOLATION = Violation(line=1, column=1, rule_id="MD001", rule_name="test", message="Test")

    def _file(self, kind: str) -> FileResult:
        if kind == "error":
            return FileResult(path=Path("bad.md"), error="'utf-8' codec can't decode byte")
        if kind == "violation":
            return FileResult(path=Path("v.md"), violations=[self.VIOLATION], content="# H\n")
        result = FileResult(path=Path("ok.md"), content="# H\n")
        result.was_fixed = kind == "fixed"
        return result

    @pytest.mark.parametrize(
        ("kinds", "summary"),
        [
            (["clean"], "✓ All files valid (1 file checked)"),
            (["violation", "clean"], "✘ Found 1 violation in 1 file (2 files checked)"),
            (["error", "error"], "✘ Found errors in 2 files (2 files checked)"),
            (
                ["violation", "error"],
                "✘ Found 1 violation in 1 file and errors in 1 file (2 files checked)",
            ),
            (["fixed"], "✓ Fixed 1 file. All files valid (1 file checked)"),
            (
                ["fixed", "violation"],
                "✓ Fixed 1 file. 1 violation remaining in 1 file (2 files checked)",
            ),
            (["fixed", "error"], "✓ Fixed 1 file. Errors in 1 file (2 files checked)"),
        ],
    )
    def test_summary_line(self, kinds: list[str], summary: str) -> None:
        result = LintResult(files=[self._file(kind) for kind in kinds])

        output = _capture_terminal_output(result)

        assert output.splitlines()[-1] == summary
