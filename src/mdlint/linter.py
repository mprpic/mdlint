# Lazy on Python 3.15+
__lazy_modules__ = ["concurrent.futures", "difflib"]

import difflib
import os
import re
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from typing import Literal

from mdlint.config import Configuration, Exclusions, matches_patterns
from mdlint.document import MARKDOWN_EXTENSIONS, Document
from mdlint.rules import RULE_REGISTRY
from mdlint.rules.base import Rule, RuleConfig
from mdlint.rules.mdl001 import MDL001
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


def _rendering(content: str, *, keep_code_whitespace: bool = True) -> str:
    """The HTML a document renders to, ignoring whitespace a browser would collapse.

    Formatting fixes may change whitespace (tabs to spaces, blank lines, indentation) but
    must keep every element, so runs of whitespace and whitespace around tags are dropped
    before comparing. A browser shows the whitespace in a <pre> as written, so it is kept,
    except at the end of a line, unless `keep_code_whitespace` is off.
    """
    # The newline ending a code block shows as nothing. MD047 adds it to a fence left open
    # at the end of the file.
    html = Document.render_html(content).replace("\n</code></pre>", "</code></pre>")
    # The capturing group makes every second part a <pre> element
    parts = _PRE.split(html) if keep_code_whitespace else [html]
    for i, part in enumerate(parts):
        if i % 2:
            parts[i] = _PRE_TRAILING_SPACE.sub("", part)
        else:
            text = re.sub(r"\s+", " ", part)
            parts[i] = re.sub(r" ?(<[^>]+>) ?", r"\1", text).strip(" ")
    return "".join(parts)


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
        refused_fixes: IDs of rules whose fix was not applied because it would change how the
            document renders, so their violations remain for the user to fix by hand.
    """

    path: Path
    violations: list[Violation] = field(default_factory=list)
    error: str | None = None
    content: str | None = None
    was_fixed: bool = False
    diff: str = ""
    refused_fixes: list[str] = field(default_factory=list)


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


def discover_files(
    paths: list[Path],
    respect_gitignore: bool = True,
    exclude_patterns: list[str] | Exclusions | None = None,
) -> list[Path]:
    """Discover Markdown files from given paths.

    Args:
        paths: List of file or directory paths. Files given here are always included (callers
            such as pre-commit pass Markdown files of any extension); directories are searched
            for files with an extension in MARKDOWN_EXTENSIONS.
        respect_gitignore: Whether to respect ignore patterns.
        exclude_patterns: Glob patterns to exclude files/directories.

    Returns:
        List of Markdown file paths.
    """
    from ignore import WalkBuilder  # noqa: PLC0415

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

    for entry in walker.build():
        path = Path(entry.path())
        # Depth 0 entries are the paths given by the caller.
        if path.is_file() and (entry.depth() == 0 or path.suffix.lower() in MARKDOWN_EXTENSIONS):
            files.append(path)

    if exclude_patterns:
        files = [f for f in files if not matches_patterns(f, exclude_patterns)]

    return sorted(set(files))


def _process_file_worker(
    path: Path,
    rule_configs: dict[str, RuleConfig],
    enabled_rules: set[str],
    config_for_file: Callable[[Path], Configuration] | None,
    *,
    mode: Mode,
) -> FileResult:
    """Worker function for parallel file processing. Must be top-level for pickling."""
    linter = Linter(rule_configs, enabled_rules, config_for_file)
    return linter._processor(mode)(path)


def _enabled(rule_configs: dict[str, RuleConfig], enabled_rules: set[str]) -> RulesById:
    """Instantiate the enabled rules with their configs, in registry order."""
    return {
        rule_id: (rule_class(), rule_configs.get(rule_id, rule_class.config_class()))
        for rule_id, rule_class in RULE_REGISTRY.items()
        if rule_id in enabled_rules
    }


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

            return FileResult(path=path, violations=violations, content=content)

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
            try:
                path.write_text(fixed, encoding="utf-8", newline="")
            except OSError as e:
                return FileResult(path=path, error=str(e))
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
        try:
            if content is None:
                content = path.read_bytes().decode("utf-8")
            bom, newline, original = _split_encoding(content)

            rules = self._rules_for(path)
            fixable = [(rule, config) for rule, config in rules.values() if rule.fixable]
            document = Document(path, original)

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
            if Linter._changes_rendering(rule, config, document, fixed):
                continue
            document = Document(document.path, fixed)
            cached_violations.clear()

        return document

    @staticmethod
    def _changes_rendering(rule: Rule, config: RuleConfig, document: Document, fixed: str) -> bool:
        """Whether a formatting rule's fix would change what the document shows, not its style."""
        if not rule.preserves_rendering:
            return False
        # MD009 and MD010 change whitespace in code on purpose when `code_blocks` is enabled
        keep = not getattr(config, "code_blocks", False)
        return _rendering(fixed, keep_code_whitespace=keep) != _rendering(
            document.content, keep_code_whitespace=keep
        )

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
        exclude_patterns: list[str] | Exclusions | None = None,
    ) -> LintResult:
        """Fix and lint multiple files or directories.

        Args:
            paths: List of file or directory paths.
            respect_gitignore: Whether to respect .gitignore patterns.
            exclude_patterns: Glob patterns to exclude files/directories.

        Returns:
            Aggregated LintResult.
        """
        files = discover_files(
            paths, respect_gitignore=respect_gitignore, exclude_patterns=exclude_patterns
        )
        return self._process_files(files, mode="fix")

    def diff_paths(
        self,
        paths: list[Path],
        respect_gitignore: bool = True,
        exclude_patterns: list[str] | Exclusions | None = None,
    ) -> LintResult:
        """Compute fixes for multiple files or directories and report them as diffs.

        Args:
            paths: List of file or directory paths.
            respect_gitignore: Whether to respect .gitignore patterns.
            exclude_patterns: Glob patterns to exclude files/directories.

        Returns:
            Aggregated LintResult; no file is written.
        """
        files = discover_files(
            paths, respect_gitignore=respect_gitignore, exclude_patterns=exclude_patterns
        )
        return self._process_files(files, mode="diff")

    def lint_paths(
        self,
        paths: list[Path],
        respect_gitignore: bool = True,
        exclude_patterns: list[str] | Exclusions | None = None,
    ) -> LintResult:
        """Lint multiple files or directories.

        Args:
            paths: List of file or directory paths.
            respect_gitignore: Whether to respect .gitignore patterns.
            exclude_patterns: Glob patterns to exclude files/directories.

        Returns:
            Aggregated LintResult.
        """
        files = discover_files(
            paths, respect_gitignore=respect_gitignore, exclude_patterns=exclude_patterns
        )
        return self._process_files(files, mode="lint")

    _PARALLEL_THRESHOLD = 64

    def _processor(self, mode: Mode) -> Callable[[Path], FileResult]:
        return {"lint": self.lint_file, "fix": self.fix_file, "diff": self.diff_file}[mode]

    def _process_files(self, files: list[Path], *, mode: Mode) -> LintResult:
        process_fn = self._processor(mode)
        workers = min(os.cpu_count() or 1, len(files))

        if workers < 2 or len(files) < self._PARALLEL_THRESHOLD:
            return LintResult(files=[process_fn(f) for f in files])

        worker = partial(
            _process_file_worker,
            rule_configs=self.rule_configs,
            enabled_rules=set(self._rules),
            config_for_file=self._config_for_file,
            mode=mode,
        )
        with ProcessPoolExecutor(max_workers=workers) as executor:
            results = list(executor.map(worker, files))
        return LintResult(files=results)
