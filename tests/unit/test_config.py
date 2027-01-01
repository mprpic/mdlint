import errno
import os
import re
import tempfile
import tomllib
from pathlib import Path

import pytest

from mdlint.config import (
    ConfigError,
    Configuration,
    apply_cli_overrides,
    build_configuration,
    build_rule_configs,
    find_config_file,
    load_config,
    matches_patterns,
    parse_inline_config,
    parse_toml_file,
    resolve_file_config,
    resolve_rule_names,
)
from mdlint.rules.base import RuleConfig
from mdlint.rules.md003 import MD003Config
from mdlint.rules.md007 import MD007Config
from mdlint.rules.md013 import MD013Config
from mdlint.rules.md033 import MD033Config
from mdlint.rules.md041 import MD041Config
from mdlint.rules.md044 import MD044Config
from mdlint.rules.mdl002 import MDL002Config
from mdlint.rules.mdl003 import ForbiddenPattern, MDL003Config
from mdlint.rules.mdl005 import KeySchema, MDL005Config
from mdlint.rules.registry import RULE_REGISTRY
from tests.conftest import fixture_path


class TestFindConfigFile:
    """Tests for find_config_file function."""

    def test_find_mdlint_toml(self) -> None:
        """Find .mdlint.toml in fixtures."""
        # Use a subdirectory of the config fixture so it finds the fixture's config
        # and not the project's pyproject.toml
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            config_file = root / ".mdlint.toml"
            config_file.write_text("ignore = ['MD001']\n")

            result = find_config_file(root)

            assert result is not None
            assert result.name == ".mdlint.toml"

    def test_find_config_traverses_upward(self) -> None:
        """Find config file when starting from subdirectory."""
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            subdir = root / "nested" / "deep"
            subdir.mkdir(parents=True)

            # Create config in root
            config_file = root / ".mdlint.toml"
            config_file.write_text("ignore = ['MD001']\n")

            result = find_config_file(subdir)

            assert result is not None
            # Windows may spell the temp directory in its short 8.3 form on one side
            assert result.resolve() == config_file.resolve()

    def test_returns_none_when_no_config_exists(self) -> None:
        """Return None when no config file exists in hierarchy."""
        with tempfile.TemporaryDirectory() as tmpdir:
            result = find_config_file(Path(tmpdir))

            assert result is None

    def test_finds_pyproject_with_mdlint_section(self) -> None:
        """Find pyproject.toml only if it has [tool.mdlint] section."""
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)

            # Create pyproject.toml with mdlint section
            pyproject = root / "pyproject.toml"
            pyproject.write_text("[tool.mdlint]\nignore = ['MD001']\n")

            result = find_config_file(root)

            assert result is not None
            assert result.name == "pyproject.toml"

    def test_ignores_pyproject_without_mdlint_section(self) -> None:
        """Ignore pyproject.toml if it lacks [tool.mdlint] section."""
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)

            # Create pyproject.toml without mdlint section
            pyproject = root / "pyproject.toml"
            pyproject.write_text("[tool.other]\nkey = 'value'\n")

            result = find_config_file(root)

            assert result is None

    def test_skips_pyproject_that_is_not_utf8(self, tmp_path: Path) -> None:
        """Another tool's broken pyproject.toml must not hide a config file above it."""
        config_file = tmp_path / ".mdlint.toml"
        config_file.write_text("select = ['MD001']\n")
        subdir = tmp_path / "project"
        subdir.mkdir()
        (subdir / "pyproject.toml").write_bytes(b"[tool.other]\nkey = 'caf\xe9'\n")

        assert find_config_file(subdir) == config_file.resolve()

    @pytest.mark.parametrize(
        "header",
        [
            "[tool.mdlint]",
            "[tool.mdlint.rules.MD013]",
            "[[tool.mdlint.overrides]]",
            "[ tool.mdlint ]",
            "  [tool.mdlint]  # comment",
            "[tool.mdlint",
        ],
    )
    def test_finds_invalid_pyproject_with_mdlint_section(self, tmp_path: Path, header: str) -> None:
        """Its error must be reported, and not the settings ignored."""
        pyproject = tmp_path / "pyproject.toml"
        pyproject.write_text(f"[tool.other]\n{header}\nignore = [MD041]\n")

        assert find_config_file(tmp_path) == pyproject.resolve()

    def test_finds_pyproject_with_mdlint_section_that_is_not_utf8(self, tmp_path: Path) -> None:
        pyproject = tmp_path / "pyproject.toml"
        pyproject.write_bytes(b"[project]\nauthors = ['Ren\xe9']\n[tool.mdlint]\n")

        assert find_config_file(tmp_path) == pyproject.resolve()

    @pytest.mark.parametrize(
        "line",
        [
            "[tool.other]",
            "# [tool.mdlint]",
            "key = '[tool.mdlint]'",
            "[tool.mdlint-plugins]",
            "[tool.other.mdlint]",
        ],
    )
    def test_skips_invalid_pyproject_without_mdlint_section(
        self, tmp_path: Path, line: str
    ) -> None:
        """Another tool's broken pyproject.toml must not hide a config file above it."""
        config_file = tmp_path / ".mdlint.toml"
        config_file.write_text("select = ['MD001']\n")
        subdir = tmp_path / "project"
        subdir.mkdir()
        (subdir / "pyproject.toml").write_text(f"{line}\nkey = [x]\n")

        assert find_config_file(subdir) == config_file.resolve()

    def test_skips_pyproject_that_cannot_be_read(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Nobody can tell whether it configures mdlint, so it must not stop mdlint."""

        def read_bytes(path: Path) -> bytes:
            raise PermissionError(13, "Permission denied", str(path))

        config_file = tmp_path / ".mdlint.toml"
        config_file.write_text("select = ['MD001']\n")
        subdir = tmp_path / "project"
        subdir.mkdir()
        (subdir / "pyproject.toml").write_text("[tool.mdlint]\n")
        monkeypatch.setattr(Path, "read_bytes", read_bytes)

        assert find_config_file(subdir) == config_file.resolve()

    @pytest.mark.parametrize("rule", ["'MD001'", "MD001"])
    def test_finds_pyproject_with_byte_order_mark(self, tmp_path: Path, rule: str) -> None:
        """A byte order mark does not make the search skip a pyproject.toml."""
        pyproject = tmp_path / "pyproject.toml"
        pyproject.write_text(f"[tool.mdlint]\nignore = [{rule}]\n", encoding="utf-8-sig")

        assert find_config_file(tmp_path) == pyproject.resolve()

    @pytest.mark.parametrize("name", [".mdlint.toml", "pyproject.toml"])
    def test_skips_inaccessible_file(self, tmp_path: Path, name: str) -> None:
        config_file = tmp_path / ".mdlint.toml"
        config_file.write_text("select = ['MD001']\n")
        subdir = tmp_path / "project"
        subdir.mkdir()
        # A target name that is too long fails like a directory without permission, also for root
        (subdir / name).symlink_to("x" * 300)

        assert find_config_file(subdir) == config_file.resolve()

    def test_prefers_mdlint_toml_over_pyproject(self) -> None:
        """Prefer .mdlint.toml over pyproject.toml in same directory."""
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)

            # Create both config files
            (root / ".mdlint.toml").write_text("select = ['MD001']\n")
            (root / "pyproject.toml").write_text("[tool.mdlint]\nignore = ['MD001']\n")

            result = find_config_file(root)

            assert result is not None
            assert result.name == ".mdlint.toml"


class TestParseTomlFile:
    """Tests for parse_toml_file function."""

    def test_parse_mdlint_toml(self) -> None:
        """Parse .mdlint.toml file."""
        path = fixture_path("config", ".mdlint.toml")
        result = parse_toml_file(path)

        assert "ignore" in result
        assert result["ignore"] == ["MD041"]
        assert result["rules"]["MD003"]["style"] == "atx"

    def test_parse_pyproject_toml(self) -> None:
        """Parse pyproject.toml file."""
        path = fixture_path("config", "pyproject.toml")
        result = parse_toml_file(path)

        assert "select" in result
        assert result["select"] == ["MD001", "MD003", "MD004"]

    def test_parse_file_with_byte_order_mark(self, tmp_path: Path) -> None:
        """A byte order mark is not read as part of the first statement."""
        path = tmp_path / ".mdlint.toml"
        path.write_bytes(b"\xef\xbb\xbfignore = ['MD041']\r\n")

        assert parse_toml_file(path) == {"ignore": ["MD041"]}

    def test_decode_error_position_counts_byte_order_mark(self, tmp_path: Path) -> None:
        """The position in the error is the offset in the file."""
        path = tmp_path / ".mdlint.toml"
        path.write_bytes(b"\xef\xbb\xbf# caf\xe9\n")

        with pytest.raises(UnicodeDecodeError, match="position 8"):
            parse_toml_file(path)


class TestParseInlineConfig:
    """Tests for parse_inline_config function."""

    def test_parse_simple_rule_param(self) -> None:
        """Parse simple rule.param=value format."""
        result = parse_inline_config("MD003.style='atx'")

        assert result["rules"]["MD003"]["style"] == "atx"

    def test_parse_select_list(self) -> None:
        """Parse select list format (full TOML)."""
        result = parse_inline_config("select = ['MD001', 'MD002']")

        assert result["select"] == ["MD001", "MD002"]

    def test_parse_full_toml_section(self) -> None:
        """Parse full TOML section format."""
        result = parse_inline_config("[rules.MD003]\nstyle = 'atx'")

        assert result["rules"]["MD003"]["style"] == "atx"

    def test_parse_several_dotted_keys(self) -> None:
        result = parse_inline_config(
            "MD051.ignore_case=true\nignore=['MD001']\nMD051.ignored_pattern='^zzz'\n"
            "MD003.style='atx'\n[rules.MD013]\nline_length=100"
        )

        assert result == {
            "ignore": ["MD001"],
            "rules": {
                "MD051": {"ignore_case": True, "ignored_pattern": "^zzz"},
                "MD003": {"style": "atx"},
                "MD013": {"line_length": 100},
            },
        }

    def test_surrounding_whitespace_is_ignored(self) -> None:
        """A shell keeps the carriage return at the end of "$(cat file)"."""
        assert parse_inline_config("MD003.style='atx'\r") == {"rules": {"MD003": {"style": "atx"}}}

    def test_invalid_toml_raises_error(self) -> None:
        """Invalid TOML raises TOMLDecodeError."""
        with pytest.raises(tomllib.TOMLDecodeError):
            parse_inline_config("invalid = [unclosed")


class TestBuildRuleConfigs:
    """Tests for build_rule_configs function."""

    def test_build_from_dict(self) -> None:
        """Build rule configs from dictionary."""
        data = {
            "rules": {
                "MD003": {"style": "atx"},
            }
        }
        result = build_rule_configs(data)

        assert "MD003" in result
        config = result["MD003"]
        assert isinstance(config, MD003Config)
        assert config.style == "atx"

    def test_build_with_empty_data(self) -> None:
        """Build rule configs with empty config data."""
        result = build_rule_configs({})

        # Should create default configs for all registered rules
        for rule_id in RULE_REGISTRY:
            assert rule_id in result

    def test_build_with_no_rules_section(self) -> None:
        """Build rule configs when rules section is missing."""
        data = {"other": "data"}
        result = build_rule_configs(data)

        # Should create default configs for all registered rules
        assert len(result) == len(RULE_REGISTRY)

    def test_rule_section_by_name(self) -> None:
        """A rule section may be named by rule name instead of ID."""
        result = build_rule_configs({"rules": {"line-length": {"line_length": 100}}})

        config = result["MD013"]
        assert isinstance(config, MD013Config)
        assert config.line_length == 100

    def test_rule_section_lowercase_id(self) -> None:
        """A rule section ID is matched case-insensitively."""
        result = build_rule_configs({"rules": {"md013": {"line_length": 5}}})

        config = result["MD013"]
        assert isinstance(config, MD013Config)
        assert config.line_length == 5

    def test_optional_fields_accept_values(self) -> None:
        """Options typed `X | None` accept a value of type X."""
        result = build_rule_configs(
            {
                "rules": {
                    "MD007": {"start_indent": 4},
                    "MD033": {"table_allowed_elements": ["br"]},
                }
            }
        )

        md007 = result["MD007"]
        assert isinstance(md007, MD007Config)
        assert md007.start_indent == 4
        md033 = result["MD033"]
        assert isinstance(md033, MD033Config)
        assert md033.table_allowed_elements == ["br"]


class TestBuildRuleConfigsErrors:
    """Invalid rule configuration raises ConfigError naming the rule and key."""

    @pytest.mark.parametrize(
        ("rules", "message"),
        [
            ({"MD013": {"stern": True}}, "rules.MD013.stern: Unknown option"),
            (
                {"MD013": {"line-length": 100}},
                "rules.MD013.line-length: Unknown option (did you mean line_length?)",
            ),
            ({"MD013": False}, "rules.MD013: Expected a table of options, got false"),
            (
                {"MD022": {"lines_above": [1, 2, 1, 1, 1, 1]}},
                "rules.MD022.lines_above: Expected an integer, got [1, 2, 1, 1, 1, 1]",
            ),
            (
                {"MD013": {"line_length": True}},
                "rules.MD013.line_length: Expected an integer, got true",
            ),
            (
                {"MD013": {"code_blocks": "no"}},
                'rules.MD013.code_blocks: Expected a boolean, got "no"',
            ),
            (
                {"MD033": {"allowed_elements": ["br", 1]}},
                'rules.MD033.allowed_elements: Expected a list of strings, got ["br", 1]',
            ),
            (
                {"MD029": {"style": "one-or-ordered"}},
                'rules.MD029.style: Expected one of "one", "ordered", "one_or_ordered", '
                '"zero", got "one-or-ordered"',
            ),
            ({"MD060": {"style": "aligned-no-space"}}, "rules.MD060.style: Expected one of"),
            ({"MD007": {"start_indent": "4"}}, "rules.MD007.start_indent: Expected an integer"),
            ({"MD999": {}}, "rules.MD999: Unknown rule"),
            (
                {"MD013": {"line_length": 100}, "line-length": {"line_length": 120}},
                "rules.line-length: Duplicates rules.MD013",
            ),
        ],
    )
    def test_invalid_rule_config(self, rules: dict, message: str) -> None:
        with pytest.raises(ConfigError) as exc_info:
            build_rule_configs({"rules": rules})

        assert str(exc_info.value).startswith(message)

    def test_string_for_list_option_shows_list_form(self) -> None:
        """A comma-separated string for a list option is an error that shows the list form."""
        with pytest.raises(ConfigError) as exc_info:
            build_rule_configs({"rules": {"MD033": {"allowed_elements": "br, img"}}})

        assert str(exc_info.value) == (
            'rules.MD033.allowed_elements: Expected a list of strings, got "br, img"; '
            'write it as allowed_elements = ["br", "img"]'
        )

    def test_rules_not_a_table(self) -> None:
        with pytest.raises(ConfigError, match=r"^rules: Expected a table"):
            build_rule_configs({"rules": ["MD013"]})


class TestRegexOptions:
    """Options that hold a regular expression are compiled when the config is loaded."""

    @pytest.mark.parametrize(
        ("rule", "option"), [("MD041", "front_matter_title"), ("MD051", "ignored_pattern")]
    )
    def test_invalid_regex_is_a_config_error(self, rule: str, option: str) -> None:
        with pytest.raises(
            ConfigError, match=f"^rules.{rule}.{option}: Invalid regular expression: "
        ):
            build_rule_configs({"rules": {rule: {option: "("}}})

    def test_valid_regex_is_accepted(self) -> None:
        configs = build_rule_configs({"rules": {"MD041": {"front_matter_title": "^name:"}}})

        config = configs["MD041"]
        assert isinstance(config, MD041Config)
        assert config.front_matter_title == "^name:"


class TestTableListOptions:
    """Options that hold a list of tables are validated like the rule's own options."""

    def test_tables_become_dataclasses(self) -> None:
        options = {"patterns": [{"pattern": "a"}, {"pattern": "b", "ignore_case": True}]}

        config = build_rule_configs({"rules": {"MDL003": options}})["MDL003"]

        assert isinstance(config, MDL003Config)
        assert config.patterns == [
            ForbiddenPattern("a"),
            ForbiddenPattern("b", ignore_case=True),
        ]

    @pytest.mark.parametrize(
        ("patterns", "message"),
        [
            ("TODO", ': Expected a list of tables, got "TODO"'),
            ({"pattern": "a"}, ': Expected a list of tables, got {"pattern": "a"}'),
            (["TODO"], '[0]: Expected a table of options, got "TODO"'),
            ([{"pattern": "a"}, {"hint": "b"}], "[1]: Missing option pattern"),
            ([{"pattern": 1}], "[0].pattern: Expected a string, got 1"),
            (
                [{"pattern": "a", "ignore-case": True}],
                "[0].ignore-case: Unknown option (did you mean ignore_case?)",
            ),
            (
                [{"pattern": "("}],
                "[0].pattern: Invalid regular expression: "
                "missing ), unterminated subpattern at position 0",
            ),
        ],
    )
    def test_invalid_tables(self, patterns: object, message: str) -> None:
        with pytest.raises(ConfigError) as exc_info:
            build_rule_configs({"rules": {"forbidden-text": {"patterns": patterns}}})

        assert str(exc_info.value) == f"rules.forbidden-text.patterns{message}"

    def test_inline_config(self) -> None:
        config = load_config("forbidden-text.patterns=[{pattern='a=b'}]").rules["MDL003"]

        assert isinstance(config, MDL003Config)
        assert config.patterns == [ForbiddenPattern("a=b")]


class TestNamedTableOptions:
    """Options that hold tables or strings under names the user chooses."""

    def test_named_tables_become_dataclasses(self) -> None:
        options = {
            "rejected_keys": {"parent": "use parents"},
            "keys": {"title": {"non_empty": True}, "date": {"type": "date"}},
        }

        config = build_rule_configs({"rules": {"MDL005": options}})["MDL005"]

        assert config == MDL005Config(
            rejected_keys={"parent": "use parents"},
            keys={"title": KeySchema(non_empty=True), "date": KeySchema(type="date")},
        )

    @pytest.mark.parametrize(
        ("options", "message"),
        [
            ({"keys": ["title"]}, 'keys: Expected a table of tables, got ["title"]'),
            ({"keys": {"a": "string"}}, 'keys.a: Expected a table of options, got "string"'),
            (
                {"keys": {"a": {"type": "str"}}},
                'keys.a.type: Expected one of "string", "int", "float", "bool", "date", "list", '
                '"map", got "str"',
            ),
            ({"keys": {"a": {"values": "b"}}}, 'keys.a.values: Expected a list, got "b"'),
            (
                {"keys": {"a": {"non-empty": True}}},
                "keys.a.non-empty: Unknown option (did you mean non_empty?)",
            ),
            (
                {"keys": {"a": {"pattern": "("}}},
                "keys.a.pattern: Invalid regular expression: "
                "missing ), unterminated subpattern at position 0",
            ),
            (
                {"rejected_keys": ["parent"]},
                'rejected_keys: Expected a table of strings, got ["parent"]',
            ),
            (
                {"rejected_keys": {"parent": 1}},
                'rejected_keys: Expected a table of strings, got {"parent": 1}',
            ),
            (
                {"unique": "title"},
                'unique: Expected a list of strings or lists of strings, got "title"; '
                'write it as unique = ["title"]',
            ),
            (
                {"unique": ["title", ["space", 1]]},
                "unique: Expected a list of strings or lists of strings, "
                'got ["title", ["space", 1]]',
            ),
        ],
    )
    def test_invalid_options(self, options: dict, message: str) -> None:
        with pytest.raises(ConfigError) as exc_info:
            build_rule_configs({"rules": {"front-matter-schema": options}})

        assert str(exc_info.value) == f"rules.front-matter-schema.{message}"

    def test_inline_configs_add_to_the_same_table(self) -> None:
        config = load_config(
            (
                "MDL005.keys.title.type='string'",
                "front-matter-schema.keys.title.non_empty=true",
                "MDL005.keys.title.type='list'",
                "MDL005.keys.date.type='date'",
                "MDL005.required=['title']",
                "MDL005.required=['date']",
            )
        )

        assert config.rules["MDL005"] == MDL005Config(
            required=["date"],
            keys={"title": KeySchema(type="list", non_empty=True), "date": KeySchema(type="date")},
        )


class TestResolveRuleNames:
    """Tests for resolve_rule_names function."""

    def test_resolves_ids_and_names(self) -> None:
        assert resolve_rule_names(["md013", "line-length", "MD001"]) == ["MD013", "MD013", "MD001"]

    def test_unknown_names_raise(self) -> None:
        with pytest.raises(ConfigError, match=r"^Unknown rule\(s\): MD999, nope$"):
            resolve_rule_names(["MD001", "MD999", "nope"])


class TestBuildConfiguration:
    """build_configuration validates parsed settings the way config files are validated."""

    def test_resolves_rule_names(self) -> None:
        config = build_configuration({"ignore": ["first-line-heading"]})

        assert config.ignore == ["MD041"]
        assert "MD041" not in config.enabled_rules

    @pytest.mark.parametrize(
        ("data", "message"),
        [
            ({"ignore": "MD041"}, "^ignore: "),
            ({"selct": ["MD001"]}, "^selct: Unknown option"),
            ({"rules": {"MD004": {"styel": "dash"}}}, "^rules.MD004.styel: Unknown option"),
        ],
    )
    def test_rejects_invalid_settings(self, data: dict, message: str) -> None:
        with pytest.raises(ConfigError, match=message):
            build_configuration(data)


LIMIT = {"max-length": {"max_lines": 5}}
NO_LIMIT = {"max-length": {"include_front_matter": True}}


class TestLimits:
    """A setting that names a rule which needs a limit is an error if no limit is set."""

    @pytest.mark.parametrize(
        "data",
        [
            {"rules": NO_LIMIT},
            {"rules": {"MDL006": {}}},
            {"rules": {"MDL006": {"max_lines": 0, "max_words": -1}}},
            {"select": ["MD001", "max-length"]},
            {"overrides": [{"files": ["a"], "rules": NO_LIMIT}]},
            {"overrides": [{"files": ["a"], "select": ["MDL006"]}]},
            {"ignore": ["MDL006"], "overrides": [{"files": ["a"], "select": ["MDL006"]}]},
        ],
    )
    def test_missing(self, data: dict) -> None:
        message = "MDL006 (max-length): Set at least one of these options: max_lines, max_words"
        with pytest.raises(ConfigError, match=f"^{re.escape(message)}$"):
            build_configuration(data)

    @pytest.mark.parametrize(
        "data",
        [
            {},
            # Not enabled, so it needs no limit
            {"ignore": ["max-length"], "rules": NO_LIMIT},
            {"ignore": ["max-length"], "select": ["MD001", "max-length"]},
            {"select": ["MD001"], "rules": NO_LIMIT},
            {"select": ["max-length"], "rules": LIMIT},
            {"rules": NO_LIMIT, "overrides": [{"files": ["a"], "rules": LIMIT}]},
            {"rules": LIMIT, "overrides": [{"files": ["a"], "rules": NO_LIMIT}]},
            {"select": ["max-length"], "overrides": [{"files": ["a"], "rules": LIMIT}]},
        ],
    )
    def test_not_missing(self, data: dict) -> None:
        build_configuration(data)

    @pytest.mark.parametrize("options", [{}, {"index": "", "exclude": []}, {"root": "docs"}])
    def test_missing_option_that_is_not_a_limit(self, options: dict) -> None:
        message = "MDL007 (orphan-pages): Set at least one of these options: index, exclude"
        with pytest.raises(ConfigError, match=f"^{re.escape(message)}$"):
            build_configuration({"rules": {"orphan-pages": options}})

    @pytest.mark.parametrize("options", [{"index": "README.md"}, {"exclude": ["README.md"]}])
    def test_option_that_is_not_a_limit(self, options: dict) -> None:
        build_configuration({"rules": {"orphan-pages": options}})

    @pytest.mark.parametrize(
        ("rule", "options", "needed"),
        [
            ("MDL003 (forbidden-text)", {}, "patterns"),
            ("MDL003 (forbidden-text)", {"patterns": [], "code_blocks": True}, "patterns"),
            ("MDL004 (file-name)", {"pattern": "", "hint": "Use lowercase"}, "pattern"),
            (
                "MDL005 (front-matter-schema)",
                {"required": [], "allow_unknown_keys": True},
                "required, allow_unknown_keys, rejected_keys, keys, unique",
            ),
        ],
    )
    def test_missing_pattern_or_schema(self, rule: str, options: dict, needed: str) -> None:
        message = f"{rule}: Set at least one of these options: {needed}"
        rules = {rule.split()[0]: options}
        for data in ({"rules": rules}, {"overrides": [{"files": ["a"], "rules": rules}]}):
            with pytest.raises(ConfigError, match=f"^{re.escape(message)}$"):
                build_configuration(data)

    @pytest.mark.parametrize(
        "rules",
        [
            {"MDL003": {"patterns": [{"pattern": "TODO"}]}},
            {"MDL004": {"pattern": "[a-z]+"}},
            {"MDL005": {"required": ["title"]}},
            {"MDL005": {"allow_unknown_keys": False}},
            {"MDL005": {"rejected_keys": {"parent": ""}}},
            {"MDL005": {"keys": {"title": {}}}},
            {"MDL005": {"unique": ["id"]}},
        ],
    )
    def test_pattern_or_schema(self, rules: dict) -> None:
        build_configuration({"rules": rules})
        build_configuration({"select": [*rules], "overrides": [{"files": ["a"], "rules": rules}]})

    def test_inline_values_are_checked_together(self) -> None:
        values = ("select=['max-length']", "max-length.include_front_matter=true")

        with pytest.raises(ConfigError, match=r"^<inline>: MDL006 \(max-length\): Set at least"):
            load_config(values)

        assert load_config((*values, "max-length.max_words=5")).select == ["MDL006"]


class TestLoadConfigErrors:
    """load_config reports problems as ConfigError prefixed with the config source."""

    def test_invalid_toml_file(self, tmp_path: Path) -> None:
        config_file = tmp_path / ".mdlint.toml"
        config_file.write_text("[rules.MD013\n")

        with pytest.raises(ConfigError, match=f"^{re.escape(str(config_file))}: Invalid TOML: "):
            load_config(config_path=str(config_file))

    def test_config_file_that_is_not_utf8(self, tmp_path: Path) -> None:
        config_file = tmp_path / ".mdlint.toml"
        config_file.write_bytes(b"ignore = []  # caf\xe9\n")

        with pytest.raises(
            ConfigError, match=f"^{re.escape(str(config_file))}: Invalid TOML: 'utf-8' codec"
        ):
            load_config(config_path=str(config_file))

    @pytest.mark.parametrize("name", [".mdlint.toml", "pyproject.toml"])
    @pytest.mark.parametrize("discovered", [True, False])
    def test_unreadable_config_file(
        self, tmp_path: Path, monkeypatch, name: str, discovered: bool
    ) -> None:
        config_file = tmp_path / name
        config_file.write_text("[tool.mdlint]\n")

        # Removing the file's permissions would not stop root from reading it
        def deny(path: Path) -> dict:
            raise PermissionError(errno.EACCES, "Permission denied", str(path))

        monkeypatch.setattr("mdlint.config.parse_toml_file", deny)
        monkeypatch.chdir(tmp_path)
        source = config_file.resolve() if discovered else config_file

        with pytest.raises(
            ConfigError, match=f"^{re.escape(str(source))}: Cannot read file: Permission denied$"
        ):
            load_config(config_path=None if discovered else str(config_file))

    def test_invalid_toml_discovered_file(self, tmp_path: Path, monkeypatch) -> None:
        (tmp_path / ".mdlint.toml").write_text("[rules.MD013\n")
        monkeypatch.chdir(tmp_path)

        with pytest.raises(ConfigError, match="Invalid TOML"):
            load_config()

    def test_invalid_inline_toml(self) -> None:
        with pytest.raises(ConfigError, match=r"^<inline>: Invalid TOML: "):
            load_config(config_path="MD013.line_length=[")

    def test_missing_config_file(self, tmp_path: Path) -> None:
        missing = tmp_path / "missing.toml"

        with pytest.raises(
            ConfigError, match=f"^Config file not found: {re.escape(str(missing))}$"
        ):
            load_config(config_path=str(missing))

    @pytest.mark.parametrize("file_first", [True, False])
    def test_file_combined_with_other_config(self, tmp_path: Path, file_first: bool) -> None:
        """Settings are never merged into a config file, so neither value may be dropped."""
        config_file = tmp_path / ".mdlint.toml"
        config_file.write_text('ignore = ["MD001"]\n')
        values = (str(config_file), "MD013.line_length=100")

        with pytest.raises(
            ConfigError, match=f"^{re.escape(str(config_file))}: A config file cannot be combined"
        ):
            load_config(config_path=values if file_first else values[::-1])

    def test_invalid_inline_value_replaced_by_later_one(self) -> None:
        with pytest.raises(ConfigError, match=r"^<inline>: rules\.MD013\.line_length: Expected"):
            load_config(config_path=("MD013.line_length='x'", "MD013.line_length=100"))

    def test_rule_error_names_source(self, tmp_path: Path) -> None:
        config_file = tmp_path / ".mdlint.toml"
        config_file.write_text("[rules.MD013]\nstern = true\n")

        with pytest.raises(
            ConfigError, match=f"^{re.escape(str(config_file))}: rules.MD013.stern: Unknown option"
        ):
            load_config(config_path=str(config_file))

    def test_inline_rule_error_names_source(self) -> None:
        with pytest.raises(ConfigError, match=r"^<inline>: rules\.MD029\.style: Expected one of"):
            load_config(config_path="MD029.style='one-or-ordered'")

    def test_unknown_top_level_key(self, tmp_path: Path) -> None:
        """A misspelled setting must not be ignored, or the config silently does nothing."""
        config_file = tmp_path / ".mdlint.toml"
        config_file.write_text('selct = ["MD001"]\n')

        with pytest.raises(ConfigError) as exc_info:
            load_config(config_path=str(config_file))

        assert str(exc_info.value) == (
            f"{config_file}: selct: Unknown option "
            "(valid options: exclude, ignore, overrides, rules, select)"
        )

    def test_unknown_key_in_pyproject(self, tmp_path: Path) -> None:
        config_file = tmp_path / "pyproject.toml"
        config_file.write_text('[tool.mdlint]\nselct = ["MD001"]\n\n[tool.other]\nkey = 1\n')

        with pytest.raises(
            ConfigError, match=f"^{re.escape(str(config_file))}: selct: Unknown option"
        ):
            load_config(config_path=str(config_file))

    def test_unknown_key_in_inline_config(self) -> None:
        with pytest.raises(ConfigError, match=r"^<inline>: selct: Unknown option"):
            load_config(config_path="select = ['MD001']\nselct = ['MD002']")

    @pytest.mark.parametrize(
        ("config", "message"),
        [
            ("MD999.style='atx'", "rules.MD999: Unknown rule"),
            ("MD013=100", "rules.MD013: Expected a table of options, got 100"),
            ("select.MD013=true", 'select: Expected a list of strings, got {"MD013": true}'),
            ("MD013.strict=true\nrules=1", "rules: Expected a table, got 1"),
            (
                "MD013.strict=true\n[rules.MD013]\nline_length=100",
                "rules.MD013: Duplicates MD013",
            ),
        ],
    )
    def test_misplaced_key_in_inline_config(self, config: str, message: str) -> None:
        with pytest.raises(ConfigError) as exc_info:
            load_config(config_path=config)

        assert str(exc_info.value) == f"<inline>: {message}"

    @pytest.mark.parametrize("key", ["select", "ignore"])
    def test_unknown_rule_in_rule_list(self, tmp_path: Path, key: str) -> None:
        config_file = tmp_path / ".mdlint.toml"
        config_file.write_text(f'{key} = ["MD001", "line-lenght"]\n')

        with pytest.raises(
            ConfigError,
            match=f"^{re.escape(str(config_file))}: {key}: Unknown rule\\(s\\): line-lenght$",
        ):
            load_config(config_path=str(config_file))

    @pytest.mark.parametrize("key", ["select", "ignore", "exclude"])
    def test_string_for_top_level_list(self, tmp_path: Path, key: str) -> None:
        config_file = tmp_path / ".mdlint.toml"
        config_file.write_text(f'{key} = "MD013"\n')

        with pytest.raises(ConfigError) as exc_info:
            load_config(config_path=str(config_file))

        assert str(exc_info.value) == (
            f'{config_file}: {key}: Expected a list of strings, got "MD013"; '
            f'write it as {key} = ["MD013"]'
        )


class TestLoadConfig:
    """Tests for load_config function."""

    def test_load_from_file(self) -> None:
        """Load config from explicit file path."""
        path = fixture_path("config", ".mdlint.toml")
        result = load_config(config_path=str(path))

        assert result.source == str(path)
        assert "MD003" in result.rules
        assert result.ignore == ["MD041"]

    def test_load_with_inline_config(self) -> None:
        """Load config from inline TOML string."""
        result = load_config(config_path="MD003.style='atx'")

        assert result.source == "<inline>"
        config = result.rules["MD003"]
        assert isinstance(config, MD003Config)
        assert config.style == "atx"

    def test_load_exclude_from_file(self) -> None:
        """Load exclude list from config file."""
        with tempfile.TemporaryDirectory() as tmpdir:
            config_file = Path(tmpdir) / ".mdlint.toml"
            config_file.write_text('exclude = ["docs/rules/", "*.tmp.md"]\n')

            result = load_config(config_path=str(config_file))

            assert result.exclude == ["docs/rules/", "*.tmp.md"]

    def test_load_defaults_exclude_to_empty(self) -> None:
        """Config without exclude defaults to empty list."""
        with tempfile.TemporaryDirectory() as tmpdir:
            config_file = Path(tmpdir) / ".mdlint.toml"
            config_file.write_text('ignore = ["MD001"]\n')

            result = load_config(config_path=str(config_file))

            assert result.exclude == []

    def test_select_and_ignore_resolve_names(self, tmp_path: Path) -> None:
        """select/ignore accept rule names and lowercase IDs and store rule IDs."""
        config_file = tmp_path / ".mdlint.toml"
        config_file.write_text(
            'select = ["line-length", "md001"]\nignore = ["heading-increment"]\n'
        )

        result = load_config(config_path=str(config_file))

        assert result.select == ["MD013", "MD001"]
        assert result.ignore == ["MD001"]
        assert result.enabled_rules == {"MD013"}

    def test_inline_config_with_rule_name(self) -> None:
        result = load_config(config_path="line-length.line_length=100")

        config = result.rules["MD013"]
        assert isinstance(config, MD013Config)
        assert config.line_length == 100

    def test_inline_config_longer_than_a_file_name(self) -> None:
        names = [f"Name{i:06}" for i in range(1000)]

        result = load_config(config_path=f"MD044.names={names}")

        assert result.rules["MD044"] == MD044Config(names=names)

    def test_inline_configs_merge(self) -> None:
        """Repeated values add up, later ones win per option, and rule names match IDs."""
        result = load_config(
            config_path=(
                "MD013.line_length=100",
                "MD013.strict=true",
                "line-length.line_length=90",
                "ignore=['MD001']",
                "MD003.style='atx'",
                "ignore=['MD041']",
            )
        )

        assert result.rules["MD013"] == MD013Config(line_length=90, strict=True)
        assert result.rules["MD003"] == MD003Config(style="atx")
        assert result.ignore == ["MD041"]


class TestApplyCliOverrides:
    """Tests for apply_cli_overrides function."""

    def test_select_replaces_baseline(self) -> None:
        """--select replaces the entire select baseline."""
        config = Configuration(select=["MD001", "MD002"])
        result = apply_cli_overrides(config, select=("MD003",))

        assert result.select == ["MD003"]

    def test_ignore_replaces_list(self) -> None:
        """--ignore replaces the entire ignore list."""
        config = Configuration(ignore=["MD001"])
        result = apply_cli_overrides(config, ignore=("MD002", "MD003"))

        assert result.ignore == ["MD002", "MD003"]

    def test_extend_select_adds_to_baseline(self) -> None:
        """--extend-select adds to the existing select list."""
        config = Configuration(select=["MD001"])
        result = apply_cli_overrides(config, extend_select=("MD002", "MD003"))

        assert result.select == ["MD001", "MD002", "MD003"]

    def test_extend_ignore_adds_to_list(self) -> None:
        """--extend-ignore adds to the existing ignore list."""
        config = Configuration(ignore=["MD001"])
        result = apply_cli_overrides(config, extend_ignore=("MD002",))

        assert result.ignore == ["MD001", "MD002"]

    def test_combined_overrides(self) -> None:
        """Combine multiple override options."""
        config = Configuration(select=["MD001"], ignore=["MD005"])
        result = apply_cli_overrides(
            config,
            extend_select=("MD002",),
            extend_ignore=("MD003",),
        )

        assert result.select == ["MD001", "MD002"]
        assert result.ignore == ["MD005", "MD003"]


class TestEnabledRules:
    """Tests for Configuration.enabled_rules property."""

    def test_no_config_enables_all(self) -> None:
        """Empty config enables all registered rules."""
        config = Configuration()

        assert config.enabled_rules == set(RULE_REGISTRY.keys())

    def test_select_narrows_baseline(self) -> None:
        """select establishes a narrow baseline."""
        config = Configuration(select=["MD001", "MD003"])

        assert config.enabled_rules == {"MD001", "MD003"}

    def test_ignore_subtracts_from_all(self) -> None:
        """ignore subtracts from all rules when no select."""
        config = Configuration(ignore=["MD001", "MD003"])

        expected = set(RULE_REGISTRY.keys()) - {"MD001", "MD003"}
        assert config.enabled_rules == expected

    def test_select_then_ignore(self) -> None:
        """ignore subtracts from select baseline."""
        config = Configuration(select=["MD001", "MD003", "MD004"], ignore=["MD003"])

        assert config.enabled_rules == {"MD001", "MD004"}

    def test_ignore_outside_select_is_noop(self) -> None:
        """Ignoring a rule not in select does nothing."""
        config = Configuration(select=["MD001", "MD003"], ignore=["MD010"])

        assert config.enabled_rules == {"MD001", "MD003"}


class TestMatchesPatterns:
    @pytest.fixture
    def base(self, tmp_path: Path) -> Path:
        (tmp_path / "docs" / "adr").mkdir(parents=True)
        (tmp_path / "README.md").touch()
        return tmp_path

    @pytest.mark.parametrize(
        ("path", "pattern", "expected"),
        [
            # An existing directory or file
            ("docs/adr/0001.md", "docs/adr", True),
            ("docs/adr/old/0001.md", "docs/adr/", True),
            ("docs/adr.md", "docs/adr", False),
            ("README.md", "README.md", True),
            ("docs/README.md", "README.md", False),
            # Globs, in which "*" also matches "/"
            ("docs/adr/0001.md", "docs/adr/*.md", True),
            ("docs/adr/old/0001.md", "docs/adr/*.md", True),
            ("docs/guide.md", "docs/adr/*.md", False),
            # A single part of the path
            ("docs/CHANGELOG.md", "CHANGELOG.md", True),
            ("a/generated/b.md", "generated", True),
            ("notes.tmp.md", "*.tmp.md", True),
        ],
    )
    def test_patterns(self, base: Path, path: str, pattern: str, expected: bool) -> None:
        assert matches_patterns(Path(path), [pattern], base) is expected

    @pytest.mark.parametrize(
        ("path", "expected"),
        [
            ("README.md", True),
            ("README.md/a.md", False),
            ("docs/adr/a.md", True),
            ("docs/[/a.md", True),
            ("docs/[/a.txt", False),
            ("docs/1.txt", True),
            ("docs/a\n.txt", True),
            ("docs/a\n.txt\n", False),
            ("docs/é.rst", True),
            ("docs/éé.rst", False),
            ("DOCS/A.TMP", os.name == "nt"),
        ],
    )
    def test_several_patterns(self, base: Path, path: str, expected: bool) -> None:
        """Each pattern counts on its own, next to others of any kind."""
        patterns = ["docs/adr", "[/*.md", "*[[]/*.md", "[!a].txt", "README.md", "a?.txt", "?.rst"]

        assert matches_patterns(Path(path), [*patterns, "docs/*.tmp"], base) is expected

    def test_no_patterns(self, base: Path) -> None:
        assert not matches_patterns(Path("README.md"), [], base)

    @pytest.mark.parametrize("pattern", ["", ".", "../{name}", "docs/.."])
    def test_pattern_for_the_base_directory(self, base: Path, pattern: str) -> None:
        assert matches_patterns(Path("a/b.md"), [pattern.format(name=base.name)], base)
        assert not matches_patterns(Path("../b.md"), [pattern.format(name=base.name)], base)

    def test_symlinks(self, base: Path) -> None:
        (base / "link").symlink_to(base / "docs" / "adr", target_is_directory=True)
        (base / "link.md").symlink_to(base / "README.md")

        assert matches_patterns(Path("docs/adr/a.md"), ["link"], base)
        assert matches_patterns(Path("link/a.md"), ["docs/adr"], base)
        assert matches_patterns(Path("README.md"), ["link.md"], base)
        assert matches_patterns(Path("link.md"), ["README.md"], base)

    def test_later_changes_are_seen(self, base: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """Nothing is remembered between two calls, unless they belong to one run."""
        path = base / "docs" / "adr" / "a.md"
        monkeypatch.chdir(base)
        assert not matches_patterns(path, ["new", "docs/adr/a.txt"])

        (base / "new").symlink_to(base / "docs", target_is_directory=True)
        assert matches_patterns(path, ["new", "docs/adr/a.txt"])

        monkeypatch.chdir(base / "docs")
        assert not matches_patterns(path, ["new", "docs/adr/a.txt"])


class TestOverrides:
    """Overrides change the settings of the files they match."""

    @staticmethod
    def for_file(
        overrides: list[dict], path: str = "docs/a.md", **settings: object
    ) -> Configuration:
        for override in overrides:
            override.setdefault("files", ["docs/*"])
        return build_configuration({**settings, "overrides": overrides}).for_file(Path(path))

    def test_other_files_keep_the_settings(self) -> None:
        config = build_configuration({"overrides": [{"files": ["docs/*"], "ignore": ["MD001"]}]})

        assert config.for_file(Path("README.md")) is config

    def test_options_merge_by_key(self) -> None:
        """Rules may be named differently in each place, and later overrides win."""
        rules = {"MD013": {"line_length": 100, "strict": True}}
        config = self.for_file(
            [
                {"rules": {"line-length": {"line_length": 120, "code_blocks": False}}},
                {"rules": {"md013": {"line_length": 140}}},
                {"files": ["other/*"], "rules": {"MD013": {"line_length": 1}}},
            ],
            rules=rules,
        )

        assert config.rules["MD013"] == MD013Config(line_length=140, strict=True, code_blocks=False)

    def test_top_level_settings_are_not_modified(self) -> None:
        config = build_configuration(
            {
                "ignore": ["MD001"],
                "overrides": [
                    {
                        "files": ["docs/*"],
                        "ignore": ["MD003"],
                        "rules": {"MD013": {"line_length": 1}},
                    }
                ],
            }
        )
        config.for_file(Path("docs/a.md"))

        assert config.ignore == ["MD001"]
        assert config.rules["MD013"] == MD013Config()

    def test_option_set_to_its_default(self) -> None:
        """An option written in an override counts even if it equals the rule's default."""
        config = self.for_file(
            [{"rules": {"MD013": {"line_length": MD013Config().line_length}}}],
            rules={"MD013": {"line_length": 200}},
        )

        assert config.rules["MD013"] == MD013Config()

    @pytest.mark.parametrize(
        ("select", "ignore", "overrides", "expected"),
        [
            # Both lists add to the ones so far
            (["MD001"], [], [{"select": ["MD003"]}], {"MD001", "MD003"}),
            (["MD001", "MD003"], ["MD001"], [{"ignore": ["MD003"]}], set()),
            # select brings back an ignored rule; within one override, ignore wins
            (["MD001"], ["MD001"], [{"select": ["MD001"]}], {"MD001"}),
            (["MD001"], [], [{"select": ["MD003"], "ignore": ["MD003"]}], {"MD001"}),
            # Later overrides win
            (["MD001"], [], [{"ignore": ["MD001"]}, {"select": ["md001"]}], {"MD001"}),
            (["MD001"], [], [{"select": ["MD003"]}, {"ignore": ["MD003"]}], {"MD001"}),
            # Replacing the lists
            ([], ["MD001"], [{"select": ["MD001"], "replace_selection": True}], {"MD001"}),
            (
                ["MD001", "MD003"],
                ["MD003"],
                [{"replace_selection": True}, {"ignore": ["MD001"]}],
                set(RULE_REGISTRY) - {"MD001"},
            ),
        ],
    )
    def test_rule_selection(
        self, select: list[str], ignore: list[str], overrides: list[dict], expected: set[str]
    ) -> None:
        config = self.for_file(overrides, select=select, ignore=ignore)

        assert config.enabled_rules == expected

    def test_select_without_a_top_level_list(self) -> None:
        """All rules run then, so adding one must not turn the others off."""
        config = self.for_file([{"select": ["MD001"]}], ignore=["MD001", "MD003"])

        assert config.enabled_rules == set(RULE_REGISTRY) - {"MD003"}

    @pytest.mark.parametrize(
        ("flags", "expected"),
        [
            ({}, {"MD001", "MD005"}),
            ({"select": ("MD003", "MD004")}, {"MD003"}),
            ({"ignore": ("MD001",)}, {"MD004", "MD005"}),
            ({"extend_select": ("MD003",)}, {"MD001", "MD003", "MD005"}),
            ({"extend_ignore": ("MD005",)}, {"MD001"}),
        ],
    )
    def test_cli_flags_apply_last(
        self, flags: dict[str, tuple[str, ...]], expected: set[str]
    ) -> None:
        config = build_configuration(
            {
                "select": ["MD001", "MD004"],
                "overrides": [{"files": ["docs/*"], "select": ["MD005"], "ignore": ["MD004"]}],
            }
        )

        resolved = resolve_file_config(Path("docs/a.md"), config, flags)

        assert resolved.enabled_rules == expected

    @pytest.mark.parametrize("cwd", [".", "docs", "elsewhere"])
    @pytest.mark.parametrize("absolute", [True, False])
    def test_files_are_relative_to_the_config_file(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cwd: str, absolute: bool
    ) -> None:
        for name in ("docs", "elsewhere"):
            (tmp_path / name).mkdir()
        config_file = tmp_path / ".mdlint.toml"
        config_file.write_text(
            '[[overrides]]\nfiles = ["docs/*.md"]\n[overrides.rules.MDL002]\nroot = "docs"\n'
        )
        monkeypatch.chdir(tmp_path / cwd)
        config = load_config(str(config_file))

        def rule_config(name: str) -> RuleConfig:
            path = tmp_path / name
            path = path if absolute else Path(os.path.relpath(path))
            return config.for_file(path).rules["MDL002"]

        assert rule_config("docs/a.md") == MDL002Config(root="docs")
        assert rule_config("docs/a.md").config_dir == tmp_path.resolve()
        assert rule_config("elsewhere/a.md") == MDL002Config()

    def test_symlinked_config_file(self, tmp_path: Path) -> None:
        """A shared config applies to the project that links to it, not to its own directory."""
        for name in ("project", "shared"):
            (tmp_path / name).mkdir()
        shared = tmp_path / "shared" / "mdlint.toml"
        shared.write_text('[[overrides]]\nfiles = ["docs/*.md"]\nignore = ["MD024"]\n')
        link = tmp_path / "project" / ".mdlint.toml"
        link.symlink_to(shared)

        config = load_config(str(link))

        path = tmp_path / "project" / "docs" / "a.md"
        assert "MD024" not in config.for_file(path).enabled_rules
        assert config.rules["MDL002"].config_dir == (tmp_path / "project").resolve()

    def test_symlinked_file_matches_by_its_own_name(self, tmp_path: Path) -> None:
        (tmp_path / "docs").mkdir()
        (tmp_path / "README.md").touch()
        (tmp_path / "docs" / "index.md").symlink_to(tmp_path / "README.md")
        config_file = tmp_path / ".mdlint.toml"
        config_file.write_text('[[overrides]]\nfiles = ["docs/*.md"]\nignore = ["MD024"]\n')

        config = load_config(str(config_file))

        assert "MD024" not in config.for_file(tmp_path / "docs" / "index.md").enabled_rules
        assert "MD024" in config.for_file(tmp_path / "README.md").enabled_rules

    def test_path_through_a_symlinked_directory(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A path matches as it is written if it leads to the config file's directory."""
        project = tmp_path / "project"
        (project / "website" / "docs").mkdir(parents=True)
        (project / "docs").symlink_to(project / "website" / "docs", target_is_directory=True)
        (tmp_path / "link").symlink_to(project, target_is_directory=True)
        config_file = project / ".mdlint.toml"
        config_file.write_text('exclude = ["docs/*.tmp.md", "notes/*.md"]\n')
        monkeypatch.chdir(project)

        config = load_config(str(config_file))

        assert config.excludes(Path("docs/a.tmp.md"))
        assert not config.excludes(Path("docs/a.md"))
        # Here only the real path leads there
        assert config.excludes(tmp_path / "link" / "notes" / "a.md")
        # This is website/notes/a.md, except on Windows, which drops "docs/.." first
        assert config.excludes(Path("docs/../notes/a.md")) is (os.name == "nt")

    def test_file_on_another_drive(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Windows has no relative path between drives, but patterns for names still match."""

        def relpath(path: Path, start: Path) -> str:
            raise ValueError("path is on mount 'D:', start on mount 'C:'")

        monkeypatch.setattr(os.path, "relpath", relpath)
        config = build_configuration({"overrides": [{"files": ["*.tmp.md"], "ignore": ["MD024"]}]})

        assert "MD024" not in config.for_file(Path("a.tmp.md")).enabled_rules
        assert "MD024" in config.for_file(Path("a.md")).enabled_rules

    @pytest.mark.parametrize(
        "value",
        [
            'overrides=[{files=["docs/*"], ignore=["MD024"]}]',
            '[[overrides]]\nfiles = ["docs/*"]\nignore = ["MD024"]',
        ],
    )
    def test_inline_config(self, value: str) -> None:
        """Without a config file, files are relative to the current directory."""
        config = load_config(value)

        assert "MD024" not in config.for_file(Path("docs/a.md")).enabled_rules
        assert "MD024" in config.for_file(Path("a.md")).enabled_rules

    def test_pyproject(self, tmp_path: Path) -> None:
        config_file = tmp_path / "pyproject.toml"
        config_file.write_text(
            '[[tool.mdlint.overrides]]\nfiles = ["CHANGELOG.md"]\nignore = ["MD024"]\n'
        )

        config = load_config(str(config_file))

        assert "MD024" not in config.for_file(tmp_path / "CHANGELOG.md").enabled_rules
        assert "MD024" in config.enabled_rules

    @pytest.mark.parametrize(
        ("overrides", "message"),
        [
            ({"files": ["a"]}, "overrides: Expected a list of tables, each written as"),
            (["docs"], 'overrides[0]: Expected a table, got "docs"'),
            ([{}], "overrides[0].files: Expected at least one path or glob pattern"),
            ([{"files": []}], "overrides[0].files: Expected at least one path or glob pattern"),
            ([{"files": "docs"}], "overrides[0].files: Expected a list of strings"),
            ([{"files": ["a"], "exclude": []}], "overrides[0].exclude: Unknown option"),
            ([{"files": ["a"], "ignore": ["x"]}], "overrides[0].ignore: Unknown rule(s): x"),
            (
                [{"files": ["a"], "replace_selection": "yes"}],
                "overrides[0].replace_selection: Expected a boolean",
            ),
            (
                [{"files": ["a"]}, {"files": ["a"], "rules": {"MD13": {}}}],
                "overrides[1].rules.MD13: Unknown rule",
            ),
            (
                [{"files": ["a"], "rules": {"MD013": {"line-length": 1}}}],
                "overrides[0].rules.MD013.line-length: Unknown option",
            ),
            (
                [{"files": ["a"], "rules": {"MD013": {"line_length": "1"}}}],
                "overrides[0].rules.MD013.line_length: Expected an integer",
            ),
        ],
    )
    def test_invalid(self, overrides: object, message: str) -> None:
        with pytest.raises(ConfigError, match=f"^{re.escape(message)}"):
            build_configuration({"overrides": overrides})
