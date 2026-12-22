# SPDX-License-Identifier: LGPL-3.0-or-later
"""``CommentedMap`` and ``CommentedSeq``: the data of round-trip mode, which
carry comments and styles, with ruamel.yaml's names and comment methods
(API.md, "Round-trip mode")."""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any, NamedTuple

from .scalarstring import ScalarString

__all__ = ["CommentedMap", "CommentedSeq", "snapshot"]


def snapshot(value: object, memo: dict[int, object] | None = None) -> object:
    """A value's contents and types at every depth, to tell whether the program
    changed it since it was loaded (API.md, "Line for line")."""
    if memo is not None and isinstance(value, (dict, list, tuple)):
        found = memo.get(id(value))
        if found is not None:
            return found
    kind = type(value)
    if isinstance(value, dict):
        result: object = (
            kind,
            tuple((snapshot(k), snapshot(v, memo)) for k, v in value.items()),
        )
    elif isinstance(value, (list, tuple)):
        result = (kind, tuple(snapshot(v, memo) for v in value))
    else:
        # A float by its text, which tells -0.0 from 0.0 and finds NaN equal.
        result = (kind, repr(value) if kind is float else value)
    if memo is not None and isinstance(value, (dict, list, tuple)):
        memo[id(value)] = result
    return result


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


class BlockTail(NamedTuple):
    """The block scalar that an entry's lines end with."""

    #: The column its content lines start at.
    column: int
    #: It keeps trailing line breaks (``|+``, ``>+``).
    keep: bool
    #: Its last line is the document's last and has no line break, which its value
    #: would gain from a line after it.
    unbroken: bool


@dataclass
class Span:
    """Where an entry was in the document it was loaded from: raw lines
    ``start`` (its comment and blank lines before it) to ``stop`` (exclusive),
    with its key or '-' on line ``key``."""

    start: int
    key: int
    stop: int
    #: The block scalar its lines end with, if any: what is written after it must
    #: not be read as part of it.
    block_tail: BlockTail | None = None


@dataclass
class Entry:
    before: list[Line] = field(default_factory=list)
    eol: Eol | None = None
    #: How a null value was written: ``null``, ``~``, ``Null``, ``NULL`` or "".
    null: str | None = None
    #: Where it was read from, and a snapshot of its value as loaded (round trip).
    source: Span | None = None
    original: object = None
    #: As written: the key, and a single-line scalar or flow value; the value's
    #: style ("plain", "'", '"', "|", ">", "" or "flow" or "block").
    key_token: str | None = None
    value_token: str | None = None
    value_style: str | None = None
    #: A flow collection value: whether every mapping in it had its keys in
    #: order, for a set ``sort_keys`` (API.md, "Settings that win").
    in_order: bool = True
    #: A method changed its comments.
    dirty: bool = False
    #: The collection it held when loaded: a collection is written back only
    #: where it was read (API.md, "Line for line"). Holding it on purpose keeps
    #: its id from being reused by a new collection while the entry lives.
    loaded: object = field(default=None, repr=False, compare=False)


@dataclass
class Document:
    """The document a root collection was loaded from, for writing back what the
    program did not change (API.md, "Round-trip mode", "Line for line")."""

    #: The raw lines, each with its own line break ("\r\n", "\n", or "" at the end).
    raw: list[str]
    bom: bool
    #: The line break of new lines: the first line's.
    newline: str
    #: Raw lines before the first entry and from the end of the last.
    head: int
    tail: int
    #: A snapshot of the whole data as loaded.
    original: object = None
    #: The root as an entry (its style and text), for a scalar or flow root.
    root: Entry | None = None
    #: Where the root's text starts and ends: line, column, end line, end column.
    region: tuple[int, int, int, int] = (0, 0, 0, -1)


@dataclass
class Format:
    #: True for flow style, False for block, None to let the settings decide.
    flow: bool | None = None
    #: Comment lines before the first entry (the head comments of the root).
    start: list[Line] = field(default_factory=list)
    #: Comment lines after the last entry (the tail of the root).
    end: list[Line] = field(default_factory=list)
    #: As read: the column of the entries (a sequence's '-'), a sequence's item
    #: column, the line of the first entry, and the raw lines of ``end``.
    column: int | None = None
    item_column: int | None = None
    line: int | None = None
    end_lines: list[int] = field(default_factory=list)
    #: ``fa`` changed the style, or a method the start comments.
    dirty: bool = False
    start_dirty: bool = False
    #: On a root collection: the document it was loaded from.
    document: Document | None = None


class _FlowAttribute:
    """ruamel.yaml's ``fa``: a collection's flow or block style."""

    def __init__(self, fmt: Format) -> None:
        self._fmt = fmt

    def set_flow_style(self) -> None:
        self._fmt.flow = True
        self._fmt.dirty = True

    def set_block_style(self) -> None:
        self._fmt.flow = False
        self._fmt.dirty = True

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
        entry.dirty = True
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
        self.yays_format.start_dirty = True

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
            entry = self._entry(key)
            entry.before = _lines(before, indent)
            entry.dirty = True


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
        for k in self:
            if k == key and snapshot(k) != snapshot(key):  # 1 and True are equal
                self.yays_entries.pop(k, None)  # its text and comments were the old key's
                break
        items = [(k, v) for k, v in self.items() if k is not key and k != key]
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
            self._drop()
        return self.yays_entries

    def _entry(self, key: Any) -> Entry:
        entries = self._sync()
        index = range(len(self))[key]
        entry = entries[index]
        if entry is None:
            entry = entries[index] = Entry()
        return entry

    def _drop(self) -> None:
        # Item comments dropped: the items are written by the settings (API.md).
        self.yays_entries = [None] * len(self)
        self.yays_format.dirty = True

    def __setitem__(self, key: Any, value: Any) -> None:
        if isinstance(key, slice):
            super().__setitem__(key, value)
            self._drop()
            return
        value = _keep_style(list.__getitem__(self, key), value)
        super().__setitem__(key, value)

    def __delitem__(self, key: Any) -> None:
        entries = self._sync()
        if isinstance(key, slice):
            super().__delitem__(key)
            self._drop()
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
