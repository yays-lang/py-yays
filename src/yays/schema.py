# SPDX-License-Identifier: LGPL-3.0-or-later
"""The scalar rules that loading and dumping share.

Each rule lives here once (IMPLEMENTING.md, "Share the scalar rules"): the
parser scans plain scalars with :func:`plain_end`, and the emitter writes a
string plain only when :func:`can_be_plain` says the parser reads it back as
that string.
"""

from __future__ import annotations

import re

__all__ = [
    "FLOW_INDICATORS",
    "INDICATORS",
    "NOT_ALLOWED_RAW",
    "WHITE",
    "can_be_plain",
    "cast_type",
    "core_type",
    "is_marker",
    "loads_as_null",
    "plain_end",
    "plain_first_ok",
]

#: Whitespace: space and tab only (SPEC §1.2).
WHITE = " \t"

#: Indicator characters (SPEC §9.1 rule 2).
INDICATORS = frozenset("-?:,[]{}#&*!|>'\"%@`")

#: Flow indicators (SPEC §9.1 rule 4).
FLOW_INDICATORS = frozenset(",[]{}")

#: A character that may not appear raw: outside ``c-printable``, or U+FEFF
#: (SPEC §4.1, §4.2). Line breaks are allowed here; callers handle them.
NOT_ALLOWED_RAW = re.compile(
    r"[^\t\n\r\x20-\x7e\x85\xa0-\U0000D7FF\U0000E000-\U0000FEFE\U0000FF00-\U0000FFFD\U00010000-\U0010ffff]"
)

# Core schema patterns, YAML 1.2.2 §10.3.2, tried in this order (SPEC §11.2).
# [0-9] rather than \d, which also matches non-ASCII digits.
_NULL = re.compile(r"null|Null|NULL|~")
_BOOL = re.compile(r"true|True|TRUE|false|False|FALSE")
_INT = re.compile(r"[-+]?[0-9]+|0o[0-7]+|0x[0-9a-fA-F]+")
_FLOAT = re.compile(
    r"[-+]?(?:\.[0-9]+|[0-9]+(?:\.[0-9]*)?)(?:[eE][-+]?[0-9]+)?"
    r"|[-+]?(?:\.inf|\.Inf|\.INF)"
    r"|\.nan|\.NaN|\.NAN"
)


def core_type(text: str) -> str | None:
    """The type the YAML 1.2 core schema gives a plain scalar, or None for a string.

    Returns ``"null"``, ``"bool"``, ``"int"`` or ``"float"``. The first matching
    row wins, so ``"1"`` is an int (SPEC §11.2).
    """
    if text == "" or _NULL.fullmatch(text):
        return "null"
    if _BOOL.fullmatch(text):
        return "bool"
    if _INT.fullmatch(text):
        return "int"
    if _FLOAT.fullmatch(text):
        return "float"
    return None


def loads_as_null(text: str) -> bool:
    """Whether a plain scalar with this text loads as null in a value position.

    Keys never load as null (SPEC §2.2, §9.5 rule 4).
    """
    return text == "" or _NULL.fullmatch(text) is not None


def cast_type(text: str, is_key: bool) -> str | None:
    """The core type that makes a plain scalar a cast, or None (SPEC §11.2).

    A null value is not a cast, but a null-like key is.
    """
    kind = core_type(text)
    if kind == "null" and not is_key:
        return None
    return kind


def _plain_safe(char: str, flow: bool) -> bool:
    return char not in WHITE and not (flow and char in FLOW_INDICATORS)


def plain_first_ok(text: str, index: int, flow: bool) -> bool:
    """Whether a plain scalar may start at ``text[index]`` (SPEC §9.1 rule 2)."""
    char = text[index]
    if char in WHITE:
        return False
    if char not in INDICATORS:
        return True
    if char in "-?:":
        following = text[index + 1] if index + 1 < len(text) else ""
        return following != "" and _plain_safe(following, flow)
    return False


def plain_end(text: str, index: int, flow: bool) -> int:
    """Scan a single-line plain scalar that starts at ``text[index]``.

    The first character must already have passed :func:`plain_first_ok`.
    Returns the index just after its last non-whitespace character. Scanning
    stops at ``: `` (or ``:`` at the end of the line), at `` #``, at the end of
    the line, and, inside flow collections, at ``,[]{}`` and at ``:`` followed
    by one of them (SPEC §9.1 rules 3–5).
    """
    length = len(text)
    end = index + 1
    j = index + 1
    while j < length:
        char = text[j]
        if char in WHITE:
            j += 1
            continue
        if char == ":":
            following = text[j + 1] if j + 1 < length else ""
            if following == "" or not _plain_safe(following, flow):
                break
        elif char == "#":
            if text[j - 1] in WHITE:
                break
        elif flow and char in FLOW_INDICATORS:
            break
        j += 1
        end = j
    return end


def is_marker(line: str, marker: str | None = None) -> bool:
    """Whether a line is a document marker, ``---`` or ``...`` (SPEC §6.2 rule 4)."""
    if marker is None:
        return is_marker(line, "---") or is_marker(line, "...")
    return line.startswith(marker) and (len(line) == 3 or line[3] in WHITE)


def can_be_plain(text: str, flow: bool = False) -> bool:
    """Whether the parser reads ``text`` written plain back as exactly ``text``.

    ``flow`` selects the rules inside a flow collection. This does not check
    whether the scalar loads as null (:func:`loads_as_null`) or whether a
    dumper prefers to quote it.
    """
    if not text or text[0] in WHITE or text[-1] in WHITE:
        return False
    if "\n" in text or "\r" in text or NOT_ALLOWED_RAW.search(text):
        return False
    if not plain_first_ok(text, 0, flow):
        return False
    if plain_end(text, 0, flow) != len(text) or text.endswith(":"):
        return False
    return not is_marker(text)
