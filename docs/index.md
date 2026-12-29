---
hide:
  - toc
---

# mdlint

[![PyPI version](https://img.shields.io/pypi/v/mdlint)](https://pypi.org/project/mdlint/)
[![PyPI - Python Version](https://img.shields.io/pypi/pyversions/mdlint)](https://pypi.org/project/mdlint/)
[![CI](https://github.com/mprpic/mdlint/actions/workflows/ci.yml/badge.svg)](https://github.com/mprpic/mdlint/actions/workflows/ci.yml)
[![License](https://img.shields.io/github/license/mprpic/mdlint)](https://github.com/mprpic/mdlint/blob/main/LICENSE)
[![PyPI - Downloads](https://img.shields.io/pypi/dm/mdlint)](https://pypi.org/project/mdlint/)

mdlint is a Python Markdown linter that checks files for style and formatting violations. It helps maintain consistent
Markdown in your code base or documentation project.

## Features

- **50+ built-in rules** covering headings, lists, whitespace, links, code blocks, etc.
- **Configurable** via `.mdlint.toml` or `pyproject.toml` with per-rule customization
- **Multiple output formats** including human-readable terminal output, JSON and JUnit XML
- **Gitignore-aware** file discovery that respects `.gitignore`/`.ignore` patterns
- **Auto-fix support** via `--fix` to automatically correct fixable violations
- **stdin support** for integration with editors and or use in CI pipelines
- **Built-in rule documentation** accessible from the CLI, with valid/invalid examples
- **[Online playground](playground.md)** to try mdlint directly in the browser — no installation needed
- **Parallel processing** of files automatically when checking large projects
- **Familiar** rule IDs, names, and options from `markdownlint`, with a few
  [differences](rules/index.md#differences-from-markdownlint)

## Quick start

Install mdlint:

```bash
uv tool install mdlint
```

Lint a file:

```bash
mdlint check README.md
```

Lint all Markdown files in a directory:

```bash
mdlint check docs/
```

View available rules:

```bash
mdlint rule
```
