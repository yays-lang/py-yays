# SPDX-License-Identifier: LGPL-3.0-or-later
"""Nodes to Python data: types, YAML 1.1 differences, duplicate keys (SPEC §11)."""

from __future__ import annotations

import math
import sys
from typing import NoReturn

from .error import ConstructorError
from .reader import Source
from .reporting import Reporter, Yaml11Difference
from .schema import core_type, plain_value, yaml11_type
from .tree import MappingNode, Node, ScalarNode, SequenceNode

__all__ = ["Scalar", "construct", "construct_text"]

Scalar = str | int | float | bool | None


def construct(node: Node, source: Source, reporter: Reporter | None) -> object:
    """Build the data of a node tree, with the types of SPEC §11.2. Without a
    ``reporter`` it only checks the tree, for :func:`construct_text`, and what Python
    cannot hold is no error."""

    def fail(node: ScalarNode, problem: str) -> NoReturn:
        raise ConstructorError(None, None, problem, source.mark(node.line, node.column))

    def scalar(node: ScalarNode) -> Scalar:
        if node.style not in ("plain", ""):
            return node.value
        text = node.value
        try:
            value = plain_value(text)
        except ValueError:
            if reporter is None:
                return text
            fail(
                node,
                "this integer has more digits than Python converts "
                f"(sys.get_int_max_str_digits() is {sys.get_int_max_str_digits()}; SPEC §13.4)",
            )
        if isinstance(value, float) and math.isinf(value) and text[-1] not in "fF":
            if reporter is None:
                return text
            fail(node, f"the number {text} is too large for a Python float (SPEC §13.4)")
        if reporter is not None and node.style == "plain":
            other = yaml11_type(text)
            if other is not None:
                reporter.yaml11(
                    Yaml11Difference(
                        (node.line + 1, node.column + 1), text, other, core_type(text) or "str"
                    )
                )
        return value

    def build(node: Node) -> object:
        if isinstance(node, ScalarNode):
            return scalar(node)
        if isinstance(node, SequenceNode):
            return [build(item) for item in node.items]
        assert isinstance(node, MappingNode)
        result: dict[Scalar, object] = {}
        # Python holds 1 and True to be equal, YAYS does not (SPEC §3.2 rule 4).
        first: dict[tuple[bool, Scalar], ScalarNode] = {}
        for key_node, value_node in node.pairs:
            key = scalar(key_node)
            is_bool = isinstance(key, bool)
            earlier = same = first.get((is_bool, key))
            if earlier is None and reporter is not None:
                earlier = first.get((not is_bool, key))
            if earlier is not None:
                problem = (
                    f"found duplicate key {key!r} (SPEC §3.2); it first appears at"
                    if same is not None
                    else f"the key {key_node.value} and an earlier one are different, but Python "
                    "treats them as the same key (SPEC §3.2 rule 4); the earlier one is at"
                )
                raise ConstructorError(
                    "while constructing a mapping",
                    source.mark(node.line, node.column),
                    f"{problem} line {earlier.line + 1}, column {earlier.column + 1}",
                    source.mark(key_node.line, key_node.column),
                )
            first[is_bool, key] = key_node
            result[key] = build(value_node)
        return result

    return build(node)


def construct_text(node: Node, source: Source) -> object:
    """Build the data of a tree that :func:`construct` accepted with every scalar as
    its text, for ``BaseLoader`` (SPEC §11.1)."""
    if isinstance(node, ScalarNode):
        return node.value
    if isinstance(node, SequenceNode):
        return [construct_text(item, source) for item in node.items]
    assert isinstance(node, MappingNode)
    result: dict[str, object] = {}
    for key, value in node.pairs:
        if key.value in result:
            raise ConstructorError(
                "while constructing a mapping",
                source.mark(node.line, node.column),
                f"two keys become the same string {key.value!r} (SPEC §11.1)",
                source.mark(key.line, key.column),
            )
        result[key.value] = construct_text(value, source)
    return result
