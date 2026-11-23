# SPDX-License-Identifier: LGPL-3.0-or-later
"""``CommentedMap`` and ``CommentedSeq``: the data of round-trip mode, which
carry comments and styles, with ruamel.yaml's names and comment methods
(API.md, "Round-trip mode")."""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any

from .scalarstring import ScalarString

__all__ = ["CommentedMap", "CommentedSeq"]


@dataclass
class Line:
    """A comment line (``text`` starts with ``#``) or a blank line (``text`` is
    empty). ``column`` is relative to its entry's column, or absolute when
    ``absolute`` is true (set by a method, as in ruamel.yaml)."""

    text: str
    column: int = 0
    absolute: bool = False


@dataclass
class Eol:
    """An end-of-line comment: ``column`` of its ``#`` relative to the entry's
    column, or absolute; None places it by default."""

    text: str
    column: int | None = None
    absolute: bool = False


@dataclass
class Entry:
    before: list[Line] = field(default_factory=list)
    eol: Eol | None = None
    #: How a null value was written: ``null``, ``~``, ``Null``, ``NULL`` or "".
    null: str | None = None


@dataclass
class Format:
    #: True for flow style, False for block, None to let the settings decide.
    flow: bool | None = None
    #: Comment lines before the first entry (the head comments of the root).
    start: list[Line] = field(default_factory=list)
    #: Comment lines after the last entry (the tail of the root).
    end: list[Line] = field(default_factory=list)


class _FlowAttribute:
    """ruamel.yaml's ``fa``: a collection's flow or block style."""

    def __init__(self, fmt: Format) -> None:
        self._fmt = fmt

    def set_flow_style(self) -> None:
        self._fmt.flow = True

    def set_block_style(self) -> None:
        self._fmt.flow = False

    def flow_style(self, default: bool | None = None) -> bool | None:
        return default if self._fmt.flow is None else self._fmt.flow


def _comment_text(comment: str) -> str:
    comment = comment.rstrip("\n")
    return comment if comment.startswith("#") else "# " + comment


def _lines(comment: str, indent: int) -> list[Line]:
    return [
        Line(_comment_text(text), indent, True) if text else Line("")
        for text in comment.rstrip("\n").split("\n")
    ]


def _keep_style(old: object, new: object) -> object:
    """As ruamel.yaml: a plain ``str`` that replaces a styled string takes its style."""
    if type(new) is str and isinstance(old, ScalarString):
        return type(old)(new)
    return new


class _Commented:
    """The comment methods shared by both collections."""

    yays_format: Format

    @property
    def fa(self) -> _FlowAttribute:
        return _FlowAttribute(self.yays_format)

    def _entry(self, key: Any) -> Entry:
        raise NotImplementedError

    def yaml_add_eol_comment(self, comment: str, key: Any, column: int | None = None) -> None:
        entry = self._entry(key)
        if comment == "":
            entry.eol = None
            return
        if "\n" in comment.rstrip("\n") or "\r" in comment:
            raise ValueError(
                "an end-of-line comment is one line; this one has a line break "
                '(API.md, "Round-trip mode")'
            )
        entry.eol = Eol(_comment_text(comment), column, column is not None)

    def yaml_set_start_comment(self, comment: str, indent: int = 0) -> None:
        self.yays_format.start = _lines(comment, indent)

    def yaml_set_comment_before_after_key(
        self,
        key: Any,
        before: str | None = None,
        indent: int = 0,
        after: str | None = None,
        after_indent: int | None = None,
    ) -> None:
        if after is not None:
            raise NotImplementedError(
                "yaml_set_comment_before_after_key's after argument is not supported "
                '(API.md, "Round-trip mode")'
            )
        if before is not None:
            self._entry(key).before = _lines(before, indent)


