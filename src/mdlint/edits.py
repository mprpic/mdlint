from collections.abc import Callable
from typing import TypeVar

T = TypeVar("T")


def safe_edits(edits: list[T], is_safe: Callable[[list[T]], bool]) -> list[T]:
    """Choose edits that can be made together, leaving out the ones that do harm.

    One edit that would change what a document renders must not keep the others from being made.
    All edits are tried at once, and only a set that fails is split in half, so a few harmful edits
    among many cost few `is_safe` calls. If most are harmful, it can take up to two calls per edit.

    Args:
        edits: The edits in the order to try them. Ones that only work together must be one edit.
        is_safe: Whether making exactly these edits is fine.

    Returns:
        The chosen edits, in their original order.
    """
    chosen: list[T] = []
    pending = [edits] if edits else []
    while pending:
        part = pending.pop()
        if is_safe(chosen + part):
            chosen += part
        elif len(part) > 1:
            middle = len(part) // 2
            pending += [part[middle:], part[:middle]]
    return chosen
