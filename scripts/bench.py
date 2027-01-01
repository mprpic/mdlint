"""Compare the speed and output of the working tree with another version of mdlint.

Both versions run in the environment of this script, so that they use the same Python and
dependencies. Only the mdlint source differs. They take turns, one command at a time.

From Python 3.14 on, Linux starts worker processes in a way that hides their user time from this
script, so `make bench` uses Python 3.13.
"""

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
from itertools import zip_longest
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / ".work" / "corpus"
MDLINT = Path(sys.executable).with_name("mdlint")
ROUNDS = 2
# A time counts as slower when it is above both limits. Two identical versions differed by up to 5%,
# and by up to 0.02 s in the shortest cases.
SLOWER_RATIO = 1.10
SLOWER_SECONDS = 0.03


class Case(NamedTuple):
    name: str
    cwd: Path
    args: list[str]
    one_cpu: bool = False
    restore: dict[Path, str] | None = None  # Written before each run, as the command changes them


class Run(NamedTuple):
    elapsed: float
    user: float  # Includes worker processes, whose repeated work the elapsed time can hide
    exit_code: int
    output: str


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def create_cases(root: Path) -> list[Case]:
    """Write the input files. Each case was once slow, or guards the time that every run takes."""
    cases = []

    def add(
        name: str,
        *args: str,
        cwd: Path = root,
        one_cpu: bool = False,
        restore: dict[Path, str] | None = None,
    ) -> None:
        # Without a config of its own, a case must not pick one up from a parent directory.
        config = [] if "--config" in args else ["-c", "exclude=[]"]
        cases.append(Case(name, cwd, [*config, *args], one_cpu, restore))

    write(root / "tiny.md", "# Title\n")
    add("startup", "tiny.md")

    write(root / "spaces.md", "word \n\n" * 50_000)
    add("50,000 violations", "--select", "MD009", "spaces.md")

    write(root / "emphasis.md", "Some *emphasis* and **strong** text with `code`.\n\n" * 10_000)
    add("emphasis (MD049)", "--select", "MD049", "emphasis.md")

    write(
        root / "plain.md",
        "Set snake_case_name, see [the docs](https://example.com/a).\n\n" * 10_000,
    )
    add("snake_case words (MD037)", "--select", "MD037", "plain.md")

    # Patterns that can match the same text in many ways
    write(root / "tag.md", "<div>\n<a b=a" + "\u00a0a\u00a0a=a" * 22 + "\n")
    add("unclosed HTML tag (MD033)", "--select", "MD033", "tag.md")
    write(root / "heading.md", "#" + " " * 1000 + "b\n")
    add("long run of spaces (MD021)", "--select", "MD021", "heading.md")

    section = "## Part {}\nSome *text*.\n* one\n* two\n\n\n```sh\nls\n```\nMore text.\n\n"
    write(root / "fixable.md", "# Title\n\n" + "".join(map(section.format, range(1500))))
    add("--diff", "--diff", "fixable.md")

    directive = "<!-- mdlint: disable-next-line MD009 MD034 MD047 -->\nSome text.\n\n"
    write(root / "directives.md", directive * 200)
    select = [f"--select={rule}" for rule in ("MD009", "MD034", "MD047", "MDL001")]
    add("unused directives (MDL001)", *select, "directives.md")

    write(root / "names.md", "Some words about a tool and what it does for people.\n\n" * 5000)
    write(root / "names.toml", f"[rules.MD044]\nnames = {[f'Product{i}' for i in range(200)]}\n")
    add("200 names (MD044)", "--config", "names.toml", "--select", "MD044", "names.md")

    # A link that starts with a slash is relative to the Git repository.
    repository = root / "repository"
    (repository / ".git").mkdir(parents=True)
    write(repository / "docs/guides/linux/page.md", "# Page\n")
    write(repository / "docs/links.md", "[page](/docs/guides/linux/page)\n\n" * 5000)
    add("5,000 links (MDL002)", "--select", "MDL002", "docs/links.md", cwd=repository)

    section = "## Part {}\n\nSome *text* with `code` and [a link](https://example.com).\n\n"
    write(root / "linked/reference.md", "".join(map(section.format, range(3000))))
    for i in range(100):
        write(root / f"linked/{i}.md", f"See [part](reference.md#part-{i}).\n")
    add("links to a large file (MDL002)", "--select", "MDL002", "linked")

    # Just too few files for worker processes on macOS and Windows
    for i in range(63):
        write(root / f"medium/{i}.md", "Some *text* with `code` and **more**.\n\n" * 200)
    add("63 files", "medium")

    if shutil.which("taskset"):
        for i in range(4000):
            write(root / f"small/{i}.md", f"# Page {i}\n\nSome *text* with `code`.\n")
        add("4,000 files on one CPU", "small", one_cpu=True)

    # MDL002 lists the directory again if fixing a file changes the directory's modification time.
    fixed = {}
    for i in range(2000):
        links = "".join(f"- [page]({(i + j) % 2000}.md)\n" for j in range(1, 6))
        fixed[root / f"fixed/{i}.md"] = f"# Page {i}\n\nSome text \n\n{links}"
    select = ["--select=MD009", "--select=MDL002"]
    add("--fix, 2,000 linked files", "--fix", *select, "fixed", restore=fixed)

    site = root / "site"
    for i in range(10_000):
        write(site / f"docs/{i % 100}/{i}.md", f"---\ntitle: Page {i}\nslug: page-{i}\n---\n")
    for i in range(20):
        (site / f"skip{i}").mkdir()
    write(site / "exclude.toml", f"exclude = {[f'skip{i}/' for i in range(20)]}\n")
    add("20 excludes, 10,000 files", "--config", "exclude.toml", "--show-files", "docs", cwd=site)
    write(site / "unique.toml", '[rules.MDL005]\nunique = ["slug"]\n')
    add("unique, 10,000 files (MDL005)", "--config", "unique.toml", "docs/1/1.md", cwd=site)

    return cases


