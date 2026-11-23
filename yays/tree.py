# SPDX-License-Identifier: LGPL-3.0-or-later
"""The internal node tree produced by the parser.

These are not PyYAML's ``yaml.nodes`` (``compose`` converts them into those).
Positions are 0-based. A node starts at (``line``, ``column``) and ends just
before (``end_line``, ``end_column``); an end line at or past the last line
means the end of the stream.
"""

from __future__ import annotations

from dataclasses import dataclass, field

__all__ = ["MappingNode", "Node", "ScalarNode", "SequenceNode"]

#: Scalar styles: plain, single-quoted, double-quoted, literal, folded, and the
#: empty scalar of an absent value (SPEC §7.2 rule 7).
STYLES = ("plain", "'", '"', "|", ">", "")


@dataclass(slots=True)
class Node:
    line: int
    column: int
    end_line: int = field(default=-1, kw_only=True)
    end_column: int = field(default=-1, kw_only=True)


@dataclass(slots=True)
class ScalarNode(Node):
    value: str
    style: str


@dataclass(slots=True)
class SequenceNode(Node):
    items: list[Node] = field(default_factory=list)
    #: ``[...]`` rather than block style.
    flow: bool = field(default=False, kw_only=True)
    #: A block sequence at the indentation of its mapping key (SPEC §7.2 rule 6).
    indentless: bool = field(default=False, kw_only=True)
    #: The line of each item's ``-`` (block sequences), for round-trip mode.
    item_lines: list[int] = field(default_factory=list, kw_only=True)


@dataclass(slots=True)
class MappingNode(Node):
    pairs: list[tuple[ScalarNode, Node]] = field(default_factory=list)
    #: ``{...}`` rather than block style.
    flow: bool = field(default=False, kw_only=True)
