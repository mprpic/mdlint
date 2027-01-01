# The github {{< icon github >}} page

{{< github id="abc" >}}

{{< figure
  src="/images/python.png"
  title="python" >}}

{{% python %}}
Text about python.
{{% /python %}}

{% ifversion github-app %} python {{ site.github.url }} github {%- endif python -%}

> See [the python API](/docs/python/{{< param "python" >}}/github#python), github.

See [the github docs](/docs/github/{{< param "github"
>}}/index.html).

| python                      | github                    |
|-----------------------------|---------------------------|
| {{ python \| upper }} python | {{ a | python }} github   |

<div {{ github }}>
{% include python.html %} python
</div>

- :simple-github: github :python:{ .python } and Python:github: or python: github: os::github::fs
