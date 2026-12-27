import bisect
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal

import yaml
from yaml.reader import ReaderError

from mdlint.document import Document
from mdlint.rules.base import Rule, RuleConfig
from mdlint.violation import Violation

_TYPE_DESCRIPTIONS = {
    "string": "a string",
    "int": "an integer",
    "float": "a number",
    "bool": "true or false",
    "date": "a valid date written as YYYY-MM-DD",
    "list": "a list",
    "map": "a map",
}

_INT = re.compile(r"[-+]?[0-9]+")
_FLOAT = re.compile(r"[-+]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][-+]?[0-9]+)?")
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")

# Most files that the message about a duplicate value names
_MAX_NAMED_FILES = 3

# Types of the values that TOML does not keep as text -> the matching `type` of a key
_TOML_TYPES = {bool: "bool", int: "int", float: "float", date: "date"}


class _Loader(yaml.SafeLoader):
    """Accepts tabs between and inside values, as YAML and most of its parsers do.

    PyYAML reports them as errors. Tabs used as indentation are still errors.
    """

    def scan_to_next_token(self) -> None:
        super().scan_to_next_token()
        while self.peek() == "\t" and (self.flow_level or not self.allow_simple_key):
            self.forward()
            super().scan_to_next_token()

    def scan_plain_spaces(self, indent: int, start_mark: yaml.Mark) -> list[str] | None:
        length = 0
        while self.peek(length) in " \t":
            length += 1
        spaces = self.prefix(length)
        if "\t" not in spaces:
            return super().scan_plain_spaces(indent, start_mark)
        self.forward(length)
        # Only finds something if the line ends here, where trailing spaces do not count
        chunks = super().scan_plain_spaces(indent, start_mark)
        return [spaces] if chunks == [] else chunks


@dataclass
class KeySchema:
    """One entry of the `keys` option."""

    type: Literal["string", "int", "float", "bool", "date", "list", "map"] | None = None
    values: list = field(default_factory=list)
    pattern: str = field(default="", metadata={"regex": True})
    non_empty: bool = False


@dataclass
class MDL005Config(RuleConfig):
    """Configuration for MDL005 rule."""

    required: list[str] = field(
        default_factory=list,
        metadata={
            "description": (
                "Keys that must be present. If any are listed, the front matter itself is "
                "required too."
            ),
        },
    )
    allow_unknown_keys: bool = field(
        default=True,
        metadata={
            "description": "Whether to allow keys that neither `keys` nor `required` names.",
        },
    )
    rejected_keys: dict[str, str] = field(
        default_factory=dict,
        metadata={
            "description": (
                "Table of keys that must not be used, each with a message that tells the author "
                "what to do instead."
            ),
        },
    )
    keys: dict[str, KeySchema] = field(
        default_factory=dict,
        metadata={
            "description": (
                "Table of keys, each with a table of checks for its value: `type`, `values`, "
                "`pattern` and `non_empty`."
            ),
        },
    )
    unique: list[str | list[str]] = field(
        default_factory=list,
        metadata={
            "description": (
                "Keys whose value no two files may share. A list of keys inside the list stands "
                "for the combination of their values."
            ),
        },
    )


@dataclass(frozen=True)
class UniqueValue:
    """What one file has for an entry of the `unique` option, to compare with other files.

    Attributes:
        identity: The keys and their values, which are equal in files that share them.
        violation: What to report if another file has the same, except for the files' names.
    """

    identity: tuple[tuple[str, ...], tuple[Any, ...]]
    violation: Violation

    def shared_with(self, paths: list[Path]) -> Violation:
        """The violation to report if the files at these paths have the same value."""
        files = ", ".join(str(path) for path in paths[:_MAX_NAMED_FILES])
        if len(paths) > _MAX_NAMED_FILES:
            files += f" and {len(paths) - _MAX_NAMED_FILES} more"
        return replace(self.violation, message=f"{self.violation.message} is also used by {files}")


