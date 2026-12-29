from datetime import UTC, date, datetime, time
from pathlib import Path
from typing import Any

import pytest

from mdlint.config import build_configuration
from mdlint.document import Document
from mdlint.linter import Linter
from mdlint.rules.mdl005 import MDL005, KeySchema, MDL005Config, unique_values
from mdlint.violation import Violation
from tests.conftest import load_fixture

DATE = "a valid date written as YYYY-MM-DD, with or without a time"


def check(content: str, config: MDL005Config) -> list[Violation]:
    return MDL005().check(Document(Path("test.md"), content), config)


def problems(content: str, config: MDL005Config) -> list[tuple[int, str]]:
    return [(v.line, v.message) for v in check(content, config)]


def value_problems(value: str, **schema: Any) -> list[str]:
    """Messages for front matter that holds one key, `key`."""
    config = MDL005Config(keys={"key": KeySchema(**schema)})
    return [v.message for v in check(f"---\nkey: {value}\n---\n", config)]


class TestMDL005:
    @pytest.fixture
    def config(self) -> MDL005Config:
        return MDL005Config(
            required=["title", "status", "date"],
            keys={
                "title": KeySchema(type="string", non_empty=True),
                "status": KeySchema(values=["proposed", "accepted"]),
                "date": KeySchema(type="date"),
            },
        )

    def test_valid_document(self, config: MDL005Config) -> None:
        assert check(load_fixture("mdl005", "valid.md"), config) == []

    def test_invalid_document(self, config: MDL005Config) -> None:
        violations = check(load_fixture("mdl005", "invalid.md"), config)

        assert [(v.line, v.column, v.message) for v in violations] == [
            (2, 1, "title must not be empty"),
            (3, 1, "status `draft` must be one of proposed, accepted"),
            (4, 1, f"date `2026-02-31` must be {DATE}"),
        ]
        assert violations[1].rule_id == "MDL005"
        assert violations[1].rule_name == "front-matter-schema"
        assert violations[1].context == "status: draft"

    @pytest.mark.parametrize("fixture", ["invalid.md", "invalid_yaml.md"])
    def test_nothing_reported_unless_configured(self, fixture: str) -> None:
        assert check(load_fixture("mdl005", fixture), MDL005Config()) == []


class TestKeys:
    """Which keys may and must be present."""

    def test_missing_front_matter(self) -> None:
        config = MDL005Config(required=["title", "date"])

        assert problems("# Title\n", config) == [(1, "Missing front matter with keys: title, date")]
        assert problems("", config) == [(1, "Missing front matter with keys: title, date")]

    def test_front_matter_is_optional_without_required_keys(self) -> None:
        config = MDL005Config(allow_unknown_keys=False, keys={"title": KeySchema(non_empty=True)})

        assert check("# Title\n", config) == []

    @pytest.mark.parametrize("content", ["---\n---\n", "---\n# Comment\n---\n"])
    def test_front_matter_without_keys(self, content: str) -> None:
        config = MDL005Config(required=["title", "date"])

        assert problems(content, config) == [
            (1, "Missing required key title"),
            (1, "Missing required key date"),
        ]

    def test_missing_unknown_and_rejected_keys(self) -> None:
        config = MDL005Config(
            required=["title", "status"],
            allow_unknown_keys=False,
            rejected_keys={"parent": "use `parents`"},
            keys={"extra": KeySchema()},
        )

        violations = check(load_fixture("mdl005", "keys.md"), config)

        assert [(v.line, v.message, v.hint) for v in violations] == [
            (1, "Missing required key status", None),
            (4, "Key parent is not allowed", "use `parents`"),
            (7, "Unknown key quoted, expected one of title, status, extra", None),
        ]

    def test_rejected_key_without_text_has_no_hint(self) -> None:
        config = MDL005Config(rejected_keys={"parent": ""})

        (violation,) = check("---\nparent: A\n---\n", config)
        assert violation.message == "Key parent is not allowed"
        assert violation.hint is None

    def test_unknown_keys_are_allowed_by_default(self) -> None:
        config = MDL005Config(required=["title"])

        assert check(load_fixture("mdl005", "keys.md"), config) == []

    @pytest.mark.parametrize("content", ["+++\n+++\n", "+++\n# Comment\n+++\n"])
    def test_toml_without_keys(self, content: str) -> None:
        assert problems(content, MDL005Config(required=["title"])) == [
            (1, "Missing required key title")
        ]

    def test_toml_missing_unknown_and_rejected_keys(self) -> None:
        """Text that only looks like a key, and the keys of tables, are not keys."""
        config = MDL005Config(
            required=["title", "decoy"],
            allow_unknown_keys=False,
            rejected_keys={"table": "remove it"},
        )

        violations = check(load_fixture("mdl005", "toml_keys.md"), config)

        expected = "expected one of title, decoy"
        assert [(v.line, v.column, v.message) for v in violations] == [
            (1, 1, "Missing required key decoy"),
            (7, 1, f"Unknown key quoted key, {expected}"),
            (8, 3, f"Unknown key indented, {expected}"),
            (12, 1, f"Unknown key dotted, {expected}"),
            (16, 1, "Key table is not allowed"),
            (20, 1, f"Unknown key parent, {expected}"),
            (23, 1, f"Unknown key array, {expected}"),
        ]


