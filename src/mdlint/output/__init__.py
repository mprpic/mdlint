"""Output formatters for linting results."""

import re

_LINE_BREAK = re.compile(r"\s*[\r\n]\s*")


def one_line(text: str) -> str:
    """Text for a line-based format, where people grep for violations and a line break ends one.

    Patterns and hints from the configuration can span several lines.
    """
    return _LINE_BREAK.sub(" ", text).strip()
