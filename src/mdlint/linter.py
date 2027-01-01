# Lazy on Python 3.15+
__lazy_modules__ = ["concurrent.futures", "difflib", "multiprocessing"]

import difflib
import math
import multiprocessing
import os
import re
import stat
import sys
from bisect import bisect_right
from collections import defaultdict
from collections.abc import Callable, Iterator
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from functools import cache, lru_cache, partial
from itertools import groupby
from pathlib import Path
from typing import Any, ClassVar, Literal, NamedTuple

from mdlint.config import Configuration
from mdlint.document import MARKDOWN_EXTENSIONS, Document, front_matter_end
from mdlint.edits import safe_edits
from mdlint.paths import relative_path, share_lookups, share_lookups_in_worker
from mdlint.rules.base import Rule, RuleConfig
from mdlint.rules.mdl001 import MDL001
from mdlint.rules.mdl005 import MDL005, MDL005Config, UniqueValue, unique_values
from mdlint.rules.mdl007 import (
    MDL007,
    MDL007Config,
    linked_pages,
    page_identity,
    read_linked_pages,
)
from mdlint.rules.registry import RULE_REGISTRY
from mdlint.suppression import filter_suppressed, find_unused_directives
from mdlint.violation import Violation

# Upper bound on fix passes per file; see Linter.fix_file().
MAX_FIX_PASSES = 10

_BOM = "\ufeff"
_LINE_ENDING = re.compile(r"\r\n?|\n")
# A line up to and including "\n", or the unterminated last line. Like `patch`, this keeps
# "\r" as part of the line, so CRLF lines keep their ending and a lone CR is not a break.
_LINE = re.compile(r"[^\n]*\n|[^\n]+")
_PRE = re.compile(r"(<pre(?=[\s>]).*?</pre>)", re.DOTALL | re.IGNORECASE)
_PRE_TRAILING_SPACE = re.compile(r"[ \t]+(?=\n|(?:</code>)?</pre>)", re.IGNORECASE)

_STDIN = Path("<stdin>")

# How Linter._process_files() handles each file
Mode = Literal["lint", "fix", "diff"]

RulesById = dict[str, tuple[Rule, RuleConfig]]


def _split_encoding(text: str) -> tuple[str, str, str]:
    """Separate a leading BOM and the line-ending style from the text that rules see.

    Rules and markdown-it expect "\\n"-separated lines and would read a BOM as content (so a
    first-line heading is not seen as one). Fixes put both back on write, so the only changes
    to a file are the ones rules made.

    Returns:
        Tuple of (bom, newline, text): bom is "" or U+FEFF, newline is the first line ending
        found ("\\n" if there is none), and text has every line ending replaced by "\\n".
    """
    bom = _BOM if text.startswith(_BOM) else ""
    match = _LINE_ENDING.search(text)
    newline = match.group() if match else "\n"
    return bom, newline, _LINE_ENDING.sub("\n", text[len(bom) :])


def _unified_diff(path: Path, before: str, after: str) -> str:
    """A unified diff of a file's content, which `patch -p0` and `git apply -p0` can apply.

    Lines keep their own endings so that CRLF files diff as they are written, and a last
    line without one gets the marker `patch` needs to reproduce that. A name with a space
    ends with a tab, as `git diff` writes it, or `patch` would stop reading it at the space.
    """
    name = f"{path}\t" if " " in str(path) else str(path)
    lines = difflib.unified_diff(_LINE.findall(before), _LINE.findall(after), name, name)
    return "".join(
        line if line.endswith("\n") else f"{line}\n\\ No newline at end of file\n" for line in lines
    )


@lru_cache(maxsize=1)
def _parse(path: Path, content: str) -> Document:
    """Parse a version of the file being fixed.

    The last one is kept because a fix is first rendered, to check it, and then becomes the
    document that the next rules see. Linter._fix() clears it for each file.
    """
    return Document(path, content)


@cache
def _rendering(path: Path, content: str, *, keep_code_whitespace: bool = True) -> str:
    """The HTML a document renders to, ignoring whitespace a browser would collapse.

    Formatting fixes may change whitespace (tabs to spaces, blank lines, indentation) but
    must keep every element, so runs of whitespace and whitespace around tags are dropped
    before comparing. A browser shows the whitespace in a <pre> as written, so it is kept,
    except at the end of a line, unless `keep_code_whitespace` is off.

    Results are cached because every pass over a file looks again for the safe part of a fix.
    Linter._fix() clears them for each file.
    """
    # The newline ending a code block shows as nothing. MD047 adds it to a fence left open
    # at the end of the file.
    html = _parse(path, content).html.replace("\n</code></pre>", "</code></pre>")
    # The capturing group makes every second part a <pre> element
    parts = _PRE.split(html) if keep_code_whitespace else [html]
    for i, part in enumerate(parts):
        if i % 2:
            parts[i] = _PRE_TRAILING_SPACE.sub("", part)
        else:
            text = re.sub(r"\s+", " ", part)
            parts[i] = re.sub(r" ?(<[^>]+>) ?", r"\1", text).strip(" ")
    return "".join(parts)