class TestValues:
    @pytest.mark.parametrize(
        ("value_type", "value"),
        [
            ("string", "no"),
            ("string", "0012"),
            ("string", "''"),
            ("string", ""),
            ("int", "0012"),
            ("int", "-3"),
            ("int", "9" * 5000),
            ("float", "3"),
            ("float", "1.5e3"),
            ("bool", "true"),
            ("bool", "False"),
            ("date", "2026-02-28"),
            ("date", "'2026-02-28'"),
            ("date", "2026-02-28T10:00:00-08:00"),
            ("date", "2026-02-28t10:00:00.123z"),
            ("date", "2026-02-28 10:00"),
            ("date", "2026-02-28 10:00:00 +0900"),
            ("list", "[]"),
            ("list", ""),
            ("list", "[a]"),
            ("map", "{a: b}"),
            ("map", ""),
        ],
    )
    def test_type_matches(self, value_type: str, value: str) -> None:
        assert value_problems(value, type=value_type) == []

    @pytest.mark.parametrize(
        ("value_type", "value", "message"),
        [
            ("string", "[a]", "key must be a string"),
            ("int", "1.5", "key `1.5` must be an integer"),
            ("int", "0x1F", "key `0x1F` must be an integer"),
            ("int", "", "key must be an integer"),
            ("float", "one", "key `one` must be a number"),
            ("bool", "no", "key `no` must be true or false"),
            ("date", "20260228", f"key `20260228` must be {DATE}"),
            ("date", "2026-02-28T24:00:00", f"key `2026-02-28T24:00:00` must be {DATE}"),
            ("date", "2026-02-28T25:00", f"key `2026-02-28T25:00` must be {DATE}"),
            ("date", "2026-02-28x10:00", f"key `2026-02-28x10:00` must be {DATE}"),
            ("date", "", f"key must be {DATE}"),
            ("list", "a", "key `a` must be a list"),
            ("list", "''", "key must be a list"),
            ("map", "[a]", "key must be a map"),
        ],
    )
    def test_type_does_not_match(self, value_type: str, value: str, message: str) -> None:
        # Only the type is reported, since other checks would repeat the problem
        assert value_problems(value, type=value_type, values=["x"], pattern="x") == [message]

    @pytest.mark.parametrize("value", ["", "''", "[]", "{}"])
    def test_non_empty(self, value: str) -> None:
        assert value_problems(value, non_empty=True, type="date") == ["key must not be empty"]

    @pytest.mark.parametrize(
        ("schema", "value", "matches"),
        [
            ({"values": ["no"]}, "no", True),
            ({"values": ["no"]}, "NO", False),
            ({"values": ["a"]}, "", False),
            ({"values": [12]}, "12", True),
            ({"values": [12]}, "0012", True),
            ({"values": ["12"]}, "0012", False),
            ({"values": [3.10]}, "3.10", True),
            ({"values": ["3.10"]}, "3.1", False),
            ({"values": [1.0], "type": "int"}, "1", True),
            ({"values": ["12"], "type": "int"}, "0012", True),
            ({"values": [date(2026, 1, 31)]}, "2026-01-31", True),
            ({"values": [date(2026, 1, 31)]}, "2026-01-31T00:00:00", False),
            ({"values": [datetime(2026, 1, 31, tzinfo=UTC)]}, "2026-01-31T00:00:00Z", True),
            ({"type": "date", "pattern": "[0-9-]{10}"}, "2026-01-31T00:00:00Z", False),
            ({"values": [12]}, "[[12]]", False),
            ({"values": [12], "type": "int"}, "0012", True),
            ({"values": [1.5], "type": "float"}, "1.50", True),
            ({"values": [False], "type": "bool"}, "False", True),
            ({"values": [False], "type": "bool"}, "true", False),
        ],
    )
    def test_allowed_values(self, schema: dict[str, Any], value: str, matches: bool) -> None:
        assert (value_problems(value, **schema) == []) is matches

    @pytest.mark.parametrize(
        ("pattern", "value", "matches"),
        [
            ("[a-z]+", "guide", True),
            ("^[a-z]+$", "guide", True),
            # The whole value has to match
            ("[a-z]+", "guide 2", False),
            ("[0-9]+", "0012", True),
            ("[a-z]+", "", False),
        ],
    )
    def test_pattern(self, pattern: str, value: str, matches: bool) -> None:
        assert (value_problems(value, pattern=pattern) == []) is matches

    def test_list_items(self) -> None:
        config = MDL005Config(
            keys={
                "authors": KeySchema(type="list", pattern=r"^\S+@\S+$"),
                "jira": KeySchema(pattern="[A-Z]+-[0-9]+"),
                "empty_items": KeySchema(type="list", values=["a"], pattern="a"),
                "labels": KeySchema(type="list", values=["a", "b"]),
                "single": KeySchema(type="list", pattern="[A-Z]+-[0-9]+"),
            }
        )

        assert problems(load_fixture("mdl005", "lists.md"), config) == [
            (2, r"authors `Bob` must match the pattern '^\S+@\S+$'"),
            (2, r"authors must match the pattern '^\S+@\S+$'"),
            (6, "jira `abc-2` must match the pattern '[A-Z]+-[0-9]+'"),
            (8, "labels `c` must be one of a, b"),
            (9, "single `ABC-1` must be a list"),
        ]

    def test_value_on_several_lines_is_shown_on_one(self) -> None:
        content = "|\n  one\n  two"

        assert value_problems(content, type="int") == ["key `one two` must be an integer"]


