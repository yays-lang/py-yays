# SPDX-License-Identifier: LGPL-3.0-or-later
"""Shared test helpers. Tests cite the spec rule they check (SPEC §n rule m)."""

from __future__ import annotations

import logging
import warnings
from collections.abc import Iterator
from contextlib import contextmanager

import pytest

import yays


def load(text: object, **kwds: object) -> object:
    """Load, ignoring surrogate-pair warnings."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", yays.SurrogatePairWarning)
        return yays.safe_load(text, **kwds)


def dump(data: object, **kwds: object) -> str:
    """Dump, ignoring cast warnings."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", yays.CastWarning)
        return yays.safe_dump(data, **kwds)


def typed(value: object, in_order: bool = True) -> object:
    """``value`` with every scalar as its type and text, since Python holds ``1``,
    ``1.0`` and ``True`` to be equal and NaN to differ from itself. The order of keys
    counts unless ``in_order`` is false."""
    if isinstance(value, dict):
        pairs = [(typed(k), typed(v, in_order)) for k, v in value.items()]
        return pairs if in_order else sorted(pairs, key=repr)
    if isinstance(value, (list, tuple)):
        return [typed(item, in_order) for item in value]
    return (type(value).__name__, repr(value))


def plain(value: object) -> object:
    """``value`` as built-in types, so that what a round-trip dump writes is checked
    against the data itself, not against another round-trip dump."""
    if isinstance(value, dict):
        return {plain(key): plain(item) for key, item in value.items()}
    if isinstance(value, list):
        return [plain(item) for item in value]
    return str(value) if isinstance(value, str) else value


def rejects(
    text: object, match: str, cls: type[Exception] = yays.YAMLError, **kwds: object
) -> Exception:
    """Assert that loading ``text`` fails with ``cls`` and a message matching ``match``."""
    with pytest.raises(cls, match=match) as info:
        load(text, **kwds)
    return info.value


class _Collector(logging.Handler):
    def __init__(self) -> None:
        super().__init__(logging.INFO)
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)


@contextmanager
def reports() -> Iterator[tuple[list[warnings.WarningMessage], list[logging.LogRecord]]]:
    """Collect the warnings and the ``yays`` log records of the enclosed calls."""
    logger = logging.getLogger("yays")
    handler = _Collector()
    old_level = logger.level
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    try:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            yield caught, handler.records
    finally:
        logger.removeHandler(handler)
        logger.setLevel(old_level)
