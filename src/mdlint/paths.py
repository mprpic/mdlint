"""Path helpers for both the configuration and rules, which the configuration imports."""

import fnmatch
import os
import re
from collections.abc import Generator, Iterable
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple


class _Patterns(NamedTuple):
    """A list of patterns, sorted by what they name."""

    directories: frozenset[Path]
    files: frozenset[Path]
    globs: re.Pattern[str] | None
    error: OSError | None  # why the patterns after these could not be looked up


def _sort_patterns(patterns: tuple[str, ...], base: Path) -> _Patterns:
    directories, files, globs = set(), set(), []
    error = None
    for pattern in patterns:
        named = base / pattern
        try:
            if named.is_dir():
                directories.add(named.resolve())
            elif named.is_file():
                files.add(named.resolve())
            else:
                globs.append(fnmatch.translate(os.path.normcase(pattern)))
        except OSError as e:
            # Before Python 3.14, is_dir() raises an error if a parent directory is not accessible.
            # It only matters for files that no earlier pattern matches.
            error = e
            break
    regex = re.compile("|".join(globs)) if globs else None
    return _Patterns(frozenset(directories), frozenset(files), regex, error)


class _Lookups:
    """Answers from the file system, kept so that most are asked for only once."""

    def __init__(self) -> None:
        self.sort_patterns = lru_cache(maxsize=1024)(_sort_patterns)
        self.resolve = lru_cache(maxsize=1024)(lambda base, path: (base / path).resolve())
        self.with_parents = lru_cache(maxsize=1024)(lambda path: (path, *path.parents))


_shared_lookups: ContextVar[_Lookups | None] = ContextVar("_shared_lookups", default=None)


@contextmanager
def share_lookups() -> Generator[None]:
    """Let the functions below remember what they look up while this is active.

    Use it for a run over many files, in which neither the current directory nor what the patterns
    name changes. Outside of it nothing is kept, since both can change between two calls.
    """
    if _shared_lookups.get():
        yield
        return
    token = _shared_lookups.set(_Lookups())
    try:
        yield
    finally:
        _shared_lookups.reset(token)


def share_lookups_in_worker() -> None:
    """Like share_lookups(), for the rest of a worker process, which serves a single run."""
    if not _shared_lookups.get():
        _shared_lookups.set(_Lookups())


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
    lookups = _shared_lookups.get() or _Lookups()
    resolved = lookups.resolve(base, path)
    directories, files, globs, error = lookups.sort_patterns(tuple(patterns), base)
    if resolved in files:
        return True
    if directories and not directories.isdisjoint(lookups.with_parents(resolved)):
        return True
    if globs and any(globs.match(os.path.normcase(part)) for part in (str(path), *path.parts)):
        return True
    if error:
        # Without its old traceback, which would keep the documents of all earlier files in memory
        raise error.with_traceback(None)
    return False


def relative_path(path: Path, base: Path) -> Path:
    """The path of a file as seen from a directory, for patterns that are relative to it."""
    lookups = _shared_lookups.get() or _Lookups()
    # Only the parent is resolved, so that globs see a symlink under its own name
    path = lookups.resolve(Path(), path.parent) / path.name
    try:
        return Path(os.path.relpath(path, base))
    except ValueError:
        return path  # On another Windows drive than the directory, so there is no relative path
