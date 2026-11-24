# SPDX-License-Identifier: LGPL-3.0-or-later
"""ruamel.yaml's ``YAML`` object, for the common uses (API.md, "ruamel.yaml").

It is a thin wrapper around the core load and dump functions (ARCHITECTURE.md,
"Compatibility layers"); its settings become the core's dump options.
"""

from __future__ import annotations

import io
import logging
import pathlib
from collections.abc import Callable, Iterable, Iterator
from dataclasses import replace
from typing import Any

from . import core, roundtrip
from .comments import CommentedMap, CommentedSeq, Document
from .nodes import Node
from .reporting import logger
from .unsupported import refuse

__all__ = ["YAML"]

#: The layout settings that win over a loaded document where it differs, by
#: attribute, with the name the INFO record gives them (API.md, "Settings that win").
_LAYOUT = {
    "map_indent": "indent",
    "sequence_indent": "indent",
    "sequence_dash_offset": "indent",
    "block_seq_indent": "indent",
    "width": "width",
    "default_flow_style": "default_flow_style",
    "default_style": "default_style",
    "explicit_start": "explicit_start",
    "explicit_end": "explicit_end",
    "sort_keys": "sort_keys",
    "line_break": "line_break",
}

_TYPS = ("rt", "safe", "base", "unsafe", "full")


class _Hooks:
    """``YAML().representer`` and ``YAML().constructor``: their ``add_*`` methods
    are refused; any other attribute can be set and has no effect."""

    def add_representer(self, *args: object, **kwds: object) -> None:
        refuse("add_representer")

    def add_multi_representer(self, *args: object, **kwds: object) -> None:
        refuse("add_multi_representer")

    def add_constructor(self, *args: object, **kwds: object) -> None:
        refuse("add_constructor")

    def add_multi_constructor(self, *args: object, **kwds: object) -> None:
        refuse("add_multi_constructor")


def _typ(typ: object) -> list[str]:
    names = ["rt"] if typ is None else [typ] if isinstance(typ, str) else typ
    if (
        not isinstance(names, list)
        or not names
        or not all(isinstance(name, str) and name in _TYPS for name in names)
    ):
        raise ValueError(
            f"typ must be one of {', '.join(map(repr, _TYPS))} or a list of them, not {typ!r}"
        )
    return list(names)


def _check_indent(name: str, value: object, low: int) -> int | None:
    if value is None:
        return None
    if type(value) is not int or not low <= value <= 9:
        raise ValueError(f"{name} must be None or an int from {low} to 9, not {value!r}")
    return value


