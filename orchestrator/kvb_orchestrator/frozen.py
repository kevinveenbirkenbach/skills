from __future__ import annotations

from typing import NoReturn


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


def frozen(value: object) -> object:
    """Args:
        value: JSON data: dicts, lists and tuples of scalars, however deep.

    Returns:
        The same data that nobody can change, detached from value: it equals
        value, encodes to the same JSON, reads like a dict or a list and
        raises TypeError on every write. A part frozen before is shared, not
        copied again.
    """
    if isinstance(value, FrozenDict | FrozenList):
        return value
    if isinstance(value, dict):
        return FrozenDict({key: frozen(part) for key, part in value.items()})
    if isinstance(value, list):
        return FrozenList(map(frozen, value))
    if isinstance(value, tuple):
        return tuple(map(frozen, value))
    return value
