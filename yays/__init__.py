# SPDX-License-Identifier: LGPL-3.0-or-later
"""py-yays: load and dump YAYS ("YAYS: A YAML Subset") with PyYAML's API.

Plain scalars have the types of YAML 1.2's core schema: ``int``, ``float``,
``bool``, ``None``, else ``str``. YAML 1.1 forms such as ``yes`` are strings, and are
logged on the ``yays`` logger. See USAGE.md and API.md.
"""

from __future__ import annotations

import io
from collections.abc import Iterable, Iterator
from importlib import metadata as _metadata
from typing import IO, Any, NoReturn

from . import comments as comments
from . import core
from . import scalarstring as scalarstring
from .dumper import BaseDumper, CBaseDumper, CDumper, CSafeDumper, Dumper, SafeDumper
from .error import (
    ComposerError,
    ConstructorError,
    EmitterError,
    Mark,
    MarkedYAMLError,
    ParserError,
    ReaderError,
    RepresenterError,
    ResolverError,
    ScannerError,
    SerializerError,
    YAMLError,
)
from .loader import (
    BaseLoader,
    CBaseLoader,
    CFullLoader,
    CLoader,
    CSafeLoader,
    CUnsafeLoader,
    FullLoader,
    Loader,
    SafeLoader,
    UnsafeLoader,
)
from .nodes import CollectionNode, MappingNode, Node, ScalarNode, SequenceNode
from .reporting import CastWarning, SurrogatePairWarning
from .ruamel_compat import YAML
from .unsupported import refuse

try:
    # pbr writes it into the package's metadata from the git tags.
    __version__ = _metadata.version("yays")
except _metadata.PackageNotFoundError:  # not installed, as in a plain checkout
    __version__ = "0+unknown"
__with_libyaml__ = False

__all__ = [
    "YAML",
    "BaseDumper",
    "BaseLoader",
    "CBaseDumper",
    "CBaseLoader",
    "CDumper",
    "CFullLoader",
    "CLoader",
    "CSafeDumper",
    "CSafeLoader",
    "CUnsafeLoader",
    "CastWarning",
    "CollectionNode",
    "ComposerError",
    "ConstructorError",
    "Dumper",
    "EmitterError",
    "FullLoader",
    "Loader",
    "MappingNode",
    "Mark",
    "MarkedYAMLError",
    "Node",
    "ParserError",
    "ReaderError",
    "RepresenterError",
    "ResolverError",
    "SafeDumper",
    "SafeLoader",
    "ScalarNode",
    "ScannerError",
    "SequenceNode",
    "SerializerError",
    "SurrogatePairWarning",
    "UnsafeLoader",
    "YAMLError",
    "add_constructor",
    "add_implicit_resolver",
    "add_multi_constructor",
    "add_multi_representer",
    "add_path_resolver",
    "add_representer",
    "compose",
    "compose_all",
    "dump",
    "dump_all",
    "emit",
    "full_load",
    "full_load_all",
    "load",
    "load_all",
    "parse",
    "safe_dump",
    "safe_dump_all",
    "safe_load",
    "safe_load_all",
    "scan",
    "serialize",
    "serialize_all",
    "unsafe_load",
    "unsafe_load_all",
    "warnings",
]

# -- loading ------------------------------------------------------------------------


def safe_load(stream: object, *, allow_surrogate_pairs: bool = True) -> Any:
    """Load one YAYS document from a ``str``, ``bytes`` or file object.

    Returns nested ``dict`` and ``list`` values with typed scalars. Raises a
    :class:`YAMLError` subclass if the input is not a YAYS document.
    """
    return core.load(stream, allow_surrogate_pairs=allow_surrogate_pairs)


def load(stream: object, Loader: type[BaseLoader], *, allow_surrogate_pairs: bool = True) -> Any:  # noqa: N803
    """As :func:`safe_load`. ``Loader`` is required, as in PyYAML 6; every
    Loader class loads YAYS the same way, but ``BaseLoader`` loads strings."""
    loader = Loader(stream, allow_surrogate_pairs=allow_surrogate_pairs)
    try:
        return loader.get_single_data()
    finally:
        loader.dispose()


def full_load(stream: object) -> Any:
    """The same as :func:`safe_load`."""
    return core.load(stream)


def unsafe_load(stream: object) -> Any:
    """The same as :func:`safe_load`: a YAYS document has nothing unsafe to construct."""
    return core.load(stream)


def safe_load_all(stream: object, *, allow_surrogate_pairs: bool = True) -> Iterator[Any]:
    """Yield the one document of a YAYS stream."""
    yield core.load(stream, allow_surrogate_pairs=allow_surrogate_pairs)


def load_all(
    stream: object,
    Loader: type[BaseLoader],  # noqa: N803
    *,
    allow_surrogate_pairs: bool = True,
) -> Iterator[Any]:
    """Yield the one document of a YAYS stream, as :func:`load`."""
    yield load(stream, Loader, allow_surrogate_pairs=allow_surrogate_pairs)


def full_load_all(stream: object) -> Iterator[Any]:
    yield core.load(stream)


def unsafe_load_all(stream: object) -> Iterator[Any]:
    yield core.load(stream)


# -- composing -----------------------------------------------------------------------


