# SPDX-License-Identifier: LGPL-3.0-or-later
"""PyYAML-compatible Loader classes.

Every class loads YAYS the same way: PyYAML's loaders differ in which tags
they construct, and YAYS documents have no tags (DESIGN.md). Only BaseLoader
differs: it loads every scalar as a string.
"""

from __future__ import annotations

from . import core
from .nodes import Node
from .unsupported import refuse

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
    """Loads one YAYS document from ``stream``, with every scalar as its text."""

    _typed = False

    def __init__(self, stream: object, *, allow_surrogate_pairs: bool = True) -> None:
        self.stream = stream
        self.allow_surrogate_pairs = allow_surrogate_pairs
        self._done = False

    def _take(self) -> None:
        if self._done:
            raise ValueError("a YAYS stream holds exactly one document, already loaded")
        self._done = True

    def check_data(self) -> bool:
        """Whether a document is left to load (PyYAML's ``load_all`` protocol)."""
        return not self._done

    def get_data(self) -> object:
        self._take()
        return core.load(
            self.stream, allow_surrogate_pairs=self.allow_surrogate_pairs, typed=self._typed
        )

    def get_single_data(self) -> object:
        return self.get_data()

    def check_node(self) -> bool:
        """Whether a document is left to compose (PyYAML's ``compose_all`` protocol)."""
        return not self._done

    def get_node(self) -> Node:
        self._take()
        return core.compose(
            self.stream, allow_surrogate_pairs=self.allow_surrogate_pairs, typed=self._typed
        )

    def get_single_node(self) -> Node:
        return self.get_node()

    # PyYAML's extension hooks, refused as the module-level functions are.

    @classmethod
    def add_constructor(cls, *args: object, **kwds: object) -> None:
        refuse("add_constructor")

    @classmethod
    def add_multi_constructor(cls, *args: object, **kwds: object) -> None:
        refuse("add_multi_constructor")

    @classmethod
    def add_implicit_resolver(cls, *args: object, **kwds: object) -> None:
        refuse("add_implicit_resolver")

    @classmethod
    def add_path_resolver(cls, *args: object, **kwds: object) -> None:
        refuse("add_path_resolver")

    def dispose(self) -> None:
        pass


class SafeLoader(BaseLoader):
    """Loads one YAYS document from ``stream``."""

    _typed = True


class FullLoader(SafeLoader):
    pass


class Loader(SafeLoader):
    pass


class UnsafeLoader(SafeLoader):
    pass


# py-yays has no C extension; the C* names are aliases so imports keep working.
CBaseLoader = BaseLoader
CSafeLoader = SafeLoader
CFullLoader = FullLoader
CLoader = Loader
CUnsafeLoader = UnsafeLoader
