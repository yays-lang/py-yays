# SPDX-License-Identifier: LGPL-3.0-or-later
"""String subclasses that remember a scalar's style in round-trip mode, with
ruamel.yaml's names (API.md, "Round-trip mode")."""

from __future__ import annotations

__all__ = [
    "DoubleQuotedScalarString",
    "FoldedScalarString",
    "LiteralScalarString",
    "ScalarString",
    "SingleQuotedScalarString",
]


class ScalarString(str):
    """A ``str`` written in a given style when it can be."""

    #: The style: ``|``, ``>``, ``'`` or ``"``.
    style = ""


class LiteralScalarString(ScalarString):
    style = "|"


class FoldedScalarString(ScalarString):
    """A folded block scalar. ``fold_lines`` holds its content lines as loaded,
    so an unchanged value is folded where it was; the dumper checks they still
    fold to the value before using them."""

    style = ">"
    fold_lines: list[str | None] | None = None


class SingleQuotedScalarString(ScalarString):
    style = "'"


class DoubleQuotedScalarString(ScalarString):
    style = '"'