def compose(
    stream: object,
    Loader: type[BaseLoader] = Loader,  # noqa: N803
    *,
    allow_surrogate_pairs: bool = True,
) -> Node:
    """Return the root node of one YAYS document, with PyYAML's node shapes.

    Accepts, rejects and reports exactly as :func:`safe_load` (API.md, "Composing").
    """
    loader = Loader(stream, allow_surrogate_pairs=allow_surrogate_pairs)
    try:
        return loader.get_single_node()
    finally:
        loader.dispose()


def compose_all(
    stream: object,
    Loader: type[BaseLoader] = Loader,  # noqa: N803
    *,
    allow_surrogate_pairs: bool = True,
) -> Iterator[Node]:
    """Yield the root node of the one document of a YAYS stream."""
    yield compose(stream, Loader, allow_surrogate_pairs=allow_surrogate_pairs)


# -- dumping ------------------------------------------------------------------------


def dump_all(
    documents: Iterable[object],
    stream: IO[str] | IO[bytes] | None = None,
    Dumper: type[BaseDumper] = Dumper,  # noqa: N803
    **kwds: Any,
) -> Any:
    """Dump the one item of ``documents``.

    No documents raises ValueError; more than one raises NotImplementedError (DESIGN.md).
    """
    documents = list(documents)
    if not documents:
        raise ValueError("a YAYS stream holds exactly one document, but none was given (SPEC §6.1)")
    if len(documents) > 1:
        raise NotImplementedError(
            f"more than one document is not supported: a YAYS stream holds exactly one, "
            f"but {len(documents)} were given (SPEC §6.1)"
        )
    target: IO[str] | IO[bytes]
    if stream is None:
        target = io.StringIO() if kwds.get("encoding") is None else io.BytesIO()
    else:
        target = stream
    dumper = Dumper(target, **kwds)
    try:
        dumper.open()
        dumper.represent(documents[0])
        dumper.close()
    finally:
        dumper.dispose()
    if stream is None:
        return target.getvalue()  # type: ignore[union-attr]
    return None


def dump(
    data: object,
    stream: IO[str] | IO[bytes] | None = None,
    Dumper: type[BaseDumper] = Dumper,  # noqa: N803
    **kwds: Any,
) -> Any:
    """Dump ``data`` as one YAYS document.

    Returns a ``str`` (or ``bytes`` with ``encoding``) when ``stream`` is None.
    """
    return dump_all([data], stream, Dumper=Dumper, **kwds)


def safe_dump_all(
    documents: Iterable[object], stream: IO[str] | IO[bytes] | None = None, **kwds: Any
) -> Any:
    return dump_all(documents, stream, Dumper=SafeDumper, **kwds)


def safe_dump(data: object, stream: IO[str] | IO[bytes] | None = None, **kwds: Any) -> Any:
    """Dump ``data`` as one YAYS document; see :func:`dump`."""
    return dump_all([data], stream, Dumper=SafeDumper, **kwds)


# -- not supported --------------------------------------------------------------------


def add_implicit_resolver(*args: object, **kwds: object) -> None:
    """Not supported: the types of plain scalars are fixed (SPEC §11.2)."""
    refuse("add_implicit_resolver")


def add_constructor(*args: object, **kwds: object) -> None:
    """Not supported: YAYS has no tags (SPEC §3.1)."""
    refuse("add_constructor")


def add_multi_constructor(*args: object, **kwds: object) -> None:
    """Not supported: YAYS has no tags (SPEC §3.1)."""
    refuse("add_multi_constructor")


def add_multi_representer(*args: object, **kwds: object) -> None:
    """Not supported: the dumper writes only the accepted types (SPEC §12.1)."""
    refuse("add_multi_representer")


def add_representer(*args: object, **kwds: object) -> None:
    """Not supported: the dumper writes only the accepted types (SPEC §12.1)."""
    refuse("add_representer")


def add_path_resolver(*args: object, **kwds: object) -> None:
    """Not supported: YAYS has no tags to resolve (SPEC §3.1)."""
    refuse("add_path_resolver")


def scan(stream: object, Loader: object = None) -> NoReturn:  # noqa: N803
    """Not supported: py-yays's parser produces no tokens (API.md)."""
    refuse("scan")


def parse(stream: object, Loader: object = None) -> NoReturn:  # noqa: N803
    """Not supported: py-yays's parser produces no events (API.md)."""
    refuse("parse")


def emit(
    events: object,
    stream: object = None,
    Dumper: object = None,  # noqa: N803
    **kwds: object,
) -> NoReturn:
    """Not supported: py-yays's emitter takes no events (API.md)."""
    refuse("emit")


def serialize(
    node: object,
    stream: object = None,
    Dumper: object = None,  # noqa: N803
    **kwds: object,
) -> NoReturn:
    """Not supported: py-yays dumps Python data, not nodes (API.md)."""
    refuse("serialize")


def serialize_all(
    nodes: object,
    stream: object = None,
    Dumper: object = None,  # noqa: N803
    **kwds: object,
) -> NoReturn:
    """Not supported: py-yays dumps Python data, not nodes (API.md)."""
    refuse("serialize_all")


def warnings(settings: object = None) -> dict[str, object]:
    """PyYAML's leftover from a removed warnings setting; returns ``{}``."""
    return {}