class TestTomlValues:
    """Values in TOML have their own types, which are not converted."""

    @staticmethod
    def value_problems(value: str, **schema: Any) -> list[str]:
        config = MDL005Config(keys={"key": KeySchema(**schema)})
        return [v.message for v in check(f"+++\nkey = {value}\n+++\n", config)]

    def test_fixture(self) -> None:
        config = MDL005Config(
            keys={
                "title": KeySchema(non_empty=True),
                "draft": KeySchema(type="bool"),
                "date": KeySchema(type="date"),
                "weight": KeySchema(type="int"),
                "version": KeySchema(pattern=r"3\.1"),
                "tags": KeySchema(type="list", values=["a", 12]),
                "number": KeySchema(values=[12]),
                "time": KeySchema(type="date"),
                "params": KeySchema(type="list"),
            }
        )

        assert problems(load_fixture("mdl005", "toml_values.md"), config) == [
            (2, "title must not be empty"),
            (3, 'draft `"false"` must be true or false'),
            (4, f'date `"2026-01-31"` must be {DATE}'),
            (5, "weight `1.0` must be an integer"),
            (6, r"version `3.10` must match the pattern '3\.1'"),
            (7, 'tags `"c"` must be one of a, 12'),
            (7, "tags must be one of a, 12"),
            (8, 'number `"12"` must be one of 12'),
            (9, f"time `10:00:00` must be {DATE}"),
            (10, "params must be a list"),
        ]

    @pytest.mark.parametrize(
        ("value_type", "value", "matches"),
        [
            ("string", "'a'", True),
            ("string", "''", True),
            ("string", "12", False),
            ("string", "true", False),
            ("int", "0x1F", True),
            ("int", "1_000", True),
            ("int", "'12'", False),
            ("float", "1_000.5", True),
            ("float", "5e+22", True),
            ("float", "3", True),
            ("float", "-inf", True),
            ("float", "nan", True),
            ("float", "'1.5'", False),
            ("bool", "true", True),
            ("date", "2026-01-31", True),
            ("date", "2026-01-31T10:00:00-08:00", True),
            ("date", "2026-01-31 10:00:00.123456", True),
            ("list", "[]", True),
            ("list", "''", False),
            ("map", "{}", True),
            ("map", "[]", False),
        ],
    )
    def test_types(self, value_type: str, value: str, matches: bool) -> None:
        assert (self.value_problems(value, type=value_type) == []) is matches

    @pytest.mark.parametrize("value", ["''", "[]", "{}"])
    def test_non_empty(self, value: str) -> None:
        assert self.value_problems(value, non_empty=True) == ["key must not be empty"]

    @pytest.mark.parametrize(
        ("allowed", "value", "matches"),
        [
            (3.1, "3.10", True),
            ("3.10", "3.10", True),
            (1.0, "1", True),
            (False, "false", True),
            (False, "'false'", False),
            (date(2026, 1, 31), "2026-01-31", True),
            (date(2026, 1, 31), "'2026-01-31'", False),
            (datetime(2026, 1, 31, 18, tzinfo=UTC), "2026-01-31T10:00:00-08:00", True),
            (time(10), "10:00:00", True),
            (time(10), "11:00:00", False),
            (time(10), "'10:00:00'", False),
        ],
    )
    def test_allowed_values(self, allowed: Any, value: str, matches: bool) -> None:
        assert (self.value_problems(value, values=[allowed]) == []) is matches


