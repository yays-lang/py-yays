# SPDX-License-Identifier: LGPL-3.0-or-later
"""py-yays: load and dump YAYS ("YAYS: A YAML Subset") with PyYAML's API.

Every scalar loads as a string, except null, which loads as ``None``. Numbers
and booleans are dumped as strings. Each such change of type is a *cast*,
reported with one :class:`CastWarning` per call and a log record per cast on
the ``yays`` logger. See USAGE.md and API.md.
"""

from __future__ import annotations

import io
from collections.abc import Iterable, Iterator
from typing import IO, Any

from . import core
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
from .reporting import CastWarning, SurrogatePairWarning

__version__ = "0.1.0.dev0"
__with_libyaml__ = False

__all__ = [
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
    "ComposerError",
    "ConstructorError",
    "Dumper",
    "EmitterError",
    "FullLoader",
    "Loader",
    "Mark",
    "MarkedYAMLError",
    "ParserError",
    "ReaderError",
    "RepresenterError",
    "ResolverError",
    "SafeDumper",
    "SafeLoader",
    "ScannerError",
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
    "dump",
    "dump_all",
    "full_load",
    "full_load_all",
    "load",
    "load_all",
    "safe_dump",
    "safe_dump_all",
    "safe_load",
    "safe_load_all",
    "unsafe_load",
    "unsafe_load_all",
]

# -- loading ------------------------------------------------------------------------


def safe_load(stream: object, *, allow_surrogate_pairs: bool = True) -> Any:
    """Load one YAYS document from a ``str``, ``bytes`` or file object.

    Returns nested ``dict``, ``list``, ``str`` and ``None`` values. Raises a
    :class:`YAMLError` subclass if the input is not a YAYS document.
    """
    return core.load(stream, allow_surrogate_pairs=allow_surrogate_pairs)


def load(stream: object, Loader: type[BaseLoader], *, allow_surrogate_pairs: bool = True) -> Any:  # noqa: N803
    """As :func:`safe_load`. ``Loader`` is required, as in PyYAML 6; every
    Loader class loads YAYS the same way."""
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
    """Not supported: YAYS loads every scalar as a string (SPEC §11.1)."""
    raise NotImplementedError(
        "add_implicit_resolver is not supported: YAYS loads every scalar except null "
        "as a string (SPEC §11.1)"
    )


def add_constructor(*args: object, **kwds: object) -> None:
    """Not supported: YAYS has no tags (SPEC §3.1, §11.1)."""
    raise NotImplementedError(
        "add_constructor is not supported: YAYS has no tags, and "
        "constructors would bring back typed scalars (SPEC §3.1, §11.1)"
    )


def add_multi_constructor(*args: object, **kwds: object) -> None:
    """Not supported: YAYS has no tags (SPEC §3.1, §11.1)."""
    raise NotImplementedError(
        "add_multi_constructor is not supported: YAYS has no tags, and "
        "constructors would bring back typed scalars (SPEC §3.1, §11.1)"
    )


def add_multi_representer(*args: object, **kwds: object) -> None:
    """Not supported: the dumper writes only the accepted types (SPEC §12.1)."""
    raise NotImplementedError(
        "add_multi_representer is not supported: the dumper writes only str, int, float, "
        "bool, None, dict, list and tuple; "
        "convert other values first (SPEC §12.1)"
    )


def add_representer(*args: object, **kwds: object) -> None:
    """Not supported: the dumper writes only the accepted types (SPEC §12.1)."""
    raise NotImplementedError(
        "add_representer is not supported: the dumper writes only str, int, float, "
        "bool, None, dict, list and tuple; "
        "convert other values first (SPEC §12.1)"
    )


def add_path_resolver(*args: object, **kwds: object) -> None:
    """Not supported: YAYS has no tags to resolve (SPEC §3.1, §11.1)."""
    raise NotImplementedError(
        "add_path_resolver is not supported: YAYS has no tags to resolve (SPEC §3.1)"
    )
