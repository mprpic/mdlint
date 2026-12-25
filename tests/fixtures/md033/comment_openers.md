# Escaped Comment Openers

\<!-- <b>x</b> -->

An escaped backslash opens a comment: \\<!-- <b>x</b> -->

Three backslashes do not: \\\<!-- <b>x</b> -->

A real comment after an escaped opener: \<!-- <b>x</b> <!-- <i>y</i> --> <u>z</u>

An escaped opener \<!-- whose text
continues <b>here</b> -->

> - Nested \<!-- <b>x</b> -->

| Cell | Cell |
| ---- | ---- |
| \<!-- <b>x</b> --> | <!-- <i>y</i> --> |

<div>
Backslashes are text in an HTML block: \<!-- a comment

that goes on <b>here</b> -->
</div>

A comment around a block <!--
<p>not real</p>
-->

Short comments end at once: \<!-- <!--> <b>x</b> <!---> <i>y</i> -->

A comment that never closes: <!-- <b>x</b>