class MDL005(Rule[MDL005Config]):
    """Front matter should match the configured schema."""

    id = "MDL005"
    name = "front-matter-schema"
    summary = "Front matter should match the configured schema"
    config_class = MDL005Config

    description = (
        "This rule checks the keys and values of YAML front matter against a schema. It reports "
        "nothing until it is configured. Schemas usually differ between directories, so set them "
        "in an [override](../configuration.md#settings-for-some-files-only). For example, for a "
        "directory of decision records:\n\n"
        "```toml\n"
        "[[overrides]]\n"
        'files = ["docs/adr"]\n\n'
        "[overrides.rules.front-matter-schema]\n"
        'required = ["title", "status", "date"]\n'
        "allow_unknown_keys = false\n"
        'rejected_keys = { parent = "use `parents`, a list of page titles" }\n\n'
        "[overrides.rules.front-matter-schema.keys]\n"
        'title = { type = "string", non_empty = true }\n'
        'status = { values = ["proposed", "accepted", "superseded", "deprecated"] }\n'
        'date = { type = "date" }\n'
        'parents = { type = "list", non_empty = true }\n'
        "authors = { type = \"list\", pattern = '\\S+@\\S+' }\n"
        "```\n\n"
        "Each entry of `keys` describes the value of one key, if the key is present. All of its "
        "settings are optional:\n\n"
        "- `type` is one of:\n"
        "    - `string`: any single value\n"
        "    - `int`: a whole number, such as `42`\n"
        "    - `float`: a number, such as `42` or `1.5`\n"
        "    - `bool`: `true` or `false`, but not `yes` or `no`\n"
        "    - `date`: a date that exists, written as `2026-01-31`, without a time\n"
        "    - `list`: a list\n"
        "    - `map`: a nested table of keys and values\n"
        "- `values` lists the allowed values. In a list, every item must be one of them.\n"
        "- `pattern` is a Python regular expression that the whole value must match, so it needs "
        "no `^` and `$`. In a list, every item must match. Write it in single quotes, so that "
        "TOML keeps its backslashes.\n"
        "- `non_empty = true` reports an empty string, list or map, and a key without a value.\n\n"
        "Values are read as they are written, quoted or not, and are only interpreted as the "
        "`type` says: `no` is not turned into `false`, and `0012` is the number 12 for an `int` "
        "but stays `0012` for a `string`. In `values`, numbers without quotes are compared as "
        'numbers, so write versions as strings: `"3.10"`, because `3.10` equals `3.1`.\n\n'
        "A key without a value counts as an empty string, list or map, which is neither a number "
        "nor a date.\n\n"
        "`unique` lists keys whose value no two files may share, such as the number of a decision "
        "record. If only a combination of values has to be unique, list its keys together. For "
        "example, this allows the same title in two spaces:\n\n"
        "```toml\n"
        "[rules.front-matter-schema]\n"
        'unique = ["id", ["space", "title"]]\n'
        "```\n\n"
        "Every file with a shared value is reported, at the last key of a combination. Values are "
        "compared as their `type` says and without whitespace around them, so `0012` and `12` are "
        "the same `int` but not the same `string`. Lists are compared as a whole. Files that lack "
        "one of the keys are not compared, nor are empty values, `null`, maps, and lists with "
        "empty or nested items.\n\n"
        "The comparison includes files that are not being linted, so it also works in a pre-commit "
        "hook that only gets the changed files. mdlint looks for them in the directory of the "
        "configuration file (or in the current directory without one) and skips excluded and "
        "ignored files. It only compares files that get `unique` from the same place in the "
        "configuration: if two overrides each set it, files of one are not compared with files of "
        "the other. Input from stdin is not compared.\n\n"
        "Problems are reported at the line of the key, and a missing key or missing front matter "
        "at line 1. Front matter that is not valid YAML is reported too. TOML front matter "
        "(between `+++` lines) is not checked.\n\n"
        "If a second override matches the same file, its `keys` and `rejected_keys` replace the "
        "earlier tables instead of adding to them. Front matter cannot hold a suppression "
        "comment, so to exempt a file, ignore the rule for it in an override."
    )

    rationale = (
        "Site generators and publishing tools read the title, the parent page or the status of a "
        "document from its front matter. They often ignore a missing key or a typo, so the page "
        "is published in the wrong place or not at all, and nobody is told."
    )

    example_valid = """\
---
title: Use PostgreSQL
status: accepted
date: 2026-02-28
---

# Use PostgreSQL
"""

    example_invalid = """\
---
title:
status: draft
date: 2026-02-31
---

# Use PostgreSQL
"""

    def check(self, document: Document, config: MDL005Config) -> list[Violation]:
        """Check the document's front matter against the configured schema."""
        if config == MDL005Config():
            return []

        if document.front_matter is None:
            if not config.required:
                return []
            keys = ", ".join(config.required)
            return [self._violation(document, 1, 1, f"Missing front matter with keys: {keys}")]
        if document.lines[0].startswith("+++"):
            return []

        return [
            self._violation(document, *position, message)
            for position, message in self._problems(document.front_matter, config)
        ]

    def _violation(self, document: Document, line: int, column: int, message: str) -> Violation:
        return Violation(
            line=line,
            column=column,
            rule_id=self.id,
            rule_name=self.name,
            message=message,
            context=document.get_line(line),
        )

    @staticmethod
    def _problems(front_matter: str, config: MDL005Config) -> Iterator[tuple[tuple[int, int], str]]:
        """Yield the line and column in the document, and the message, of each problem."""

        position = _position_finder(front_matter)
        try:
            # Only composed, not loaded, because YAML 1.1 typing would change the values
            root = yaml.compose(front_matter, Loader=_Loader)
        except yaml.MarkedYAMLError as e:
            index = e.problem_mark.index if e.problem_mark else 0
            problem = (e.problem or "").removeprefix("but ")
            yield position(index), f"Invalid YAML in front matter: {problem}"
            return
        except ReaderError as e:
            yield position(e.position), f"Invalid YAML in front matter: {e.reason}"
            return
        except (ValueError, OverflowError) as e:  # An escape sequence beyond the Unicode range
            yield position(0), f"Invalid YAML in front matter: {e}"
            return
        except RecursionError:
            yield position(0), "Invalid YAML in front matter: nested too deeply"
            return

        if root is not None and not isinstance(root, yaml.MappingNode):
            yield position(root.start_mark.index), "Front matter must be a map of keys to values"
            return

        entries = _entries(root)
        present = {name for name, _, _ in entries}
        for name in config.required:
            if name not in present:
                yield (1, 1), f"Missing required key {name}"

        known = list(dict.fromkeys([*config.required, *config.keys]))
        for name, index, value in entries:
            if name in config.rejected_keys:
                yield position(index), f"Key {name} is not allowed: {config.rejected_keys[name]}"
            elif name in config.keys:
                for problem in _value_problems(value, config.keys[name]):
                    yield position(index), f"{name}{problem}"
            elif not config.allow_unknown_keys and name not in known:
                message = f"Unknown key {_printable(name)}"
                if known:
                    message += f", expected one of {', '.join(known)}"
                yield position(index), message


