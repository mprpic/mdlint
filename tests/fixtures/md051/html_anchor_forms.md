# HTML anchor forms

[Colon](#foo:bar), [encoded colon](#foo%3Abar), [slash](#api/users), [accent](#café).

<a name="foo:bar"></a> <a id="api/users"></a> <a id="café"></a>

[Unquoted](#plain), [single quotes](#single), [angle bracket in a value](#after-title).

<a id=plain></a> <a id='single'></a> <a title="a > b" id="after-title"></a>

[Wrapped](#wrapped), [wrapped in a quote](#quoted), [wrapped in a block](#block).

An anchor <a
id="wrapped"></a> in a paragraph.

> An anchor <a
> id="quoted"></a> in a quote.

<div
  id="block">
</div>

[Lines on GitHub](#L3-L5), [lines on GitLab](#L3-5).

[Wrong case](#Foo:Bar), [in a code block](#in-code).

```html
<a id="in-code"></a>
```
