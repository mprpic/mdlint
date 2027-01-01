---
pattern: (jpe?g|png)[0-9]
---

# Brackets of Parsed Elements

Requested often[[3]](https://a.example/3)[[4]](https://a.example/4).

See the [guide](https://a.example/guide)[API][api], [guide](https://a.example/guide)[api] and
[guide](https://a.example/guide)[api][].

A (deprecated)[new method][api], a (deprecated)[api] and a (deprecated)[api][].

An image ![logo](https://a.example/logo.png)[api] and ![(a)[b]](https://a.example/logo.png).

Tags: <span title="(a)[b]">text</span> and <!-- (a)[b] -->, <https://a.example/(a)[b]>.

A link in the text (see [api] first)[b], (<https://a.example>)[b] or destination (a)[b [api]].

Code, an image or a tag in the destination: (a)[`b`], (a)[![b](c)], (a)[b<br>].

Code ending in the text (a `b)[c]` d)[e

A [link that
wraps](https://a.example/wrapped)[API][api] and `code (a
b)[c]`.

Code that wraps in the text (a `b
c`)[d].

HTML code: <code>(^|/)[Vv]+endor/</code>, <CODE class="re">(a|b)[cd]</CODE>, <pre>(a)[b]</pre>,
<code>(a</code>)[b], (a)[<code>b</code>], (a <code>[b](c)</code>)[d] and <code>a
(b)[c]</code>.

| HTML code in a cell       |
| ------------------------- |
| <code>(a\|b)[cd]</code>   |

[re]: https://a.example/?q=(a)[b]
[api]: https://a.example/api
<!-- (a)[b] -->