class YAML:
    """ruamel.yaml's ``YAML`` object, loading and dumping YAYS."""

    def __init__(
        self,
        *,
        typ: str | list[str] | None = None,
        pure: bool = False,
        output: object = None,
        plug_ins: object = None,
    ) -> None:
        self.typ = _typ(typ)
        self.pure = pure
        if output is not None:
            raise ValueError("output must be None: pass the stream to dump")
        if plug_ins is not None:
            raise ValueError("plug_ins must be None: py-yays has no plug-ins")
        rt = "rt" in self.typ
        self.default_flow_style: bool | None = False if rt else None
        self.width: float | None = None
        # Round-trip mode writes non-ASCII text as it is, as ruamel.yaml does (the
        # owner, 2026-11-23); the other modes keep PyYAML's default.
        self.allow_unicode: bool | None = rt
        self.explicit_start: bool | None = None
        self.explicit_end: bool | None = None
        self.default_style: str | None = None
        self.encoding: str | None = "utf-8"
        self.line_break: str | None = None
        self.map_indent: int | None = None
        self.sequence_indent: int | None = None
        self.sequence_dash_offset: int = 0
        self.preserve_quotes: bool | None = None
        self.allow_duplicate_keys: bool = False
        self.version: object = None
        self.mode = "yays"
        # Round-trip mode quotes typed-looking strings it writes (the owner,
        # 2026-11-23; SPEC §12.5 rule 4 allows it for a write-back).
        self.quote_typed_strings = rt
        self.allow_surrogate_pairs = True
        self.sort_keys = False
        self.representer = _Hooks()
        self.constructor = _Hooks()
        self._old_indent: int | None = None
        #: The layout settings the program set (API.md, "Settings that win").
        self._explicit: set[str] = set()
        #: A scalar root loaded in round-trip mode, with its document.
        self._scalar_root: tuple[object, Document] | None = None
        self._ready = True

    def __setattr__(self, name: str, value: object) -> None:
        if getattr(self, "_ready", False) and name in _LAYOUT:
            self._explicit.add(_LAYOUT[name])
        object.__setattr__(self, name, value)

    # -- indentation ---------------------------------------------------------------

    def _indent(
        self, mapping: int | None = None, sequence: int | None = None, offset: int | None = None
    ) -> None:
        self._explicit.add("indent")
        if mapping is not None:
            self.map_indent = mapping
        if sequence is not None:
            self.sequence_indent = sequence
        if offset is not None:
            self.sequence_dash_offset = offset

    @property
    def indent(self) -> Callable[..., None]:
        """``indent(mapping=, sequence=, offset=)``; assigning a number sets the
        fallback for ``map_indent`` and ``sequence_indent``, as in ruamel.yaml."""
        return self._indent

    @indent.setter
    def indent(self, value: int) -> None:
        self._explicit.add("indent")
        self._old_indent = value

    @property
    def block_seq_indent(self) -> int:
        """ruamel.yaml's older name for ``sequence_dash_offset``."""
        return self.sequence_dash_offset

    @block_seq_indent.setter
    def block_seq_indent(self, value: int) -> None:
        self.sequence_dash_offset = value

    # -- loading ---------------------------------------------------------------------

    def _check_load(self) -> None:
        if self.allow_duplicate_keys:
            raise ValueError(
                "allow_duplicate_keys must be False: a mapping with a duplicate key is not "
                "YAYS (SPEC §3.2)"
            )
        if self.version is not None:
            raise ValueError("version must be None: YAYS has no %YAML directive (SPEC §6.3)")

    def load(self, stream: object) -> Any:
        """Load one YAYS document, as :func:`yays.safe_load`."""
        self._check_load()
        self._scalar_root = None  # only the last document loaded is written back
        if isinstance(stream, pathlib.Path):
            stream = stream.read_bytes()
        if "rt" in self.typ:
            data, document = roundtrip.load(
                stream,
                allow_surrogate_pairs=bool(self.allow_surrogate_pairs),
                preserve_quotes=bool(self.preserve_quotes),
            )
            if data is None or isinstance(data, str):
                self._scalar_root = (data, document)
            return data
        return core.load(stream, allow_surrogate_pairs=bool(self.allow_surrogate_pairs))

    def load_all(self, stream: object) -> Iterator[Any]:
        """Yield the one document of a YAYS stream."""
        yield self.load(stream)

    def compose(self, stream: object) -> Node:
        self._check_load()
        if isinstance(stream, pathlib.Path):
            stream = stream.read_bytes()
        return core.compose(stream, allow_surrogate_pairs=bool(self.allow_surrogate_pairs))

    def compose_all(self, stream: object) -> Iterator[Node]:
        yield self.compose(stream)

    # -- dumping ---------------------------------------------------------------------

    def _options(self) -> core.DumpOptions:
        fallback = self._old_indent
        mapping = _check_indent("map_indent", self.map_indent, 1)
        sequence = _check_indent("sequence_indent", self.sequence_indent, 1)
        offset = _check_indent("sequence_dash_offset", self.sequence_dash_offset, 0)
        if fallback is not None:
            _check_indent("indent", fallback, 1)
        default = fallback if fallback is not None else 2
        layout = (
            mapping if mapping is not None else default,
            sequence if sequence is not None else default,
            offset if offset is not None else 0,
        )
        if self.version is not None:
            raise ValueError("version must be None: YAYS has no %YAML directive (SPEC §6.3)")
        width = self.width
        if width is not None and (isinstance(width, bool) or not isinstance(width, (int, float))):
            raise ValueError(f"width must be None or a number, not {width!r}")
        if self.encoding is not None and not isinstance(self.encoding, str):
            raise ValueError(f"encoding must be 'utf-8' or None, not {self.encoding!r}")
        return core.dump_options(
            default_style=self.default_style,
            default_flow_style=self.default_flow_style,
            width=width,
            allow_unicode=self.allow_unicode,
            line_break=self.line_break,
            encoding=self.encoding,
            explicit_start=self.explicit_start,
            explicit_end=self.explicit_end,
            sort_keys=bool(self.sort_keys),
            mode=self.mode,
            quote_typed_strings=bool(self.quote_typed_strings),
            # json mode lays out by indent alone, as json.dumps does (API.md).
            indent=mapping if mapping is not None else fallback,
            layout=layout,
        )

    def _write(self, data: object, options: core.DumpOptions) -> str:
        """Dump in round-trip mode, writing back what the program did not change;
        log when settings the program set change it (API.md, "Settings that win")."""
        root = self._scalar_root
        if root is not None and data is root[0] and options.emit.mode == "yays":
            document = root[1]
            if not self._explicit:
                return ("\ufeff" if document.bom else "") + "".join(document.raw)
        explicit = frozenset(self._explicit) if options.emit.mode == "yays" else frozenset()
        text = core.dump(data, _with_explicit(options, explicit), roundtrip=True)
        # The record costs a dump with no settings and one per setting set, so it
        # is worked out only when it would be logged.
        if explicit and _loaded(data) and logger.isEnabledFor(logging.INFO):
            plain = core.dump(data, _with_explicit(options, frozenset()), roundtrip=True)
            if plain != text:
                names = sorted(
                    name
                    for name in explicit
                    if core.dump(data, _with_explicit(options, frozenset({name})), roundtrip=True)
                    != plain
                ) or sorted(explicit)  # only together: name them all
                logger.info(
                    "the settings %s reformatted the document",
                    ", ".join(names),
                    extra={"reformatted": names},
                )
        return text

    def dump(
        self,
        data: object,
        stream: object = None,
        *,
        transform: Callable[[str], str] | None = None,
    ) -> None:
        """Write ``data`` as one YAYS document to ``stream``, which is required."""
        if stream is None:
            raise TypeError("dump needs a stream argument, as in ruamel.yaml")
        options = self._options()
        text = self._write(data, options)
        if transform is not None:
            text = transform(text)
        if isinstance(stream, pathlib.Path):
            stream.write_bytes(text.encode("utf-8"))
        elif (
            self.encoding is None
            or isinstance(stream, io.TextIOBase)
            or hasattr(stream, "encoding")
        ):
            stream.write(text)  # type: ignore[attr-defined]
        else:
            stream.write(text.encode("utf-8"))  # type: ignore[attr-defined]

    def dump_all(
        self,
        documents: Iterable[object],
        stream: object = None,
        *,
        transform: Callable[[str], str] | None = None,
    ) -> None:
        """As :meth:`dump` for the one document of ``documents``."""
        items = list(documents)
        if not items:
            raise ValueError("a YAYS stream holds exactly one document (SPEC §6.5); got none")
        if len(items) > 1:
            raise NotImplementedError(
                "dumping more than one document is not implemented: a YAYS stream holds "
                "exactly one document (SPEC §6.1)"
            )
        self.dump(items[0], stream, transform=transform)

    # -- not supported ---------------------------------------------------------------

    def register_class(self, cls: object) -> None:
        refuse("add_representer")

    def scan(self, *args: object, **kwds: object) -> None:
        refuse("scan")

    def parse(self, *args: object, **kwds: object) -> None:
        refuse("parse")

    def emit(self, *args: object, **kwds: object) -> None:
        refuse("emit")

    def serialize(self, *args: object, **kwds: object) -> None:
        refuse("serialize")

    def serialize_all(self, *args: object, **kwds: object) -> None:
        refuse("serialize_all")


def _with_explicit(options: core.DumpOptions, explicit: frozenset[str]) -> core.DumpOptions:
    # Without "sort_keys" among them, the keys stay in their order, as a document
    # written back with no settings would have them.
    sort_keys = options.sort_keys and "sort_keys" in explicit
    return core.DumpOptions(replace(options.emit, explicit=explicit), options.encoding, sort_keys)


def _loaded(data: object) -> bool:
    return isinstance(data, (CommentedMap, CommentedSeq)) and data.yays_format.document is not None