def corpus_cases() -> list[Case]:
    sources = tomllib.loads((ROOT / "scripts/corpora.toml").read_text(encoding="utf-8"))["source"]
    names = [source["name"] for source in sources]
    if missing := [name for name in names if not (CORPUS / name).is_dir()]:
        sys.exit(f"Run `make corpus` first. Missing: {', '.join(missing)}")
    return [
        Case(f"corpus, {style}", CORPUS, ["-c", "exclude=[]", "-f", style, *names])
        for style in ("terminal", "json")
    ]


def run(case: Case, tree: Path) -> Run:
    command = [str(MDLINT), "check", *case.args]
    if case.one_cpu:
        command = ["taskset", "-c", "0", *command]
    for path, text in (case.restore or {}).items():
        write(path, text)
    user, start = os.times().children_user, time.perf_counter()
    process = subprocess.run(
        command,
        cwd=case.cwd,
        # The base starts without bytecode, and would compile on every run if it could not save it.
        env={**os.environ, "PYTHONPATH": str(tree / "src"), "PYTHONDONTWRITEBYTECODE": ""},
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    elapsed = time.perf_counter() - start
    user = os.times().children_user - user
    return Run(elapsed, user, process.returncode, process.stdout.decode(errors="replace"))


def is_slower(before: float, after: float) -> bool:
    return after > before * SLOWER_RATIO and after - before > SLOWER_SECONDS


def compare(case: Case, base: Path) -> bool:
    """Print the result of a case. Return whether it needs a look."""
    before, after = [], []
    for _ in range(ROUNDS):
        before.append(run(case, base))
        after.append(run(case, ROOT))

    columns, notes = "", []
    for name in ("elapsed", "user"):
        old = min(getattr(result, name) for result in before)
        new = min(getattr(result, name) for result in after)
        columns += f"{old:9.2f}{new:8.2f}{new / old - 1:+8.0%}"
        if is_slower(old, new):
            notes.append(f"SLOWER ({name})")
    results = before + after
    differs = len({(result.exit_code, result.output) for result in results}) > 1
    # An uncaught exception exits with 1, as violations do.
    failed = any(
        result.exit_code not in (0, 1) or "\nTraceback (" in f"\n{result.output}"
        for result in results
    )
    notes += ["OUTPUT DIFFERS"] * differs + ["FAILED"] * failed
    print(f"{case.name:32}{columns}  {', '.join(notes)}", flush=True)

    if differs or failed:
        old, new = before[0], after[0]
        print(f"    exit code {old.exit_code} before, {new.exit_code} after")
        if failed:  # The end of the output names the error.
            print(
                f"    before: {old.output.strip()[-300:]}\n    after:  {new.output.strip()[-300:]}"
            )
        else:
            lines = zip_longest(old.output.splitlines(), new.output.splitlines())
            for old_line, new_line in lines:
                if old_line != new_line:
                    print(f"    before: {old_line}\n    after:  {new_line}")
                    break
    return bool(notes)


def git(*args: str | Path) -> str:
    process = subprocess.run(["git", "-C", ROOT, *args], stdout=subprocess.PIPE, text=True)
    if process.returncode:
        sys.exit(process.returncode)  # Git has printed the reason.
    return process.stdout.strip()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", nargs="?", default="main", help="Git ref to compare with")
    parser.add_argument("--corpus", action="store_true", help="also check the test corpus")
    args = parser.parse_args()

    corpus = corpus_cases() if args.corpus else []
    # A previous run of this script leaves a load of up to about 2.
    if (load := os.getloadavg()[0]) > 2:
        print(f"Warning: the load average is {load:.1f}. Other programs make the times unreliable.")
    print(f"Before: {args.base}, {git('log', '-1', '--format=%h %s', args.base, '--')}")
    print(f"After:  working tree. Lowest of {ROUNDS} runs, in seconds.\n")
    print(f"{'':32}{'Elapsed time':^25}{'User time':^25}")
    print(f"{'Case':32}" + f"{'before':>9}{'after':>8}{'change':>8}" * 2, flush=True)

    with tempfile.TemporaryDirectory(prefix="mdlint-bench-") as directory:
        base = Path(directory, "base")
        git("worktree", "add", "--quiet", "--detach", base, args.base)
        try:
            cases = create_cases(Path(directory, "inputs")) + corpus
            marked = [case.name for case in cases if compare(case, base)]
        finally:
            git("worktree", "remove", "--force", base)
    print(f"\nMarked: {', '.join(marked) or 'none'}")
    return 1 if marked else 0


if __name__ == "__main__":
    sys.exit(main())
