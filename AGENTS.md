# mdlint Development Guidelines

To add or change a rule, its fixtures or its docs page, use the [`add-rule` skill](.agents/skills/add-rule/SKILL.md).

## Commands

Run all four checks after every code change. Also run `make bench`, with nothing else running, after changes to
parsing, the linter's process handling, `--fix` or a rule's `check()`. It compares the speed and output with `main`.

```bash
uvx tox -e py313,lint,check-format,typecheck        # tests, lint, format check, type check
uvx tox -e py313 -- tests/unit/rules/test_md013.py  # one test file
uvx tox -e lint-fix,format                          # fix lint errors and formatting
uv run mdlint check README.md                       # run mdlint on a file
uv run mkdocs build --strict; rm -rf site/          # build the docs, then delete the output
```

## Test corpus

`make corpus` clones the public repositories listed in `scripts/corpora.toml` into a gitignored directory. They hold
about 33,000 Markdown files to try rules on. If you run it again, it updates the clones and undoes any local changes in
them, such as those of `--fix`. When you compare results before and after a change, do not sync in between.

```bash
make corpus                                            # clone or update .work/corpus/<name>
uv run mdlint check -c 'exclude=[]' .work/corpus/node  # lint one repository
```

Always pass `-c` when you lint the corpus. This repository's `.mdlint.toml` excludes `.work`, so without `-c`, mdlint
checks 0 files there and still reports success. The inline config replaces that file, so the rules run with their
defaults. To set options, add more `-c` values, such as `-c 'MD013.line_length=100'`.

## Conventions

- `MDxxx` IDs mean the markdownlint rule of the same ID and name. Use one only for a rule that implements that
  markdownlint rule. Never invent new `MD` numbers, because markdownlint may assign them later.
- Rules original to mdlint (no markdownlint equivalent) get the next free `MDLxxx` ID, starting at `MDL001`, and a
  descriptive kebab-case name. This applies to every new rule proposed in the issue tracker unless the issue names a
  markdownlint rule.
- Never reuse an ID, even after its rule is removed.
- Some fixes only change how the Markdown is written (indentation, markers, blank lines). A rule with such a fix sets
  `preserves_rendering = True`. The fix engine then leaves out the parts of a fix that change the rendered HTML.
- mdlint reads one configuration source and never merges settings from different files. CLI rule and file selection
  flags apply on top. `docs/configuration.md` gives the search order.
- `build_configuration()` validates settings for config files and for the docs playground (`docs/assets/playground.js`).
  Keep the playground on it so that both accept and reject the same settings.
- To map a rule ID or name written by a user to its ID, use `resolve_rule_id()`. CLI flags, config files and inline
  directives do the same.
- In `docs/`, link to other pages by their `.md` source path. The build publishes each page's Markdown at that path for
  agents, and those links keep working there.

## Gotchas

- `Document.lines` splits on `"\n"` only. This matches markdown-it's line numbers and `content.split("\n")` in fixes.
  `str.splitlines()` also splits at form feeds and Unicode line separators, so do not use it on document content.
- `Document.REFERENCE_DEF_PATTERN` only approximates a reference definition on one line. To decide whether a line is a
  definition, use `reference_definition_lines`. Then use the pattern to find its parts.
- Lines inside blockquotes and list items start with container text. When you read a line's content, skip
  `Document.container_prefix()`. When you rewrite the line, put the prefix back. An empty line ends a quote, so insert
  blank lines with `blank_line_between()` or `blank_container_line()`. Never insert one after a list marker alone on its
  line (`follows_bare_list_marker()`).
- `is_blank_line()` counts lines of only whitespace, `>` markers and HTML comments as blank. It does not count the lines
  of a comment that spans several lines. `Document.comment_block_lines` holds those.

## Changelog Entries

Release notes are compiled from `Changelog:` commit trailers. There is no changelog file. Add a trailer only for a
change worth announcing to users: a new option, rule or output field, a change that can break a setup, or a fix for a
bug users hit. Write it for users, put it with the other trailers and indent continuation lines. Merge pull requests
with a merge commit so that trailers survive. The convention started on 2026-12-16, and older commits have no trailers.
To list the entries for a release:

```bash
git log <previous-tag>..HEAD --reverse --format='%(trailers:key=Changelog,valueonly,unfold)' | grep .
```
