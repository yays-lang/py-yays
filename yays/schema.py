# SPDX-License-Identifier: LGPL-3.0-or-later
"""The scalar rules that loading and dumping share.

Each rule lives here once (IMPLEMENTING.md, "Share the scalar rules"): the
parser scans plain scalars with :func:`plain_end`, and the emitter writes a
string plain only when :func:`can_be_plain` says the parser reads it back as
that string.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable

__all__ = [
    "FLOW_INDICATORS",
    "INDICATORS",
    "NOT_ALLOWED_RAW",
    "WHITE",
    "can_be_plain",
    "core_type",
    "in_key_order",
    "is_marker",
    "plain_end",
    "plain_first_ok",
    "plain_value",
    "scalar_text",
    "yaml11_type",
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


#: The first characters of plain scalars that YAYS or YAML 1.1 gives a type: most
#: strings start with another, and need no pattern.
_TYPED_START = frozenset("0123456789+-.~<=nNtTfFyYoO")


def core_type(text: str) -> str | None:
    """The type the YAML 1.2 core schema gives a plain scalar, or None for a string.

    Returns ``"null"``, ``"bool"``, ``"int"`` or ``"float"``. The first matching
    row wins, so ``"1"`` is an int (SPEC §11.2).
    """
    if text == "":
        return "null"
    if text[0] not in _TYPED_START:
        return None
    if _NULL.fullmatch(text):
        return "null"
    if _BOOL.fullmatch(text):
        return "bool"
    if _INT.fullmatch(text):
        return "int"
    if _FLOAT.fullmatch(text):
        return "float"
    return None


def plain_value(text: str) -> str | int | float | bool | None:
    """The value of a plain scalar (SPEC §11.2). Raises ValueError for an integer
    with more digits than Python converts to or from decimal; a number too large for a
    float gives infinity, which the constructor refuses."""
    kind = core_type(text)
    if kind == "null":
        return None
    if kind == "bool":
        return text[0] in "tT"
    if kind == "int":
        base = {"0o": 8, "0x": 16}.get(text[:2])
        if base is None:
            return int(text)
        value = int(text[2:], base)
        str(value)  # what cannot be written in decimal could not be dumped
        return value
    if kind == "float":
        if text[-1] in "nN":
            return math.nan  # one object, so that a dict finds it as a key
        # Python writes infinity without YAML's leading ".".
        return float(text.replace(".", "") if text[-1] in "fF" else text)
    return text


# The types PyYAML's YAML 1.1 resolver gives plain scalars (SPEC §11.3).
_YAML11 = {
    "bool": re.compile(
        r"yes|Yes|YES|no|No|NO|true|True|TRUE|false|False|FALSE|on|On|ON|off|Off|OFF"
    ),
    "int": re.compile(
        r"[-+]?0b[01_]+|[-+]?0[0-7_]+|[-+]?(?:0|[1-9][0-9_]*)|[-+]?0x[0-9a-fA-F_]+"
        r"|[-+]?[1-9][0-9_]*(?::[0-5]?[0-9])+"
    ),
    "float": re.compile(
        r"[-+]?[0-9][0-9_]*\.[0-9_]*(?:[eE][-+][0-9]+)?|\.[0-9][0-9_]*(?:[eE][-+][0-9]+)?"
        r"|[-+]?[0-9][0-9_]*(?::[0-5]?[0-9])+\.[0-9_]*"
        r"|[-+]?(?:\.inf|\.Inf|\.INF)|\.nan|\.NaN|\.NAN"
    ),
    "timestamp": re.compile(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}"
        r"|[0-9]{4}-[0-9]{1,2}-[0-9]{1,2}(?:[Tt]|[ \t]+)[0-9]{1,2}:[0-9]{2}:[0-9]{2}"
        r"(?:\.[0-9]*)?(?:[ \t]*(?:Z|[-+][0-9]{1,2}(?::[0-9]{2})?))?"
    ),
    "merge": re.compile(r"<<"),
    "value": re.compile(r"="),
}
_LEADING_ZERO = re.compile(r"[-+]?0[0-7]+")


def yaml11_type(text: str) -> str | None:
    """The type YAML 1.1 gives a plain scalar, if it reads it differently, with
    another type or another value (SPEC §11.3); otherwise None."""
    if text[:1] not in _TYPED_START:
        return None
    kind = core_type(text)
    if kind == "null":
        return None
    other = next((name for name, pattern in _YAML11.items() if pattern.fullmatch(text)), "str")
    if other != (kind or "str"):
        return other
    if kind == "int" and _LEADING_ZERO.fullmatch(text) and int(text, 8) != int(text):
        return other
    return None


def scalar_text(value: int | float | bool | None) -> str:
    """The plain text of a value that is not a string (SPEC §12.1, §12.2)."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if math.isnan(value):
        return ".nan"
    if math.isinf(value):
        return ".inf" if value > 0 else "-.inf"
    text = repr(value)
    # YAML 1.1 reads "1e+16" as a string and "1.0e+16" as a float.
    return text if "." in text else text.replace("e", ".0e")


def in_key_order(keys: Iterable[object]) -> list[object]:
    """Keys as ``sort_keys`` orders them: by value, or by their text where Python
    cannot compare them (API.md, "Keyword arguments")."""
    keys = list(keys)
    try:
        return sorted(keys)  # type: ignore[type-var]
    except TypeError:
        return sorted(keys, key=lambda key: key if isinstance(key, str) else scalar_text(key))  # type: ignore[arg-type]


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
    whether it has another type (:func:`core_type`, :func:`yaml11_type`).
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
