# SPDX-License-Identifier: LGPL-3.0-or-later
"""The one core load function and the one core dump function.

Every public function and class is a thin wrapper around these
(ARCHITECTURE.md, "Compatibility layers").
"""

from __future__ import annotations

from .constructor import construct
from .emitter import EmitOptions, emit
from .parser import Parser
from .reader import read
from .reporting import Reporter
from .representer import represent

__all__ = ["DumpOptions", "dump", "dump_options", "load"]


def load(stream: object, *, allow_surrogate_pairs: bool = True) -> object:
    """Load one YAYS document from a ``str``, ``bytes`` or file object."""
    source = read(stream)
    reporter = Reporter()
    node = Parser(source, reporter, allow_surrogate_pairs).parse()
    return construct(node, source, reporter)


class DumpOptions:
    """Checked dump keywords."""

    __slots__ = ("emit", "encoding", "sort_keys")

    def __init__(self, emit: EmitOptions, encoding: str | None, sort_keys: bool) -> None:
        self.emit = emit
        self.encoding = encoding
        self.sort_keys = sort_keys


def dump_options(
    *,
    default_style: str | None = None,
    default_flow_style: bool | None = False,
    canonical: bool | None = None,
    indent: int | None = None,
    width: int | None = None,
    allow_unicode: bool | None = None,
    line_break: str | None = None,
    encoding: str | None = None,
    explicit_start: bool | None = None,
    explicit_end: bool | None = None,
    version: tuple[int, int] | None = None,
    tags: dict[str, str] | None = None,
    sort_keys: bool = False,
    mode: str = "yays",
    quote_typed_strings: bool = False,
) -> DumpOptions:
    """Check PyYAML's dump keywords and py-yays's own; raise ValueError for
    values YAYS cannot honor."""
    if mode not in ("yays", "json"):
        raise ValueError(f"mode must be 'yays' or 'json', not {mode!r} (SPEC §12.4 rule 7)")
    if canonical:
        raise ValueError(
            "canonical output is not supported: PyYAML's canonical form uses tags and "
            "explicit keys, which YAYS does not permit"
        )
    if line_break not in (None, "\n"):
        raise ValueError(
            "YAYS output uses LF line breaks (SPEC §4.3); line_break must be None or '\\n'"
        )
    if encoding is not None and encoding.lower().replace("_", "-") not in ("utf-8", "utf8"):
        raise ValueError(f"YAYS is UTF-8 only (SPEC §4.1); encoding {encoding!r} is not supported")
    if version is not None:
        raise ValueError("YAYS has no directives (SPEC §6.3); version must be None")
    if tags:
        raise ValueError("YAYS has no tags (SPEC §3.1); tags must be None or empty")
    if default_style not in (None, '"', "'", "|", ">"):
        raise ValueError(f"unsupported default_style {default_style!r}")
    if mode == "json":
        if explicit_start or explicit_end:
            raise ValueError("json mode writes no document markers (SPEC §12.6 rule 6)")
        if indent is not None and (type(indent) is not int or indent < 0):
            raise ValueError(
                f"indent must be None or a non-negative int in json mode, not {indent!r}"
            )
    del width  # Accepted for compatibility; YAYS scalars are never folded.
    return DumpOptions(
        EmitOptions(
            mode=mode,
            indent=indent,
            default_flow_style=default_flow_style,
            default_style=default_style,
            allow_unicode=bool(allow_unicode),
            quote_typed_strings=bool(quote_typed_strings),
            explicit_start=bool(explicit_start),
            explicit_end=bool(explicit_end),
        ),
        encoding,
        bool(sort_keys),
    )


def dump(data: object, options: DumpOptions) -> str:
    """Dump ``data`` as one YAYS document and return the text."""
    reporter = Reporter()
    tree = represent(data, reporter, options.sort_keys)
    return emit(tree, options.emit)
