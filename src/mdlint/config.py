import copy
import dataclasses
import fnmatch
import json
import os
import re
import tomllib
import types
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Union, get_args, get_origin, get_type_hints

from mdlint.rules import RULE_REGISTRY, resolve_rule_id
from mdlint.rules.base import RuleConfig

_TYPE_NAMES: dict[Any, str] = {bool: "boolean", int: "integer", str: "string"}

# Every key a config file may hold at its top level (under [tool.mdlint] in pyproject.toml)
_TOP_LEVEL_KEYS = ("exclude", "ignore", "overrides", "rules", "select")

# Every key a table in the `overrides` list may hold
_OVERRIDE_KEYS = ("files", "ignore", "replace_selection", "rules", "select")


class ConfigError(Exception):
    """Invalid configuration.

    Raised instead of letting bad values reach rule code, where they would either crash
    with a traceback or silently change what a rule checks.
    """


def _toml_value(value: Any) -> str:
    """Render a parsed value close to how it was written in TOML, for error messages."""
    return json.dumps(value, ensure_ascii=False, default=str)


def _table_class(hint: Any) -> type | None:
    """The dataclass that describes each table of an option that holds several, or None.

    Such an option is a list of tables, or a table of tables that the user names.
    """
    if get_origin(hint) in (list, dict) and dataclasses.is_dataclass(item := get_args(hint)[-1]):
        return item
    return None


def _describe(hint: Any) -> str:
    """Describe a type hint in the words used for config error messages."""
    if hint == list[str | list[str]]:
        return "a list of strings or lists of strings"
    origin = get_origin(hint)
    args = get_args(hint)
    if origin is Literal:
        return "one of " + ", ".join(_toml_value(arg) for arg in args)
    if origin in (Union, types.UnionType):
        return " or ".join(_describe(arg) for arg in args if arg is not type(None))
    if origin in (list, dict):
        container = "list" if origin is list else "table"
        item = "table" if _table_class(hint) else _TYPE_NAMES.get(args[-1], args[-1].__name__)
        return f"a {container} of {item}s"
    name = _TYPE_NAMES.get(hint, getattr(hint, "__name__", str(hint)))
    return f"an {name}" if name[0] in "aeiou" else f"a {name}"


def _matches(value: Any, hint: Any) -> bool:
    """Check a parsed TOML value against a config field's type hint."""
    origin = get_origin(hint)
    args = get_args(hint)
    if origin is Literal:
        return any(type(value) is type(arg) and value == arg for arg in args)
    if origin in (Union, types.UnionType):
        return any(_matches(value, arg) for arg in args)
    if origin is list:
        return isinstance(value, list) and all(_matches(item, args[0]) for item in value)
    if origin is dict:
        return isinstance(value, dict) and all(_matches(item, args[1]) for item in value.values())
    if hint is int:
        # TOML booleans are Python bools, which are also ints
        return isinstance(value, int) and not isinstance(value, bool)
    expected = origin or hint
    if isinstance(expected, type):
        return isinstance(value, expected)
    return True


def _type_error(key: str, value: Any, hint: Any) -> ConfigError:
    """Build the error for a value of the wrong type.

    A comma-separated string for a list option is a likely mistake, so the message shows
    the list it was probably meant to be.
    """
    message = f"{key}: Expected {_describe(hint)}, got {_toml_value(value)}"
    accepts_list = any(
        get_origin(arg) is list and not _table_class(arg) for arg in (hint, *get_args(hint))
    )
    if accepts_list and isinstance(value, str):
        items = [item.strip() for item in value.split(",") if item.strip()]
        message += f"; write it as {key.rsplit('.', 1)[-1]} = {_toml_value(items)}"
    return ConfigError(message)


