# SPDX-License-Identifier: LGPL-3.0-or-later
"""Exceptions and marks, with PyYAML's names and hierarchy.

Existing ``except yaml.YAMLError`` clauses keep working. ``Mark.line`` and
``Mark.column`` are 0-based, as in PyYAML; messages show them 1-based.
"""

from __future__ import annotations

__all__ = [
    "ComposerError",
    "ConstructorError",
    "EmitterError",
    "Mark",
    "MarkedYAMLError",
    "ParserError",
    "ReaderError",
    "RepresenterError",
    "ResolverError",
    "ScannerError",
    "SerializerError",
    "YAMLError",
]


class Mark:
    """A position in the input: 0-based line and column, counted in code points."""

    def __init__(
        self,
        name: str,
        index: int,
        line: int,
        column: int,
        buffer: str | None = None,
        pointer: int | None = None,
    ) -> None:
        self.name = name
        self.index = index
        self.line = line
        self.column = column
        self.buffer = buffer
        self.pointer = pointer

    def get_snippet(self, indent: int = 4, max_length: int = 75) -> str | None:
        return None

    def __str__(self) -> str:
        return f'  in "{self.name}", line {self.line + 1}, column {self.column + 1}'

    def __repr__(self) -> str:
        return f"Mark({self.name!r}, line={self.line + 1}, column={self.column + 1})"


class YAMLError(Exception):
    """Base class of every error py-yays raises for bad input or data."""


class MarkedYAMLError(YAMLError):
    """An error with a position in the input."""

    def __init__(
        self,
        context: str | None = None,
        context_mark: Mark | None = None,
        problem: str | None = None,
        problem_mark: Mark | None = None,
        note: str | None = None,
    ) -> None:
        super().__init__(problem)
        self.context = context
        self.context_mark = context_mark
        self.problem = problem
        self.problem_mark = problem_mark
        self.note = note

    def __str__(self) -> str:
        lines = []
        if self.context is not None:
            lines.append(self.context)
        if self.context_mark is not None and (
            self.problem is None
            or self.problem_mark is None
            or self.context_mark.name != self.problem_mark.name
            or self.context_mark.line != self.problem_mark.line
            or self.context_mark.column != self.problem_mark.column
        ):
            lines.append(str(self.context_mark))
        if self.problem is not None:
            lines.append(self.problem)
        if self.problem_mark is not None:
            lines.append(str(self.problem_mark))
        if self.note is not None:
            lines.append(self.note)
        return "\n".join(lines)


class ReaderError(YAMLError):
    """The input is not UTF-8, or contains a character YAYS does not allow raw."""

    def __init__(
        self,
        name: str,
        position: int,
        character: int | bytes | None,
        encoding: str,
        reason: str,
        mark: Mark | None = None,
    ) -> None:
        super().__init__(reason)
        self.name = name
        self.position = position
        self.character = character
        self.encoding = encoding
        self.reason = reason
        self.mark = mark

    def __str__(self) -> str:
        if self.mark is not None:
            return f"{self.reason}\n{self.mark}"
        return f'{self.reason}\n  in "{self.name}", position {self.position}'


class ScannerError(MarkedYAMLError):
    """A malformed scalar, escape, indicator or indentation."""


class ParserError(MarkedYAMLError):
    """A malformed document structure, or a YAML feature YAYS excludes."""


class ComposerError(MarkedYAMLError):
    """Not raised by py-yays; kept so existing ``except`` clauses work."""


class ConstructorError(MarkedYAMLError):
    """The document is well-formed but its data is not allowed (duplicate keys)."""


class ResolverError(YAMLError):
    """Not raised by py-yays; kept so existing ``except`` clauses work."""


class RepresenterError(YAMLError):
    """Data that cannot be dumped as YAYS."""


class EmitterError(YAMLError):
    """Not raised by py-yays; kept so existing ``except`` clauses work."""


class SerializerError(YAMLError):
    """Not raised by py-yays; kept so existing ``except`` clauses work."""
