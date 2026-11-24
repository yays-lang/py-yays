# SPDX-License-Identifier: LGPL-3.0-or-later
"""Input: decoding, character checks, lines and positions (SPEC §4)."""

from __future__ import annotations

import re
from dataclasses import dataclass

from .error import Mark, ReaderError
from .schema import NOT_ALLOWED_RAW

__all__ = ["Source", "read"]

_LONE_CR = re.compile(r"\r(?!\n)")


@dataclass(slots=True)
class Source:
    """A checked document, split into lines.

    ``text`` has the byte order mark removed, so column 1 is the first
    character after it (SPEC Appendix B, Q12 provisional answer).
    """

    name: str
    text: str
    #: The lines, without their line breaks (LF or CRLF).
    lines: list[str]
    #: The index in ``text`` where each line starts, plus one past the end.
    offsets: list[int]
    #: Whether the input began with a byte order mark (removed from ``text``).
    bom: bool = False

    def mark(self, line: int, column: int) -> Mark:
        if line >= len(self.lines):
            line = len(self.lines)
            column = 0
        return Mark(self.name, self.offsets[line] + column, line, column)

    def end_mark(self) -> Mark:
        """The end of the stream: after the last line break, or after the last
        character of a last line that has none."""
        lines = self.lines
        if self.text == "" or self.text.endswith("\n"):
            return Mark(self.name, len(self.text), len(lines), 0)
        return Mark(self.name, len(self.text), len(lines) - 1, len(lines[-1]))


def _position(text: str, index: int) -> tuple[int, int]:
    line = text.count("\n", 0, index)
    column = index - (text.rfind("\n", 0, index) + 1)
    return line, column


def _decode(data: bytes, name: str) -> str:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")) or b"\x00" in data[:4]:
        raise ReaderError(
            name,
            0,
            None,
            "utf-8",
            "YAYS documents must be encoded in UTF-8 (SPEC §4.1); "
            "this input looks like UTF-16 or UTF-32",
            Mark(name, 0, 0, 0),
        )
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as error:
        prefix = data[: error.start].decode("utf-8")
        if prefix.startswith("\U0000feff"):
            prefix = prefix[1:]
        line, column = _position(prefix, len(prefix))
        raise ReaderError(
            name,
            error.start,
            data[error.start : error.start + 1],
            "utf-8",
            f"invalid UTF-8 byte 0x{data[error.start]:02X} "
            "(YAYS documents must be encoded in UTF-8, SPEC §4.1)",
            Mark(name, len(prefix), line, column),
        ) from None


def read(stream: object) -> Source:
    """Read a ``str``, ``bytes`` or file object and check its characters."""
    if isinstance(stream, str):
        name, data = "<unicode string>", stream
    elif isinstance(stream, (bytes, bytearray, memoryview)):
        name, data = "<byte string>", bytes(stream)
    elif callable(getattr(stream, "read", None)):
        name = getattr(stream, "name", "<file>")
        if not isinstance(name, str):
            name = "<file>"
        data = stream.read()  # type: ignore[attr-defined]
        if isinstance(data, (bytearray, memoryview)):
            data = bytes(data)
        if not isinstance(data, (str, bytes)):
            raise TypeError("the stream's read() must return str or bytes")
    else:
        raise TypeError(
            f"cannot load from {type(stream).__name__}: expected str, bytes or a file object"
        )

    text = _decode(data, name) if isinstance(data, bytes) else data
    bom = text.startswith("\U0000feff")
    if bom:
        text = text[1:]

    bad = NOT_ALLOWED_RAW.search(text)
    if bad is not None:
        index = bad.start()
        code = ord(bad.group())
        if code == 0xFEFF:
            reason = (
                "a byte order mark (U+FEFF) is only permitted at the start of the "
                "document (SPEC §4.1)"
            )
        elif 0xD800 <= code <= 0xDFFF:
            reason = f"U+{code:04X} is a lone surrogate, not a character (SPEC §4.2)"
        else:
            reason = (
                f"the character U+{code:04X} is not permitted raw (SPEC §4.2); "
                "write it as an escape in a double-quoted scalar"
            )
        line, column = _position(text, index)
        raise ReaderError(name, index, code, "utf-8", reason, Mark(name, index, line, column))

    cr = _LONE_CR.search(text)
    if cr is not None:
        index = cr.start()
        line, column = _position(text, index)
        raise ReaderError(
            name,
            index,
            0x0D,
            "utf-8",
            "a carriage return (U+000D) must be followed by a line feed (SPEC §4.3)",
            Mark(name, index, line, column),
        )

    pieces = text.split("\n")
    if pieces[-1] == "":
        pieces.pop()
    lines = []
    offsets = []
    offset = 0
    for piece in pieces:
        offsets.append(offset)
        offset += len(piece) + 1
        lines.append(piece[:-1] if piece.endswith("\r") else piece)
    offsets.append(len(text))
    return Source(name, text, lines, offsets, bom)