def _build_table(config_class: type[Any], key: str, options: Any) -> Any:
    """Validate a table of options, such as `[rules.<key>]`, against its dataclass."""
    if not isinstance(options, dict):
        raise ConfigError(f"{key}: Expected a table of options, got {_toml_value(options)}")
    hints = get_type_hints(config_class)
    fields = {f.name: f for f in dataclasses.fields(config_class)}
    field_names = fields.keys()
    values: dict[str, Any] = {}
    for name, value in options.items():
        if name not in field_names:
            message = f"{key}.{name}: Unknown option"
            if name.replace("-", "_") in field_names:
                message += f" (did you mean {name.replace('-', '_')}?)"
            raise ConfigError(message)
        table_class = _table_class(hints[name])
        container = get_origin(hints[name])
        if table_class and container is list and isinstance(value, list):
            values[name] = [
                _build_table(table_class, f"{key}.{name}[{i}]", item)
                for i, item in enumerate(value)
            ]
            continue
        if table_class and container is dict and isinstance(value, dict):
            values[name] = {
                item_name: _build_table(table_class, f"{key}.{name}.{item_name}", item)
                for item_name, item in value.items()
            }
            continue
        if not _matches(value, hints[name]):
            raise _type_error(f"{key}.{name}", value, hints[name])
        if fields[name].metadata.get("regex"):
            try:
                re.compile(value)
            except re.error as e:
                raise ConfigError(f"{key}.{name}: Invalid regular expression: {e}") from None
        values[name] = value
    for name, f in fields.items():
        required = f.default is dataclasses.MISSING and f.default_factory is dataclasses.MISSING
        if required and name not in values:
            raise ConfigError(f"{key}: Missing option {name}")
    return config_class(**values)


def resolve_rule_names(names: Iterable[str]) -> list[str]:
    """Map rule names written by a user to rule IDs.

    Raises:
        ConfigError: If any name matches no rule; every unknown name is listed so the user
            can fix them all at once.
    """
    resolved: list[str] = []
    unknown: list[str] = []
    for name in names:
        rule_id = resolve_rule_id(name)
        if rule_id is None:
            unknown.append(name)
        else:
            resolved.append(rule_id)
    if unknown:
        raise ConfigError(f"Unknown rule(s): {', '.join(unknown)}")
    return resolved


def _relative_path(path: Path, base: Path) -> Path:
    """Keep the file's own name for globs, even when it is a symlink."""
    path = path.parent.resolve() / path.name
    try:
        return Path(os.path.relpath(path, base))
    except ValueError:
        return path  # On another Windows drive, so there is no relative path


@dataclass(frozen=True)
class Exclusions:
    """Keep configuration and command-line patterns relative to their own directories."""

    config_dir: Path
    config_patterns: list[str]
    cli_patterns: tuple[str, ...]


def matches_patterns(path: Path, patterns: Iterable[str] | Exclusions, base: Path = Path()) -> bool:
    """Whether a file matches any pattern of a list such as `exclude` or an override's `files`.

    A pattern that names an existing directory matches every file below it, and one that names an
    existing file matches that file. Any other pattern is a glob, matched against the path as
    given and against each of its parts.

    Args:
        path: File path. If relative, it starts at `base`.
        patterns: Paths and glob patterns, or exclusions from the config file and CLI.
        base: Directory that patterns naming a file or directory are relative to.
    """
    if isinstance(patterns, Exclusions):
        path = base / path
        if patterns.cli_patterns:
            # The duplicate check also visits files from the config directory.
            if matches_patterns(_relative_path(path, Path.cwd()), patterns.cli_patterns):
                return True
        if not patterns.config_patterns:
            return False
        base = patterns.config_dir
        path = _relative_path(path, base)
        patterns = patterns.config_patterns

    resolved = (base / path).resolve()
    for pattern in patterns:
        named = base / pattern
        if named.is_dir():
            if resolved.is_relative_to(named.resolve()):
                return True
        elif named.is_file():
            if resolved == named.resolve():
                return True
        elif Path(pattern).is_absolute():
            if fnmatch.fnmatch(str(base / path), pattern):
                return True
        elif any(fnmatch.fnmatch(part, pattern) for part in (str(path), *path.parts)):
            return True
    return False


