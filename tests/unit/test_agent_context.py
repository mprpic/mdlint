"""Checks that keep the agent context (AGENTS.md and the skills) true and short.

AGENTS.md and the add-rule skill state each convention once and leave the details to these
tests, so a rule that is missing a piece, a path that no longer exists, or a context file that
grows back fails here instead of misleading the next agent.
"""

import re
from pathlib import Path

import pytest

from mdlint.rules.registry import RULE_REGISTRY

REPO_ROOT = Path(__file__).resolve().parents[2]
RULE_IDS = sorted(rule_id.lower() for rule_id in RULE_REGISTRY)

CONTEXT_FILES = [
    REPO_ROOT / "AGENTS.md",
    *sorted((REPO_ROOT / ".agents" / "skills").glob("*/SKILL.md")),
]

# Every line of AGENTS.md is read on every task, so the cap is the trimmed length plus room for
# a few more conventions. Growing past it means moving detail into a skill, a docstring or a
# test instead of raising the cap.
AGENTS_MD_MAX_LINES = 75

# A nav entry for a rule page, such as "      - rules/md013.md"
NAV_RULE_PAGE = re.compile(r"^\s*-\s+(?:[^:\n]+:\s+)?rules/(mdl?\d+)\.md\s*$", re.MULTILINE)
FENCE = re.compile(r"^\s*(`{3,}|~{3,})")
CLOSING_FENCE = re.compile(r"^\s*(`{3,}|~{3,})\s*$")
CODE_SPAN = re.compile(r"(`+)(.+?)\1")
LINK_TARGET = re.compile(r"\]\(([^)\s]+)\)")
URL_SCHEME = re.compile(r"[a-zA-Z][a-zA-Z0-9+.-]*:")
PATH_TOKEN = re.compile(r"[\w.-]+(?:/[\w.-]+)*/?")
# Tokens standing for a name to fill in, such as mdXXX or MDLxxx, are not real paths.
PLACEHOLDER = re.compile(r"XXX|xxx")


def _nav_rule_pages() -> set[str]:
    # mkdocs.yml holds a !!python tag that yaml.safe_load rejects, so match the entries.
    return set(NAV_RULE_PAGE.findall((REPO_ROOT / "mkdocs.yml").read_text(encoding="utf-8")))


def _prose_lines(text: str) -> list[tuple[int, str]]:
    """Number the lines outside fenced code blocks, which hold illustrative commands.

    A fence left open would exempt the rest of the file from the checks, so it is an error.
    """
    prose = []
    fence: str | None = None
    fence_line = 0
    for number, line in enumerate(text.split("\n"), start=1):
        if fence is None:
            match = FENCE.match(line)
            if match:
                fence, fence_line = match.group(1), number
            else:
                prose.append((number, line))
            continue
        match = CLOSING_FENCE.match(line)
        if match and match.group(1).startswith(fence[0] * len(fence)):
            fence = None
    if fence is not None:
        raise ValueError(f"the code fence opened on line {fence_line} is never closed")
    return prose


def _missing_paths(path: Path) -> list[str]:
    """Paths named in the prose of a context file that do not exist.

    Link targets resolve from the file's directory, as Markdown links do. Inline code is a
    path when it contains a slash, and may be written from the repo root or, as the Agent
    Skills spec has skills name their bundled files, from the file's directory. Bare file
    names such as ``valid.md`` are not paths from either, so they are left alone.
    """
    missing = []
    for number, line in _prose_lines(path.read_text(encoding="utf-8")):
        for match in LINK_TARGET.finditer(line):
            target = match.group(1).split("#", 1)[0]
            if target and not URL_SCHEME.match(target) and not (path.parent / target).exists():
                missing.append(f"{path.relative_to(REPO_ROOT)}:{number}: link to {target}")
        for match in CODE_SPAN.finditer(line):
            token = match.group(2).strip()
            if (
                "/" in token
                and PATH_TOKEN.fullmatch(token)
                and not PLACEHOLDER.search(token)
                and not (REPO_ROOT / token).exists()
                and not (path.parent / token).exists()
            ):
                missing.append(f"{path.relative_to(REPO_ROOT)}:{number}: `{token}`")
    return missing


class TestRuleRegistry:
    """Every registered rule has the files the add-rule skill lists, and nothing is orphaned."""

    @pytest.mark.parametrize("rule_id", RULE_IDS)
    def test_rule_module(self, rule_id: str) -> None:
        # Compare module names: under tox the rules are imported from an installed copy.
        assert RULE_REGISTRY[rule_id.upper()].__module__ == f"mdlint.rules.{rule_id}"
        assert (REPO_ROOT / "src" / "mdlint" / "rules" / f"{rule_id}.py").is_file()

    @pytest.mark.parametrize("rule_id", RULE_IDS)
    def test_docs_stub(self, rule_id: str) -> None:
        assert (REPO_ROOT / "docs" / "rules" / f"{rule_id}.md").is_file()

    @pytest.mark.parametrize("rule_id", RULE_IDS)
    def test_nav_entry(self, rule_id: str) -> None:
        assert rule_id in _nav_rule_pages(), f"mkdocs.yml nav has no rules/{rule_id}.md"

    @pytest.mark.parametrize("rule_id", RULE_IDS)
    @pytest.mark.parametrize("filename", ["valid.md", "invalid.md"])
    def test_fixture(self, rule_id: str, filename: str) -> None:
        assert (REPO_ROOT / "tests" / "fixtures" / rule_id / filename).is_file()

    @pytest.mark.parametrize("rule_id", RULE_IDS)
    def test_unit_tests(self, rule_id: str) -> None:
        assert (REPO_ROOT / "tests" / "unit" / "rules" / f"test_{rule_id}.py").is_file()

    def test_no_docs_stub_without_rule(self) -> None:
        stubs = {path.stem for path in (REPO_ROOT / "docs" / "rules").glob("*.md")}
        assert stubs - {"index"} - set(RULE_IDS) == set()


class TestContextFiles:
    @pytest.mark.parametrize("path", CONTEXT_FILES, ids=lambda p: str(p.relative_to(REPO_ROOT)))
    def test_named_paths_exist(self, path: Path) -> None:
        missing = _missing_paths(path)
        assert not missing, (
            "Paths in links and inline code must exist; write an illustrative one with a "
            "placeholder such as mdXXX, or in a fenced code block:\n" + "\n".join(missing)
        )

    def test_agents_md_line_budget(self) -> None:
        lines = len((REPO_ROOT / "AGENTS.md").read_text(encoding="utf-8").splitlines())
        assert lines <= AGENTS_MD_MAX_LINES, (
            f"AGENTS.md has {lines} lines, over the cap of {AGENTS_MD_MAX_LINES}. Move "
            "procedures into a skill and rules that a check can enforce into a test."
        )
