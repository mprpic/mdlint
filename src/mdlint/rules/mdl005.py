import bisect
import re
import tomllib
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field, replace
from datetime import date, datetime, time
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
    "date": "a valid date written as YYYY-MM-DD, with or without a time",
    "list": "a list",
    "map": "a map",
}

_INT = re.compile(r"[-+]?[0-9]+")
_FLOAT = re.compile(r"[-+]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][-+]?[0-9]+)?")
_DATE = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}"
    # Python versions disagree on whether 24:00 is a time
    r"(?:[Tt ](?:[01][0-9]|2[0-3]):[0-9]{2}(?::[0-9]{2}(?:\.[0-9]+)?)?"
    r"(?: ?(?:[Zz]|[-+][0-9]{2}:?[0-9]{2}))?)?"
)
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")

# Most files that the message about a duplicate value names
_MAX_NAMED_FILES = 3

# Types of the values that TOML does not keep as text -> the matching `type` of a key. A time
# without a date has none, so `time` only serves to compare it with allowed values.
_TOML_TYPES = {
    bool: "bool",
    int: "int",
    float: "float",
    date: "date",
    datetime: "date",
    time: "time",
}

# Starts the tag of a node made from a TOML value. The rest of the tag is the value's type.
_TOML_TAG = "toml:"
_TOML_ERROR_POSITION = re.compile(r" \(at (?:line (\d+), column (\d+)|end of document)\)$")


class _InvalidFrontMatterError(Exception):
    """Front matter that has no keys to check, with the index in it where the problem is."""

    def __init__(self, index: int, message: str) -> None:
        super().__init__(message)
        self.index = index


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

    needs_one_of = ("required", "allow_unknown_keys", "rejected_keys", "keys", "unique")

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
                "Table of keys that must not be used, each with a hint that tells the author what "
                "to do instead. It is shown below the violation."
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
        "This rule checks the keys and values of YAML front matter (between `---` lines) and TOML "
        "front matter (between `+++` lines) against a schema. It reports nothing until it is "
        "configured. Schemas usually differ between directories, so set them "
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
        "    - `date`: a date that exists, written as `2026-01-31`, with or without a time, such "
        "as `2026-01-31T10:00:00Z`. To forbid a time, add `pattern = '[0-9-]{10}'`.\n"
        "    - `list`: a list\n"
        "    - `map`: a nested table of keys and values\n"
        "- `values` lists the allowed values. In a list, every item must be one of them.\n"
        "- `pattern` is a Python regular expression that the whole value must match, so it needs "
        "no `^` and `$`. In a list, every item must match. Write it in single quotes, so that "
        "TOML keeps its backslashes.\n"
        "- `non_empty = true` reports an empty string, list or map, and a key without a value.\n\n"
        "Values in YAML are read as they are written, quoted or not, and are only interpreted as "
        "the `type` says: `no` is not turned into `false`, and `0012` is the number 12 for an "
        "`int` but stays `0012` for a `string`. In `values`, numbers without quotes are compared "
        'as numbers, so write versions as strings: `"3.10"`, because `3.10` equals `3.1`.\n\n'
        "A key without a value counts as an empty string, list or map, which is neither a number "
        "nor a date.\n\n"
        "Values in TOML have a type of their own, which has to be the `type` of the key: "
        '`draft = "false"` is a string and not a `bool`, and `version = 3` is not a `string`. Only '
        "a `float` can also be a whole number. In the same way, a string in the front matter never "
        "equals a number, boolean or date in `values`. A `pattern` sees floats as they are "
        "written, but numbers without underscores, whole numbers in decimal and dates in the form "
        "`2026-01-31T10:00:00+00:00`.\n\n"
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
        "at line 1. Front matter that is not valid YAML or TOML is reported too.\n\n"
        "If a second override matches the same file, its `keys` and `rejected_keys` replace the "
        "earlier tables instead of adding to them. Front matter cannot hold a suppression "
        "comment, so to exempt a file, ignore the rule for it in an override.\n\n"
        "It is an error to turn on this rule by name without any check: in a section of its "
        "options, in `select`, or with `--select` or `--extend-select`. Each of its options is "
        "enough, but `allow_unknown_keys` only if it is `false`."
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

        return [
            self._violation(document, *position, message, hint)
            for position, message, hint in self._problems(document, config)
        ]

    def _violation(
        self, document: Document, line: int, column: int, message: str, hint: str | None = None
    ) -> Violation:
        return Violation(
            line=line,
            column=column,
            rule_id=self.id,
            rule_name=self.name,
            message=message,
            context=document.get_line(line),
            hint=hint,
        )

    @staticmethod
    def _problems(
        document: Document, config: MDL005Config
    ) -> Iterator[tuple[tuple[int, int], str, str | None]]:
        """Yield the line and column in the document, the message and any hint of each problem."""

        position = _position_finder(document.front_matter or "")
        try:
            entries = _entries(document)
        except _InvalidFrontMatterError as e:
            yield position(e.index), str(e), None
            return

        present = {name for name, _, _ in entries}
        for name in config.required:
            if name not in present:
                yield (1, 1), f"Missing required key {name}", None

        known = list(dict.fromkeys([*config.required, *config.keys]))
        for name, index, value in entries:
            if name in config.rejected_keys:
                hint = config.rejected_keys[name] or None
                yield position(index), f"Key {name} is not allowed", hint
            elif name in config.keys:
                for problem in _value_problems(value, config.keys[name]):
                    yield position(index), f"{name}{problem}", None
            elif not config.allow_unknown_keys and name not in known:
                message = f"Unknown key {_printable(name)}"
                if known:
                    message += f", expected one of {', '.join(known)}"
                yield position(index), message, None


