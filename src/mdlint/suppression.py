import re
from collections.abc import Mapping
from dataclasses import dataclass, field

from mdlint.document import Document
from mdlint.rules.base import Rule, RuleConfig
from mdlint.rules.mdl001 import MDL001
from mdlint.rules.registry import resolve_rule_id
from mdlint.violation import Violation

# The names include the space around them. A separate pattern for that space could split a long
# run of spaces in many ways.
DIRECTIVE_PATTERN = re.compile(
    r"^\s*<!--\s*mdlint:\s*(disable|enable|disable-next-line)(\s[\w\s,-]*)?-->\s*$"
)


@dataclass
class Directive:
    """A parsed suppression directive."""

    line: int  # 1-indexed line number
    kind: str  # "disable", "enable", or "disable-next-line"
    rule_ids: list[str]  # Empty list means all rules, unless unknown_names is set
    unknown_names: list[str] = field(default_factory=list)  # Names no rule matches

    @property
    def blanket(self) -> bool:
        """Whether the directive applies to all rules because it names none."""
        return not self.rule_ids and not self.unknown_names


def _parse_directives(document: Document) -> list[Directive]:
    """Parse suppression directives from document lines, skipping code blocks."""
    if "mdlint:" not in document.content:
        return []

    code_block_lines = document.code_block_lines
    directives: list[Directive] = []

    for line_num, line in enumerate(document.lines, start=1):
        if line_num in code_block_lines:
            continue
        match = DIRECTIVE_PATTERN.match(line[len(document.container_prefix(line_num)) :])
        if match:
            kind = match.group(1)
            names = (match.group(2) or "").replace(",", " ").split()
            rule_ids: list[str] = []
            unknown_names: list[str] = []
            for name in dict.fromkeys(names):
                rule_id = resolve_rule_id(name)
                if rule_id:
                    rule_ids.append(rule_id)
                else:
                    unknown_names.append(name)
            directives.append(
                Directive(line=line_num, kind=kind, rule_ids=rule_ids, unknown_names=unknown_names)
            )

    return directives


def _is_suppressed(rule_id: str, line: int, directives: list[Directive]) -> bool:
    """Check if a rule is suppressed at a given line by walking directives in order."""
    disabled_all = False
    disabled_rules: set[str] = set()
    enabled_overrides: set[str] = set()

    for d in directives:
        if d.line > line:
            break
        # A directive that only names unknown rules must not widen into "all rules".
        if not d.rule_ids and not d.blanket:
            continue

        if d.kind == "disable-next-line":
            if d.line + 1 == line:
                if not d.rule_ids:
                    return True
                if rule_id in d.rule_ids:
                    return True
        elif d.kind == "disable":
            if d.rule_ids:
                disabled_rules.update(d.rule_ids)
                for r in d.rule_ids:
                    enabled_overrides.discard(r)
            else:
                disabled_all = True
                enabled_overrides.clear()
        elif d.kind == "enable":
            if d.rule_ids:
                disabled_rules.difference_update(d.rule_ids)
                if disabled_all:
                    enabled_overrides.update(d.rule_ids)
            else:
                disabled_all = False
                disabled_rules.clear()
                enabled_overrides.clear()

    if rule_id in disabled_rules:
        return True
    if disabled_all and rule_id not in enabled_overrides:
        return True

    return False


def filter_suppressed(document: Document, violations: list[Violation]) -> list[Violation]:
    """Filter out violations that are suppressed by inline directives.

    Also filters MD033 violations that fall on directive comment lines.
    """
    directives = _parse_directives(document)
    if not directives:
        return violations

    directive_lines = {d.line for d in directives}
    # Directives are already sorted by line since we parse in order
    result = []

    for v in violations:
        # Suppress MD033 on directive lines (the comment itself)
        if v.rule_id == "MD033" and v.line in directive_lines:
            continue

        if _is_suppressed(v.rule_id, v.line, directives):
            continue

        result.append(v)

    return result


def _reach(
    directive: Directive, rule_id: str, directives: list[Directive], last_line: int
) -> tuple[int, int]:
    """Lines on which a disable directive could suppress a violation of one rule.

    A range ends before the first later enable of the rule, even past another disable of the
    same rule, so the reach can be wider than what the directive alone is needed for. That can
    leave an unneeded directive unreported, but never reports one that is needed.
    """
    if directive.kind == "disable-next-line":
        return directive.line + 1, directive.line + 1
    for d in directives:
        if d.line > directive.line and d.kind == "enable" and (d.blanket or rule_id in d.rule_ids):
            return directive.line, d.line - 1
    return directive.line, last_line


def _without_directive(document: Document, directive: Directive) -> Document:
    """The document with the directive's line deleted, to see whether that adds violations.

    is_blank_line() counts a comment line as blank, so a directive can itself satisfy a rule
    that wants a blank line, such as MD022 above a heading. That rule then reports nothing in
    the directive's reach, yet deleting the directive brings its violation back.
    """
    index = directive.line - 1
    lines = document.lines[:index] + document.lines[index + 1 :]
    prefix = document.container_prefix(directive.line)
    if prefix.strip(" \t>"):
        # The list marker has to stay: with the item's next line moved up behind it, or alone
        # if that line does not start with the item's indentation.
        indent = document.continuation_prefix(directive.line)
        following = (document.get_line(directive.line + 1) or "").expandtabs(4)
        if following.startswith(indent):
            lines[index] = prefix + following[len(indent) :]
        else:
            lines.insert(index, prefix.rstrip())
    return Document(document.path, "\n".join(lines))


def _directive_violation(document: Document, directive: Directive, message: str) -> Violation:
    line = document.lines[directive.line - 1]
    return Violation(
        line=directive.line,
        column=line.index("<!--") + 1,
        rule_id=MDL001.id,
        rule_name=MDL001.name,
        message=message,
        context=line,
    )


def find_unused_directives(
    document: Document,
    violations: list[Violation],
    checked_rules: Mapping[str, tuple[Rule, RuleConfig]],
) -> list[Violation]:
    """Report directives that suppress nothing, as MDL001 violations.

    A rule cannot see other rules' violations, so the linter calls this with every violation
    found before suppression, and with the rules that ran (by ID) to check a directive that
    looks unused once more. Only those rules are judged: a rule that did not run reported
    nothing, which says nothing about whether its directive is needed. Directives naming no
    rule are not judged either, since they also cover rules that did not run.
    """
    directives = _parse_directives(document)
    if not directives:
        return []

    violation_lines: dict[str, list[int]] = {}
    for v in violations:
        violation_lines.setdefault(v.rule_id, []).append(v.line)

    result: list[Violation] = []
    for d in directives:
        if d.unknown_names:
            message = f"Unknown rule in suppression directive: {', '.join(d.unknown_names)}"
            result.append(_directive_violation(document, d, message))
        if d.kind == "enable":
            continue

        suspects = []
        for rule_id in dict.fromkeys(d.rule_ids):
            if rule_id == MDL001.id or rule_id not in checked_rules:
                continue
            start, end = _reach(d, rule_id, directives, len(document.lines))
            if not any(start <= n <= end for n in violation_lines.get(rule_id, [])):
                suspects.append(rule_id)
        if not suspects:
            continue

        # Each directive is judged alone: deleting several at once can hide what one of them does.
        without = _without_directive(document, d)
        unused = []
        for rule_id in suspects:
            rule, config = checked_rules[rule_id]
            if len(rule.check(without, config)) <= len(violation_lines.get(rule_id, [])):
                unused.append(rule_id)
        if unused:
            message = f"Unused suppression: {', '.join(unused)}"
            result.append(_directive_violation(document, d, message))

    return result
