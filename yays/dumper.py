# SPDX-License-Identifier: LGPL-3.0-or-later
"""PyYAML-compatible Dumper classes. Every class writes YAYS the same way."""

from __future__ import annotations

from typing import IO

from . import core
from .unsupported import refuse

__all__ = ["BaseDumper", "CBaseDumper", "CDumper", "CSafeDumper", "Dumper", "SafeDumper"]


class BaseDumper:
    """Writes one YAYS document to ``stream``, with PyYAML's keywords and
    py-yays's ``mode`` and ``quote_typed_strings``."""

    def __init__(
        self,
        stream: IO[str] | IO[bytes],
        default_style: str | None = None,
        default_flow_style: bool | None = False,
        canonical: bool | None = None,
        indent: int | None = None,
        width: float | None = None,
        allow_unicode: bool | None = None,
        line_break: str | None = None,
        encoding: str | None = None,
        explicit_start: bool | None = None,
        explicit_end: bool | None = None,
        version: tuple[int, int] | None = None,
        tags: dict[str, str] | None = None,
        sort_keys: bool = False,
        *,
        mode: str = "yays",
        quote_typed_strings: bool = False,
    ) -> None:
        self.stream = stream
        self.options = core.dump_options(
            default_style=default_style,
            default_flow_style=default_flow_style,
            canonical=canonical,
            indent=indent,
            width=width,
            allow_unicode=allow_unicode,
            line_break=line_break,
            encoding=encoding,
            explicit_start=explicit_start,
            explicit_end=explicit_end,
            version=version,
            tags=tags,
            sort_keys=sort_keys,
            mode=mode,
            quote_typed_strings=quote_typed_strings,
        )
        self._written = False

    def open(self) -> None:
        pass

    def represent(self, data: object) -> None:
        if self._written:
            raise ValueError("a YAYS stream holds exactly one document (SPEC §6.1)")
        text = core.dump(data, self.options)
        self._written = True
        if self.options.encoding is not None:
            self.stream.write(text.encode("utf-8"))  # type: ignore[arg-type]
        else:
            self.stream.write(text)  # type: ignore[arg-type]

    def close(self) -> None:
        pass

    def dispose(self) -> None:
        pass

    # PyYAML's extension hooks, refused as the module-level functions are.

    @classmethod
    def add_representer(cls, *args: object, **kwds: object) -> None:
        refuse("add_representer")

    @classmethod
    def add_multi_representer(cls, *args: object, **kwds: object) -> None:
        refuse("add_multi_representer")

    @classmethod
    def add_implicit_resolver(cls, *args: object, **kwds: object) -> None:
        refuse("add_implicit_resolver")

    @classmethod
    def add_path_resolver(cls, *args: object, **kwds: object) -> None:
        refuse("add_path_resolver")


class SafeDumper(BaseDumper):
    pass


class Dumper(BaseDumper):
    pass


# py-yays has no C extension; the C* names are aliases so imports keep working.
CBaseDumper = BaseDumper
CSafeDumper = SafeDumper
CDumper = Dumper
