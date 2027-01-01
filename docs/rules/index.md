---
hide:
  - toc
---

# Rules

## Rule IDs

`MD` rule IDs and names are based on [markdownlint](https://github.com/DavidAnson/markdownlint), but the rules
[differ](#differences-from-markdownlint) in places. `MDL` rules are original to mdlint.

## Differences from markdownlint

- MD002 and MD006 are not implemented (markdownlint removed them too); use MD041 and MD007 instead.
- MD010 and MD044 skip code blocks and code spans by default (`code_blocks = false`); markdownlint checks them.
- MD025 ignores a title in front matter unless `front_matter_title` is set; markdownlint matches `title:` lines by
  default.
- MD046 requires fenced code blocks by default; markdownlint accepts either style if it is used consistently.
- These markdownlint options are not supported: MD009 `list_item_empty_lines` and `strict`, MD010
  `ignore_code_languages` and `spaces_per_tab`, MD013 `stern`, MD027 `list_items`, and MD055 `style = "per_table"`.
- mdlint can also fix MD001, MD003, MD028, MD035, MD046, MD048, and MD055, but not MD037 and MD054, which markdownlint
  can fix.
- The content of Hugo's `highlight` shortcode is code, and so is that of `mermaid`, and of `tab` with a `codelang`. The
  tags have to be on lines of their own, as in `{{< highlight yaml >}}`. markdownlint reads it as Markdown.
- Rules decide edge cases by how markdown-it parses the document, so on unusual Markdown they can report lines that
  markdownlint does not, and the reverse.

mdlint does not read markdownlint configuration files or `<!-- markdownlint-disable -->` comments. See
[Configuration](../configuration.md) and [Inline suppression](../usage.md#inline-suppression) for the mdlint equivalents.

## Available Rules

This is a list of all available rules.
