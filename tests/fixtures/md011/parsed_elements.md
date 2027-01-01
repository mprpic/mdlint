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

[re]: https://a.example/?q=(a)[b]
[api]: https://a.example/api
<!-- (a)[b] -->
