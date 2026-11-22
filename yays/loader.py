# SPDX-License-Identifier: LGPL-3.0-or-later
"""PyYAML-compatible Loader classes.

Every class loads YAYS the same way: PyYAML's loaders differ in which tags
they construct, and YAYS documents have no tags (DESIGN.md).
"""

from __future__ import annotations

from . import core

__all__ = [
    "BaseLoader",
    "CBaseLoader",
    "CFullLoader",
    "CLoader",
    "CSafeLoader",
    "CUnsafeLoader",
    "FullLoader",
    "Loader",
    "SafeLoader",
    "UnsafeLoader",
]


class BaseLoader:
    """Loads one YAYS document from ``stream``."""

    def __init__(self, stream: object, *, allow_surrogate_pairs: bool = True) -> None:
        self.stream = stream
        self.allow_surrogate_pairs = allow_surrogate_pairs
        self._done = False

    def check_data(self) -> bool:
        """Whether a document is left to load (PyYAML's ``load_all`` protocol)."""
        return not self._done

    def get_data(self) -> object:
        if self._done:
            raise ValueError("a YAYS stream holds exactly one document, already loaded")
        self._done = True
        return core.load(self.stream, allow_surrogate_pairs=self.allow_surrogate_pairs)

    def get_single_data(self) -> object:
        return self.get_data()

    def dispose(self) -> None:
        pass


class SafeLoader(BaseLoader):
    pass


class FullLoader(BaseLoader):
    pass


class Loader(BaseLoader):
    pass


class UnsafeLoader(BaseLoader):
    pass


# py-yays has no C extension; the C* names are aliases so imports keep working.
CBaseLoader = BaseLoader
CSafeLoader = SafeLoader
CFullLoader = FullLoader
CLoader = Loader
CUnsafeLoader = UnsafeLoader
