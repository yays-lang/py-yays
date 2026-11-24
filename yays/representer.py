# SPDX-License-Identifier: LGPL-3.0-or-later
"""Python data to a tree of ``dict``, ``list``, ``str`` and ``None`` (SPEC §12.1–§12.3).

The result has every cast applied and every key a string, in output order.
The emitter writes it; nothing else about the input reaches the emitter.
"""

from __future__ import annotations

import re
import sys

from .comments import CommentedMap, CommentedSeq, Entry, snapshot
from .error import RepresenterError
from .parser import MAX_DEPTH
from .reporting import Cast, Reporter, format_path
from .scalarstring import ScalarString

__all__ = ["represent"]

_ACCEPTED = "str, int, float, bool, None, dict, list and tuple"
_SURROGATE = re.compile(r"[\ud800-\udfff]")

Tree = dict[str, "Tree"] | list["Tree"] | str | None


def _check_string(text: str, path: tuple[object, ...], what: str) -> None:
    bad = _SURROGATE.search(text)
    if bad is not None:
        raise RepresenterError(
            f"the {what} at {format_path(path)} contains the unpaired surrogate "
            f"U+{ord(bad.group()):04X}, which is not valid Unicode (SPEC §12.4 rule 9)"
        )


def _cast(value: object, path: tuple[object, ...], is_key: bool, reporter: Reporter) -> str:
    """Cast an ``int``, ``float`` or ``bool`` to its string and report it (SPEC §12.2)."""
    kind = type(value)
    if kind is bool:
        text = "true" if value else "false"
    elif kind is int:
        try:
            text = str(value)
        except ValueError:
            raise RepresenterError(
                f"the integer at {format_path(path)} has more digits than Python "
                f"converts to a string (sys.get_int_max_str_digits() is "
                f"{sys.get_int_max_str_digits()}; SPEC §13.4)"
            ) from None
    else:
        text = repr(value)
    reporter.cast(Cast("dump", is_key, value, kind, path=path))
    return text


def represent(
    data: object,
    reporter: Reporter,
    sort_keys: bool = False,
    formats: dict[int, tuple[object, object]] | None = None,
) -> Tree:
    """Check and cast ``data``; refuse anything YAYS cannot represent.

    With ``formats`` (round-trip mode, ``YAML().dump``), the commented types and
    the scalar string types are accepted too: strings keep their type in the
    tree, and each commented collection's comments and styles are put in
    ``formats`` under the id of the collection that represents it."""
    active: set[int] = set()
    roundtrip = formats is not None

    def walk(value: object, path: tuple[object, ...], depth: int) -> Tree:
        kind = type(value)
        if kind is str or (roundtrip and isinstance(value, ScalarString)):
            _check_string(value, path, "string")  # type: ignore[arg-type]
            return value  # type: ignore[return-value]
        if roundtrip and isinstance(value, CommentedMap):
            kind = dict
        elif roundtrip and isinstance(value, CommentedSeq):
            kind = list
        if value is None:
            return None
        if kind is bool or kind is int or kind is float:
            return _cast(value, path, False, reporter)
        if kind is dict or kind is list or kind is tuple:
            if depth >= MAX_DEPTH:
                raise RepresenterError(
                    f"the data at {format_path(path)} is nested more than {MAX_DEPTH} "
                    "levels deep, py-yays's limit (SPEC §13.4)"
                )
            if id(value) in active:
                raise RepresenterError(
                    f"the data contains a reference cycle at {format_path(path)} "
                    "(SPEC §12.1 rule 7)"
                )
            active.add(id(value))
            try:
                if kind is dict:
                    return mapping(value, path, depth)  # type: ignore[arg-type]
                result = [
                    walk(item, (*path, index), depth + 1)
                    for index, item in enumerate(value)  # type: ignore[arg-type]
                ]
                if roundtrip and isinstance(value, CommentedSeq):
                    formats[id(result)] = (  # type: ignore[index]
                        value.yays_format,
                        [
                            _kept(entry, item, memo)
                            for entry, item in zip(value._sync(), value, strict=True)
                        ],
                    )
                return result
            finally:
                active.discard(id(value))
        raise RepresenterError(
            f"cannot dump an object of type {kind.__qualname__} at {format_path(path)}: "
            f"only {_ACCEPTED} can be dumped (SPEC §12.1 rule 1)"
        )

    def mapping(value: dict[object, object], path: tuple[object, ...], depth: int) -> Tree:
        entries: list[tuple[str, object, object]] = []
        seen: dict[str, object] = {}
        for key, item in value.items():
            kind = type(key)
            if kind is str or (roundtrip and isinstance(key, ScalarString)):
                _check_string(key, path, "key of the mapping")  # type: ignore[arg-type]
                text = key
            elif kind is bool or kind is int or kind is float:
                text = _cast(key, path, True, reporter)
            elif key is None:
                raise RepresenterError(
                    f"the mapping at {format_path(path)} has the key None; keys cannot "
                    "be null (SPEC §12.1 rule 2)"
                )
            else:
                raise RepresenterError(
                    f"the mapping at {format_path(path)} has a key of type "
                    f"{kind.__qualname__}; keys must be str, int, float or bool "
                    "(SPEC §12.1 rule 2)"
                )
            if text in seen:
                raise RepresenterError(
                    f"the keys {seen[text]!r} and {key!r} of the mapping at "
                    f"{format_path(path)} both become {text!r} (SPEC §12.1 rule 4)"
                )
            seen[text] = key
            entries.append((text, key, item))  # type: ignore[arg-type]
        if sort_keys:
            entries.sort(key=lambda entry: entry[0])
        result = {text: walk(item, (*path, key), depth + 1) for text, key, item in entries}
        if roundtrip and isinstance(value, CommentedMap):
            kept = value.yays_entries
            formats[id(result)] = (  # type: ignore[index]
                value.yays_format,
                {text: _kept(kept[key], item, memo) for text, key, item in entries if key in kept},
            )
        return result

    memo: dict[int, object] = {}
    tree = walk(data, (), 0)
    if roundtrip and isinstance(data, (CommentedMap, CommentedSeq)):
        document = data.yays_format.document
        if document is not None:
            same = snapshot(data, memo) == document.original and not _restyled(data)
            formats[0] = (document, same)  # type: ignore[index]
    return tree


def _restyled(value: object) -> bool:
    """Whether ``fa`` or a method changed a style or a comment anywhere in it."""
    if isinstance(value, (CommentedMap, CommentedSeq)):
        fmt = value.yays_format
        if fmt.dirty or fmt.start_dirty:
            return True
        entries = value.yays_entries.values() if isinstance(value, CommentedMap) else value._sync()
        if any(entry is not None and entry.dirty for entry in entries):
            return True
        items = value.values() if isinstance(value, CommentedMap) else value
        return any(_restyled(item) for item in items)
    return False


def _kept(
    entry: Entry | None, item: object, memo: dict[int, object]
) -> tuple[Entry | None, bool, bool, bool]:
    """An entry with whether it is unchanged since it was loaded (API.md, "Line
    for line": same value and types, no comment or style changed by a method),
    whether its value alone is, and whether it holds the collection it was loaded
    with (so it is still where it was read)."""
    if entry is None or entry.original is None:  # not loaded
        return entry, False, False, False
    in_place = not isinstance(item, (dict, list)) or item is entry.loaded
    value_same = in_place and snapshot(item, memo) == entry.original and not _restyled(item)
    return entry, value_same and not entry.dirty, value_same, in_place
