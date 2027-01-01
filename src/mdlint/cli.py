# Lazy on Python 3.15+
__lazy_modules__ = ["difflib", "rich.markdown", "rich.syntax"]

import dataclasses
import difflib
import io
import os
import re
import sys
from functools import partial
from pathlib import Path
from typing import Any, Literal, get_args, get_origin

import rich_click as click
from rich.console import Console, Group
from rich.markdown import Markdown
from rich.padding import Padding
from rich.panel import Panel
from rich.syntax import Syntax

from mdlint import __version__
from mdlint.config import (
    ConfigError,
    apply_cli_overrides,
    check_needed_options,
    load_config,
    resolve_file_config,
    resolve_rule_names,
)
from mdlint.linter import Linter, LintResult, discover_files
from mdlint.output.json import format_json
from mdlint.output.junit import format_junit
from mdlint.output.terminal import print_results
from mdlint.paths import matches_patterns
from mdlint.rules.base import Rule
from mdlint.rules.registry import RULE_REGISTRY, resolve_rule_id

# Maximum width of rule documentation and help output; narrower terminals use their own width
RULE_DOC_WIDTH = 120
HELP_CONFIG_WIDTH = 120
RULE_DOC_INDENT = 2

CONTEXT_SETTINGS = {
    "help_option_names": ["-h", "--help"],
}


class _Group(click.RichGroup):
    """Lets every command, and --help, print characters that the encoding of stdout lacks.

    Up to Python 3.14, Windows uses a code page such as cp1252 when the output goes to a pipe or a
    file. Files there can have names and text that it cannot encode.
    """

    def main(self, *args: Any, **kwargs: Any) -> Any:
        # sys.stdout is None if the process starts with stdout closed.
        if isinstance(sys.stdout, io.TextIOWrapper):
            # As Python does for stderr. Unlike "replace", it still tells which file is meant.
            sys.stdout.reconfigure(errors="backslashreplace")
        return super().main(*args, **kwargs)


@click.group(cls=_Group, context_settings=CONTEXT_SETTINGS)
@click.rich_config(
    help_config=click.RichHelpConfiguration(text_markup="markdown", max_width=HELP_CONFIG_WIDTH)
)
@click.version_option(version=__version__, prog_name="mdlint")
def cli() -> None:
    """mdlint - A Python Markdown linter."""


