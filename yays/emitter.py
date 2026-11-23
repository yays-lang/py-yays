# SPDX-License-Identifier: LGPL-3.0-or-later
"""Write a represented tree as YAYS text, in yays or json mode (SPEC §12.4–§12.6)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .comments import Entry, Eol, Format, Line
from .error import RepresenterError
from .parser import MAX_KEY_LENGTH, Parser
from .representer import Tree
from .scalarstring import (
    DoubleQuotedScalarString,
    FoldedScalarString,
    LiteralScalarString,
    SingleQuotedScalarString,
)
from .schema import NOT_ALLOWED_RAW, can_be_plain, core_type

#: Round-trip mode's comments and styles: for the id of each collection in the
#: tree, its format and its entries (by key for a mapping, by index for a sequence).
Formats = dict[int, tuple[Format, Any]]

fold = Parser._fold

__all__ = ["EmitOptions", "emit"]

# Short escapes in double-quoted scalars, yays mode (SPEC §9.3 rule 2).
_YAYS_ESCAPES = {
    "\x00": "\\0",
    "\x07": "\\a",
    "\x08": "\\b",
    "\t": "\\t",
    "\n": "\\n",
    "\x0b": "\\v",
    "\x0c": "\\f",
    "\r": "\\r",
    "\x1b": "\\e",
    '"': '\\"',
    "\\": "\\\\",
    "\x85": "\\N",
    "\U00002028": "\\L",
    "\U00002029": "\\P",
}

# Escapes JSON and YAML share (SPEC §12.6 rule 4).
_JSON_ESCAPES = {
    '"': '\\"',
    "\\": "\\\\",
    "\x08": "\\b",
    "\x0c": "\\f",
    "\n": "\\n",
    "\r": "\\r",
    "\t": "\\t",
}

# Characters YAML 1.1 reads as line breaks; always escaped (SPEC §12.4 rule 10).
_YAML11_BREAKS = frozenset("\x85\U00002028\U00002029")


@dataclass(frozen=True, slots=True)
class EmitOptions:
    mode: str = "yays"
    indent: int | None = None
    default_flow_style: bool | None = False
    default_style: str | None = None
    allow_unicode: bool = False
    quote_typed_strings: bool = False
    explicit_start: bool = False
    explicit_end: bool = False
    width: float = 80
    #: ruamel.yaml's layout (map_indent, sequence_indent, sequence_dash_offset),
    #: for ``YAML()``; None for PyYAML's, from ``indent`` (API.md, "ruamel.yaml").
    layout: tuple[int, int, int] | None = None


def _key_length_check(written: str) -> str:
    if len(written) > MAX_KEY_LENGTH:
        raise RepresenterError(
            f"a key would be {len(written)} characters long as written; YAYS keys are "
            f"limited to {MAX_KEY_LENGTH} (SPEC §12.4 rule 6): {written[:40]}..."
        )
    return written


class _YaysEmitter:
    def __init__(self, options: EmitOptions, formats: Formats | None = None) -> None:
        self.options = options
        #: Round-trip mode: the comments and styles of each collection, by the id
        #: of the collection in the tree (``representer.represent``).
        self.formats = formats or {}
        #: Where the last block scalar ended: (index of the line after it in the
        #: output, the column its lines start at, whether it keeps trailing breaks).
        self.after_block: tuple[int, int, bool] | None = None
        indent = options.indent
        self.step = indent if isinstance(indent, int) and 1 < indent < 10 else 2
        #: ruamel.yaml writes a scalar or flow item at its item column; PyYAML one
        #: space after its '-'.
        self.item_at_column = options.layout is not None
        if options.layout is not None:
            self.map_indent, self.seq_indent, self.dash_offset = options.layout
            self.step = self.map_indent
        else:
            # PyYAML's layout: ruamel.yaml's with no offset, except that a scalar
            # item follows its '-' after one space (see ``item``).
            self.map_indent, self.seq_indent, self.dash_offset = self.step, self.step, 0
        width = options.width
        # PyYAML's rule: a width of at most twice the indentation means 80.
        self.width = width if width and width > 2 * self.step else 80

    # -- scalars ------------------------------------------------------------------

    def _raw_ok(self, char: str) -> bool:
        """Whether a character may be written unescaped outside double quotes."""
        if char in "\t\r\n" or char in _YAML11_BREAKS or NOT_ALLOWED_RAW.match(char):
            return False
        return self.options.allow_unicode or char <= "\x7e"

    def double_quoted(self, text: str) -> str:
        allow_unicode = self.options.allow_unicode
        out = ['"']
        for char in text:
            escape = _YAYS_ESCAPES.get(char)
            if escape is not None:
                out.append(escape)
            elif NOT_ALLOWED_RAW.match(char) or (not allow_unicode and char > "\x7e"):
                code = ord(char)
                if code == 0xA0:
                    out.append("\\_")
                elif code <= 0xFF:
                    out.append(f"\\x{code:02X}")
                elif code <= 0xFFFF:
                    out.append(f"\\u{code:04X}")
                else:
                    out.append(f"\\U{code:08X}")
            else:
                out.append(char)
        out.append('"')
        return "".join(out)

    def scalar(self, text: str | None, flow: bool) -> str:
        """Write a scalar in a single-line position: a key, a flow entry, or a
        block value that is not written as a block scalar."""
        if text is None:
            return "null"
        style = self.options.default_style
        if isinstance(text, DoubleQuotedScalarString):
            style = '"'
        elif isinstance(text, SingleQuotedScalarString):
            style = "'"
        if style == '"':
            return self.double_quoted(text)
        raw = all(self._raw_ok(char) for char in text)
        # Inside flow collections, YAML 1.1 processors end a plain scalar at any
        # "?" and reject one that starts with ":" (SPEC §12.4 rule 10).
        yaml11_safe = not (flow and ("?" in text or text.startswith(":")))
        if style is None and raw and yaml11_safe and can_be_plain(text, flow):
            kind = core_type(text)
            if kind != "null" and not (self.options.quote_typed_strings and kind is not None):
                return text
        if raw:
            return "'" + text.replace("'", "''") + "'"
        return self.double_quoted(text)

    def literal(self, text: str, n: int, content_indent: int) -> tuple[str, list[str]] | None:
        """A literal block scalar for ``text`` whose parent has indentation ``n``
        (-1 at the root) and whose lines start at ``content_indent``, as its header
        and content lines, or None if one cannot represent it."""
        if not all(char in "\n\t" or self._raw_ok(char) for char in text):
            return None
        trailing = len(text) - len(text.rstrip("\n"))
        body = text[: len(text) - trailing].split("\n")
        first = next((i for i, line in enumerate(body) if line.strip(" ")), None)
        if first is None:
            return None
        indicator = ""
        if body[first].startswith(" ") or any(body[:first]):
            if n < 0:
                # At the root, YAML 1.2 counts the indicator from indentation -1 and
                # PyYAML from 0 (SPEC §12.4 rule 10); write double quotes instead.
                return None
            amount = content_indent - n
            if amount > 9:
                content_indent = n + 9
                amount = 9
            indicator = str(amount)
        chomping = "-" if trailing == 0 else ("" if trailing == 1 else "+")
        lines = body + [""] * max(trailing - 1, 0)
        pad = " " * content_indent
        return "|" + indicator + chomping, [pad + line if line else "" for line in lines]

    def folded(self, text: str, n: int, content_indent: int) -> tuple[str, list[str]] | None:
        """A folded block scalar for ``text`` whose parent has indentation ``n``, or
        None where folding it would need more than the simple rules (DESIGN.md,
        "`default_style='>'` writes folded block scalars")."""
        kept = self.folded_as_loaded(text, content_indent)
        if kept is not None:
            return kept
        if "\t" in text or text.startswith("\n") or self.literal(text, n, content_indent) is None:
            return None
        trailing = len(text) - len(text.rstrip("\n"))
        segments = text[: len(text) - trailing].split("\n")
        if any(seg != seg.strip(" ") for seg in segments):
            return None
        pad = " " * content_indent
        lines: list[str] = []
        for index, seg in enumerate(segments):
            if index:
                lines.append("")  # one empty line per line break between content lines
            if seg:
                lines.append(pad)
                for i, char in enumerate(seg):
                    # No segment starts or ends with a space (checked above), so a space
                    # here has a neighbour on both sides.
                    single = char == " " and seg[i - 1] != " " and seg[i + 1] != " "
                    if single and len(lines[-1]) > self.width:
                        lines.append(pad)
                    else:
                        lines[-1] += char
        chomping = "-" if trailing == 0 else ("" if trailing == 1 else "+")
        return ">" + chomping, lines + [""] * max(trailing - 1, 0)

    def folded_as_loaded(self, text: str, content_indent: int) -> tuple[str, list[str]] | None:
        """A folded scalar's lines as they were loaded, while they still fold to
        its text (API.md, "Round-trip mode")."""
        lines = getattr(text, "fold_lines", None)
        if not lines or not all(line is None or all(map(self._raw_ok, line)) for line in lines):
            return None
        body = text.rstrip("\n")
        if fold(lines) != body:
            return None
        trailing = len(text) - len(body)
        chomping = "-" if trailing == 0 else ("" if trailing == 1 else "+")
        pad = " " * content_indent
        out = [pad + line if line else "" for line in lines]
        return ">" + chomping, out + [""] * max(trailing - 1, 0)

    def block_scalar_or_inline(
        self, text: str | None, n: int, content_indent: int
    ) -> tuple[str, list[str]]:
        """Write a block-context value: one inline string, or a header and lines
        starting at ``content_indent``."""
        if text is not None:
            style = self.options.default_style
            if isinstance(text, (LiteralScalarString, FoldedScalarString)):
                style = text.style
            # Plain and single-quoted scalars cannot hold a line break, so a
            # multi-line string is written literal unless double quotes are asked for.
            if style in ("|", ">") or (style != '"' and "\n" in text):
                block = (
                    self.folded(text, n, content_indent) if style == ">" else None
                ) or self.literal(text, n, content_indent)
                if block is not None:
                    return block
        return self.scalar(text, flow=False), []

    def key(self, text: str, flow: bool) -> str:
        return _key_length_check(self.scalar(text, flow))

    # -- collections ------------------------------------------------------------------

    def use_flow(self, value: dict | list) -> bool:
        kept = self.formats.get(id(value))
        if kept is not None and kept[0].flow is not None:
            return kept[0].flow
        style = self.options.default_flow_style
        if style is None:
            items = value.values() if isinstance(value, dict) else value
            return all(item is None or isinstance(item, str) for item in items)
        return bool(style)

    def flow(self, value: Tree, head: str, base: int) -> list[str]:
        """Write ``value`` in flow style after ``head`` (the start of its first line),
        as lines, wrapped at the width as PyYAML wraps them (DESIGN.md, "Flow
        collections wrap at `width`"). ``base`` is the indentation of the enclosing
        block collection, 0 at the root; each flow level adds one step."""
        lines = [head]

        def entry_break(indent: int) -> bool:
            if len(lines[-1]) > self.width:
                lines.append(" " * indent)
                return True
            return False

        def write(node: Tree, indent: int) -> None:
            if isinstance(node, (dict, list)) and node:
                inner = indent + self.step
                lines[-1] += "{" if isinstance(node, dict) else "["
                items = node.items() if isinstance(node, dict) else enumerate(node)
                for index, (key, item) in enumerate(items):
                    if index:
                        lines[-1] += ","
                    if not entry_break(inner) and index:
                        lines[-1] += " "
                    if isinstance(node, dict):
                        lines[-1] += f"{self.key(key, True)}: "
                    write(item, inner)
                lines[-1] += "}" if isinstance(node, dict) else "]"
            elif isinstance(node, (dict, list)):
                lines[-1] += "{}" if isinstance(node, dict) else "[]"
            else:
                lines[-1] += self.scalar(node, flow=True)

        write(value, base)
        return lines

    # -- comments (round-trip mode) -------------------------------------------------

    def block_lines(self, head: str, lines: list[str], out: list[str], indent: int) -> None:
        """Append a block scalar's lines and remember where it ended."""
        out.extend(lines)
        if lines or head[:1] in ("|", ">"):
            self.after_block = (len(out), indent, "+" in head)

    def comment_lines(self, lines: list[Line], base: int, out: list[str]) -> None:
        """Write comment and blank lines, each at its column relative to ``base``
        (or absolute), never left of column 0. Right after a block scalar, a
        comment line goes left of the scalar's lines and a keep scalar gets no
        blank lines, so neither is read as part of it (API.md, "Dumping")."""
        guard = self.after_block if self.after_block and self.after_block[0] == len(out) else None
        for line in lines:
            if not line.text:
                if guard is not None and guard[2]:
                    continue
                out.append("")
                if guard is not None:
                    guard = (len(out), guard[1], guard[2])
                continue
            column = line.column if line.absolute else base + line.column
            if guard is not None:
                column = min(column, guard[1] - 1)
                guard = None
            out.append(" " * max(column, 0) + line.text)

    @staticmethod
    def add_eol(out: list[str], index: int, eol: Eol, base: int, previous: int | None) -> int:
        """Append an end-of-line comment to line ``index``; return its column."""
        line = out[index]
        if eol.column is None:
            # As ruamel.yaml: under the previous entry's comment, else two spaces on.
            column = previous if previous is not None and previous > len(line) else len(line) + 2
        else:
            column = eol.column if eol.absolute else base + eol.column
        if column <= len(line):
            column = len(line) + 1  # it no longer fits: one space (SPEC §5)
        out[index] = line + " " * (column - len(line)) + eol.text
        return column

    @staticmethod
    def null_spelling(entry: Entry | None, value: Tree) -> str | None:
        if value is None and entry is not None and entry.null is not None:
            return entry.null
        return None

    # -- collections, continued --------------------------------------------------------

    def value(
        self, value: Tree, n: int, prefix: str, out: list[str], entry: Entry | None = None
    ) -> None:
        """Write the value of a mapping entry after ``prefix`` (the key and ``:``);
        ``n`` is the key's column."""
        null = self.null_spelling(entry, value)
        if null is not None:
            out.append(f"{prefix} {null}" if null else prefix)
        elif value is None or isinstance(value, str):
            head, lines = self.block_scalar_or_inline(value, n, n + self.map_indent)
            out.append(f"{prefix} {head}")
            self.block_lines(head, lines, out, n + self.map_indent)
        elif not value or self.use_flow(value):
            out.extend(self.flow(value, f"{prefix} ", n))
        elif isinstance(value, dict):
            out.append(prefix)
            self.mapping(value, n + self.map_indent, out)
        else:
            out.append(prefix)
            self.sequence(value, n, out)

    def item(
        self,
        value: Tree,
        dash: int,
        col: int,
        prefix: str,
        out: list[str],
        entry: Entry | None = None,
    ) -> None:
        """Write a sequence item after ``prefix`` (ending with its ``-`` at column
        ``dash``); the item starts at column ``col`` (API.md, "ruamel.yaml")."""
        pad = prefix + " " * (col - dash - 1)
        inline = pad if self.item_at_column else prefix + " "
        null = self.null_spelling(entry, value)
        if null is not None:
            out.append(inline + null if null else prefix)
        elif value is None or isinstance(value, str):
            head, lines = self.block_scalar_or_inline(value, dash, col)
            out.append(f"{inline}{head}")
            self.block_lines(head, lines, out, col)
        elif not value or self.use_flow(value):
            out.extend(self.flow(value, inline, dash))
        elif entry is not None and entry.eol is not None:
            # The '-' keeps its own comment: the collection goes below it.
            out.append(prefix)
            if isinstance(value, dict):
                self.mapping(value, col, out)
            else:
                self.sequence(value, col, out)
        elif isinstance(value, dict):
            # Compact collection on the line of the "-" (SPEC §7.3 rule 3).
            self.mapping(value, col, out, pad)
        else:
            self.sequence(value, col, out, pad)

    def mapping(self, value: dict, col: int, out: list[str], first: str | None = None) -> None:
        """Write a block mapping with its keys at ``col``; ``first``, if given, is
        the text before the first key on its line (``col`` characters)."""
        pad = " " * col
        fmt, entries = self.formats.get(id(value), (None, {}))
        if fmt is not None:
            self.comment_lines(fmt.start, col, out)
        previous: int | None = None
        for index, (key, item) in enumerate(value.items()):
            entry = entries.get(key)
            if entry is not None:
                self.comment_lines(entry.before, col, out)
            lead = first if index == 0 and first is not None else pad
            start = len(out)
            self.value(item, col, f"{lead}{self.key(key, False)}:", out, entry)
            if entry is not None and entry.eol is not None:
                previous = self.add_eol(out, start, entry.eol, col, previous)
        if fmt is not None:
            self.comment_lines(fmt.end, col, out)

    def sequence(self, value: list, base: int, out: list[str], first: str | None = None) -> None:
        """Write a block sequence counted from column ``base`` (its key's column, 0
        at the root, or the column of the item that holds it); ``first``, if given,
        is the text before ``base`` on the first item's line."""
        dash = base + self.dash_offset
        col = max(base + self.seq_indent, dash + 2)
        fmt, entries = self.formats.get(id(value), (None, []))
        if fmt is not None:
            self.comment_lines(fmt.start, dash, out)
        previous: int | None = None
        for index, item in enumerate(value):
            entry = entries[index] if index < len(entries) else None
            if entry is not None:
                self.comment_lines(entry.before, dash, out)
            lead = first if index == 0 and first is not None else " " * base
            start = len(out)
            self.item(item, dash, col, f"{lead}{' ' * (dash - base)}-", out, entry)
            if entry is not None and entry.eol is not None:
                previous = self.add_eol(out, start, entry.eol, dash, previous)
        if fmt is not None:
            self.comment_lines(fmt.end, dash, out)

    def document(self, tree: Tree) -> str:
        out: list[str] = []
        if self.options.explicit_start:
            out.append("---")
        if isinstance(tree, (dict, list)):
            if not tree or self.use_flow(tree):
                out.extend(self.flow(tree, "", 0))
            elif isinstance(tree, dict):
                self.mapping(tree, 0, out)
            else:
                self.sequence(tree, 0, out)
        else:
            head, lines = self.block_scalar_or_inline(tree, -1, self.map_indent)
            out.append(head)
            out.extend(lines)
        if self.options.explicit_end:
            out.append("...")
        return "\n".join(out) + "\n"


class _JsonEmitter:
    def __init__(self, options: EmitOptions) -> None:
        self.indent = options.indent
        self.allow_unicode = options.allow_unicode

    def string(self, text: str) -> str:
        out = ['"']
        for char in text:
            escape = _JSON_ESCAPES.get(char)
            if escape is not None:
                out.append(escape)
                continue
            code = ord(char)
            if (
                code < 0x20
                or 0x7F <= code <= 0x9F
                or code in (0x2028, 0x2029, 0xFEFF, 0xFFFE, 0xFFFF)
                or (not self.allow_unicode and 0x7F <= code <= 0xFFFF)
            ):
                out.append(f"\\u{code:04x}")
            else:
                # Characters above U+FFFF are always written raw (SPEC §12.6 rule 5).
                out.append(char)
        out.append('"')
        return "".join(out)

    def node(self, value: Tree, level: int) -> str:
        if value is None:
            return "null"
        if isinstance(value, str):
            return self.string(value)
        if isinstance(value, dict):
            items = [
                f"{_key_length_check(self.string(key))}: {self.node(item, level + 1)}"
                for key, item in value.items()
            ]
            opener, closer = "{", "}"
        else:
            items = [self.node(item, level + 1) for item in value]
            opener, closer = "[", "]"
        if not items:
            return opener + closer
        if self.indent is None:
            return opener + ", ".join(items) + closer
        inner = "\n" + " " * (self.indent * (level + 1))
        outer = "\n" + " " * (self.indent * level)
        return opener + inner + ("," + inner).join(items) + outer + closer

    def document(self, tree: Tree) -> str:
        return self.node(tree, 0) + "\n"


def emit(tree: Tree, options: EmitOptions, formats: Formats | None = None) -> str:
    """Write ``tree``; ``formats`` carries round-trip mode's comments and styles."""
    if options.mode == "json":
        return _JsonEmitter(options).document(tree)
    return _YaysEmitter(options, formats).document(tree)
