---
hide:
  - toc
---

# Rules

## Differences from markdownlint

mdlint uses the rule IDs, names, and options of the JavaScript
[markdownlint](https://github.com/DavidAnson/markdownlint). Rules original to mdlint, which markdownlint does not have,
use the `MDL` prefix (`MDL001`, `MDL002`, ...), so an `MD` ID always means the markdownlint rule of that number. The
rules that markdownlint also has differ in these ways:

- MD002 and MD006 are not implemented (markdownlint removed them too); use MD041 and MD007 instead.
- MD010 and MD044 skip code blocks and code spans by default (`code_blocks = false`); markdownlint checks them.
- MD025 ignores a title in front matter unless `front_matter_title` is set; markdownlint matches `title:` lines by
  default.
- MD046 requires fenced code blocks by default; markdownlint accepts either style if it is used consistently.
- These markdownlint options are not supported: MD009 `list_item_empty_lines` and `strict`, MD010
  `ignore_code_languages` and `spaces_per_tab`, MD013 `stern`, MD027 `list_items`, and MD055 `style = "per_table"`.
- mdlint can also fix MD001, MD003, MD028, MD035, MD046, MD048, and MD055, but not MD037 and MD054, which markdownlint
  can fix.
- Rules decide edge cases by how markdown-it parses the document, so on unusual Markdown they can report lines that
  markdownlint does not, and the reverse.

mdlint does not read markdownlint configuration files or `<!-- markdownlint-disable -->` comments. See
[Configuration](../configuration.md) and [Inline suppression](../usage.md#inline-suppression) for the mdlint equivalents.

## Available Rules

This is a list of all available rules.