@cli.command()
@click.rich_config(
    help_config=click.RichHelpConfiguration(
        option_groups={
            "mdlint check": [
                {
                    "name": "Rule selection",
                    "options": ["--select", "--ignore", "--extend-select", "--extend-ignore"],
                },
                {
                    "name": "File selection",
                    "options": ["--exclude", "--extend-exclude", "--no-exclude", "--no-ignore"],
                },
                {
                    "name": "Output options",
                    "options": [
                        "--format",
                        "--fix",
                        "--diff",
                        "--verbose",
                        "--show-files",
                        "--show-context",
                    ],
                },
            ],
        },
        max_width=HELP_CONFIG_WIDTH,
    )
)
@click.argument("paths", nargs=-1, type=click.Path())
@click.option(
    "--format",
    "-f",
    "output_format",
    type=click.Choice(["terminal", "json", "junit"]),
    default="terminal",
    help="Output format.",
)
@click.option(
    "--config",
    "-c",
    "config_path",
    multiple=True,
    help="Path to config file or inline TOML (e.g., MD003.style='atx'). Inline TOML is repeatable.",
)
@click.option(
    "--select",
    "-s",
    multiple=True,
    help="Rules to run. Replaces any select list in config (repeatable).",
)
@click.option(
    "--ignore",
    "-i",
    multiple=True,
    help="Rules to skip. Replaces any ignore list in config (repeatable).",
)
@click.option(
    "--extend-select",
    "-S",
    multiple=True,
    help="Rules to add on top of the select list. Without such a list, all rules already run "
    "(repeatable).",
)
@click.option(
    "--extend-ignore",
    "-I",
    multiple=True,
    help="Rules to add on top of the ignore list (repeatable).",
)
@click.option(
    "--exclude",
    multiple=True,
    help="Files/directories to leave out, relative to the current directory. "
    "Replaces config exclude list (repeatable).",
)
@click.option(
    "--extend-exclude",
    multiple=True,
    help="Files/directories to leave out on top of the config exclude list, relative to the "
    "current directory (repeatable).",
)
@click.option(
    "--no-exclude",
    is_flag=True,
    help="Ignore the exclude list from the configuration for this run.",
)
@click.option(
    "--no-ignore",
    is_flag=True,
    default=False,
    help="Disable .gitignore pattern matching.",
)
@click.option(
    "--verbose",
    "-v",
    is_flag=True,
    default=False,
    help="Show files being processed.",
)
@click.option(
    "--show-files",
    is_flag=True,
    default=False,
    help="List files that would be linted and exit.",
)
@click.option(
    "--show-context",
    is_flag=True,
    default=False,
    help="Show surrounding lines for each violation.",
)
@click.option(
    "--fix",
    is_flag=True,
    default=False,
    help="Auto-fix violations where possible.",
)
@click.option(
    "--diff",
    is_flag=True,
    default=False,
    help="Show the changes --fix would make as a unified diff, without writing files.",
)
def check(
    paths: tuple[str, ...],
    output_format: str,
    config_path: tuple[str, ...],
    select: tuple[str, ...],
    ignore: tuple[str, ...],
    extend_select: tuple[str, ...],
    extend_ignore: tuple[str, ...],
    exclude: tuple[str, ...],
    extend_exclude: tuple[str, ...],
    no_exclude: bool,
    no_ignore: bool,
    verbose: bool,
    show_files: bool,
    show_context: bool,
    fix: bool,
    diff: bool,
) -> None:
    """Lint Markdown files for style violations.

    PATHS can be files or directories. Use '-' for stdin. If no paths provided, lints current
    directory.
    """
    if diff and fix:
        raise click.UsageError("--diff cannot be used with --fix.")
    if diff and output_format != "terminal":
        raise click.UsageError(f"--diff cannot be used with --format {output_format}.")
    if fix and paths == ("-",) and output_format != "terminal":
        raise click.UsageError(f"--fix - cannot be used with --format {output_format}.")

    try:
        # Validate every rule flag at once so all unknown names are reported together
        resolve_rule_names(sorted({*select, *ignore, *extend_select, *extend_ignore}))
        config = load_config(config_path=config_path)
        cli_flags = {
            "select": tuple(resolve_rule_names(select)),
            "ignore": tuple(resolve_rule_names(ignore)),
            "extend_select": tuple(resolve_rule_names(extend_select)),
            "extend_ignore": tuple(resolve_rule_names(extend_ignore)),
        }
        selected = cli_flags["select"] + cli_flags["extend_select"]
        check_needed_options(apply_cli_overrides(config, **cli_flags), selected)
    except ConfigError as e:
        click.echo(f"Error: {e}", err=True)
        sys.exit(2)
    config_for_file = None
    if config.overrides:
        config_for_file = partial(resolve_file_config, config=config, cli_flags=cli_flags)
    config = apply_cli_overrides(config, **cli_flags)

    if verbose and config.source:
        click.secho(f"Using config: {config.source}", dim=True, err=True)

    linter = Linter(config.rules, config.enabled_rules, config_for_file)
    if verbose:
        scope = " (before overrides)" if config.overrides else ""
        click.secho(
            f"Linting with these rules enabled{scope}: {', '.join(sorted(config.enabled_rules))}",
            dim=True,
            err=True,
        )

    # Handle stdin
    if len(paths) == 1 and paths[0] == "-":
        try:
            content = sys.stdin.buffer.read().decode("utf-8")
        except UnicodeDecodeError as e:
            click.echo(f"Error: <stdin>: {e}", err=True)
            sys.exit(2)
        if diff:
            file_result = linter.diff_file(Path("<stdin>"), content=content)
        elif fix:
            file_result, fixed_content = linter.fix_stdin(content)
            # Written as bytes: fix_stdin already restored the input's line endings, and a
            # text-mode stdout (as on Windows) would translate them a second time.
            click.echo(fixed_content.encode("utf-8"), nl=False)
            # Callers use stdout as the new text. Some of them show any stderr output as an error,
            # so nothing is printed if no violations remain.
            if file_result.violations:
                print_results(
                    LintResult(files=[file_result]),
                    console=Console(stderr=True, soft_wrap=True),
                    show_context=show_context,
                )
            sys.exit(1 if file_result.violations else 0)
        else:
            file_result = linter.lint_stdin(content)
        result = LintResult(files=[file_result])
    else:
        # Default to current directory if no paths
        if not paths:
            paths = (".",)

        path_list = [Path(p) for p in paths]
        for path in path_list:
            # Before Python 3.14, Path.exists() raises an error below a directory without access
            if not os.path.exists(path):
                name = click.format_filename(path)
                click.echo(f"Error: no such file or directory: {name}", err=True)
                sys.exit(2)

        # Kept apart from the config's list, which is relative to another directory
        flag_patterns = exclude + extend_exclude

        def is_excluded(path: Path) -> bool:
            if not (exclude or no_exclude) and config.excludes(path):
                return True
            return bool(flag_patterns) and matches_patterns(path, flag_patterns)

        if show_files:
            unreadable: dict[Path, str] = {}
            files = discover_files(
                path_list,
                respect_gitignore=not no_ignore,
                is_excluded=is_excluded,
                unreadable=unreadable,
            )
            # A caller piping this list to xargs needs the original file name.
            for file in files:
                click.echo(os.fsencode(file))
            for error in unreadable.values():
                click.echo(f"Error: {error}", err=True)
            sys.exit(2 if unreadable else 0)

        if verbose:
            click.secho(f"Scanning {len(path_list)} path(s)...", dim=True, err=True)

        if diff:
            result = linter.diff_paths(
                path_list, respect_gitignore=not no_ignore, is_excluded=is_excluded
            )
        elif fix:
            result = linter.fix_paths(
                path_list, respect_gitignore=not no_ignore, is_excluded=is_excluded
            )
        else:
            result = linter.lint_paths(
                path_list, respect_gitignore=not no_ignore, is_excluded=is_excluded
            )

        if verbose:
            click.secho(f"Found {result.files_checked} file(s)", dim=True, err=True)

    # Write bytes before the report so that `patch` gets the original file names
    # and line endings (including CRLF, which Rich would strip).
    for file_result in result.files:
        if file_result.diff:
            click.echo(file_result.diff.encode("utf-8", "surrogateescape"), nl=False)

    # Output results
    if output_format == "json":
        click.echo(format_json(result))
    elif output_format == "junit":
        click.echo(format_junit(result))
    else:
        print_results(result, show_context=show_context)

    sys.exit(result.exit_code)