class _LineEdit(NamedTuple):
    """Replacement of the lines from `start` up to `end` (0-indexed), as part of a fix."""

    start: int
    end: int
    lines: list[str]


def _apply_edits(
    lines: list[str], edits: list[_LineEdit], start: int = 0, end: int | None = None
) -> str:
    """The text of the lines from `start` up to `end`, with the edits that fall inside made."""
    end = len(lines) if end is None else end
    result: list[str] = []
    for edit in edits:
        if start <= edit.start and edit.end <= end:
            result += lines[start : edit.start] + edit.lines
            start = edit.end
    return "\n".join(result + lines[start:end])


def _changed_lines(lines: list[str], fixed: list[str]) -> Iterator[tuple[int, int, int, int]]:
    """Ranges of lines that differ, as (start, end, start in `fixed`, end in `fixed`).

    difflib takes minutes to compare tens of thousands of lines with thousands of changes, so
    this gives it a few hundred lines at a time.
    """
    start = fixed_start = 0
    size = 200
    while start < len(lines) or fixed_start < len(fixed):
        end, fixed_end = start + size, fixed_start + size
        chunk = difflib.SequenceMatcher(
            None, lines[start:end], fixed[fixed_start:fixed_end], autojunk=False
        ).get_opcodes()
        if end < len(lines) or fixed_end < len(fixed):
            # The last lines may match ones after the chunk
            while chunk and chunk[-1][0] != "equal":
                chunk.pop()
            if not chunk:
                size *= 2
                continue
        for tag, a, b, c, d in chunk:
            if tag != "equal":
                yield start + a, start + b, fixed_start + c, fixed_start + d
        start, fixed_start = start + chunk[-1][2], fixed_start + chunk[-1][4]
        size = 200


def _split_fix(lines: list[str], fixed: list[str], blocks: list[int]) -> list[list[_LineEdit]]:
    """Divide a fix into parts that can be made without each other.

    Changes in one top-level block belong together: the items of a list, for example, must all
    move for it to stay one list.

    Args:
        lines: The lines of the document.
        fixed: The lines of the document after the fix.
        blocks: First line of each top-level block, 0-indexed.
    """
    edits: list[_LineEdit] = []
    for start, end, fixed_start, fixed_end in _changed_lines(lines, fixed):
        if end - start == fixed_end - fixed_start:
            # Adjacent changed lines may be in different blocks
            edits += [
                _LineEdit(start + i, start + i + 1, [fixed[fixed_start + i]])
                for i in range(end - start)
            ]
        else:
            edits.append(_LineEdit(start, end, fixed[fixed_start:fixed_end]))
    return [list(part) for _, part in groupby(edits, lambda e: bisect_right(blocks, e.start))]


def _safe_part(document: Document, fixed: str, *, keep_code_whitespace: bool) -> str:
    """Make only those changes of a fix that keep what the document renders to.

    Rendering the whole document for every attempt would take minutes on a large file. Each
    attempt therefore renders only the blocks around the changes it adds. The caller must still
    compare the whole document, since a change can have an effect further away.
    """
    lines = document.content.split("\n")
    blocks = [
        token.map[0]
        for token in document.tokens
        if token.level == 0 and token.nesting >= 0 and token.map
    ]
    rendering = partial(_rendering, document.path, keep_code_whitespace=keep_code_whitespace)
    accepted: list[list[_LineEdit]] = []

    def is_safe(parts: list[list[_LineEdit]]) -> bool:
        nonlocal accepted
        added = parts[len(accepted) :]  # safe_edits() only adds to what it has accepted
        # From the block before the first change to the end of the block after the last one
        first = bisect_right(blocks, added[0][0].start - 1) - 2
        last = bisect_right(blocks, added[-1][-1].end) + 1
        start = blocks[first] if first > 0 else 0
        end = blocks[last] if last < len(blocks) else len(lines)
        # Below the first line of the document, "---" does not open front matter
        prefix = "\n" if start else ""
        before, after = (
            prefix + _apply_edits(lines, edits, start, end)
            for edits in ([], [edit for part in parts for edit in part])
        )
        if rendering(before) != rendering(after):
            return False
        accepted = parts
        return True

    chosen = safe_edits(_split_fix(lines, fixed.split("\n"), blocks), is_safe)
    return _apply_edits(lines, [edit for part in chosen for edit in part])


def _version(path: Path) -> tuple[int, int] | None:
    """Tells whether a file was written since an earlier call; None if it cannot be found."""
    try:
        status = path.stat()
    except OSError:
        return None
    return status.st_mtime_ns, status.st_size


@dataclass
class FileResult:
    """Aggregates violations for a single file.

    Attributes:
        path: File path.
        violations: All violations found.
        error: Error message if file couldn't be read.
        content: File content for context display.
        was_fixed: Whether fixes were written to the file.
        diff: Unified diff of the changes fixes would make, when previewing them with --diff;
            empty if there are none.
        refused_fixes: IDs of rules with violations that were not fixed because that would change
            how the document renders, so they remain for the user to fix by hand.
        unique_values: Front matter values that no other file may have, for _report_duplicates().
        links: Identities of the pages it links to, for _report_orphans(); None if not collected.
        orphan: What _report_orphans() reports if no other page links to this one.
        unwritten: What Linter._write_fixes() has yet to write to the file; None if nothing.
    """

    path: Path
    violations: list[Violation] = field(default_factory=list)
    error: str | None = None
    content: str | None = None
    was_fixed: bool = False
    diff: str = ""
    refused_fixes: list[str] = field(default_factory=list)
    unique_values: list[UniqueValue] = field(default_factory=list)
    links: frozenset[str] | None = None
    orphan: list[Violation] = field(default_factory=list)
    unwritten: str | None = None


