# SPDX-License-Identifier: LGPL-3.0-or-later
"""The internal node tree produced by the parser.

These are not PyYAML's ``yaml.nodes``. Positions are 0-based.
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


@dataclass(slots=True)
class ScalarNode(Node):
    value: str
    style: str


@dataclass(slots=True)
class SequenceNode(Node):
    items: list[Node] = field(default_factory=list)


@dataclass(slots=True)
class MappingNode(Node):
    pairs: list[tuple[ScalarNode, Node]] = field(default_factory=list)