class TestInvalidToml:
    @pytest.fixture
    def config(self) -> MDL005Config:
        return MDL005Config(required=["title"])

    def test_syntax_error(self, config: MDL005Config) -> None:
        violations = check(load_fixture("mdl005", "invalid_toml.md"), config)

        assert [(v.line, v.column, v.message) for v in violations] == [
            (
                3,
                7,
                "Invalid TOML in front matter: Expected '=' after a key in a key/value pair",
            )
        ]

    @pytest.mark.parametrize(
        ("toml_text", "line"),
        [
            ("title = 'a'\ntitle = 'b'", 3),
            ("title = 'a'\ndate = 2026-02-31", 3),
            ("title = 'a'\nb =", 3),
            ("title = 'a'\nb = [\n1,", 4),  # Not closed, which only shows at the end
            ("title = " + "9" * 5000, 2),  # More digits than Python converts
            ("title = " + "[" * 3000, 2),  # Nested deeper than Python can recurse
        ],
    )
    def test_other_errors(self, config: MDL005Config, toml_text: str, line: int) -> None:
        violations = check(f"+++\n{toml_text}\n+++\n", config)

        assert [v.line for v in violations] == [line]
        assert violations[0].message.startswith("Invalid TOML in front matter: ")
        assert "(at " not in violations[0].message

    def test_nesting_at_the_recursion_limit(self) -> None:
        """Values are parsed twice, and the limit may only be hit the second time.

        A level of nesting takes several stack frames, so whether that happens at any depth also
        depends on how many frames the caller uses.
        """
        config = MDL005Config(rejected_keys={"a": "remove it"})

        def messages(depth: int, frames: int) -> list[str]:
            if frames:
                return messages(depth, frames - 1)
            content = f"+++\na = {'[' * depth}{']' * depth}\n+++\n"
            return [v.message for v in check(content, config)]

        found = {
            message
            for depth in range(300, 520)
            for frames in range(4)
            for message in messages(depth, frames)
        }

        assert found == {
            "Key a is not allowed",
            "Invalid TOML in front matter: nested too deeply",
        }


