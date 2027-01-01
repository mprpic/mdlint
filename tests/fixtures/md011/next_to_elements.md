# Reversed Links Next to Parsed Elements

After a link [a](https://a.example/a)(text)[https://a.example/b].

Before a link (text)[https://a.example/b] [a](https://a.example/a), `code` (x)[y].

Code (`name`)[https://a.example/b], an image (![logo](logo.png))[https://a.example/b].

An autolink (text)[<https://a.example/b>] and a footnote[^1].

> - Text in a list
>   that wraps (text)[https://a.example/b]
> and goes on lazily (text)[https://a.example/b].

Not one (that
wraps)[https://a.example/b] or (text)[https://a.example/
b].

Setext (text)[https://a.example/b]
----------------------------------

| A \| B (a\|b)[c] | (not | one)[x] |
| ---------------- | ---- | ------- |
| `\|` (a)[b\|c]   | (d)[e] | [f](g)[h] |

[^1]: A footnote (text)[https://a.example/b].

HTML code (<code>name</code>)[https://a.example/b] and (<code>f(x)</code>)[https://a.example/b].

Not closed: <code>(text)[https://a.example/b].