class CommentedMap(_Commented, dict):  # type: ignore[type-arg]
    """A ``dict`` that keeps comments and styles in round-trip mode."""

    def __init__(self, *args: Any, **kwds: Any) -> None:
        super().__init__(*args, **kwds)
        self.yays_format = Format()
        self.yays_entries: dict[Any, Entry] = {}

    def _entry(self, key: Any) -> Entry:
        if key not in self:
            raise KeyError(key)
        return self.yays_entries.setdefault(key, Entry())

    def __setitem__(self, key: Any, value: Any) -> None:
        if key in self:
            value = _keep_style(dict.__getitem__(self, key), value)
        super().__setitem__(key, value)

    def __delitem__(self, key: Any) -> None:
        super().__delitem__(key)
        self.yays_entries.pop(key, None)

    def pop(self, key: Any, *default: Any) -> Any:
        self.yays_entries.pop(key, None)
        return super().pop(key, *default)

    def popitem(self) -> tuple[Any, Any]:
        key, value = super().popitem()
        self.yays_entries.pop(key, None)
        return key, value

    def clear(self) -> None:
        super().clear()
        self.yays_entries.clear()

    def insert(self, pos: int, key: Any, value: Any, comment: str | None = None) -> None:
        """Insert ``key`` at position ``pos``, as ruamel.yaml's ``insert``."""
        items = [(k, v) for k, v in self.items() if k != key]
        items.insert(pos, (key, value))
        dict.clear(self)
        for k, v in items:
            dict.__setitem__(self, k, v)
        if comment is not None:
            self.yaml_add_eol_comment(comment, key)

    def __deepcopy__(self, memo: dict[int, Any]) -> CommentedMap:
        new = CommentedMap()
        memo[id(self)] = new
        for key, value in self.items():
            dict.__setitem__(new, copy.deepcopy(key, memo), copy.deepcopy(value, memo))
        new.yays_format = copy.deepcopy(self.yays_format, memo)
        new.yays_entries = copy.deepcopy(self.yays_entries, memo)
        return new


class CommentedSeq(_Commented, list):  # type: ignore[type-arg]
    """A ``list`` that keeps comments and styles in round-trip mode; item comments
    move with the item through ``insert``, ``append``, ``extend``, ``pop``,
    ``remove``, ``del`` of one index, ``sort`` and ``reverse``."""

    def __init__(self, *args: Any) -> None:
        super().__init__(*args)
        self.yays_format = Format()
        self.yays_entries: list[Entry | None] = [None] * len(self)

    def _sync(self) -> list[Entry | None]:
        # After a change this class does not track (slice assignment, ``*=``),
        # item comments are dropped (API.md, "Round-trip mode").
        if len(self.yays_entries) != len(self):
            self.yays_entries = [None] * len(self)
        return self.yays_entries

    def _entry(self, key: Any) -> Entry:
        entries = self._sync()
        index = range(len(self))[key]
        entry = entries[index]
        if entry is None:
            entry = entries[index] = Entry()
        return entry

    def __setitem__(self, key: Any, value: Any) -> None:
        if isinstance(key, slice):
            super().__setitem__(key, value)
            self.yays_entries = [None] * len(self)
            return
        value = _keep_style(list.__getitem__(self, key), value)
        super().__setitem__(key, value)

    def __delitem__(self, key: Any) -> None:
        entries = self._sync()
        if isinstance(key, slice):
            super().__delitem__(key)
            self.yays_entries = [None] * len(self)
            return
        index = range(len(self))[key]
        super().__delitem__(index)
        del entries[index]

    def insert(self, index: Any, value: Any) -> None:
        entries = self._sync()
        size = len(self)
        super().insert(index, value)
        position = max(0, min(size, index + size if index < 0 else index))
        entries.insert(position, None)

    def append(self, value: Any) -> None:
        entries = self._sync()
        super().append(value)
        entries.append(None)

    def extend(self, values: Any) -> None:
        for value in values:
            self.append(value)

    def __iadd__(self, values: Any) -> CommentedSeq:  # type: ignore[override]
        self.extend(values)
        return self

    def pop(self, index: Any = -1) -> Any:
        entries = self._sync()
        position = range(len(self))[index]
        value = super().pop(position)
        del entries[position]
        return value

    def remove(self, value: Any) -> None:
        del self[self.index(value)]

    def clear(self) -> None:
        super().clear()
        self.yays_entries = []

    def sort(self, *, key: Any = None, reverse: bool = False) -> None:
        pairs = list(zip(list(self), self._sync(), strict=True))
        pairs.sort(key=lambda pair: key(pair[0]) if key else pair[0], reverse=reverse)
        list.__init__(self, [value for value, _ in pairs])
        self.yays_entries = [entry for _, entry in pairs]

    def reverse(self) -> None:
        entries = self._sync()
        super().reverse()
        entries.reverse()

    def __deepcopy__(self, memo: dict[int, Any]) -> CommentedSeq:
        new = CommentedSeq()
        memo[id(self)] = new
        list.extend(new, (copy.deepcopy(value, memo) for value in self))
        new.yays_format = copy.deepcopy(self.yays_format, memo)
        new.yays_entries = copy.deepcopy(self._sync(), memo)
        return new