def unique_values(document: Document, config: MDL005Config) -> list[UniqueValue]:
    """The document's values for the entries of the `unique` option.

    A rule sees one document at a time, so the linter collects these and compares them.
    """
    if not config.unique or document.front_matter is None:
        return []
    try:
        entries = _entries(document)
    except _InvalidFrontMatterError:
        return []  # check() reports it

    position = _position_finder(document.front_matter)
    nodes = {name: (index, value) for name, index, value in entries}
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
    if value_type and _has_other_type(node, value_type):
        return None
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


def _entries(document: Document) -> list[tuple[str, int, yaml.Node]]:
    """The name, index in the front matter and value of each key.

    Values in TOML become YAML nodes too, so that every check works for both formats.
    """
    is_toml = document.lines[0].startswith("+++")
    return (_toml_entries if is_toml else _yaml_entries)(document.front_matter or "")


def _yaml_entries(front_matter: str) -> list[tuple[str, int, yaml.Node]]:
    invalid = "Invalid YAML in front matter:"
    try:
        # Only composed, not loaded, because YAML 1.1 typing would change the values
        root = yaml.compose(front_matter, Loader=_Loader)
    except yaml.MarkedYAMLError as e:
        index = e.problem_mark.index if e.problem_mark else 0
        problem = (e.problem or "").removeprefix("but ")
        raise _InvalidFrontMatterError(index, f"{invalid} {problem}") from e
    except ReaderError as e:
        raise _InvalidFrontMatterError(e.position, f"{invalid} {e.reason}") from e
    except (ValueError, OverflowError) as e:  # An escape sequence beyond the Unicode range
        raise _InvalidFrontMatterError(0, f"{invalid} {e}") from e
    except RecursionError as e:
        raise _InvalidFrontMatterError(0, f"{invalid} nested too deeply") from e

    if root is not None and not isinstance(root, yaml.MappingNode):
        message = "Front matter must be a map of keys to values"
        raise _InvalidFrontMatterError(root.start_mark.index, message)
    # A key can itself be a list or map in YAML, which no schema can name
    return [
        (key.value, key.start_mark.index, value)
        for key, value in (root.value if root else [])
        if isinstance(key, yaml.ScalarNode)
    ]


def _toml_entries(front_matter: str) -> list[tuple[str, int, yaml.Node]]:
    invalid = "Invalid TOML in front matter:"
    try:
        # With a final line break, an error in the last line is not only "at end of document"
        data = tomllib.loads(front_matter + "\n", parse_float=_toml_float)
        nodes = {name: _toml_node(value) for name, value in data.items()}
        indexes = _toml_key_indexes(front_matter)
    except tomllib.TOMLDecodeError as e:
        # The error has attributes for the position only since Python 3.14
        message = str(e)
        index = len(front_matter)
        if match := _TOML_ERROR_POSITION.search(message):
            message = message[: match.start()]
            if match[1]:
                lines_before = front_matter.split("\n")[: int(match[1]) - 1]
                index = sum(len(line) + 1 for line in lines_before) + int(match[2]) - 1
        raise _InvalidFrontMatterError(index, f"{invalid} {message}") from e
    except ValueError as e:  # Python limits the digits of an integer
        raise _InvalidFrontMatterError(0, f"{invalid} a number has too many digits") from e
    except RecursionError as e:
        raise _InvalidFrontMatterError(0, f"{invalid} nested too deeply") from e

    return [(name, indexes[name], node) for name, node in nodes.items()]


