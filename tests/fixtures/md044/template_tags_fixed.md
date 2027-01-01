# The GitHub {{< icon github >}} page

{{< github id="abc" >}}

{{< figure
  src="/images/python.png"
  title="python" >}}

{{% python %}}
Text about Python.
{{% /python %}}

{% ifversion github-app %} Python {{ site.github.url }} GitHub {%- endif python -%}

> See [the Python API](/docs/python/{{< param "python" >}}/github#python), GitHub.

See [the GitHub docs](/docs/github/{{< param "github"
>}}/index.html).

| Python                      | GitHub                    |
|-----------------------------|---------------------------|
| {{ python \| upper }} Python | {{ a | python }} GitHub   |

<div {{ github }}>
{% include python.html %} Python
</div>

- :simple-github: GitHub :python:{ .python } and Python:GitHub: or Python: GitHub: os::GitHub::fs
