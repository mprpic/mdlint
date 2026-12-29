# First cells that start another block without the leading pipe

| #   | Step              |
| --- | ----------------- |
| 1   | Build the package |

| <!-- --> | Example |
| -------- | ------- |
| Name     | mdlint  |

> | +   | Added |
> | --- | ----- |
> | a   | b     |

- Item

  | 1.  | Step |
  | --- | ---- |
  | a   | b    |

| Sign | Meaning |
| ---- | ------- |
| >    | Greater |

| Tag  | Meaning    |
| ---- | ---------- |
| <br> |
| b    | Bold       |

An escaped pipe does not make the second line a delimiter row:

| \|  |
| --- |
| a   |

The other tables can lose their pipes:

| Name | Value |
| ---- | ----- |
| #1   | -1    |

- | Name | Value |
  | ---- | ----- |
  | a    | b     |
