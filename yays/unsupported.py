# SPDX-License-Identifier: LGPL-3.0-or-later
"""The parts of PyYAML's API that py-yays refuses, and why (API.md, "Not
supported"; DESIGN.md, "No extension hooks, and `compose` as the only low-level
API")."""

from __future__ import annotations

from typing import NoReturn

__all__ = ["refuse"]

_NO_TAGS = "YAYS has no tags, and constructors would bring back typed scalars (SPEC §3.1, §11.1)"
_ACCEPTED = (
    "the dumper writes only str, int, float, bool, None, dict, list and tuple; "
    "convert other values first (SPEC §12.1)"
)
_NO_EVENTS = (
    "py-yays's parser does not produce PyYAML's tokens or events; "
    "use compose for the node tree (API.md)"
)

REASONS = {
    "add_implicit_resolver": "YAYS loads every scalar except null as a string (SPEC §11.1)",
    "add_path_resolver": "YAYS has no tags to resolve (SPEC §3.1)",
    "add_constructor": _NO_TAGS,
    "add_multi_constructor": _NO_TAGS,
    "add_representer": _ACCEPTED,
    "add_multi_representer": _ACCEPTED,
    "scan": _NO_EVENTS,
    "parse": _NO_EVENTS,
    "emit": _NO_EVENTS,
    "serialize": "py-yays dumps Python data, not nodes; use dump (API.md)",
    "serialize_all": "py-yays dumps Python data, not nodes; use dump (API.md)",
}


def refuse(name: str) -> NoReturn:
    raise NotImplementedError(f"{name} is not supported: {REASONS[name]}")