@cli.command()
@click.argument("rule_id", required=False)
@click.option(
    "--show-examples",
    "-e",
    is_flag=True,
    default=False,
    help="Show valid/invalid examples for the rule.",
)
def rule(rule_id: str | None, show_examples: bool) -> None:
    """Display rule documentation.

    RULE_ID is the ID (`MD013`, `md13`), number (`13`) or name (`line-length`) of a rule, or
    a part of its name (`length`). Shows detailed documentation for that rule, or lists the
    rules if several names contain RULE_ID.

    Without RULE_ID, lists all available rules.
    """
    console = Console()
    console.width = min(console.width, RULE_DOC_WIDTH)

    if rule_id is None:
        # List all rules
        console.print("[bold]Available rules:[/bold]\n")
        _print_rule_list(console, sorted(RULE_REGISTRY))
        raise SystemExit(0)  # ty doesn't recognize sys.exit(0) as terminating function

    query = rule_id.strip().lower()
    # Only this command accepts IDs without the exact leading zeros. Configs, flags and
    # directives are kept and shared, so there an ID has one spelling.
    if match := re.fullmatch(r"(mdl?)?(\d+)", query):
        number = int(match[2])
        # A bare number can mean both an MD and an MDL rule
        prefixes = [match[1]] if match[1] else ["md", "mdl"]
        candidates = [resolve_rule_id(f"{prefix}{number:03d}") for prefix in prefixes]
    else:
        candidates = [resolve_rule_id(query)]
    matches = [rid for rid in candidates if rid]

    if query and not matches:
        matches = sorted(rid for rid, cls in RULE_REGISTRY.items() if query in cls.name.lower())
        if len(matches) > 1:
            console.print(f"[bold]Rules matching '{query}':[/bold]\n")
            _print_rule_list(console, matches)
            return

    if not matches:
        click.echo(f"Error: Unknown rule '{rule_id}'", err=True)
        names = [rule_class.name for rule_class in RULE_REGISTRY.values()]
        if suggestions := difflib.get_close_matches(query, names):
            click.echo(f"Did you mean: {', '.join(suggestions)}?", err=True)
        sys.exit(2)

    _print_rule(console, RULE_REGISTRY[matches[0]], show_examples)
    for other_id in matches[1:]:
        name = RULE_REGISTRY[other_id].name
        console.print(f"Also: {other_id} {name} (mdlint rule {other_id.lower()})")


