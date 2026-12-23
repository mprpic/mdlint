# References to undefined labels

[![alt][img]][around-image] and [[brackets] inside][around-brackets].

Both of [![alt][inner]][outer] are missing.

The text can [wrap onto
the next line][wrapped-text], as can [the label][wrapped
label] and [a collapsed
label][].

> - Prefixes are not part of a [label][in
>   quote] or ![image][in-item].

| First [cell][head] | Second |
| ------------------ | ------ |
| \| [same][cell]    | [same][cell] |

Only the first pair of [one][two][three] counts.

Escaped brackets [in \] text][esc\]aped] are text.

![description [of][in-alt][label] an image][img].

The same alt text in `[the [same][alt]]`, ![the [same][alt]][img] and ![the [same][alt]][img].

![An image can hold [a link](https://example.com)][around-link].

[img]: https://example.com/image.png