class TestInvalidYaml:
    @pytest.fixture
    def config(self) -> MDL005Config:
        return MDL005Config(required=["title"])

    def test_syntax_error(self, config: MDL005Config) -> None:
        violations = check(load_fixture("mdl005", "invalid_yaml.md"), config)

        assert [(v.line, v.column, v.message) for v in violations] == [
            (3, 13, "Invalid YAML in front matter: mapping values are not allowed here")
        ]

    @pytest.mark.parametrize(
        ("yaml_text", "line"),
        [
            ("title: a\nb: \x01", 3),  # Not a printable character
            ('title: "\\UFFFFFFFF"', 2),  # Not a Unicode character
            ("title: a\nb: [", 3),
            ("title: a\nb:\n\t- c", 4),  # A tab as indentation
            ("title: a\n--- b", 3),
            ("title: " + "[" * 3000, 2),  # Nested deeper than Python can recurse
        ],
    )
    def test_other_errors(self, config: MDL005Config, yaml_text: str, line: int) -> None:
        violations = check(f"---\n{yaml_text}\n---\n", config)

        assert [v.line for v in violations] == [line]
        assert violations[0].message.startswith("Invalid YAML in front matter: ")

    def test_not_a_map(self, config: MDL005Config) -> None:
        assert problems("---\n- title\n---\n", config) == [
            (2, "Front matter must be a map of keys to values")
        ]

    def test_unicode_line_separator_does_not_shift_lines(self) -> None:
        """YAML ends a line at U+2028, but the document does not."""
        config = MDL005Config(rejected_keys={"b": "remove it"})

        violations = check('---\ntitle: "a\u2028 c"\nb: 1\n---\n', config)

        assert [(v.line, v.column) for v in violations] == [(3, 1)]


class TestSpecialCharacters:
    def test_tabs_around_and_inside_values(self) -> None:
        """PyYAML itself reports every one of these tabs as an error."""
        config = MDL005Config(
            required=["last"],
            keys={
                "list": KeySchema(type="list", values=["a", "b"]),
                "inside": KeySchema(pattern="a\tb"),
                "folded": KeySchema(values=["a b"]),
            }
            | {name: KeySchema(values=["a"]) for name in ("before", "after", "comment", "quoted")},
        )

        assert check(load_fixture("mdl005", "tabs.md"), config) == []

    def test_block_scalars(self) -> None:
        """Their final line break does not count, whether or not another key follows."""
        config = MDL005Config(
            keys={
                "status": KeySchema(values=["accepted"]),
                "date": KeySchema(type="date"),
                "empty": KeySchema(non_empty=True),
                "summary": KeySchema(pattern=".+"),
            }
        )

        assert problems(load_fixture("mdl005", "block_scalars.md"), config) == [
            (6, "empty must not be empty")
        ]

    @pytest.mark.parametrize(
        ("value", "shown"),
        [
            (r"Launch \ud83d\ude80", "Launch \U0001f680"),  # Escaped as in JSON
            (r"\ud83d", "\ufffd"),
            (r"\e[31mred", "\ufffd[31mred"),
            (r"a\nb", "a b"),
        ],
    )
    def test_messages_are_printable(self, value: str, shown: str) -> None:
        config = MDL005Config(allow_unknown_keys=False, keys={"a": KeySchema(type="int")})

        assert problems(f'---\na: "{value}"\n"{value}": 1\n---\n', config) == [
            (2, f"a `{shown}` must be an integer"),
            (3, f"Unknown key {shown}, expected one of a"),
        ]