def _print_rule_list(console: Console, rule_ids: list[str]) -> None:
    """Print one line for each rule, with columns that line up across all rules."""
    id_width = max(len(rid) for rid in RULE_REGISTRY)
    for rid in rule_ids:
        rule_class = RULE_REGISTRY[rid]
        console.print(
            f"  [yellow]{rid:<{id_width}}[/yellow]  {rule_class.name:20}  {rule_class.summary}"
        )


def _print_rule(console: Console, rule_class: type[Rule], show_examples: bool) -> None:
    """Print the documentation of one rule."""
    console.print(f"[bold yellow]{rule_class.id}[/bold yellow]: {rule_class.name}\n")
    console.print(f"  {rule_class.summary}\n")

    if rule_class.description:
        console.print(Padding("[bold]What it does:[/bold]", (0, 0, 0, RULE_DOC_INDENT)))
        console.print(Padding(Markdown(rule_class.description), (0, 0, 1, RULE_DOC_INDENT)))

    if rule_class.rationale:
        console.print(Padding("[bold]Why is this bad?[/bold]", (0, 0, 0, RULE_DOC_INDENT)))
        console.print(Padding(Markdown(rule_class.rationale), (0, 0, 1, RULE_DOC_INDENT)))

    config_class = rule_class.config_class
    config_fields = list(dataclasses.fields(config_class))
    if config_fields:
        console.print("  [bold]Configuration:[/bold]")
        for f in config_fields:
            default = f.default if f.default is not dataclasses.MISSING else None
            # Extract metadata
            metadata = f.metadata if f.metadata else {}
            description = metadata.get("description", "")
            option_descriptions = metadata.get("option_descriptions", {})
            # Extract options from Literal types
            field_type = f.type
            options = None
            if get_origin(field_type) is Literal:
                options = get_args(field_type)
            if description:
                console.print(Padding(f"[cyan]{f.name}[/cyan]: {description}", (0, 0, 0, 4)))
            else:
                console.print(Padding(f"[cyan]{f.name}[/cyan]", (0, 0, 0, 4)))
            console.print(Padding(f"default: {default}", (0, 0, 0, 6)))
            if options:
                if option_descriptions:
                    console.print("      options:")
                    # Calculate max width for alignment
                    max_width = max(len(str(o)) for o in options)
                    for opt in options:
                        opt_desc = option_descriptions.get(opt, "")
                        console.print(f"        {opt:<{max_width}} - {opt_desc}")
                else:
                    options_str = " | ".join(str(o) for o in options)
                    console.print(f"      options: {options_str}")
        console.print()

    if not show_examples:
        return

    panel_width = console.width - RULE_DOC_INDENT
    panels = []

    if rule_class.example_invalid:
        syntax = Syntax(rule_class.example_invalid.rstrip(), "markdown", theme="ansi_dark")
        panel = Panel(
            syntax,
            title="[red]Invalid[/red]",
            title_align="left",
            border_style="red",
            width=panel_width,
        )
        panels.append(panel)

    if rule_class.example_valid:
        syntax = Syntax(rule_class.example_valid.rstrip(), "markdown", theme="ansi_dark")
        panel = Panel(
            syntax,
            title="[green]Valid[/green]",
            title_align="left",
            border_style="green",
            width=panel_width,
        )
        panels.append(panel)

    if panels:
        console.print(Padding(Group(*panels), (0, 0, 0, RULE_DOC_INDENT)))


if __name__ == "__main__":
    cli()