@dataclass
class LintResult:
    """Aggregates results across all files.

    Attributes:
        files: Results per file.
    """

    files: list[FileResult] = field(default_factory=list)

    @property
    def files_checked(self) -> int:
        """Total files processed."""
        return len(self.files)

    @property
    def files_with_violations(self) -> int:
        """Files with at least one violation."""
        return sum(1 for f in self.files if f.violations)

    @property
    def files_with_errors(self) -> int:
        """Files that couldn't be processed."""
        return sum(1 for f in self.files if f.error)

    @property
    def files_fixed(self) -> int:
        """Files where fixes were applied."""
        return sum(1 for f in self.files if f.was_fixed)

    @property
    def files_with_diff(self) -> int:
        """Files that fixes would change, when previewing them with --diff."""
        return sum(1 for f in self.files if f.diff)

    @property
    def total_violations(self) -> int:
        """Sum of all violations."""
        return sum(len(f.violations) for f in self.files)

    @property
    def exit_code(self) -> int:
        """Exit code based on results.

        Returns:
            0: No violations, no errors.
            1: Violations found, or files that --diff shows fixes would change (with or
                without errors).
            2: Errors only (no violations).
        """
        if self.total_violations > 0 or self.files_with_diff > 0:
            return 1
        if self.files_with_errors > 0:
            return 2
        return 0


def _is_file(path: Path) -> bool:
    """Whether a path is a file, or may be one that cannot be accessed.

    Reading the latter fails, which reports it. Path.is_file() raises an error or returns False,
    depending on the Python version.
    """
    try:
        return stat.S_ISREG(path.stat().st_mode)
    except PermissionError:
        return True
    except OSError:
        return False


@share_lookups()
def discover_files(
    paths: list[Path],
    respect_gitignore: bool = True,
    is_excluded: Callable[[Path], bool] | None = None,
    unreadable: dict[Path, str] | None = None,
) -> list[Path]:
    """Discover Markdown files from given paths.

    Args:
        paths: List of file or directory paths. Files given here are always included (callers
            such as pre-commit pass Markdown files of any extension); directories are searched
            for files with an extension in MARKDOWN_EXTENSIONS.
        respect_gitignore: Whether to respect ignore patterns.
        is_excluded: Whether to leave out a file or an unreadable directory.
        unreadable: Filled with the directories that could not be read and the reason. Pass it to
            tell the user that files may be missing.

    Returns:
        List of Markdown file paths.
    """
    from ignore import Error, WalkBuilder  # noqa: PLC0415

    files: list[Path] = []

    walker = WalkBuilder(paths[0])
    for path in paths[1:]:
        walker.add(path)

    if not respect_gitignore:
        walker.git_ignore(False)
        walker.git_global(False)
        walker.git_exclude(False)
        walker.ignore(False)
        walker.hidden(False)

    walk = iter(walker.build())
    path = paths[0]
    while True:
        try:
            entry = next(walk)
        except StopIteration:
            break
        except Error as e:
            # The error has no path attribute, but it directly follows the directory's own entry
            if unreadable is not None and not (is_excluded and is_excluded(path)):
                unreadable[path] = str(e)
            continue
        path = Path(entry.path())
        # Depth 0 entries are the paths given by the caller.
        if (entry.depth() == 0 or path.suffix.lower() in MARKDOWN_EXTENSIONS) and _is_file(path):
            files.append(path)

    if is_excluded:
        files = [f for f in files if not is_excluded(f)]

    return sorted(set(files))


def _max_workers() -> int:
    """How many worker processes to start at most, which is one per CPU that this one may use."""
    if sys.version_info >= (3, 13):
        count = os.process_cpu_count() or 1
    elif hasattr(os, "sched_getaffinity"):  # not on macOS and Windows
        count = len(os.sched_getaffinity(0))
    else:
        count = os.cpu_count() or 1
    # ProcessPoolExecutor does not accept more on Windows
    return min(count, 61) if sys.platform == "win32" else count


def _batches(files: list[Path], workers: int) -> list[list[Path]]:
    """Group files into units of work of a similar size, starting with the largest files.

    Handing over one small file at a time takes long compared to checking it. A large file that is
    started last would leave the other workers idle.
    """
    costs: dict[Path, int] = {}
    for path in files:
        try:
            size = path.stat().st_size
        except OSError:
            size = 0  # reading it fails too, which reports it
        costs[path] = size + 1000  # an empty file takes time as well
    # Several batches per worker, because the size only roughly tells how long a file takes
    limit = min(32_000, sum(costs.values()) / (4 * workers))
    batches: list[list[Path]] = []
    room = 0.0
    for path in sorted(files, key=costs.__getitem__, reverse=True):
        if not batches or costs[path] > room:
            batches.append([])
            room = limit
        batches[-1].append(path)
        room -= costs[path]
    return batches