class TestUniqueValues:
    """What is compared with other files, which the linter does (see test_cli.py)."""

    @staticmethod
    def values(content: str, *unique: str | list[str], **types: Any) -> list[Any]:
        config = MDL005Config(
            unique=list(unique), keys={name: KeySchema(type=t) for name, t in types.items()}
        )
        document = Document(Path("test.md"), content)
        return [value.identity[1] for value in unique_values(document, config)]

    def test_message_and_position(self) -> None:
        config = MDL005Config(unique=["title", ["space", "title"], ["number", "labels"]])
        document = Document(Path("test.md"), load_fixture("mdl005", "unique.md"))

        violations = [
            value.shared_with([Path("b.md")]) for value in unique_values(document, config)
        ]

        assert [(v.line, v.column, v.message) for v in violations] == [
            (3, 1, "title `Release process` is also used by b.md"),
            (3, 1, "(space, title) = (ENG, Release process) is also used by b.md"),
            (5, 1, "(number, labels) = (0012, [a, b]) is also used by b.md"),
        ]
        assert violations[0].context == 'title: " Release process "'
        assert violations[0].rule_id == "MDL005"

    @pytest.mark.parametrize(
        ("others", "named"),
        [
            (["b.md", "c.md"], "b.md, c.md"),
            (["b.md", "c.md", "d.md"], "b.md, c.md, d.md"),
            (["b.md", "c.md", "d.md", "e.md", "f.md"], "b.md, c.md, d.md and 2 more"),
        ],
    )
    def test_several_other_files(self, others: list[str], named: str) -> None:
        document = Document(Path("a.md"), "---\nid: 1\n---\n")
        [value] = unique_values(document, MDL005Config(unique=["id"]))

        violation = value.shared_with([Path(name) for name in others])

        assert violation.message == f"id `1` is also used by {named}"

    def test_control_characters_are_not_shown(self) -> None:
        config = MDL005Config(unique=["escaped"])
        document = Document(Path("test.md"), load_fixture("mdl005", "unique.md"))

        [value] = unique_values(document, config)

        assert value.violation.message == "escaped `\ufffd[31mred`"

    @pytest.mark.parametrize(
        ("value_type", "one", "other", "equal"),
        [
            (None, "a", "'a '", True),
            (None, "a", "A", False),
            (None, "12", "0012", False),
            ("string", "12", "0012", False),
            ("int", "12", "0012", True),
            ("float", "1.5", "1.50", True),
            ("bool", "false", "False", True),
            (None, "[a, b]", "['a', b]", True),
            (None, "[a, b]", "[b, a]", False),
            (None, "[a]", "a", False),
        ],
    )
    def test_equal_values(self, value_type: str, one: str, other: str, equal: bool) -> None:
        first = self.values(f"---\nkey: {one}\n---\n", "key", key=value_type)
        second = self.values(f"---\nkey: {other}\n---\n", "key", key=value_type)

        assert first
        assert second
        assert (first == second) is equal

    @pytest.mark.parametrize(
        "entry", ["empty", "map", "nested", "missing", ["title", "missing"], ["title", "empty"], []]
    )
    def test_not_compared(self, entry: str | list[str]) -> None:
        assert self.values(load_fixture("mdl005", "unique.md"), entry) == []

    @pytest.mark.parametrize(
        ("value", "compared"), [("null", False), ("~", False), ("'null'", True), ("[a, '']", False)]
    )
    def test_null_and_empty_items(self, value: str, compared: bool) -> None:
        assert bool(self.values(f"---\nkey: {value}\n---\n", "key")) is compared

    def test_value_of_the_wrong_type_is_not_compared(self) -> None:
        assert self.values("---\nid: a\n---\n", "id", id="int") == []

    @pytest.mark.parametrize(
        ("value_type", "yaml_value", "toml_value"),
        [
            (None, "a", "'a'"),
            ("int", "0012", "12"),
            ("float", "3.10", "3.1"),
            ("date", "2026-01-31T10:00:00-0800", "2026-01-31 18:00:00Z"),
            ("list", "[a, 1]", "['a', 1]"),
        ],
    )
    def test_equal_in_yaml_and_toml(
        self, value_type: str, yaml_value: str, toml_value: str
    ) -> None:
        in_yaml = self.values(f"---\nkey: {yaml_value}\n---\n", "key", key=value_type)
        in_toml = self.values(f"+++\nkey = {toml_value}\n+++\n", "key", key=value_type)

        assert in_yaml
        assert in_yaml == in_toml

    def test_toml_string_is_not_compared_as_a_number(self) -> None:
        assert self.values("+++\nid = '12'\n+++\n", "id", id="int") == []

    @pytest.mark.parametrize("fixture", ["invalid_toml.md", "invalid_yaml.md"])
    def test_front_matter_that_is_not_read(self, fixture: str) -> None:
        assert self.values(load_fixture("mdl005", fixture), "title") == []

    @pytest.mark.parametrize("content", ["", "# Title\n", "---\n---\n", "---\n- title\n---\n"])
    def test_no_keys(self, content: str) -> None:
        assert self.values(content, "title") == []


def test_configured_for_one_directory() -> None:
    config = build_configuration(
        {
            "overrides": [
                {
                    "files": ["adr/*"],
                    "rules": {
                        "front-matter-schema": {
                            "required": ["status"],
                            "keys": {"status": {"values": ["accepted"]}},
                        }
                    },
                }
            ]
        }
    )
    linter = Linter(config.rules, {"MDL005"}, config.for_file)

    def messages(path: str, content: str) -> list[str]:
        return [v.message for v in linter.lint_file(Path(path), content=content).violations]

    assert messages("adr/a.md", "# A\n") == ["Missing front matter with keys: status"]
    assert messages("adr/a.md", "---\nstatus: draft\n---\n") == [
        "status `draft` must be one of accepted"
    ]
    assert messages("a.md", "# A\n") == []
