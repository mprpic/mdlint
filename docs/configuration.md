---
hide:
  - toc
---

# Configuration

mdlint can be configured via a configuration file or command-line options.

## Configuration file

Create a `.mdlint.toml` file in your project root:

```toml
# Select specific rules to run (default: all rules)
select = ["MD001", "MD003", "MD041"]

# Ignore specific rules (subtracted from select)
ignore = ["MD041"]

# Rule-specific configuration
[rules.MD041]
level = 2  # Expect first heading to be h2

[rules.MD046]
style = "consistent"  # consistent | fenced | indented

[rules.MD013]
line_length = 120
code_blocks = false
```

Or add configuration to `pyproject.toml` under `[tool.mdlint]`:

```toml
[tool.mdlint]
ignore = ["MD041"]

[tool.mdlint.rules.MD003]
style = "atx"
```

Configuration files are discovered in parent directories if not discovered in the directory that the tool is being
run from.

## Excluding files

`exclude` lists files and directories that are not linted:

```toml
exclude = ["docs/drafts", "docs/old/*.md", "*.tmp.md"]
```

Its entries are paths and glob patterns, relative to the directory of the configuration file (or to the current
directory for inline configuration). They match the same files wherever mdlint is run from:

- The path of an existing directory matches every file below it, and the path of an existing file matches that file.
- Any other entry is a glob pattern, which has to match the whole path of a file or one part of it: `docs/*-draft.md`,
  `*.tmp.md` or `generated`. A `*` also matches `/`, so `docs/old/*.md` includes files in subdirectories of `docs/old`.

The `--exclude` option replaces this list, and `--extend-exclude` adds to it. Both take the same kinds of entries, but
relative to the current directory. Their glob patterns are matched against paths as they are given on the command line:
`--exclude "docs/*.md"` has an effect on `mdlint check .`, but not on `mdlint check /path/to/project`.

Use `--no-exclude` to skip the configured list for one run. Patterns from `--exclude` and `--extend-exclude` still apply.
For example, `mdlint check --no-exclude --extend-exclude vendor/` keeps `vendor/` out of the scan. To also disable
`.gitignore` and `.ignore` matching, add `--no-ignore`.

## Settings for some files only

Each `[[overrides]]` table changes the settings of the files that match its `files` list:

```toml
ignore = ["MD034"]

[rules.MD013]
line_length = 120

[[overrides]]
files = ["docs/adr"]
rules.MD043.headings = ["?", "## Context", "## Decision", "## Consequences"]
rules.MD013 = { line_length = 100, tables = false }

[[overrides]]
files = ["CHANGELOG.md"]
ignore = ["MD024"]
```

In `pyproject.toml`, write `[[tool.mdlint.overrides]]`.

`files` lists paths and glob patterns, which work as in the [`exclude` list](#excluding-files).

An override can hold these settings:

- `rules.<rule>` sets options of a rule. Options it does not name keep the value they have at the top level. A rule with
  many options can have its own `[overrides.rules.<rule>]` section below the override instead.
- `ignore` turns more rules off.
- `select` turns more rules on, including rules that the top-level `ignore` list turns off. It does not turn other rules
  off: if there is no top-level `select` list, all of them keep running.
- `replace_selection = true` makes `select` and `ignore` replace the lists that apply so far instead of adding to them.
  Without a `select` list, this turns on all rules that `ignore` does not name.

For example, this checks only the links in generated pages:

```toml
[[overrides]]
files = ["docs/reference"]
select = ["MDL002"]
replace_selection = true
```

If several overrides match a file, they apply in order, so later ones win. Input from stdin has no path, so only the
top-level settings apply to it.

## Precedence

mdlint reads a single configuration file, and settings from different files are never merged:

1. The file (or inline TOML) given with `--config`
2. Otherwise, the first file found by searching from the current directory upward; in each directory, `.mdlint.toml` is
   checked before `pyproject.toml` (which is only used if it has a `[tool.mdlint]` section)
3. Options not set in that file keep their defaults

A `pyproject.toml` that is not valid TOML is an error if it has a `[tool.mdlint]` section or one below it, such as
`[[tool.mdlint.overrides]]`, even if the mistake is in the section of another tool. The search skips any other
`pyproject.toml` that is not valid, and one that cannot be read.

The `--select`, `--ignore` and `--exclude` options, their `--extend-*` variants and `--no-exclude` are applied on top of
that file, including its overrides.

## Rule names

Rules can be referenced by ID or by name, in any case: `MD013`, `md013` and `line-length` are equivalent. This works in
`select` and `ignore`, in `[rules.<rule>]` section names, and in the command-line options.

## Validation

The configuration is checked before any file is linted. mdlint exits with code 2 and a one-line message naming the
config source, rule and option when it finds:

- invalid TOML, or a `--config` path that does not exist
- a `--config` path combined with another `--config` value
- a top-level key other than `select`, `ignore`, `exclude`, `rules` and `overrides`, such as a misspelled `selct`
- an override without a `files` list, or with an empty one
- an unknown rule or option (option names use underscores: `line_length`, not `line-length`)
- a rule configured twice, such as in both `[rules.MD013]` and `[rules.line-length]`
- a value of the wrong type, such as a string where a list is expected (`allowed_elements = ["br", "img"]`, not
  `allowed_elements = "br, img"`)
- a value that is not one of the option's allowed choices (each rule's page lists them)
- an invalid regular expression in an option that takes one
- a rule that checks nothing until an option is set, such as a limit of [MDL006](rules/mdl006.md) or the `index` of
  [MDL007](rules/mdl007.md), turned on in a rule section or in `select` without any such option

## Rule selection

The `select` and `ignore` options work together:

- `select` establishes the baseline set of rules (defaults to all rules if omitted)
- `ignore` subtracts from the select set

Examples:

```toml
# Run all rules except MD041
ignore = ["MD041"]
```

```toml
# Run only MD001 and MD003
select = ["MD001", "MD003"]
```

```toml
# Run MD001, MD003-MD005, but skip MD004
select = ["MD001", "MD003", "MD004", "MD005"]
ignore = ["MD004"]
```

## Command-line options

Configuration can also be provided via command-line options. These take precedence over configuration files.

```bash
# Use a specific config file
mdlint check --config path/to/config.toml

# Inline configuration
mdlint check --config "MD003.style='atx'"

# Several inline options (merged; a later value wins for the same option)
mdlint check --config "MD003.style='atx'" --config "MD013.line_length=100"

# Select specific rules (replaces config select list)
mdlint check --select MD001 --select MD003

# Ignore specific rules (replaces config ignore list)
mdlint check --ignore MD041

# Add to existing select/ignore lists
mdlint check --extend-select MD004 --extend-ignore MD005

# Exclude more files, relative to the current directory
mdlint check --extend-exclude docs/drafts
```

A `--config` value that is not an existing file is treated as inline TOML when it contains `=`, and is reported as a
missing file otherwise. One inline value can hold several options on separate lines. Inline values can be repeated, but
a config file cannot be combined with any other `--config` value.
