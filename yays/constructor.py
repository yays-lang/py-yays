# SPDX-License-Identifier: LGPL-3.0-or-later
"""Nodes to Python data: strings and null, casts, duplicate keys (SPEC §11)."""

from __future__ import annotations

from .error import ConstructorError
from .nodes import MappingNode, Node, ScalarNode, SequenceNode
from .reader import Source
from .reporting import Cast, Reporter
from .schema import cast_type, loads_as_null

__all__ = ["construct"]


def construct(node: Node, source: Source, reporter: Reporter) -> object:
    """Build ``dict``, ``list``, ``str`` and ``None`` values from a node tree."""

    def scalar(node: ScalarNode, is_key: bool) -> str | None:
        if node.style == "":
            return None
        if node.style == "plain":
            if not is_key and loads_as_null(node.value):
                return None
            kind = cast_type(node.value, is_key)
            if kind is not None:
                reporter.cast(
                    Cast(
                        "load",
                        is_key,
                        node.value,
                        kind,
                        position=(node.line + 1, node.column + 1),
                    )
                )
        return node.value

    def build(node: Node) -> object:
        if isinstance(node, ScalarNode):
            return scalar(node, False)
        if isinstance(node, SequenceNode):
            return [build(item) for item in node.items]
        assert isinstance(node, MappingNode)
        result: dict[str, object] = {}
        first: dict[str, ScalarNode] = {}
        for key_node, value_node in node.pairs:
            key = scalar(key_node, True)
            assert key is not None
            if key in first:
                earlier = first[key]
                raise ConstructorError(
                    "while constructing a mapping",
                    source.mark(node.line, node.column),
                    f"found duplicate key {key!r} (SPEC §3.2); it first appears at "
                    f"line {earlier.line + 1}, column {earlier.column + 1}",
                    source.mark(key_node.line, key_node.column),
                )
            first[key] = key_node
            result[key] = build(value_node)
        return result

    return build(node)
