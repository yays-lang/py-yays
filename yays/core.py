# SPDX-License-Identifier: LGPL-3.0-or-later
"""The one core load function and the one core dump function.

Every public function and class is a thin wrapper around these
(ARCHITECTURE.md, "Compatibility layers").
"""

from __future__ import annotations

from . import nodes, tree
from .constructor import construct, construct_text
from .emitter import EmitOptions, emit
from .error import Mark
from .parser import Parser
from .reader import Source, read
from .reporting import Reporter
from .representer import represent
from .schema import core_type

__all__ = ["DumpOptions", "compose", "dump", "dump_options", "load"]

_TAG = "tag:yaml.org,2002:"


def load(stream: object, *, allow_surrogate_pairs: bool = True, typed: bool = True) -> object:
    """Load one YAYS document from a ``str``, ``bytes`` or file object; every scalar
    is its text if not ``typed``."""
    source = read(stream)
    reporter = Reporter()
    node = Parser(source, reporter, allow_surrogate_pairs).parse()
    if typed:
        return construct(node, source, reporter)
    construct(node, source, None)  # the checks of a typed load
    return construct_text(node, source)


def compose(
    stream: object, *, allow_surrogate_pairs: bool = True, typed: bool = True
) -> nodes.Node:
    """Compose one YAYS document into PyYAML-shaped nodes (API.md, "Composing").

    It loads the document too, so it accepts, rejects and reports exactly as
    :func:`load` (ARCHITECTURE.md, "Load pipeline", step 6).
    """
    source = read(stream)
    reporter = Reporter()
    root = Parser(source, reporter, allow_surrogate_pairs).parse()
    construct(root, source, reporter if typed else None)
    if not typed:
        construct_text(root, source)
    return _convert(root, source, typed)


def _convert(root: tree.Node, source: Source, typed: bool) -> nodes.Node:
    """The public nodes for a tree, with YAYS's tags and PyYAML's marks."""
    count = len(source.lines)
    stream_end = source.end_mark()

    def mark(line: int, column: int) -> Mark:
        return source.mark(line, column) if line < count else stream_end

    def build(node: tree.Node) -> nodes.Node:
        start, end = mark(node.line, node.column), mark(node.end_line, node.end_column)
        if isinstance(node, tree.ScalarNode):
            plain = node.style in ("plain", "")
            kind = core_type(node.value) if plain and typed else None
            style = None if plain else node.style
            return nodes.ScalarNode(_TAG + (kind or "str"), node.value, start, end, style)
        if isinstance(node, tree.SequenceNode):
            flow = True if node.flow else (None if node.indentless else False)
            items = [build(item) for item in node.items]
            return nodes.SequenceNode(_TAG + "seq", items, start, end, flow)
        assert isinstance(node, tree.MappingNode)
        pairs = [(build(key), build(value)) for key, value in node.pairs]
        return nodes.MappingNode(_TAG + "map", pairs, start, end, node.flow)

    return build(root)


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
    width: float | None = None,
    allow_unicode: bool | None = None,
    line_break: str | None = None,
    encoding: str | None = None,
    explicit_start: bool | None = None,
    explicit_end: bool | None = None,
    version: tuple[int, int] | None = None,
    tags: dict[str, str] | None = None,
    sort_keys: bool = False,
    mode: str = "yays",
    layout: tuple[int, int, int] | None = None,
    explicit: frozenset[str] = frozenset(),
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
    return DumpOptions(
        EmitOptions(
            mode=mode,
            indent=indent,
            default_flow_style=default_flow_style,
            default_style=default_style,
            allow_unicode=bool(allow_unicode),
            explicit_start=bool(explicit_start),
            explicit_end=bool(explicit_end),
            width=width if width is not None else 80,
            layout=layout if mode == "yays" else None,
            explicit=explicit,
        ),
        encoding,
        bool(sort_keys),
    )


def dump(
    data: object, options: DumpOptions, roundtrip: bool = False, document: object = None
) -> str:
    """Dump ``data`` as one YAYS document and return the text. ``roundtrip``
    (``YAML().dump``) also writes the comments and styles of the commented types;
    ``document`` is the one an unchanged scalar root was loaded from."""
    reporter = Reporter()
    formats: dict[int, tuple[object, object]] | None = {} if roundtrip else None
    tree = represent(data, reporter, options.sort_keys, formats, options.emit.mode == "json")
    if formats is not None and document is not None:
        formats[0] = (document, True)
    return emit(tree, options.emit, formats)  # type: ignore[arg-type]