@dataclass
class Override:
    """Settings for the files that match a list of patterns.

    Attributes:
        files: Patterns of the files it applies to, relative to the config file's directory.
        select: Rules to enable, also if they were ignored before this override.
        ignore: Rules to disable.
        replace_selection: Whether `select` and `ignore` replace the lists that apply so far
            instead of adding to them.
        rules: Rule ID -> the options that are set, by name. Other options keep their value.
    """

    files: list[str]
    select: list[str] = field(default_factory=list)
    ignore: list[str] = field(default_factory=list)
    replace_selection: bool = False
    rules: dict[str, dict[str, Any]] = field(default_factory=dict)


@dataclass
class Configuration:
    """Represents the merged configuration from all sources.

    Attributes:
        rules: Rule ID -> config mapping.
        select: Rules to enable (baseline). Empty means all rules.
        ignore: Rules to disable (subtracted from select).
        overrides: Settings for some files only, which for_file() applies.
        source: Path to config file used, or None for defaults.
    """

    rules: dict[str, RuleConfig] = field(default_factory=dict)
    select: list[str] = field(default_factory=list)
    ignore: list[str] = field(default_factory=list)
    exclude: list[str] = field(default_factory=list)
    overrides: list[Override] = field(default_factory=list)
    source: str | None = None

    @property
    def config_dir(self) -> Path | None:
        """Directory of the config file in use, or None without one.

        For a symlink, this is where the link is, since a shared config describes the project
        that links to it.
        """
        if self.source and self.source != "<inline>":
            return Path(self.source).parent.resolve()
        return None

    @property
    def enabled_rules(self) -> set[str]:
        """Compute the set of enabled rule IDs.

        select establishes the baseline (all rules if empty),
        then ignore subtracts from it.
        """
        # Baseline: select list or all registered rules
        if self.select:
            baseline = set(self.select)
        else:
            baseline = set(RULE_REGISTRY.keys())

        # Subtract ignored rules
        return baseline - set(self.ignore)

    def for_file(self, path: Path) -> "Configuration":
        """The configuration for one file, with the overrides that match it applied in order."""
        base = self.config_dir or Path.cwd().resolve()
        path = _relative_path(path, base)
        config = self
        for override in self.overrides:
            if matches_patterns(path, override.files, base):
                config = config._with_override(override)
        return config

    def _with_override(self, override: Override) -> "Configuration":
        rules = dict(self.rules)
        for rule_id, options in override.rules.items():
            # A copy keeps config_dir, which is not a dataclass field
            rules[rule_id] = copy.copy(rules[rule_id])
            for name, value in options.items():
                setattr(rules[rule_id], name, value)

        select, ignore = override.select, override.ignore
        if not override.replace_selection:
            # An empty list selects all rules, so there is nothing to add to it
            select = self.select and self.select + select
            ignore = [r for r in self.ignore if r not in override.select] + ignore
        return dataclasses.replace(self, rules=rules, select=select, ignore=ignore)


def _read_toml(path: Path) -> dict:
    """Read a TOML file, without the byte order mark that some Windows editors put at its start."""
    return tomllib.loads(path.read_bytes().decode("utf-8").removeprefix("\ufeff"))


def find_config_file(start_dir: Path | None = None) -> Path | None:
    """Search upward for configuration file.

    Searches for .mdlint.toml first, then pyproject.toml.

    Args:
        start_dir: Directory to start searching from. Defaults to cwd.

    Returns:
        Path to config file, or None if not found.
    """
    current = (start_dir or Path.cwd()).resolve()
    while current != current.parent:
        # Check for .mdlint.toml first. Before Python 3.14, Path.is_file() raises an error if a
        # directory on the way to the file is not accessible.
        mdlint_config = current / ".mdlint.toml"
        if os.path.isfile(mdlint_config):
            return mdlint_config

        # Check for pyproject.toml with [tool.mdlint] section
        pyproject = current / "pyproject.toml"
        if os.path.isfile(pyproject):
            try:
                data = _read_toml(pyproject)
                if "tool" in data and "mdlint" in data["tool"]:
                    return pyproject
            except (tomllib.TOMLDecodeError, UnicodeDecodeError, OSError):
                pass

        current = current.parent

    return None


