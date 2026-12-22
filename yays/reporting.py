# SPDX-License-Identifier: LGPL-3.0-or-later
"""Reports of casts, surrogate pairs and YAML 1.1 differences: a log record each,
and for the first two one warning per call.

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
    "Yaml11Difference",
    "format_path",
    "logger",
]

#: The package logger. Every report is logged here at INFO.
logger = logging.getLogger("yays")

# Frames in this package are skipped, so warnings point at the caller's line.
_PACKAGE_PREFIX = os.path.dirname(os.path.abspath(__file__)) + os.sep


class CastWarning(UserWarning):
    """A mapping key was written as a string in json mode (SPEC §12.3)."""


class SurrogatePairWarning(UserWarning):
    """A ``\\u`` surrogate pair escape was combined into one character (SPEC §11.5)."""


@dataclass(frozen=True, slots=True)
class Cast:
    """A key cast to a string, available as ``record.cast`` on its log record."""

    #: Keys and indexes from the root to the key's mapping.
    path: tuple[object, ...]
    #: The original key and its type.
    key: object
    type: type


@dataclass(frozen=True, slots=True)
class Yaml11Difference:
    """A plain scalar that YAML 1.1 reads differently, available as
    ``record.yaml11``."""

    #: ``(line, column)``, 1-based, columns in code points.
    position: tuple[int, int]
    #: The scalar as written.
    text: str
    #: Its type in YAML 1.1, and the type it loaded as (``"str"``, ``"int"``, ...).
    yaml11_type: str
    type: str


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


class Reporter:
    """Collects the reports of one call."""

    def __init__(self) -> None:
        self._cast_warned = False
        self._pair_warned = False

    def cast(self, cast: Cast) -> None:
        message = (
            f"the {cast.type.__name__} key {cast.key!r} of the mapping at "
            f"{format_path(cast.path)} is written as a string"
        )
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

    def yaml11(self, found: Yaml11Difference) -> None:
        line, column = found.position
        if found.yaml11_type == found.type:
            other = "with another value"
        else:
            other = f"as {found.yaml11_type}"
        logger.info(
            "YAML 1.1: %r at line %d, column %d loads as %s; YAML 1.1 reads it %s",
            found.text,
            line,
            column,
            found.type,
            other,
            extra={"yaml11": found},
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