def _process_files_worker(
    paths: list[Path],
    rule_configs: dict[str, RuleConfig],
    enabled_rules: set[str],
    config_for_file: Callable[[Path], Configuration] | None,
    *,
    mode: Mode,
) -> list[FileResult]:
    """Worker function for parallel file processing. Must be top-level for pickling."""
    share_lookups_in_worker()
    linter = Linter(rule_configs, enabled_rules, config_for_file)
    return [linter._processor(mode)(path) for path in paths]


def _enabled(rule_configs: dict[str, RuleConfig], enabled_rules: set[str]) -> RulesById:
    """Instantiate the enabled rules with their configs, in registry order."""
    return {
        rule_id: (rule_class(), rule_configs.get(rule_id, rule_class.config_class()))
        for rule_id, rule_class in RULE_REGISTRY.items()
        if rule_id in enabled_rules
    }


def _schema(rules: RulesById) -> MDL005Config:
    """The front matter schema among a file's rules, which is empty if that rule is off."""
    _, config = rules.get(MDL005.id, (None, None))
    return config if isinstance(config, MDL005Config) else MDL005Config()


def _compares_links(config: RuleConfig) -> bool:
    """Whether a rule's config makes _report_orphans() look for links to a file."""
    return isinstance(config, MDL007Config) and config.compares_files


def _collect_for_comparison(result: FileResult, document: Document, rules: RulesById) -> None:
    """Add what the checks that compare files with each other need to know about a file."""
    result.unique_values = unique_values(document, _schema(rules))
    _, config = rules.get(MDL007.id, (None, None))
    if isinstance(config, MDL007Config) and config.compares_files and document.path != _STDIN:
        result.links = linked_pages(document, config.root, config.config_dir)
        result.orphan = filter_suppressed(document, MDL007().unlinked(document, config))


def _read_links(path: Path, config: MDL007Config) -> frozenset[str]:
    """Identities of the pages a file links to. Must be top-level for pickling."""
    try:
        return read_linked_pages(path, config.root, config.config_dir)
    except (OSError, UnicodeDecodeError):
        return frozenset()


def _read_front_matter(path: Path) -> Document:
    """Read a file as a document that ends after its front matter.

    It is empty if the file has no front matter or cannot be read.
    """
    try:
        content = path.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError):
        return Document(path, "")
    lines = _split_encoding(content)[2].split("\n")
    end = front_matter_end(lines)
    return Document(path, "" if end is None else "\n".join(lines[: end + 1]))


def _read_unique_values(path: Path, config: MDL005Config) -> list[Any]:
    """Identities of a file's unique values. Must be top-level for pickling."""
    return [value.identity for value in unique_values(_read_front_matter(path), config)]


