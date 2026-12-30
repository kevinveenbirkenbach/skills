from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any, NoReturn


def refused(held: dict | list, *_args: object, **_fields: object) -> NoReturn:
    raise TypeError(f"a stored {type(held).__base__.__name__} is shared by every reader and cannot be changed; build a new one from it")


class FrozenDict(dict):
    __slots__ = ()
    __setitem__ = __delitem__ = __ior__ = clear = pop = popitem = setdefault = update = refused

    def __reduce__(self) -> tuple[type[dict], tuple[dict]]:
        """Returns:
            How copy and pickle rebuild it: as a plain dict, which belongs to
            the caller and may be changed.
        """
        return dict, (dict(self),)


class FrozenList(list):
    __slots__ = ()
    __setitem__ = __delitem__ = __iadd__ = __imul__ = append = clear = extend = insert = pop = remove = reverse = sort = refused

    def __reduce__(self) -> tuple[type[list], tuple[list]]:
        """Returns:
            How copy and pickle rebuild it: as a plain list, which belongs to
            the caller and may be changed.
        """
        return list, (list(self),)


SETTLED = (str, int, float, type(None), FrozenDict, FrozenList)


def frozen(value: object) -> object:
    """Args:
        value: JSON data: dicts, lists and tuples of scalars, however deep:
            it goes level by level, since JSON may nest deeper than calls may.

    Returns:
        The same data that nobody can change, detached from value: it equals
        value, encodes to the same JSON, reads like a dict or a list and
        raises TypeError on every write. A part frozen before is shared, not
        copied again.
    """
    if isinstance(value, SETTLED):
        return value
    whole = [value]
    levels: list[dict | list] = [whole]
    while levels:
        level = levels.pop()
        put = dict.__setitem__ if isinstance(level, dict) else list.__setitem__
        for key, part in level.items() if isinstance(level, dict) else enumerate(level):
            if isinstance(part, SETTLED):
                continue
            if isinstance(part, dict | list):
                held = FrozenDict(part) if isinstance(part, dict) else FrozenList(part)
                levels.append(held)
                put(level, key, held)
            elif isinstance(part, tuple):
                put(level, key, tuple(map(frozen, part)))
    return whole[0]


class Rows(FrozenList):
    __slots__ = ("known",)

    def __init__(self, rows: Iterable[dict]) -> None:
        """Args:
            rows: the records callers share from now on; each is held
                frozen(), and derived() keeps its results in known.
        """
        super().__init__(map(frozen, rows))
        self.known: dict[Callable[..., object], tuple[tuple[object, ...], Any]] = {}


def derived(rows: list[dict], compute: Callable[..., Any], *read: object) -> Any:
    """Args:
        rows: Rows keep the last result of each compute as long as they live;
            of any other list it is computed anew.
        compute: a function of its arguments alone, defined once in a module,
            as it is the key of its result.
        read: what compute takes after rows, none ever changed in place: a
            kept result counts only while each is the very same object.

    Returns:
        compute(rows, *read), which from Rows is frozen(), as callers share
        it.
    """
    if not isinstance(rows, Rows):
        return compute(rows, *read)
    held = rows.known.get(compute)
    if held is None or len(held[0]) != len(read) or any(old is not new for old, new in zip(held[0], read, strict=True)):
        held = rows.known[compute] = (read, frozen(compute(rows, *read)))
    return held[1]