def parse_toml_file(path: Path) -> dict:
    """Parse TOML file and extract mdlint configuration.

    Args:
        path: Path to TOML file.

    Returns:
        Configuration dictionary.
    """
    data = _read_toml(path)

    # Handle pyproject.toml format
    if path.name == "pyproject.toml":
        return data.get("tool", {}).get("mdlint", {})

    return data


def parse_inline_config(config_str: str) -> dict:
    """Parse inline TOML configuration string.

    Rule options may leave out the `rules` table, to keep them short on the command line.

    Args:
        config_str: Inline TOML string (e.g., "MD003.style='atx'").

    Returns:
        Configuration dictionary, in the shape of a .mdlint.toml file.

    Raises:
        ConfigError: If a rule is configured both inside and outside the `rules` table.
    """
    config_data = tomllib.loads(config_str.strip())
    # Other unknown keys stay where they are, so that they are reported as top-level options
    sections = {
        key: config_data.pop(key)
        for key, value in list(config_data.items())
        if key not in _TOP_LEVEL_KEYS and (isinstance(value, dict) or resolve_rule_id(key))
    }
    rules = config_data.setdefault("rules", {})
    if isinstance(rules, dict):
        for key, options in sections.items():
            if key in rules:
                raise ConfigError(f"rules.{key}: Duplicates {key}")
            rules[key] = options
    return config_data


def _build_rule_sections(config_data: dict) -> dict[str, tuple[RuleConfig, list[str]]]:
    """Validate the `[rules.<rule>]` sections of parsed config data.

    Returns:
        Mapping of rule ID, for each rule that has a section, to its config and the names of
        the options set in the section.

    Raises:
        ConfigError: If a rule section names no rule, configures a rule twice, holds an
            unknown option or an invalid value, or lacks a required option.
    """
    rules_data = config_data.get("rules", {})
    if not isinstance(rules_data, dict):
        raise ConfigError(f"rules: Expected a table, got {_toml_value(rules_data)}")

    sections: dict[str, tuple[RuleConfig, list[str]]] = {}
    # Sections may use a rule name or any case, so track the key each rule ID came from
    configured_keys: dict[str, str] = {}
    for key, options in rules_data.items():
        rule_id = resolve_rule_id(key)
        if rule_id is None:
            raise ConfigError(f"rules.{key}: Unknown rule")
        if rule_id in configured_keys:
            raise ConfigError(f"rules.{key}: Duplicates rules.{configured_keys[rule_id]}")
        configured_keys[rule_id] = key
        config_class = RULE_REGISTRY[rule_id].config_class
        sections[rule_id] = (_build_table(config_class, f"rules.{key}", options), list(options))
    return sections


def build_rule_configs(config_data: dict) -> dict[str, RuleConfig]:
    """Build rule configurations from parsed config data.

    Args:
        config_data: Parsed configuration dictionary.

    Returns:
        Mapping of rule ID to RuleConfig, with the defaults for rules that are not configured.

    Raises:
        ConfigError: If a rule section is invalid; see _build_rule_sections().
    """
    rule_configs = {
        rule_id: rule_class.config_class() for rule_id, rule_class in RULE_REGISTRY.items()
    }
    sections = _build_rule_sections(config_data)
    return rule_configs | {rule_id: config for rule_id, (config, _) in sections.items()}


def _string_list(config_data: dict, key: str) -> list[str]:
    """Validate a top-level list option such as `exclude`."""
    value = config_data.get(key, [])
    if not _matches(value, list[str]):
        raise _type_error(key, value, list[str])
    return value


def _rule_list(config_data: dict, key: str) -> list[str]:
    """Validate `select`/`ignore` the same way as the CLI flags, mapping names to rule IDs."""
    names = _string_list(config_data, key)
    try:
        return resolve_rule_names(names)
    except ConfigError as e:
        raise ConfigError(f"{key}: {e}") from None