class Linter:
    """Main linter class for checking files."""

    def __init__(
        self,
        rule_configs: dict[str, RuleConfig] | None = None,
        enabled_rules: set[str] | None = None,
        config_for_file: Callable[[Path], Configuration] | None = None,
    ) -> None:
        """Initialize linter.

        Args:
            rule_configs: Optional mapping of rule ID to config.
            enabled_rules: Set of rule IDs to run. If None, runs all rules.
            config_for_file: Resolves the settings for a path, if they differ between files. Its
                result replaces the other two arguments, which then only apply to stdin. It is
                sent to worker processes, so it must support pickling.
        """
        self.rule_configs = rule_configs or {}
        self._config_for_file = config_for_file

        # Default to all rules if not specified
        if enabled_rules is None:
            enabled_rules = set(RULE_REGISTRY.keys())

        self._rules = _enabled(self.rule_configs, enabled_rules)

    def _rules_for(self, path: Path) -> RulesById:
        """The rules to run on a file, by ID."""
        if self._config_for_file is None or path == Path("<stdin>"):
            return self._rules
        config = self._config_for_file(path)
        return _enabled(config.rules, config.enabled_rules)

    def lint_file(
        self, path: Path, content: str | None = None, document: Document | None = None
    ) -> FileResult:
        """Lint a single file.

        Args:
            path: File path.
            content: Optional content (if already read, e.g., stdin).
            document: Optional pre-parsed document to avoid re-parsing.

        Returns:
            FileResult with violations or error.
        """
        try:
            if content is None:
                content = path.read_bytes().decode("utf-8")
            _, _, content = _split_encoding(content)

            if document is None:
                document = Document(path, content)

            violations: list[Violation] = []

            rules = self._rules_for(path)
            for rule, config in rules.values():
                violations.extend(rule.check(document, config))

            violations = self._suppress(document, violations, rules)

            # Sort violations by line number
            violations.sort(key=lambda v: (v.line, v.column))

            result = FileResult(path=path, violations=violations, content=content)
            _collect_for_comparison(result, document, rules)
            return result

        except (OSError, UnicodeDecodeError) as e:
            return FileResult(path=path, error=str(e))

    def lint_stdin(self, content: str) -> FileResult:
        """Lint content from stdin.

        Args:
            content: Content read from stdin.

        Returns:
            FileResult with violations.
        """
        return self.lint_file(Path("<stdin>"), content=content)

    def fix_file(self, path: Path, content: str | None = None) -> FileResult:
        """Fix and lint a single file, writing the fixed content back if it changed.

        See _fix() for how fixes are applied.

        Args:
            path: File path.
            content: Optional content (if already read, e.g., stdin).

        Returns:
            FileResult with remaining violations and was_fixed flag.
        """
        result, _, fixed = self._fix(path, content)
        if result.was_fixed and path != Path("<stdin>"):
            result.unwritten = fixed
            return self._write(result)
        return result

    def _fix_without_writing(self, path: Path) -> FileResult:
        """Like fix_file(), but leave writing the file to _write_fixes()."""
        result, _, fixed = self._fix(path)
        if result.was_fixed:
            result.unwritten = fixed
        return result

    @staticmethod
    def _write(result: FileResult) -> FileResult:
        """Write a fixed file. Returns its result, or one with the error if that fails."""
        if result.unwritten is not None:
            try:
                result.path.write_text(result.unwritten, encoding="utf-8", newline="")
            except OSError as e:
                return FileResult(path=result.path, error=str(e))
            result.unwritten = None
        return result

    def diff_file(self, path: Path, content: str | None = None) -> FileResult:
        """Compute the fixes for a single file and report them as a diff, without writing.

        Args:
            path: File path.
            content: Optional content (if already read, e.g., stdin).

        Returns:
            FileResult with the violations fixing would leave and a diff of the changes. Its
            was_fixed flag is False because nothing is written.
        """
        result, original, fixed = self._fix(path, content)
        if result.was_fixed:
            result.was_fixed = False
            result.diff = _unified_diff(path, original, fixed)
        return result

    def _fix(self, path: Path, content: str | None = None) -> tuple[FileResult, str, str]:
        """Fix and lint a single file without writing it.

        Fixable rules run in passes, and a pass is repeated because one rule's fix can create
        work for a rule that already ran. Every pass after the first must reduce the number of
        unsuppressed violations of fixable rules or it is discarded: this stops fixes that never
        resolve their own violation from growing the file on each pass, and since the count is
        a function of the content, a strictly decreasing count also rules out cycles. At most
        MAX_FIX_PASSES passes run, then remaining violations are collected from all rules.

        Args:
            path: File path.
            content: Optional content (if already read, e.g., stdin).

        Returns:
            Tuple of (FileResult with remaining violations and was_fixed flag, content as
            read, fixed content as it would be written). Both contents keep the input's BOM
            and line endings; they are "" if the file could not be read.
        """
        _parse.cache_clear()
        _rendering.cache_clear()
        try:
            if content is None:
                content = path.read_bytes().decode("utf-8")
            bom, newline, original = _split_encoding(content)

            rules = self._rules_for(path)
            fixable = [(rule, config) for rule, config in rules.values() if rule.fixable]
            document = _parse(path, original)

            # check() results for `document`, reused by the next pass and by the final
            # violation collection below. Each pass fills its own copy so that discarding
            # the pass leaves results that match the kept document.
            cached_violations: dict[str, list[Violation]] = {}
            remaining = self._count_unsuppressed(document, fixable, cached_violations)

            for pass_number in range(MAX_FIX_PASSES):
                if remaining == 0:
                    break
                pass_cache = dict(cached_violations)
                fixed = self._fix_pass(document, fixable, pass_cache)
                if fixed.content == document.content:
                    break
                fixed_remaining = self._count_unsuppressed(fixed, fixable, pass_cache)
                if pass_number > 0 and fixed_remaining >= remaining:
                    break
                document, cached_violations, remaining = fixed, pass_cache, fixed_remaining

            fixed_content = document.content
            was_fixed = fixed_content != original

            # Collect final violations from all rules, reusing cached results
            # for fixable rules already checked against the final document.
            violations: list[Violation] = []
            for rule, config in rules.values():
                if rule.id in cached_violations:
                    violations.extend(cached_violations[rule.id])
                else:
                    violations.extend(rule.check(document, config))

            violations = self._suppress(document, violations, rules)
            violations.sort(key=lambda v: (v.line, v.column))

            result = FileResult(path=path, violations=violations, content=fixed_content)
            _collect_for_comparison(result, document, rules)
            result.was_fixed = was_fixed
            result.refused_fixes = self._refused_fixes(document, fixable, cached_violations)
            written = bom + fixed_content.replace("\n", newline) if was_fixed else content
            return result, content, written

        except (OSError, UnicodeDecodeError) as e:
            return FileResult(path=path, error=str(e)), "", ""

    @staticmethod
    def _suppress(
        document: Document, violations: list[Violation], rules: RulesById
    ) -> list[Violation]:
        """Drop suppressed violations, after adding MDL001's reports of unused directives.

        MDL001 needs every rule's violations from before suppression, so it runs here rather
        than in its check(). Its own reports can be suppressed like any other violation.
        """
        if MDL001.id in rules:
            checked = {
                rule_id: (rule, config)
                for rule_id, (rule, config) in rules.items()
                if not (rule.needs_path and document.path == Path("<stdin>"))
                # Whether its violation is suppressed is only known once all files are processed
                and not _compares_links(config)
            }
            unused = find_unused_directives(document, violations, checked)
            violations = violations + unused
        return filter_suppressed(document, violations)

    @staticmethod
    def _count_unsuppressed(
        document: Document,
        fixable: list[tuple[Rule, RuleConfig]],
        cached_violations: dict[str, list[Violation]],
    ) -> int:
        """Measure how much fixing is left, to decide whether a fix pass made progress.

        Fills `cached_violations` (which must only hold results for `document`) as a side
        effect, so the next pass or the final collection does not re-run these checks.
        """
        violations: list[Violation] = []
        for rule, config in fixable:
            if rule.id not in cached_violations:
                cached_violations[rule.id] = rule.check(document, config)
            violations.extend(cached_violations[rule.id])
        return len(filter_suppressed(document, violations))

    @staticmethod
    def _fix_pass(
        document: Document,
        fixable: list[tuple[Rule, RuleConfig]],
        cached_violations: dict[str, list[Violation]],
    ) -> Document:
        """Apply each fixable rule's fix once, in registry order.

        `cached_violations` must only hold check() results for `document`; it is updated in
        place to hold results for the returned document.
        """
        for rule, config in fixable:
            if rule.id not in cached_violations:
                cached_violations[rule.id] = rule.check(document, config)
            violations = cached_violations[rule.id]
            if not violations:
                continue

            # fix() rewrites the whole document and its edits depend on each other (both
            # fences of one block, say), so it cannot be applied around a suppressed
            # violation. A rule with a suppressed violation is left unfixed in this file.
            unsuppressed = filter_suppressed(document, violations)
            if not unsuppressed or len(unsuppressed) < len(violations):
                continue

            fixed = rule.fix(document, config)
            if fixed is None or fixed == document.content:
                continue
            rechecked: dict[str, list[Violation]] = {}
            if Linter._changes_rendering(rule, config, document, fixed):
                fixed = _safe_part(
                    document, fixed, keep_code_whitespace=Linter._keeps_code_whitespace(config)
                )
                if fixed == document.content or Linter._changes_rendering(
                    rule, config, document, fixed
                ):
                    continue
                # Some changes are of no use without the ones that were left out
                rechecked[rule.id] = rule.check(_parse(document.path, fixed), config)
                if len(rechecked[rule.id]) >= len(violations):
                    continue
            document = _parse(document.path, fixed)
            cached_violations.clear()
            cached_violations.update(rechecked)

        return document

    @staticmethod
    def _keeps_code_whitespace(config: RuleConfig) -> bool:
        """Whether a rule's fix must keep whitespace in code.

        MD009 and MD010 change it on purpose when `code_blocks` is enabled.
        """
        return not getattr(config, "code_blocks", False)

    @staticmethod
    def _changes_rendering(rule: Rule, config: RuleConfig, document: Document, fixed: str) -> bool:
        """Whether a formatting rule's fix would change what the document shows, not its style."""
        if not rule.preserves_rendering:
            return False
        keep = Linter._keeps_code_whitespace(config)
        # The document comes first, while _parse() still has it
        before = _rendering(document.path, document.content, keep_code_whitespace=keep)
        return before != _rendering(document.path, fixed, keep_code_whitespace=keep)

    @staticmethod
    def _refused_fixes(
        document: Document,
        fixable: list[tuple[Rule, RuleConfig]],
        cached_violations: dict[str, list[Violation]],
    ) -> list[str]:
        """Rules whose remaining violations are left because their fix would change the rendering.

        Without this, such violations look the same as ones no fix covers. `cached_violations`
        must hold check() results for `document`, the final fixed document.
        """
        refused = []
        for rule, config in fixable:
            violations = cached_violations[rule.id]
            if not violations or len(filter_suppressed(document, violations)) < len(violations):
                continue
            fixed = rule.fix(document, config)
            if (
                fixed is not None
                and fixed != document.content
                and Linter._changes_rendering(rule, config, document, fixed)
            ):
                refused.append(rule.id)
        return refused

    def fix_stdin(self, content: str) -> tuple[FileResult, str]:
        """Fix content from stdin.

        Args:
            content: Content read from stdin.

        Returns:
            Tuple of (FileResult with remaining violations, fixed content).
        """
        result, _, fixed = self._fix(Path("<stdin>"), content=content)
        return result, fixed if result.error is None else content

    def fix_paths(
        self,
        paths: list[Path],
        respect_gitignore: bool = True,
        is_excluded: Callable[[Path], bool] | None = None,
    ) -> LintResult:
        """Fix and lint multiple files or directories.

        Args:
            paths: List of file or directory paths.
            respect_gitignore: Whether to respect .gitignore patterns.
            is_excluded: Whether to leave out a file.

        Returns:
            Aggregated LintResult.
        """
        return self._process_paths(paths, respect_gitignore, is_excluded, mode="fix")

    def diff_paths(
        self,
        paths: list[Path],
        respect_gitignore: bool = True,
        is_excluded: Callable[[Path], bool] | None = None,
    ) -> LintResult:
        """Compute fixes for multiple files or directories and report them as diffs.

        Args:
            paths: List of file or directory paths.
            respect_gitignore: Whether to respect .gitignore patterns.
            is_excluded: Whether to leave out a file.

        Returns:
            Aggregated LintResult; no file is written.
        """
        return self._process_paths(paths, respect_gitignore, is_excluded, mode="diff")

    def lint_paths(
        self,
        paths: list[Path],
        respect_gitignore: bool = True,
        is_excluded: Callable[[Path], bool] | None = None,
    ) -> LintResult:
        """Lint multiple files or directories.

        Args:
            paths: List of file or directory paths.
            respect_gitignore: Whether to respect .gitignore patterns.
            is_excluded: Whether to leave out a file.

        Returns:
            Aggregated LintResult.
        """
        return self._process_paths(paths, respect_gitignore, is_excluded, mode="lint")

    # Fewest calls or files for which starting worker processes takes less time than it saves
    _PARALLEL_THRESHOLD = 64
    # The same for the ways to start a process that take less time than spawning it
    _LOWER_THRESHOLDS: ClassVar[dict[str, int]] = {"fork": 16, "forkserver": 32}

    def _in_parallel(self, count: int) -> bool:
        """Whether to make this many calls, or process this many files, in worker processes."""
        if count >= self._PARALLEL_THRESHOLD:
            return True
        if count < min(self._LOWER_THRESHOLDS.values()):
            return False
        return count >= self._LOWER_THRESHOLDS.get(
            multiprocessing.get_start_method(), self._PARALLEL_THRESHOLD
        )

    def _processor(self, mode: Mode) -> Callable[[Path], FileResult]:
        """The function that handles each file. No file is written while it runs."""
        return {
            "lint": self.lint_file,
            "fix": self._fix_without_writing,
            "diff": self.diff_file,
        }[mode]

    @share_lookups()
    def _process_paths(
        self,
        paths: list[Path],
        respect_gitignore: bool,
        is_excluded: Callable[[Path], bool] | None,
        *,
        mode: Mode,
    ) -> LintResult:
        unreadable: dict[Path, str] = {}
        files = discover_files(paths, respect_gitignore, is_excluded, unreadable)
        result = self._process_files(files, mode=mode)
        if unreadable:
            result.files += [FileResult(path, error=error) for path, error in unreadable.items()]
            result.files.sort(key=lambda file_result: file_result.path)
        self._report_duplicates(result.files, respect_gitignore, is_excluded)
        self._report_orphans(result.files, respect_gitignore, is_excluded)
        return result

    @staticmethod
    def _project_files(
        directories: list[Path],
        respect_gitignore: bool,
        is_excluded: Callable[[Path], bool] | None,
    ) -> Iterator[Path]:
        """Files that a run for these directories lints, to compare the linted files with."""
        for i, directory in enumerate(directories):
            try:
                directories[i] = Path(os.path.relpath(directory))  # Shown as users give paths
            except ValueError:
                pass  # On another Windows drive than the current directory
        for path in discover_files(directories, respect_gitignore):
            # From a subdirectory, `path` starts with "..", which `--exclude` globs do not expect
            if not (is_excluded and is_excluded(relative_path(path, Path.cwd()))):
                yield path

    def _report_duplicates(
        self,
        results: list[FileResult],
        respect_gitignore: bool,
        is_excluded: Callable[[Path], bool] | None,
    ) -> None:
        """Add a violation for each front matter value that must be unique but is not.

        This needs every file, so it runs in the parent process once the files are processed.
        Files that are not being linted are read too: a hook that gets only the changed files
        would otherwise miss that one of them collides with an unchanged file.
        """
        with_values = [result for result in results if result.unique_values]
        if not with_values:
            return

        # Setting, keys and values -> the files that have them. Settings are told apart by the list
        # object that holds them, not by its content: two overrides may both make `number` unique,
        # each for its own kind of document. Files are told apart by resolved path, because a
        # symlink to a file is not a duplicate of it.
        users: defaultdict[tuple[int, Any], dict[Path, Path]] = defaultdict(dict)
        reports: list[tuple[FileResult, UniqueValue, dict[Path, Path]]] = []
        for result in with_values:
            config = _schema(self._rules_for(result.path))
            for value in result.unique_values:
                files = users[id(config.unique), value.identity]
                files[result.path.resolve()] = result.path
                reports.append((result, value, files))

        base = _schema(self._rules_for(with_values[0].path)).config_dir or Path.cwd()
        linted = {result.path.resolve() for result in results}
        unread = [
            (path, resolved, config)
            for path in self._project_files([base], respect_gitignore, is_excluded)
            if (resolved := path.resolve()) not in linted
            and (config := _schema(self._rules_for(path))).unique
        ]
        found = self._map(
            _read_unique_values,
            [path for path, _, _ in unread],
            [config for _, _, config in unread],
            chunksize=16,
        )
        for (path, resolved, config), identities in zip(unread, found, strict=True):
            for identity in identities:
                # Not the worker's copy of the settings, which has another id()
                users[id(config.unique), identity][resolved] = path

        for result, value, files in reports:
            own_path = result.path.resolve()
            others = sorted(path for resolved, path in files.items() if resolved != own_path)
            if others:
                result.violations.append(value.shared_with(others))
        for result in with_values:
            result.violations.sort(key=lambda v: (v.line, v.column))

    def _report_orphans(
        self,
        results: list[FileResult],
        respect_gitignore: bool,
        is_excluded: Callable[[Path], bool] | None,
    ) -> None:
        """Add a violation for each page that needs a link from any other page but has none.

        Files that are not being linted are read too, like in _report_duplicates(), but only if a
        page is not linked from the linted ones, and only until links to all pages are found.
        """
        orphans: defaultdict[str, list[FileResult]] = defaultdict(list)
        for result in results:
            if result.orphan:
                orphans[page_identity(result.path)].append(result)
        for result in results:
            for page in result.links or ():
                orphans.pop(page, None)
        if not orphans:
            return

        # The rule can be off, or need an index, for some of the linted files
        unread = [r.path for r in results if r.links is None and r.error is None]
        # The project is not always below the config file, which can be in a directory of its own
        cwd = Path.cwd().resolve()
        config_dir = self._link_config(results[0].path).config_dir or cwd
        directories = [config_dir] if cwd.is_relative_to(config_dir) else [config_dir, cwd]
        # Not resolved, because the links in a symlink start from its own directory
        linted = {os.path.abspath(result.path) for result in results}
        unread += [
            path
            for path in self._project_files(directories, respect_gitignore, is_excluded)
            if os.path.abspath(path) not in linted
        ]
        for links in self._map(_read_links, unread, [self._link_config(path) for path in unread]):
            for page in links:
                orphans.pop(page, None)
            if not orphans:
                return

        for result in (result for same_page in orphans.values() for result in same_page):
            result.violations += result.orphan
            result.violations.sort(key=lambda v: (v.line, v.column))

    def _link_config(self, path: Path) -> MDL007Config:
        """How to resolve the links of a file, for which MDL007 may be off."""
        configs = self.rule_configs
        if self._config_for_file is not None:
            configs = self._config_for_file(path).rules
        config = configs.get(MDL007.id)
        return config if isinstance(config, MDL007Config) else MDL007Config()

    def _map(
        self, function: Callable[..., Any], *arguments: list[Any], chunksize: int = 1
    ) -> Iterator[Any]:
        """Like map(), but in worker processes if there are many calls to make.

        They get `chunksize` calls at a time, for functions that are quick compared to starting a
        process.
        """
        chunks = math.ceil(len(arguments[0]) / chunksize)
        workers = min(_max_workers(), chunks)
        if workers < 2 or not self._in_parallel(chunks):
            yield from map(function, *arguments)
            return
        with ProcessPoolExecutor(max_workers=workers) as executor:
            yield from executor.map(function, *arguments, chunksize=chunksize)

    def _process_files(self, files: list[Path], *, mode: Mode) -> LintResult:
        process_fn = self._processor(mode)
        workers = min(_max_workers(), len(files))
        versions = {path: _version(path) for path in files} if mode == "fix" else {}

        if workers < 2 or not self._in_parallel(len(files)):
            results = {path: process_fn(path) for path in files}
        else:
            worker = partial(
                _process_files_worker,
                rule_configs=self.rule_configs,
                enabled_rules=set(self._rules),
                config_for_file=self._config_for_file,
                mode=mode,
            )
            with ProcessPoolExecutor(max_workers=workers) as executor:
                results = {
                    result.path: result
                    for batch in executor.map(worker, _batches(files, workers))
                    for result in batch
                }
        if mode == "fix":
            self._write_fixes(results, versions)
        return LintResult(files=[results[path] for path in files])

    def _write_fixes(
        self, results: dict[Path, FileResult], versions: dict[Path, tuple[int, int] | None]
    ) -> None:
        """Write the fixed files, once all files are processed.

        Rules can read other files, such as the target of a link. If files were written earlier,
        such a rule could see one that another process has only written in part.

        These rules saw the other files without their fixes, which can make a link valid or break
        it. Files that such a rule applies to are therefore checked again.

        Args:
            results: Result for each file, updated in place.
            versions: _version() of each file from before it was read.
        """
        for path, result in results.items():
            if not result.was_fixed:
                continue
            if _version(path) == versions[path]:
                results[path] = self._write(result)
            else:
                # Someone saved it in the meantime, or it was just written under another path,
                # such as a symlink. Writing the result would undo that.
                results[path] = self.fix_file(path)

        written = {path for path, result in results.items() if result.was_fixed}
        outdated = [
            path
            for path, result in results.items()
            if result.error is None
            and len(written) > (path in written)  # Another file was written
            and any(rule.reads_other_files for rule, _ in self._rules_for(path).values())
        ]
        for checked in self._process_files(outdated, mode="lint").files:
            previous = results[checked.path]
            checked.was_fixed = previous.was_fixed
            checked.refused_fixes = previous.refused_fixes
            results[checked.path] = checked
