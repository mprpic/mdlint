---
name: add-rule
description: >-
  Add a new mdlint lint rule or change an existing one. Covers choosing the
  MDxxx or MDLxxx rule ID, writing the rule class and its config options,
  registering it, unit tests, valid and invalid fixtures, the generated rule
  docs page and its mkdocs.yml nav entry. Use when adding, changing, fixing,
  or removing a rule, its options, examples, fixtures, or rule docs.
---

# Add or change a rule

Below, `mdXXX` stands for the lowercase rule ID: `md013` for a markdownlint rule, `mdl001` for one original to
mdlint. Pick the ID first, as the conventions in `AGENTS.md` say.

## 1. Write the rule

Create `src/mdlint/rules/mdXXX.py` with a subclass of `Rule` from `src/mdlint/rules/base.py`, named after the ID
(`MD013`, `MDL001`). The docs page is generated from its attributes:

- `id`, `name` (kebab-case), and `summary`, the one line shown in the rules table
- `description` and `rationale`, the page's main text
- `example_valid` and `example_invalid`, which must equal the rule's `valid.md` and `invalid.md` fixtures (the tests
  compare them). The page wraps them in four-backtick fences, so they may contain triple-backtick fences but no longer
  ones.

For options, write a dataclass extending `RuleConfig` and set `config_class`. Each field's `metadata` gives the docs
text: `description`, and `option_descriptions` for each value of a `Literal` field.

To find code spans, inline HTML, images, links or autolinks, use `Document.inline_texts`. It has the elements that the
parser found and maps them to lines and columns of the file. Do not search the lines with a pattern instead: such
searches go wrong next to backslash escapes, table cells and unpaired markers.

If the message does not make the fix obvious, set the violation's `hint`: one short sentence specific to the finding,
not a copy of the docs. Text that the user configures for a rule, such as the `message` option of MDL004, also goes in
the hint, and the message still says what is wrong.

Override `fix()` to make the rule fixable. Set `preserves_rendering = True` if the fix only changes how the Markdown
is written.

## 2. Register it

Import the class and add it to `RULE_REGISTRY` in `src/mdlint/rules/__init__.py`.

## 3. Add fixtures and tests

- In `tests/fixtures/mdXXX/`, keep `valid.md` and `invalid.md` minimal: the common, basic cases only.
- Put each edge case, regression or special scenario in its own fixture file with a descriptive name, such as
  `multiline_and_nested.md`.
- Write the tests in `tests/unit/rules/test_mdXXX.py`. Load fixtures with `load_fixture()` from `tests/conftest.py`;
  use inline strings only for trivial one-line cases.
- `tests/integration/test_fixtures_in_context.py` runs every fixture again in quotes, lists, table cells and after
  escapes. Add a rule about inline content to its `INLINE_RULES`, and settings to `SETTINGS` if the rule reports nothing
  by default. If a fixture differs in a context, that is a bug unless you can give a reason in `EXCEPTIONS`.

## 4. Add the docs page

Add an empty stub `docs/rules/mdXXX.md` and its entry under `Rules` in the `nav` of `mkdocs.yml`. The hook in
`docs/hooks.py` replaces the stub's content at build time and adds the rule to the table on `docs/rules/index.md`.
There is nothing to generate by hand. `uv run mkdocs serve` reloads when a file in `src/mdlint/rules/` changes.

## 5. Check

```bash
uvx tox -e py313,lint,check-format,typecheck
uv run mkdocs build --strict; rm -rf site/
```

The tests fail if a registered rule lacks its module, docs stub, nav entry, `valid.md` or `invalid.md` fixture, or
test file, and if a docs stub has no registered rule.

A new rule, or a change to a rule's options or what it reports, gets a `Changelog:` trailer (see Changelog Entries in
`AGENTS.md`).

## Changing or removing a rule

- A fix for a bug in a rule gets a fixture that reproduces it and a test that loads it.
- When a change affects the examples, update the `valid.md` and `invalid.md` fixtures with them.
- To remove a rule, delete its module, registry entry, docs stub, nav entry, fixtures and tests. Never give its ID to
  another rule.