def _check_keys(config_data: dict, valid_keys: Iterable[str]) -> None:
    for key in config_data:
        if key not in valid_keys:
            raise ConfigError(f"{key}: Unknown option (valid options: {', '.join(valid_keys)})")


def _build_override(data: dict) -> Override:
    """Validate one table of the `overrides` list. Errors name keys relative to the table."""
    _check_keys(data, _OVERRIDE_KEYS)
    files = _string_list(data, "files")
    if not files:
        raise ConfigError("files: Expected at least one path or glob pattern")
    replace_selection = data.get("replace_selection", False)
    if not _matches(replace_selection, bool):
        raise _type_error("replace_selection", replace_selection, bool)
    return Override(
        files=files,
        select=_rule_list(data, "select"),
        ignore=_rule_list(data, "ignore"),
        replace_selection=replace_selection,
        rules={
            rule_id: {name: getattr(config, name) for name in names}
            for rule_id, (config, names) in _build_rule_sections(data).items()
        },
    )


def _build_overrides(config_data: dict) -> list[Override]:
    """Validate the `overrides` list."""
    tables = config_data.get("overrides", [])
    if not isinstance(tables, list):
        raise ConfigError(
            f"overrides: Expected a list of tables, each written as [[overrides]], "
            f"got {_toml_value(tables)}"
        )
    overrides = []
    for i, data in enumerate(tables):
        if not isinstance(data, dict):
            raise ConfigError(f"overrides[{i}]: Expected a table, got {_toml_value(data)}")
        try:
            overrides.append(_build_override(data))
        except ConfigError as e:
            raise ConfigError(f"overrides[{i}].{e}") from None
    return overrides


def _merge_tables(table: dict, other: dict) -> None:
    """Add the keys of another table to a table, and those of the tables that both hold."""
    for key, value in other.items():
        if isinstance(value, dict) and isinstance(table.get(key), dict):
            _merge_tables(table[key], value)
        else:
            table[key] = value


def _merge_inline_configs(config_strs: Iterable[str]) -> dict:
    """Merge inline TOML values, so that each repeated --config adds to the ones before it.

    A later value replaces an earlier one for the same option. Each value is validated before
    merging, so an invalid one is reported even if a later value replaces it.
    """
    merged: dict = {"rules": {}}
    for config_str in config_strs:
        config_data = parse_inline_config(config_str)
        build_configuration(config_data, partial=True)
        for key, options in config_data.pop("rules", {}).items():
            # The values may refer to the same rule by ID and by name
            _merge_tables(merged["rules"].setdefault(resolve_rule_id(key), {}), options)
        merged.update(config_data)
    return merged


def load_config(config_path: str | tuple[str, ...] | None = None) -> Configuration:
    """Load configuration from file or defaults.

    Args:
        config_path: Explicit config path or inline TOML. Several inline TOML values are
            merged, but a path cannot be combined with other values.

    Returns:
        Merged Configuration object.

    Raises:
        ConfigError: If the config file is missing, cannot be read, is not valid TOML, holds
            invalid settings, or is combined with other values. The message names the config source.
    """
    config_values = (config_path,) if isinstance(config_path, str) else config_path or ()
    # An empty value, such as an unset shell variable, counts as not given
    config_values = tuple(value for value in config_values if value)
    config_data: dict = {}
    source: str | None = None

    for value in config_values:
        # Before Python 3.14, Path.is_file() raises an error if the value is too long for a path
        if os.path.isfile(Path(value)):
            source = str(Path(value))
            if len(config_values) > 1:
                raise ConfigError(
                    f"{source}: A config file cannot be combined with other --config values"
                )
        elif "=" in value:
            # Treat as inline TOML
            source = "<inline>"
        else:
            raise ConfigError(f"Config file not found: {value}")

    if not config_values:
        # Search for config file
        found_path = find_config_file()
        if found_path:
            source = str(found_path)

    try:
        if source == "<inline>":
            config_data = _merge_inline_configs(config_values)
        elif source:
            config_data = parse_toml_file(Path(source))

        return build_configuration(config_data, source)
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as e:
        raise ConfigError(f"{source}: Invalid TOML: {e}") from None
    except OSError as e:
        raise ConfigError(f"{source}: Cannot read file: {e.strerror}") from None
    except ConfigError as e:
        raise ConfigError(f"{source}: {e}") from None


