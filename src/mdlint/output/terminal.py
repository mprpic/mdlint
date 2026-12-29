from rich.console import Console
from rich.markup import escape
from rich.text import Text
from rich_click import format_filename

from mdlint.linter import LintResult
from mdlint.output.text import one_line


def _pluralize(count: int, word: str) -> str:
    return f"{count} {word}{'s' if count != 1 else ''}"


def _print_context(
    console: Console,
    content: str,
    violation_line: int,
    violation_column: int,
) -> None:
    """Print surrounding context lines for a violation.

    Shows two lines around the violation with the violation line in bold
    and a red caret pointing to the violation column.
    """
    lines = content.split("\n")
    total_lines = len(lines)

    start = max(1, violation_line - 2)
    end = min(total_lines, violation_line + 2)

    line_num_width = len(str(end))
    indent = "    "

    for line_num in range(start, end + 1):
        line_content = lines[line_num - 1]
        prefix = f"{indent}{line_num:>{line_num_width}}: "
        text = Text()
        if line_num == violation_line:
            text.append(prefix)
            text.append(line_content, style="bold")
        else:
            text.append(prefix)
            text.append(line_content)
        console.print(text)

        if line_num == violation_line:
            caret_offset = len(indent) + line_num_width + 2 + violation_column - 1
            caret_text = Text(" " * caret_offset + "^", style="red")
            console.print(caret_text)


def print_results(
    result: LintResult,
    console: Console | None = None,
    show_context: bool = False,
) -> None:
    """Print linting results to terminal with Rich formatting.

    Args:
        result: The linting result to print.
        console: Optional Rich console to use. If None, creates a new Console.
        show_context: Whether to show surrounding lines for each violation.
    """
    if console is None:
        # Each line is a record people grep and click through to; let the terminal wrap it
        # instead of Rich breaking long paths and messages across lines.
        console = Console(soft_wrap=True)

    max_lc_width = 0
    max_id_width = 0
    for f in result.files:
        for v in f.violations:
            max_lc_width = max(max_lc_width, len(f"{v.line}:{v.column}"))
            max_id_width = max(max_id_width, len(v.rule_id))

    for file_result in result.files:
        # Rich would read brackets in a path as markup and names such as ":x:" as emoji
        path = escape(format_filename(file_result.path))

        if file_result.error:
            error = escape(format_filename(file_result.error))
            console.print(f"[red]{path}[/red]: Error: {error}", emoji=False)
            continue

        if not file_result.violations:
            continue

        # File header
        console.print(f"[bold]{path}[/bold] ({len(file_result.violations)})", emoji=False)

        # Violations
        for violation in file_result.violations:
            line_col = f"{violation.line}:{violation.column}"
            text = Text()
            text.append(f"{line_col:>{max_lc_width}}  ", style="dim")
            text.append(f"{violation.rule_id:<{max_id_width}}  ", style="yellow")
            # A duplicate front matter value can name another file in the message.
            text.append(format_filename(one_line(violation.message)))
            console.print(text)
            if hint := one_line(violation.hint or ""):
                # On its own line, so that the line above stays one record to grep
                indent = " " * (max_lc_width + max_id_width + 4)
                console.print(Text(indent + format_filename(hint), style="dim"))

            if show_context and file_result.content is not None:
                console.print()
                _print_context(
                    console,
                    file_result.content,
                    violation.line,
                    violation.column,
                )
                console.print()

        for rule_id in file_result.refused_fixes:
            console.print(
                f"[dim]{rule_id} fix not applied: it would change how the document renders[/dim]"
            )

        console.print()  # Blank line between files

    # Summary line
    checked = _pluralize(result.files_checked, "file")
    # Files that could not be read have no violations, so they need their own mention or
    # a run that failed on every file reads as "0 violations in 0 files".
    problems: list[str] = []
    if result.total_violations > 0:
        violations = _pluralize(result.total_violations, "violation")
        files = _pluralize(result.files_with_violations, "file")
        remaining = " remaining" if result.files_fixed or result.files_with_diff else ""
        problems.append(f"{violations}{remaining} in {files}")
    if result.files_with_errors > 0:
        problems.append(f"errors in {_pluralize(result.files_with_errors, 'file')}")
    summary = " and ".join(problems)

    if result.files_fixed > 0:
        fixed = _pluralize(result.files_fixed, "file")
        status = summary[0].upper() + summary[1:] if summary else "All files valid"
        console.print(f"[green]✓[/green] Fixed {fixed}. {status} ({checked} checked)")
    elif result.files_with_diff > 0:
        would_fix = _pluralize(result.files_with_diff, "file")
        status = f". {summary[0].upper()}{summary[1:]}" if summary else ""
        console.print(f"[red]✘[/red] Would fix {would_fix}{status} ({checked} checked)")
    elif summary:
        console.print(f"[red]✘[/red] Found {summary} ({checked} checked)")
    else:
        console.print(f"[green]✓[/green] All files valid ({checked} checked)")