def unique_values(document: Document, config: MDL005Config) -> list[UniqueValue]:
    """The document's values for the entries of the `unique` option.

    A rule sees one document at a time, so the linter collects these and compares them.
    """
    if not config.unique or document.front_matter is None or document.lines[0].startswith("+++"):
        return []
    try:
        root = yaml.compose(document.front_matter, Loader=_Loader)
    except (yaml.YAMLError, ValueError, OverflowError, RecursionError):
        return []  # check() reports it
    if not isinstance(root, yaml.MappingNode):
        return []

    position = _position_finder(document.front_matter)
    nodes = {name: (index, value) for name, index, value in _entries(root)}
    result = []
    for entry in config.unique:
        keys = (entry,) if isinstance(entry, str) else tuple(entry)
        if not keys or not all(key in nodes for key in keys):
            continue
        values = tuple(
            _comparable(nodes[key][1], config.keys.get(key, KeySchema()).type) for key in keys
        )
        if None in values:
            continue
        shown = [_shown(nodes[key][1]) for key in keys]
        if len(keys) == 1:
            message = f"{keys[0]} `{shown[0]}`"
        else:
            message = f"({', '.join(keys)}) = ({', '.join(shown)})"
        violation = MDL005()._violation(document, *position(nodes[keys[-1]][0]), message)
        result.append(UniqueValue((keys, values), violation))
    return result


def _comparable(node: yaml.Node, value_type: str | None) -> Any:
    """A value in a form that is equal for equal values, or None if it is not to be compared."""
    if isinstance(node, yaml.SequenceNode) and value_type in (None, "list"):
        items = tuple((_text(item) or "").strip() for item in node.value)
        # Nested lists and maps have no text
        return items if items and all(items) else None
    text = (_text(node) or "").strip()
    # YAML writers put `null` where there is no value
    if not text or node.tag == "tag:yaml.org,2002:null" or value_type in ("list", "map"):
        return None
    return _convert(text, value_type or "string")


def _shown(node: yaml.Node) -> str:
    """A value that _comparable() accepts, as shown in a message."""
    if isinstance(node, yaml.SequenceNode):
        return f"[{', '.join(_printable(item.value) for item in node.value)}]"
    return _printable(node.value)


