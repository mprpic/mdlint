import re
from pathlib import Path
from xml.etree import ElementTree

from mdlint.config import relative_path
from mdlint.linter import LintResult
from mdlint.output.text import one_line

# ElementTree escapes markup, but XML 1.0 forbids these characters even in text.
# A filename may contain control characters or surrogate-escaped bytes.
_INVALID_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")


def format_junit(result: LintResult) -> str:
    """Report one test case per file, including files that passed."""
    root = ElementTree.Element("testsuites")
    suite = ElementTree.SubElement(
        root,
        "testsuite",
        name="mdlint",
        tests=str(result.files_checked),
        failures=str(result.files_with_violations),
        errors=str(result.files_with_errors),
    )
    cwd = Path.cwd()
    for file in result.files:
        path = relative_path(file.path, cwd).as_posix()
        case = ElementTree.SubElement(suite, "testcase", classname="mdlint", name=path, file=path)
        if file.error:
            ElementTree.SubElement(case, "error", message=file.error).text = file.error
        elif file.violations:
            lines = []
            for v in file.violations:
                lines.append(f"{path}:{v.line}:{v.column} {v.rule_id} {one_line(v.message)}")
                if hint := one_line(v.hint or ""):
                    lines.append(f"    {hint}")
            ElementTree.SubElement(case, "failure", message=lines[0]).text = "\n".join(lines)

    ElementTree.indent(root)
    # Keep paths intact when a shell decodes and re-encodes redirected output.
    xml = _INVALID_XML.sub("\ufffd", ElementTree.tostring(root, encoding="unicode"))
    return xml.encode("ascii", "xmlcharrefreplace").decode("ascii")
