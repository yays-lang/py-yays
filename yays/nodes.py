# SPDX-License-Identifier: LGPL-3.0-or-later
"""The node classes ``compose`` returns, with the shape of PyYAML's ``yaml.nodes``
(API.md, "Nodes")."""

from __future__ import annotations

from .error import Mark

__all__ = ["CollectionNode", "MappingNode", "Node", "ScalarNode", "SequenceNode"]


class Node:
    def __init__(
        self, tag: str, value: object, start_mark: Mark | None, end_mark: Mark | None
    ) -> None:
        self.tag = tag
        self.value = value
        self.start_mark = start_mark
        self.end_mark = end_mark

    def __repr__(self) -> str:
        return f"{type(self).__name__}(tag={self.tag!r}, value={self.value!r})"


class ScalarNode(Node):
    id = "scalar"

    def __init__(
        self,
        tag: str,
        value: str,
        start_mark: Mark | None = None,
        end_mark: Mark | None = None,
        style: str | None = None,
    ) -> None:
        super().__init__(tag, value, start_mark, end_mark)
        self.style = style


class CollectionNode(Node):
    def __init__(
        self,
        tag: str,
        value: list,
        start_mark: Mark | None = None,
        end_mark: Mark | None = None,
        flow_style: bool | None = None,
    ) -> None:
        super().__init__(tag, value, start_mark, end_mark)
        self.flow_style = flow_style


class SequenceNode(CollectionNode):
    id = "sequence"


class MappingNode(CollectionNode):
    id = "mapping"
