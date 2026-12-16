# mdlint Development Guidelines

To add or change a rule, its fixtures or its docs page, use the [`add-rule` skill](.agents/skills/add-rule/SKILL.md).

## Commands

Run all four checks after every code change:

```bash
uvx tox -e py313,lint,check-format,typecheck        # tests, lint, format check, type check
uvx tox -e py313 -- tests/unit/rules/test_md013.py  # one test file
uvx tox -e lint-fix,format                          # fix lint errors and formatting
uv run mdlint check README.md                       # run mdlint on a file
uv run mkdocs build --strict; rm -rf site/          # build the docs, then delete the output
```

## Conventions

- `MDxxx` IDs mean the markdownlint rule of the same ID and name. Use one only for a rule that implements that
  markdownlint rule; never invent new `MD` numbers, since markdownlint may assign them later.
- Rules original to mdlint (no markdownlint equivalent) get the next free `MDLxxx` ID, starting at `MDL001`, and a
  descriptive kebab-case name. This applies to every new rule proposed in the issue tracker unless the issue names a
  markdownlint rule.
- IDs are never reused, even after a rule is removed.
- A rule whose fix only changes how the Markdown is written (indentation, markers, blank lines) sets
  `preserves_rendering = True`, so the fix engine discards any of its fixes that change the rendered HTML.
- mdlint reads one configuration source and never merges settings from different files; CLI rule and file selection
  flags apply on top. `docs/configuration.md` gives the search order.
- `build_configuration()` validates settings for config files and for the docs playground
  (`docs/assets/playground.js`). Keep the playground on it so both accept and reject the same settings.
- Map a rule ID or name written by a user to its ID with `resolve_rule_id()`, as CLI flags, config files and inline
  directives do.
- Imports go at the top of the file; import inside a function only to avoid a circular import.
- In `docs/`, link to other pages by their `.md` source path: the build publishes each page's Markdown at that path
  for agents, and those links keep working there.

## Gotchas

- `Document.lines` splits on `"\n"` only, matching markdown-it's line numbers and `content.split("\n")` in fixes.
  `str.splitlines()` also splits at form feeds and Unicode line separators, so do not use it on document content.
- `Document.REFERENCE_DEF_PATTERN` only approximates a reference definition on one line. Use
  `reference_definition_lines` to decide whether a line is a definition, then the pattern to locate its parts.
- Lines inside blockquotes and list items start with container text. Skip `Document.container_prefix()` when reading a
  line's content and put it back when rewriting the line. An empty line ends a quote, so insert blank lines with
  `blank_line_between()` or `blank_container_line()`, and never after a list marker alone on its line
  (`follows_bare_list_marker()`).
- `is_blank_line()` counts lines of only whitespace, `>` markers and HTML comments as blank, but not the lines of a
  comment that spans several lines; `Document.comment_block_lines` holds those.

## Changelog Entries

Release notes are compiled from `Changelog:` commit trailers; there is no changelog file. Add one only for a change
worth announcing to users (a new option, rule or output field, a change that can break a setup, a fix for a bug users
hit), written for users and placed with the other trailers, continuation lines indented. Merge pull requests with a
merge commit so trailers survive. The convention started on 2026-12-16; older commits have no trailers. To list the
entries for a release:

```bash
git log <previous-tag>..HEAD --reverse --format='%(trailers:key=Changelog,valueonly,unfold)' | grep .
```