def _toml_key_indexes(front_matter: str) -> dict[str, int]:
    """The index of the statement in valid TOML that first names each top-level key.

    tomllib does not tell where a key is. But it accepts each statement on its own, and rejects
    one that is cut off inside a value on several lines, so it can tell where statements end.
    """
    indexes: dict[str, int] = {}
    start = 0
    statement = ""
    in_table = False
    for line in front_matter.split("\n"):
        statement += line + "\n"
        try:
            keys = tomllib.loads(statement)
        except tomllib.TOMLDecodeError:
            continue
        text = statement.lstrip(" \t")
        is_header = text.startswith("[")
        in_table = in_table or is_header
        if is_header or not in_table:
            for key in keys:
                indexes.setdefault(key, start + len(statement) - len(text))
        start += len(statement)
        statement = ""
    return indexes


def _toml_float(text: str) -> yaml.Node:
    """A float as it is written, because `3.10` would become 3.1."""
    return yaml.ScalarNode(f"{_TOML_TAG}float", text.replace("_", ""))


def _toml_node(value: Any) -> yaml.Node:
    """A value that tomllib returns as a YAML node, with its type in the tag."""
    if isinstance(value, yaml.Node):  # From _toml_float()
        return value
    if isinstance(value, dict):
        return yaml.MappingNode(f"{_TOML_TAG}map", list(value.items()))
    if isinstance(value, list):
        return yaml.SequenceNode(f"{_TOML_TAG}list", [_toml_node(item) for item in value])
    if isinstance(value, str):
        # The style tells an empty string from a YAML key without a value
        return yaml.ScalarNode(f"{_TOML_TAG}string", value, style='"')
    text = value.isoformat() if isinstance(value, (date, time)) else _toml_text(value)
    return yaml.ScalarNode(f"{_TOML_TAG}{_TOML_TYPES[type(value)]}", text)


def _has_other_type(node: yaml.Node, value_type: str) -> bool:
    """Whether a value has a type of its own, as all do in TOML, that is not the given one."""
    if not node.tag.startswith(_TOML_TAG):
        return False
    own_type = node.tag.removeprefix(_TOML_TAG)
    return own_type != value_type and (own_type, value_type) != ("int", "float")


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
    if schema.type and node.tag.startswith(_TOML_TAG):
        type_matches = not _has_other_type(node, schema.type)
    elif schema.type in ("list", "map"):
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
        if schema.values and not any(_equals(item, value, value_type) for value in schema.values):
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
    """A single value as shown after its key in a message; empty if there is none to show.

    Strings in TOML keep their quotes, which can be all that is wrong with them: `"false"`.
    """
    text = _text(node)
    if not text:
        return ""
    quote = '"' if node.tag == f"{_TOML_TAG}string" else ""
    return f" `{quote}{_printable(text)}{quote}`"


def _toml_text(value: Any) -> str:
    """An allowed value from the configuration, as it would be written in YAML."""
    return str(value).lower() if isinstance(value, bool) else str(value)


def _equals(node: yaml.Node, allowed: Any, value_type: str) -> bool:
    """Whether a value is an allowed one.

    An allowed number, boolean or date is compared as such whatever the key's type, because TOML
    does not keep how it was written: `3.10` is read as 3.1.
    """
    if not isinstance(allowed, str):
        value_type = _TOML_TYPES.get(type(allowed), "string")
        if _has_other_type(node, value_type):
            return False
        allowed = _toml_text(allowed)
    value = _convert(_text(node), value_type)
    return value is not None and value == _convert(allowed, value_type)


def _convert(text: str | None, value_type: str) -> Any:
    """Convert a single value to a type, or None if it is not one."""
    if text is None or value_type in ("string", "time"):
        return text
    if value_type == "int":
        # Unlike int(), Decimal has no limit on the number of digits
        return Decimal(text) if _INT.fullmatch(text) else None
    if value_type == "float":
        return float(text) if _FLOAT.fullmatch(text) else None
    if value_type == "bool":
        return {"true": True, "false": False}.get(text.lower())
    if not _DATE.fullmatch(text):
        return None
    day, time_of_day = text[:10], text[11:]
    try:
        if not time_of_day:
            return date.fromisoformat(day)
        return datetime.fromisoformat(f"{day}T{time_of_day.replace(' ', '').upper()}")
    except ValueError:
        return None
