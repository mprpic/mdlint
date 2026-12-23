# Tables that cannot lose all their outer pipes

A delimiter row of single dashes would turn into a list item:

| A | B |
| - | - |
| a | b |

A one-column table would turn into a paragraph:

> | A   |
> | --- |
> | a   |

Rows with an empty cell at an edge would lose it:

- Item

  | A   | B   |
  | --- | --- |
  |     | b   |
  | a   |     |

The other tables can lose them:

| A   | B   |
| --- | --- |
| a   | b   |

> | A   | B   |
> | --- | --- |
> | a   | b   |
