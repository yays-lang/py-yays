# SPDX-License-Identifier: LGPL-3.0-or-later
"""Cast and surrogate-pair reports: one warning per call, one log record each.

SPEC §11.3, §11.5 and §12.3. A :class:`Reporter` belongs to a single load or
dump call, so "once per call" holds when calls run concurrently or nest.
"""

from __future__ import annotations

import logging
import os
import warnings
from dataclasses import dataclass

__all__ = [
    "Cast",
    "CastWarning",
    "Reporter",
    "SurrogatePair",
    "SurrogatePairWarning",
    "format_path",
    "logger",
]

#: The package logger. Every cast and surrogate pair is logged here at INFO.
logger = logging.getLogger("yays")

# Frames in this package are skipped, so warnings point at the caller's line.
_PACKAGE_PREFIX = os.path.dirname(os.path.abspath(__file__)) + os.sep


class CastWarning(UserWarning):
    """A value or key changed type between YAML 1.2 and YAYS (SPEC §11.3, §12.3)."""


class SurrogatePairWarning(UserWarning):
    """A ``\\u`` surrogate pair escape was combined into one character (SPEC §11.5)."""


@dataclass(frozen=True, slots=True)
class Cast:
    """The details of one cast, available as ``record.cast`` on its log record."""

    #: ``"load"`` or ``"dump"``.
    direction: str
    #: Whether a key (rather than a value) was cast.
    is_key: bool
    #: The scalar text (load) or the original Python value (dump).
    value: object
    #: ``"bool"``, ``"int"``, ``"float"`` or ``"null"`` (load), or the Python type (dump).
    type: object
    #: ``(line, column)``, 1-based, columns in code points (load only).
    position: tuple[int, int] | None = None
    #: Keys and indexes from the root; for a key, the path of its mapping (dump only).
    path: tuple[object, ...] | None = None


@dataclass(frozen=True, slots=True)
class SurrogatePair:
    """The details of one surrogate pair, available as ``record.surrogate_pair``."""

    #: ``(line, column)`` of the first ``\\u``, 1-based.
    position: tuple[int, int]
    #: The escape text as written, e.g. ``\\ud83d\\ude00``.
    escape: str
    #: The resulting code point, e.g. ``0x1F600``.
    code_point: int


def format_path(path: tuple[object, ...]) -> str:
    """A readable form of a path from the root, e.g. ``['servers'][0]``."""
    if not path:
        return "the root"
    return "".join(f"[{part!r}]" for part in path)


def _describe_cast(cast: Cast) -> str:
    if cast.direction == "load":
        line, column = cast.position or (0, 0)
        what = "key" if cast.is_key else "value"
        return (
            f"the plain {what} {cast.value!r} at line {line}, column {column} "
            f"loads as a string; YAML 1.2 would read it as {cast.type}"
        )
    type_name = getattr(cast.type, "__name__", str(cast.type))
    if cast.is_key:
        where = f"of the mapping at {format_path(cast.path or ())}"
        return f"the {type_name} key {cast.value!r} {where} is written as a string"
    where = format_path(cast.path or ())
    return f"the {type_name} value {cast.value!r} at {where} is written as a string"


class Reporter:
    """Collects the reports of one call."""

    def __init__(self) -> None:
        self._cast_warned = False
        self._pair_warned = False

    def cast(self, cast: Cast) -> None:
        message = _describe_cast(cast)
        logger.info("cast: %s", message, extra={"cast": cast})
        if not self._cast_warned:
            self._cast_warned = True
            warnings.warn(
                CastWarning(
                    f"{message} (further casts in this call are only logged, "
                    "at INFO on the 'yays' logger)"
                ),
                skip_file_prefixes=(_PACKAGE_PREFIX,),
            )

    def surrogate_pair(self, pair: SurrogatePair) -> None:
        line, column = pair.position
        message = (
            f"the surrogate pair escape {pair.escape} at line {line}, column {column} "
            f"was combined into U+{pair.code_point:04X}; other YAML processors may "
            "reject it or read it differently"
        )
        logger.info("surrogate pair: %s", message, extra={"surrogate_pair": pair})
        if not self._pair_warned:
            self._pair_warned = True
            warnings.warn(
                SurrogatePairWarning(
                    f"{message} (further pairs in this call are only logged, "
                    "at INFO on the 'yays' logger)"
                ),
                skip_file_prefixes=(_PACKAGE_PREFIX,),
            )