def check_limits(config: Configuration, rule_ids: Iterable[str]) -> None:
    """Reject rules that are turned on by name but lack a limit they need to check anything.

    Without this, a rule that someone turned on would silently pass every file. All rules run by
    default, so rules that no setting names are not a mistake. One limit anywhere is enough,
    because an override may add it to options that are set elsewhere.

    Args:
        config: The complete configuration.
        rule_ids: IDs of the rules that settings or command-line flags name.

    Raises:
        ConfigError: If neither the top-level settings nor an override set a limit for a rule.
    """
    enabled = config.enabled_rules.union(*(override.select for override in config.overrides))
    for rule_id in rule_ids:
        if rule_id not in enabled:
            continue
        rule_config = config.rules[rule_id]
        tables = [vars(rule_config), *(o.rules.get(rule_id, {}) for o in config.overrides)]
        names = rule_config.limits
        if names and not any(table.get(name, 0) > 0 for table in tables for name in names):
            raise ConfigError(
                f"{rule_id} ({RULE_REGISTRY[rule_id].name}): Set at least one of its limits: "
                f"{', '.join(names)}"
            )


def build_configuration(
    config_data: dict, source: str | None = None, *, partial: bool = False
) -> Configuration:
    """Validate parsed settings and turn them into a Configuration.

    load_config() uses this for config files and inline TOML, and the docs playground calls
    it with the TOML typed into the page, so both accept and reject the same settings.

    Args:
        config_data: Parsed settings, in the shape of a .mdlint.toml file.
        source: Where the settings came from, recorded on the Configuration.
        partial: Whether other settings will be merged with these, so that a limit that a rule
            needs may still be missing.

    Raises:
        ConfigError: If a key, rule name or option value is invalid, or a rule lacks a limit.
    """
    _check_keys(config_data, _TOP_LEVEL_KEYS)

    config = Configuration(
        rules=build_rule_configs(config_data),
        select=_rule_list(config_data, "select"),
        ignore=_rule_list(config_data, "ignore"),
        exclude=_string_list(config_data, "exclude"),
        overrides=_build_overrides(config_data),
        source=source,
    )
    config_dir = config.config_dir
    for rule_config in config.rules.values():
        rule_config.config_dir = config_dir
    if not partial:
        named = resolve_rule_names(config_data.get("rules", {})) + config.select
        for override in config.overrides:
            named += [*override.rules, *override.select]
        check_limits(config, named)
    return config


def apply_cli_overrides(
    config: Configuration,
    select: tuple[str, ...] | None = None,
    ignore: tuple[str, ...] | None = None,
    extend_select: tuple[str, ...] | None = None,
    extend_ignore: tuple[str, ...] | None = None,
) -> Configuration:
    """Apply CLI rule selection overrides.

    Args:
        config: Base configuration.
        select: Replaces the entire select baseline.
        ignore: Replaces the entire ignore list.
        extend_select: Adds to the existing select list.
        extend_ignore: Adds to the existing ignore list.

    Returns:
        New Configuration.
    """
    return dataclasses.replace(
        config,
        select=[*(select or config.select), *(extend_select or ())],
        ignore=[*(ignore or config.ignore), *(extend_ignore or ())],
    )


def resolve_file_config(
    path: Path, config: Configuration, cli_flags: dict[str, tuple[str, ...]]
) -> Configuration:
    """The configuration for one file: overrides that match it, then command-line flags.

    Args:
        path: File path.
        config: Configuration without the flags applied, since they have the last word.
        cli_flags: Keyword arguments of apply_cli_overrides().
    """
    return apply_cli_overrides(config.for_file(path), **cli_flags)
