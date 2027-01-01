---
hide:
  - toc
---

# Usage

## Linting files

Lint the current directory (recursively finds all Markdown files):

```bash
mdlint check
```

Lint specific files:

```bash
mdlint check README.md docs/guide.md
```

Lint a directory recursively:

```bash
mdlint check docs/
```

Directories are searched for files ending in `.md`, `.markdown`, `.mdown`, `.mkd` or `.mkdn`. Files named on the
command line are linted whatever their extension, unless they match an `exclude` pattern.
To lint a file that the configuration excludes, add `--no-exclude`.

Lint from stdin:

```bash
cat README.md | mdlint check -
```

## Output formats

Human-readable terminal output (default):

```bash
$ mdlint check docs/
docs/usage.md (2)
 6:1  MD041  First heading should be h1, found h2
52:1  MD040  Fenced code block without language specified

✘ Found 2 violations in 1 file (5 files checked)
```

Some violations come with a hint on how to fix them, on a line of its own. For example, with this configuration for
[MDL003](rules/mdl003.md):

```toml
[rules.MDL003]
patterns = [{ pattern = '\bTODO\b', hint = "resolve TODOs before publishing" }]
```

```text
docs/guide.md (1)
8:1  MDL003  Text matches the forbidden pattern '\bTODO\b'
             resolve TODOs before publishing
```

JSON output for programmatic use:

```bash
$ mdlint check --format json docs/
{
  "files": [
    {
      "path": "docs/usage.md",
      "violations": [
        {
          "line": 6,
          "column": 1,
          "rule_id": "MD041",
          "rule_name": "first-line-heading",
          "message": "First heading should be h1, found h2",
          "hint": null,
          "context": "## Usage"
        },
        {
          "line": 56,
          "column": 1,
          "rule_id": "MD040",
          "rule_name": "fenced-code-language",
          "message": "Fenced code block without language specified",
          "hint": null,
          "context": "```"
        }
      ],
      "error": null,
      "refused_fixes": []
    }
  ],
  "summary": {
    "files_checked": 5,
    "files_with_violations": 1,
    "files_with_errors": 0,
    "total_violations": 2,
    "exit_code": 1
  }
}
```

To publish lint results in your CI system's test report, save the JUnit XML output:

```bash
mdlint check --format junit docs/ > mdlint.xml
```

mdlint exits with a non-zero status when it finds violations. Configure your CI job to upload the report even
when the check fails. For example, in GitLab CI, set `when: always` under `artifacts` in the job that runs mdlint.

The `mdlint` suite has one test case per file, named by its path relative to the current directory. Clean files pass.
A file with violations has one failure. The message shows the first violation with its path, line, column and rule ID.
The details list every violation in that file, with any hint on the line below. Files that could not be read appear as
errors.

Show the in-file context of the found error:

```bash
$ mdlint check --show-context docs/
docs/usage.md (2)
 6:1  MD041  First heading should be h1, found h2

    4: ---
    5:
    6: ## Usage
       ^
    7:
    8: ## Linting files

88:1  MD040  Fenced code block without language specified

    86: Show the in-file context of the found error:
    87:
    88: ```
        ^
    89: $ mdlint check --show-context docs/
    90: docs/usage.md (2)


✘ Found 2 violations in 1 file (5 files checked)
```

## Additional options

```bash
# Disable .gitignore and .ignore patterns
mdlint check --no-ignore

# Check a file excluded by the configuration
mdlint check --no-exclude docs/drafts/intro.md

# Show files being processed
mdlint check --verbose

# List files that would be linted without linting them
mdlint check --show-files
```

## Auto-fixing violations

Use `--fix` to automatically correct fixable violations:

```bash
# Fix violations in files in-place
mdlint check --fix docs/

# Fix a single file
mdlint check --fix README.md

# Fix stdin and output the result to stdout
cat README.md | mdlint check --fix -
```

Not all rules support auto-fixing. When `--fix` is used:

- Fixable rules are applied sequentially to each file, in repeated passes because one rule's fix can leave work for
  another; passes continue while they reduce the number of fixable violations, up to 10
