"""Path helpers for both the configuration and rules, which the configuration imports."""

import fnmatch
import os
from collections.abc import Iterable
from pathlib import Path


def matches_patterns(path: Path, patterns: Iterable[str], base: Path = Path()) -> bool:
    """Whether a file matches any pattern of a list such as `exclude` or an override's `files`.

    A pattern that names an existing directory matches every file below it, and one that names an
    existing file matches that file. Any other pattern is a glob, matched against the path as
    given and against each of its parts.

    Args:
        path: File path. If relative, it starts at `base`.
        patterns: Paths and glob patterns.
        base: Directory that patterns naming a file or directory are relative to.
    """
    resolved = (base / path).resolve()
    for pattern in patterns:
        named = base / pattern
        if named.is_dir():
            if resolved.is_relative_to(named.resolve()):
                return True
        elif named.is_file():
            if resolved == named.resolve():
                return True
        elif any(fnmatch.fnmatch(part, pattern) for part in (str(path), *path.parts)):
            return True
    return False


def relative_path(path: Path, base: Path) -> Path:
    """The path of a file as seen from a directory, for patterns that are relative to it."""
    # Only the parent is resolved, so that globs see a symlink under its own name
    path = path.parent.resolve() / path.name
    try:
        return Path(os.path.relpath(path, base))
    except ValueError:
        return path  # On another Windows drive than the directory, so there is no relative path