def _entries(root: yaml.MappingNode | None) -> list[tuple[str, int, yaml.Node]]:
    """The name, index in the front matter and value of each key."""
    # A key can itself be a list or map in YAML, which no schema can name
    return [
        (key.value, key.start_mark.index, value)
        for key, value in (root.value if root else [])
        if isinstance(key, yaml.ScalarNode)
    ]


def _position_finder(front_matter: str) -> Callable[[int], tuple[int, int]]:
    """A function that maps an index in the front matter to a line and column of the document."""
    line_starts = [0, *(match.end() for match in re.finditer("\n", front_matter))]

    def position(index: int) -> tuple[int, int]:
        # YAML marks also count lines, but at Unicode line separators too, unlike Document.
        line = bisect.bisect_right(line_starts, index)
        # The first line of the document is the opening delimiter
        return line + 1, index - line_starts[line - 1] + 1

    return position


def _value_problems(node: yaml.Node, schema: KeySchema) -> Iterator[str]:
    """Yield what is wrong with a key's value, worded to follow the key's name."""
    if schema.non_empty and not (_text(node) if isinstance(node, yaml.ScalarNode) else node.value):
        yield " must not be empty"
        return

    no_value = isinstance(node, yaml.ScalarNode) and not node.value and node.style is None
    if schema.type in ("list", "map"):
        node_class = yaml.SequenceNode if schema.type == "list" else yaml.MappingNode
        type_matches = no_value or isinstance(node, node_class)
    else:
        type_matches = schema.type is None or _convert(_text(node), schema.type) is not None
    if not type_matches:
        yield f"{_quote(node)} must be {_TYPE_DESCRIPTIONS[schema.type or 'string']}"
        return

    if isinstance(node, yaml.SequenceNode):
        items = node.value
    elif no_value and schema.type in ("list", "map"):
        items = []
    else:
        items = [node]
    # Items of a list have no type of their own
    value_type = "string" if schema.type in (None, "list", "map") else schema.type
    for item in items:
        text = _text(item)
        if schema.values and not any(_equals(text, value, value_type) for value in schema.values):
            allowed = ", ".join(_toml_text(value) for value in schema.values)
            yield f"{_quote(item)} must be one of {allowed}"
        if schema.pattern and (text is None or not re.fullmatch(schema.pattern, text)):
            yield f"{_quote(item)} must match the pattern '{schema.pattern}'"


def _text(node: yaml.Node) -> str | None:
    """A single value as text, or None for a list or map.

    A block scalar (`|` or `>`) ends with a line break that is not meant as part of the value.
    """
    return node.value.rstrip("\n") if isinstance(node, yaml.ScalarNode) else None


def _printable(text: str) -> str:
    """Text from the front matter as shown in a message: on one line, and safe to print.

    Escapes in quoted YAML can stand for control characters, which a terminal would act on, and
    for halves of a surrogate pair, which cannot be encoded. Whole pairs become one character.
    """
    text = text.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")
    return _CONTROL.sub("\ufffd", " ".join(text.split()))


def _quote(node: yaml.Node) -> str:
    """A single value as shown after its key in a message; empty if there is none to show."""
    text = _text(node)
    return f" `{_printable(text)}`" if text else ""


def _toml_text(value: Any) -> str:
    """An allowed value from the configuration, as it would be written in YAML."""
    return str(value).lower() if isinstance(value, bool) else str(value)


def _equals(text: str | None, allowed: Any, value_type: str) -> bool:
    """Whether a value is an allowed one.

    An allowed number, boolean or date is compared as such whatever the key's type, because TOML
    does not keep how it was written: `3.10` is read as 3.1.
    """
    if not isinstance(allowed, str):
        value_type = _TOML_TYPES.get(type(allowed), "string")
        allowed = _toml_text(allowed)
    value = _convert(text, value_type)
    return value is not None and value == _convert(allowed, value_type)


def _convert(text: str | None, value_type: str) -> Any:
    """Convert a single value to a type, or None if it is not one."""
    if text is None or value_type == "string":
        return text
    if value_type == "int":
        # Unlike int(), Decimal has no limit on the number of digits
        return Decimal(text) if _INT.fullmatch(text) else None
    if value_type == "float":
        return float(text) if _FLOAT.fullmatch(text) else None
    if value_type == "bool":
        return {"true": True, "false": False}.get(text.lower())
    try:
        return date.fromisoformat(text) if _DATE.fullmatch(text) else None
    except ValueError:
        return None