- A rule with a violation suppressed by an [inline directive](#inline-suppression) is not applied to that file, so
  the suppressed lines are left untouched and the rule's other violations there are still reported
- Fixes that only change formatting, such as list indentation or heading style, leave out the parts that would change
  how the document renders, such as one list of several; those violations are still reported for you to fix by hand,
  with a note naming the rule whose fix was not applied to them (`refused_fixes` in JSON output)
- Files are modified in-place with the corrected content, keeping their line endings (LF or CRLF) and any byte order
  mark
- No file is modified until all files are processed. Files that link to others are then checked again, because a fix can
  make a link valid or break it
- Any remaining unfixable violations are still reported in the output
- The [rules index](rules/index.md) shows which rules are fixable with a checkmark in the "Fixable" column

When used with stdin (`-`), the fixed content is written to stdout. This is useful for editor integrations that pipe
content through external formatters. Any remaining violations are reported on stderr, so that stdout holds only the
content. If none remain, mdlint prints nothing on stderr, unless you use `--verbose`. If your editor puts stderr into
the text as well, add `2>/dev/null` to the command. You cannot use `--fix -` together with `--format json` or
`--format junit`.

The exit code behavior is unchanged: exit code `1` if any violations remain after fixing, `0` if all violations were
fixed or there were none.

### Previewing fixes

Use `--diff` to see the changes that `--fix` would make. mdlint prints them as a unified diff and does not write any
files:

```bash
# Show the fixes for every file under docs/
mdlint check --diff docs/

# Show the fixes for stdin
cat README.md | mdlint check --diff -
```

`--diff` applies the same fixes as `--fix`. It prints a diff for each file that would change. Then it reports the
violations that would remain, as `--fix` does. Their line numbers refer to the fixed file, so they match the file after
you apply the diff. Each diff keeps the line endings of its file. The `---` and `+++`
headers name the file by its path, so you can apply the output with `patch -p0` or `git apply -p0`.

You cannot use `--diff` together with `--fix`, `--format json` or `--format junit`.

The exit code is `1` if any file would change or any violations would remain. It is `0` if there is nothing to change
or report. A CI job can run `mdlint check --diff` to fail when files are not fixed.

## Viewing rule documentation

List all available rules:

```bash
mdlint rule
```

View details for a specific rule, by ID or name:

```bash
mdlint rule MD001
mdlint rule line-length
```

You do not need the exact ID or name:

- Case and leading zeros do not matter in an ID: `md1`, `MD01` and `MD001` are the same rule.
- A number alone, such as `1`, finds the `MD` rule with that number. If there is also an `MDL` rule with the number, the
  last line of the output points to it. If there is only an `MDL` rule, mdlint shows that one.
- Any other text is searched for in the rule names. If several names contain it, mdlint lists those rules:

```bash
mdlint rule table
```

If nothing matches, mdlint exits with code 2 and suggests similar names, if there are any.

Only `mdlint rule` accepts these short forms. Configuration files, command-line options and inline directives need the
full [ID or name](configuration.md#rule-names).

Include valid/invalid examples:

```bash
mdlint rule MD003 --show-examples
```

## Inline suppression

You can suppress specific rule violations inline using HTML comment directives (ignored inside code blocks). This is
useful when a violation is intentional, and you don't want to disable the rule globally.

A directive must be the only content on its line. Inside a blockquote or list item, it follows the `>` or the
indentation, and it can also share a line with the list marker (`- <!-- mdlint: disable MD013 -->`). It applies to the
lines after it whether or not they are in the same quote or item.

Suppress one or more rules from a specific point until re-enabled:

```markdown
<!-- mdlint: disable MD013 -->

This long line (if it were long enough) will not trigger MD013.

<!-- mdlint: enable MD013 -->
```

```markdown
<!-- mdlint: disable MD001 MD013 -->
...
<!-- mdlint: enable -->
```

Rules can be referenced by ID or by name, in any case, and separated by spaces, commas, or both. For example, `MD013`,
`md013` and `line-length` all refer to the same rule:

```markdown
<!-- mdlint: disable no-inline-html, MD013 -->
```

Unknown rule IDs and names are reported by [MDL001](rules/mdl001.md) and otherwise ignored; the remaining rules in
the directive still apply. A directive that names only unknown rules has no effect.

You can selectively re-enable specific rules after a disable comment:

```markdown
<!-- mdlint: disable -->
<!-- mdlint: enable MD001 -->

### MD001 still applies here, but other rules are suppressed.

<!-- mdlint: enable -->
```

Suppress one or more rules for just the line immediately following the comment:

```markdown
<!-- mdlint: disable-next-line MD001 -->
### This heading won't trigger MD001
```

Suppression comments are automatically exempt from triggering MD033 (`no-inline-html`) violations

### Unused directives

A directive tends to outlive the violation it was added for. [MDL001](rules/mdl001.md) (`unused-suppression`), which
is enabled by default, reports a `disable` or `disable-next-line` directive that names a rule with no violation in the
lines it covers, and any rule name it does not recognize. A directive naming several rules is reported with only the
ones that suppress nothing:

```text
README.md (1)
3:1  MDL001  Unused suppression: MD013
```

It leaves alone directives for rules the run does not check (deselected with `select` or `ignore`), directives that
name no rule, since they also cover rules that did not run, and directives inside code blocks. To turn it off, add
`MDL001` to `ignore`, or suppress a single report with `<!-- mdlint: disable-next-line MDL001 -->` above the directive.

Only rule names are checked. A comment that is not a valid directive, such as `<!-- mdlint: disable-line MD013 -->`,
is an ordinary HTML comment: it suppresses nothing and is not reported.

## Exit codes

| Code | Meaning                                                                                                      |
|------|--------------------------------------------------------------------------------------------------------------|
| 0    | No violations and no errors                                                                                  |
| 1    | Violations found, even if some paths could not be read; with `--diff`, also when any file would change       |
| 2    | Invalid configuration, unknown rule or missing path; or paths could not be read and no violations were found |
