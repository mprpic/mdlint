# mdlint

[![PyPI version](https://img.shields.io/pypi/v/mdlint)](https://pypi.org/project/mdlint/)
[![PyPI - Python Version](https://img.shields.io/pypi/pyversions/mdlint)](https://pypi.org/project/mdlint/)
[![CI](https://github.com/mprpic/mdlint/actions/workflows/ci.yml/badge.svg)](https://github.com/mprpic/mdlint/actions/workflows/ci.yml)
[![License](https://img.shields.io/github/license/mprpic/mdlint)](https://github.com/mprpic/mdlint/blob/main/LICENSE)
[![PyPI - Downloads](https://img.shields.io/pypi/dm/mdlint)](https://pypi.org/project/mdlint/)
[![Docs](https://img.shields.io/badge/docs-mdlint.dev-blue)](https://mdlint.dev/)

A Python Markdown linter that checks files for style and formatting violations.

- **50+ built-in rules** covering headings, lists, whitespace, links, code blocks, and more
- **Configurable** via `.mdlint.toml` or `pyproject.toml` with per-rule settings
- **Multiple output formats** including human-readable terminal output, JSON and JUnit XML
- **Gitignore-aware** file discovery that respects `.gitignore` patterns
- **Auto-fix support** via `--fix` to automatically correct fixable violations
- **stdin support** for integration with editors and CI pipelines
- **Built-in rule documentation** accessible from the CLI
- **[Online playground](https://mdlint.dev/playground/)** to try mdlint directly in the browser — no installation needed
- **Parallel processing** of files automatically when checking large projects
- **Familiar** rule IDs, names, and options from `markdownlint`, with a few
  [differences](https://mdlint.dev/rules/#differences-from-markdownlint)

## Installation

```bash
uv tool install mdlint
# OR
pip install --user mdlint
# OR run directly
uvx mdlint -h
```

Requires Python 3.11 or later.

## Usage

### Lint files or directories

```bash
# Lint current directory
mdlint check

# Lint specific files
mdlint check README.md docs/guide.md

# Lint a directory recursively
mdlint check docs/

# Lint from stdin
cat README.md | mdlint check -
```

### Output formats

```bash
# Human-readable output (default)
mdlint check docs/

# JSON output
mdlint check --format json docs/

# JUnit XML for CI test reports
mdlint check --format junit docs/ > mdlint.xml
```

### Auto-fix violations

```bash
# Fix violations in-place
mdlint check --fix docs/

# Fix stdin and output result to stdout
cat README.md | mdlint check --fix -

# Preview fixes as a diff without writing files
mdlint check --diff docs/
```

Not all rules support auto-fixing. When `--fix` is used, fixable violations are corrected automatically and any
remaining unfixable violations are still reported. The rules index in the documentation indicates which rules are
fixable.

### View rule documentation

```bash
# List all rules
mdlint rule

# View specific rule details
mdlint rule MD001

# Include valid/invalid examples
mdlint rule MD003 --show-examples
```

## Configuration

### Configuration file

Create `.mdlint.toml` in your project root:

```toml
# Select specific rules to run (default: all rules)
select = ["MD001", "MD003", "MD041"]

# Ignore specific rules (subtracted from select)
ignore = ["MD041"]

# Rule-specific configuration
[rules.MD041]
level = 2  # Expect first heading to be h2

[rules.MD003]
style = "atx"  # atx | atx_closed | setext | setext_with_atx | consistent

[rules.MD013]
line_length = 120
code_blocks = false
```

Or add to `pyproject.toml`:

```toml
[tool.mdlint]
ignore = ["MD041"]

[tool.mdlint.rules.MD003]
style = "atx"
```

Settings can differ between paths:

```toml
[[overrides]]
files = ["CHANGELOG.md"]
ignore = ["MD024"]
```

See [Configuration](https://mdlint.dev/configuration/#settings-for-some-files-only) for details.

mdlint uses a single configuration file: the one passed with `--config`, or else the first one found by searching from
the current directory upward (`.mdlint.toml` before `pyproject.toml` in each directory). Settings from other files are
not merged in.

Rules can be named by ID or by name in any case, for example `MD013`, `md013`, or `line-length`; this applies to
`select`, `ignore`, `[rules.<rule>]` sections, and the command-line options. Unknown rules, unknown options, and values
of the wrong type are reported as errors (exit code 2).

### Rule selection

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
ignore = ["MD004"]  # Alternatively, omit from select list
```

### Command-line options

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

# Disable .gitignore and .ignore patterns
mdlint check --no-ignore

# Check a file excluded by the configuration
mdlint check --no-exclude docs/drafts/intro.md

# Verbose output (show files being processed)
mdlint check --verbose
```

## Exit codes

| Code | Meaning                                                                                                      |
|------|--------------------------------------------------------------------------------------------------------------|
| 0    | No violations and no errors                                                                                  |
| 1    | Violations found, even if some paths could not be read; with `--diff`, also when any file would change       |
| 2    | Invalid configuration, unknown rule or missing path; or paths could not be read and no violations were found |

## License

MIT
