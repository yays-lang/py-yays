# SPDX-License-Identifier: LGPL-3.0-or-later
"""Write a represented tree as YAYS text, in yays or json mode (SPEC §12.4–§12.6)."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any, NamedTuple

from .comments import BlockTail, Document, Entry, Eol, Format, Line, Span
from .error import RepresenterError
from .parser import MAX_KEY_LENGTH, Parser
from .representer import Tree
from .scalarstring import (
    DoubleQuotedScalarString,
    FoldedScalarString,
    LiteralScalarString,
    SingleQuotedScalarString,
)
from .schema import (
    NOT_ALLOWED_RAW,
    can_be_plain,
    core_type,
    is_marker,
    scalar_text,
    yaml11_type,
)


class _Raw(str):
    """A line written back as it was read, with its own line break (or none, at
    the end of a document that has no final one)."""

    __slots__ = ()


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
    explicit_start: bool = False
    explicit_end: bool = False
    width: float = 80
    #: ruamel.yaml's layout (map_indent, sequence_indent, sequence_dash_offset),
    #: for ``YAML()``; None for PyYAML's, from ``indent`` (API.md, "ruamel.yaml").
    layout: tuple[int, int, int] | None = None
    #: Round-trip mode: the layout settings the program set, which win over the
    #: document where it differs (API.md, "Settings that win"); and whether a set
    #: ``line_break`` makes every line break LF.
    explicit: frozenset[str] = frozenset()


def _key_length_check(written: str) -> str:
    if len(written) > MAX_KEY_LENGTH:
        raise RepresenterError(
            f"a key would be {len(written)} characters long as written; YAYS keys are "
            f"limited to {MAX_KEY_LENGTH} (SPEC §12.4 rule 6): {written[:40]}..."
        )
    return written


class _AfterBlock(NamedTuple):
    """Where a block scalar was written, for the comment and blank lines after it."""

    #: The index in the output of the line after it.
    index: int
    #: The column its content lines start at, and whether it keeps trailing breaks.
    column: int
    keep: bool
    #: The raw line that follows it in the document, if it was written back as read.
    following: int | None = None


class _YaysEmitter:
    def __init__(self, options: EmitOptions, formats: Formats | None = None) -> None:
        self.options = options
        #: Round-trip mode: the comments and styles of each collection, by the id
        #: of the collection in the tree (``representer.represent``).
        self.formats = formats or {}
        found = self.formats.get(0)
        #: Round-trip mode: the document the root was loaded from, and whether the
        #: data is unchanged since.
        self.doc: Document | None = found[0] if found else None
        self.doc_same: bool = bool(found and found[1])
        self.explicit = options.explicit
        #: A setting removes the document's `...` line.
        self.unmarked = "explicit_end" in self.explicit and not options.explicit_end
        #: The last block scalar written, with any blank lines after it.
        self.after_block: _AfterBlock | None = None
        #: Whether the document's last line, a block scalar's without a line break,
        #: got a line after it: the scalar is then written anew (``document``).
        self.continued = self.close_last = False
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

    def scalar(self, value: Tree, flow: bool) -> str:
        """Write a scalar in a single-line position: a key, a flow entry, or a
        block value that is not written as a block scalar."""
        if not isinstance(value, str):
            return scalar_text(value)  # type: ignore[arg-type]
        text = value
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
            # A string that YAYS or YAML 1.1 would type is quoted (SPEC §12.4
            # rules 4 and 10).
            if core_type(text) is None and yaml11_type(text) is None:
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
        # libyaml rejects a first line that starts with a tab without an indicator
        # (SPEC §12.4 rule 10).
        if body[first][0] in " \t" or any(body[:first]):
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
        if "width" in self.explicit and any(
            line is not None and content_indent + len(line) > self.width for line in lines
        ):
            return None  # a set width refolds it (API.md, "Settings that win")
        trailing = len(text) - len(body)
        chomping = "-" if trailing == 0 else ("" if trailing == 1 else "+")
        pad = " " * content_indent
        out = [pad + line if line else "" for line in lines]
        return ">" + chomping, out + [""] * max(trailing - 1, 0)

    def block_scalar_or_inline(
        self, value: Tree, n: int, content_indent: int
    ) -> tuple[str, list[str]]:
        """Write a block-context value: one inline string, or a header and lines
        starting at ``content_indent``."""
        if isinstance(value, str):
            text, style = value, self.options.default_style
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
        return self.scalar(value, flow=False), []

    def key(self, key: Tree, flow: bool, entry: Entry | None = None, same: bool = False) -> str:
        """A key's text; ``same`` says that its entry is unchanged."""
        if entry is not None and self.key_fits(entry, key):
            kept = self.kept_text(entry.key_token, key, same, flow)
            if kept is not None:
                return kept
        return _key_length_check(self.scalar(key, flow))

    @staticmethod
    def kept_text(token: str | None, value: Tree, same: bool, flow: bool) -> str | None:
        """The text an unchanged scalar was read as, if it is written so again: a
        plain one always, a quoted one only where all around it (``same``) is
        unchanged too (SPEC §12.4 rule 11). In a flow collection, text read outside
        one may need quotes."""
        if not token or not isinstance(value, str):
            return token or None
        if token[0] in "'\"":
            return token if same else None
        return None if flow and any(char in ",[]{}" for char in token) else token

    # -- collections ------------------------------------------------------------------

    def use_flow(self, value: dict | list) -> bool:
        kept = self.formats.get(id(value))
        if kept is not None and kept[0].flow is not None:
            # A set default_flow_style wins over the loaded style; one set by fa
            # wins over it (API.md, "Settings that win").
            if kept[0].dirty or "default_flow_style" not in self.explicit:
                return kept[0].flow
        style = self.options.default_flow_style
        if style is None:
            items = value.values() if isinstance(value, dict) else value
            return not any(isinstance(item, (dict, list)) for item in items)
        return bool(style)

    def flow(self, value: Tree, head: str, base: int, keep_text: bool = False) -> list[str]:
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

        def write(node: Tree, indent: int, keep: bool, token: str | None) -> None:
            if isinstance(node, (dict, list)) and node:
                inner = indent + self.step
                lines[-1] += "{" if isinstance(node, dict) else "["
                items = node.items() if isinstance(node, dict) else enumerate(node)
                _, entries = self.formats.get(id(node), (None, {}))
                for index, (key, item) in enumerate(items):
                    if index:
                        lines[-1] += ","
                    if not entry_break(inner) and index:
                        lines[-1] += " "
                    found = (
                        entries.get(key)
                        if isinstance(node, dict)
                        else (entries[key] if key < len(entries) else None)
                    )
                    entry, value_same = (found[0], found[2]) if found else (None, False)
                    same = keep and value_same
                    if isinstance(node, dict):
                        lines[-1] += f"{self.key(key, True, entry, same)}: "
                    # An unchanged scalar keeps its text where no setting governs it.
                    kept = (
                        self.kept_text(entry.value_token, item, same, True)
                        if value_same
                        and entry is not None
                        and not isinstance(item, (dict, list))
                        and self.fits(entry, item)
                        else None
                    )
                    write(item, inner, same, kept)
                lines[-1] += "}" if isinstance(node, dict) else "]"
            elif isinstance(node, (dict, list)):
                lines[-1] += "{}" if isinstance(node, dict) else "[]"
            elif token is not None:
                lines[-1] += token
            else:
                lines[-1] += self.scalar(node, flow=True)

        write(value, base, keep_text, None)
        return lines

    # -- comments (round-trip mode) -------------------------------------------------

    def block_lines(self, head: str, lines: list[str], out: list[str], n: int, indent: int) -> None:
        """Append a block scalar's lines, which start at ``indent`` or where its
        indicator says, counted from ``n``, and remember where it ended."""
        out.extend(lines)
        if lines:
            indicator = head.strip("|>+-")
            column = n + int(indicator) if indicator else indent
            self.after_block = _AfterBlock(len(out), column, "+" in head)

    def outside_block(self, out: list[str]) -> _AfterBlock | None:
        """The block scalar that the next line written would follow, if any."""
        block = self.after_block
        return block if block is not None and block.index == len(out) else None

    def comment_lines(self, lines: list[Line], base: int, out: list[str]) -> None:
        """Write comment and blank lines, each at its column relative to ``base``
        (or absolute), never left of column 0. Right after a block scalar, a
        comment line goes left of the scalar's lines and a keep scalar gets no
        blank lines, so neither is read as part of it (API.md, "Dumping")."""
        for line in lines:
            block = self.outside_block(out)
            if not line.text:
                if block is None or not block.keep:
                    out.append("")
                    if block is not None:
                        self.after_block = block._replace(index=len(out), following=None)
                continue
            column = line.column if line.absolute else base + line.column
            if block is not None:
                column = min(column, block.column - 1)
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
        self,
        value: Tree,
        n: int,
        prefix: str,
        out: list[str],
        entry: Entry | None = None,
        token: str | None = None,
        keep_text: bool = False,
    ) -> None:
        """Write the value of a mapping entry after ``prefix`` (the key and ``:``);
        ``n`` is the key's column. ``token`` is the value as written, for an
        unchanged entry that a setting re-indents."""
        null = self.null_spelling(entry, value)
        if token is not None:
            out.append(f"{prefix} {token}")
        elif null is not None:
            out.append(f"{prefix} {null}" if null else prefix)
        elif not isinstance(value, (dict, list)):
            head, lines = self.block_scalar_or_inline(value, n, n + self.map_indent)
            out.append(f"{prefix} {head}")
            self.block_lines(head, lines, out, n, n + self.map_indent)
        elif not value or self.use_flow(value):
            out.extend(self.flow(value, f"{prefix} ", n, keep_text))
        elif isinstance(value, dict):
            out.append(prefix)
            self.mapping(value, n + self.map_indent, out, keep_text=keep_text)
        else:
            out.append(prefix)
            self.sequence(value, n, out, keep_text=keep_text)

    def item(
        self,
        value: Tree,
        dash: int,
        col: int,
        prefix: str,
        out: list[str],
        entry: Entry | None = None,
        token: str | None = None,
        keep_text: bool = False,
    ) -> None:
        """Write a sequence item after ``prefix`` (ending with its ``-`` at column
        ``dash``); the item starts at column ``col`` (API.md, "ruamel.yaml")."""
        pad = prefix + " " * (col - dash - 1)
        inline = pad if self.item_at_column else prefix + " "
        null = self.null_spelling(entry, value)
        if token is not None:
            out.append(inline + token)
        elif null is not None:
            out.append(inline + null if null else prefix)
        elif not isinstance(value, (dict, list)):
            head, lines = self.block_scalar_or_inline(value, dash, col)
            out.append(f"{inline}{head}")
            self.block_lines(head, lines, out, dash, col)
        elif not value or self.use_flow(value):
            out.extend(self.flow(value, inline, dash, keep_text))
        elif entry is not None and entry.eol is not None:
            # The '-' keeps its own comment: the collection goes below it.
            out.append(prefix)
            if isinstance(value, dict):
                self.mapping(value, col, out, keep_text=keep_text)
            else:
                self.sequence(value, col, out, keep_text=keep_text)
        elif isinstance(value, dict):
            # Compact collection on the line of the "-" (SPEC §7.3 rule 3).
            self.mapping(value, col, out, pad, keep_text=keep_text)
        else:
            self.sequence(value, col, out, pad, keep_text=keep_text)

    # -- writing back (round-trip mode) ------------------------------------------------

    def raw(self, start: int, stop: int, out: list[str], tail: BlockTail | None = None) -> None:
        """Write lines of the document as read; ``tail``: the block scalar they end
        with, if any."""
        assert self.doc is not None
        out.extend(_Raw(line) for line in self.doc.raw[start:stop])
        if tail is not None:
            self.after_block = _AfterBlock(len(out), tail.column, tail.keep, stop)

    def raw_entry(
        self, span: Span, out: list[str], col: int, lead: str | None, compact: bool
    ) -> None:
        """Write an unchanged entry's lines. In a compact collection, the key line's
        text before ``col`` is the item's: ``lead`` there, or spaces."""
        assert self.doc is not None
        self.raw_comments(range(span.start, span.key), out)
        if compact or lead is not None:
            line = self.doc.raw[span.key]
            out.append(_Raw((lead if lead is not None else " " * col) + line[col:]))
            self.raw(span.key + 1, span.stop, out, span.block_tail)
        else:
            self.raw(span.key, span.stop, out, span.block_tail)

    def raw_comments(self, numbers: Iterable[int], out: list[str]) -> None:
        """Write comment and blank lines of the document (and what follows its root)
        as read, except right after a block scalar that they did not follow there,
        where they must not be read as part of it: no blank lines after a keep
        scalar, none longer than its indentation or with a tab (SPEC §9.4 rule 5), and
        the first comment line left of its lines (API.md, "Dumping")."""
        assert self.doc is not None
        for number in numbers:
            line = self.doc.raw[number]
            block = self.outside_block(out)
            text = line.rstrip("\r\n")
            if self.unmarked and is_marker(text, "..."):
                continue  # it no longer ends a block scalar before the next lines
            comment = text.lstrip(" \t")
            as_read = block is not None and number == block.following
            if block is not None and not as_read:
                if comment:
                    column = min(len(text) - len(comment), block.column - 1)
                    line = " " * column + comment + line[len(text) :]
                elif block.keep:
                    continue
                elif len(text) > block.column or "\t" in text:
                    line = line[len(text) :]
            out.append(_Raw(line))
            if block is not None and not comment:
                self.after_block = block._replace(
                    index=len(out), following=number + 1 if as_read else None
                )

    def fits(self, entry: Entry, value: Tree) -> bool:
        """Whether the settings the program set leave an unchanged entry's lines as
        they are (API.md, "Settings that win")."""
        span, explicit = entry.source, self.explicit
        if self.close_last and span is not None and span.block_tail is not None:
            if span.block_tail.unbroken:
                return False
        if isinstance(value, (dict, list)) and value and entry.value_style == "block":
            # A block collection is judged entry by entry when a setting could
            # change something inside it.
            return not explicit & {
                "indent",
                "width",
                "default_flow_style",
                "default_style",
                "sort_keys",
            }
        if "width" in explicit and entry.value_style in ("flow", ">") and span is not None:
            assert self.doc is not None
            longest = max(len(line.rstrip("\r\n")) for line in self.doc.raw[span.key : span.stop])
            if longest > self.width:
                return False
        if (
            "default_flow_style" in explicit
            and entry.value_style == "flow"
            and isinstance(value, (dict, list))
            and value
        ):
            if not self.wants_flow(value):
                return False
        if "default_style" in explicit and self.options.default_style is not None:
            style = self.options.default_style
            # A scalar string type keeps its own style (API.md, "Round-trip mode").
            if type(value) is str and entry.value_style != style and self.holds(value):
                return False
            if entry.value_style == "flow" and self.restyled(value):
                return False
        if "sort_keys" in explicit and entry.value_style == "flow" and not entry.in_order:
            return False
        return True

    def restyled(self, value: Tree) -> bool:
        """Whether a set ``default_style`` changes a key or scalar in a loaded flow
        collection: one not in that style, which the style can hold."""
        if not isinstance(value, (dict, list)):
            return False
        _, entries = self.formats.get(id(value), (None, {}))
        if isinstance(value, dict):
            pairs = [(key, item, entries.get(key)) for key, item in value.items()]
        else:
            pairs = [
                (None, item, entries[i] if i < len(entries) else None)
                for i, item in enumerate(value)
            ]
        for key, item, found in pairs:
            entry = found[0] if found else None
            if entry is None:
                return True
            if isinstance(value, dict) and not self.key_fits(entry, key):
                return True
            if (
                type(item) is str
                and entry.value_style != self.options.default_style
                and self.holds(item)
            ):
                return True
            if self.restyled(item):
                return True
        return False

    def key_fits(self, entry: Entry, key: Tree) -> bool:
        """Whether a set ``default_style`` leaves a key as written: it does where
        the key is in that style or the style cannot hold it."""
        style = self.options.default_style
        if (
            "default_style" not in self.explicit
            or style not in ("'", '"')
            or not isinstance(key, str)
        ):
            return True
        written = entry.key_token or ""
        return written[:1] == style or not self.holds(key)

    def holds(self, text: str) -> bool:
        """Whether ``default_style`` can hold ``text``: the settings would write
        it in that style."""
        style = self.options.default_style
        plain = str(text)  # its own type's style does not decide
        if style in ("|", ">"):
            return self.block_scalar_or_inline(plain, 0, 2)[0][:1] == style
        return self.scalar(plain, False)[:1] == (style or "")[:1] if style else True

    def keeps_value(self, entry: Entry | None, item: Tree, same: bool) -> bool:
        """Whether a written entry keeps its value as read: it is unchanged, and no
        setting governs it there (API.md, "Settings that win"); a block collection
        keeps its entries' text while a setting re-indents it."""
        return (
            same and entry is not None and (entry.value_style == "block" or self.fits(entry, item))
        )

    def partly(self, entry: Entry | None, item: Tree, in_place: bool) -> Format | None:
        """The format of an entry's block collection that is written back entry by
        entry, when the entry itself is unchanged in place but its contents are not."""
        if not in_place or entry is None or entry.dirty or entry.source is None:
            return None
        return self.below(item)

    def end(
        self, fmt: Format | None, raw_ok: bool, root: bool, column: int, out: list[str]
    ) -> None:
        """A collection's end comment lines: as read when written back (the root's
        are in the document's tail), otherwise by the settings."""
        if fmt is None or root:
            return
        if raw_ok and fmt.end_lines and not fmt.start_dirty:
            self.raw_comments(sorted(fmt.end_lines), out)
        else:
            self.comment_lines(fmt.end, column, out)

    def wants_flow(self, value: dict | list) -> bool:
        style = self.options.default_flow_style
        if style is None:
            items = value.values() if isinstance(value, dict) else value
            return not any(isinstance(item, (dict, list)) for item in items)
        return bool(style)

    def below(self, value: Tree) -> Format | None:
        """The format of a loaded block collection that can be written back entry by
        entry, at its own place."""
        found = self.formats.get(id(value))
        if not found or not value or not isinstance(value, (dict, list)):
            return None
        fmt = found[0]
        if fmt.column is None or fmt.dirty or fmt.flow:
            return None
        return fmt

    def mapping(
        self,
        value: dict,
        col: int,
        out: list[str],
        first: str | None = None,
        raw_ok: bool = False,
        compact: bool = False,
        root: bool = False,
        keep_text: bool = False,
    ) -> None:
        """Write a block mapping with its keys at ``col``; ``first``, if given, is
        the text before the first key on its line (``col`` characters). With
        ``raw_ok``, it is a loaded mapping still where it was read: unchanged
        entries are written back as they were (API.md, "Line for line")."""
        fmt, entries = self.formats.get(id(value), (None, {}))
        # ``keep_text``: an unchanged collection a setting re-indents keeps its
        # entries' text (API.md, "Settings that win").
        tokens = raw_ok or keep_text
        if raw_ok and fmt is not None and fmt.column is not None:
            if fmt.column != col and "indent" in self.explicit:
                raw_ok = False  # re-indented: written by the settings, keeping tokens
            else:
                col = fmt.column
        else:
            raw_ok = False
            tokens = keep_text
        pad = " " * col
        if fmt is not None and (fmt.start_dirty or not (raw_ok or root)):
            self.comment_lines(fmt.start, col, out)
        previous: int | None = None
        for index, (key, item) in enumerate(value.items()):
            entry, same, value_same, in_place = entries.get(key, (None, False, False, False))
            lead = first if index == 0 and first is not None else None
            if (
                raw_ok
                and same
                and entry is not None
                and self.fits(entry, item)
                and self.key_fits(entry, key)
            ):
                self.raw_entry(entry.source, out, col, lead, compact)  # type: ignore[arg-type]
                continue
            below = self.partly(entry, item, raw_ok and in_place)
            if below is not None and entry is not None and entry.source is not None:
                # Partly changed: its key line as read, then its entries one by one.
                self.raw_entry(
                    Span(entry.source.start, entry.source.key, entry.source.key + 1),
                    out,
                    col,
                    lead,
                    compact,
                )
                if isinstance(item, dict):
                    self.mapping(item, col + self.map_indent, out, raw_ok=True)
                else:
                    self.sequence(item, col, out, raw_ok=True)
                continue
            if entry is not None:
                self.comment_lines(entry.before, col, out)
            keep = self.keeps_value(entry, item, tokens and value_same)
            token = entry.value_token if keep and entry is not None else None
            key_text = self.key(key, False, entry, tokens and value_same)
            start = len(out)
            self.value(
                item,
                col,
                f"{lead if lead is not None else pad}{key_text}:",
                out,
                entry,
                token,
                keep_text=tokens and value_same,
            )
            if entry is not None and entry.eol is not None:
                previous = self.add_eol(out, start, entry.eol, col, previous)
        self.end(fmt, raw_ok, root, col, out)

    def sequence(
        self,
        value: list,
        base: int,
        out: list[str],
        first: str | None = None,
        raw_ok: bool = False,
        compact: bool = False,
        root: bool = False,
        keep_text: bool = False,
    ) -> None:
        """Write a block sequence counted from column ``base`` (its key's column, 0
        at the root, or the column of the item that holds it); ``first``, if given,
        is the text before ``base`` on the first item's line. ``raw_ok`` as for
        :meth:`mapping`."""
        dash = base + self.dash_offset
        col = max(base + self.seq_indent, dash + 2)
        fmt, entries = self.formats.get(id(value), (None, []))
        # ``keep_text``: an unchanged collection a setting re-indents keeps its
        # entries' text (API.md, "Settings that win").
        tokens = raw_ok or keep_text
        if raw_ok and fmt is not None and fmt.column is not None:
            if (fmt.column, fmt.item_column) != (dash, col) and "indent" in self.explicit:
                raw_ok = False
            else:
                if first is not None and fmt.column != dash:
                    first = first + " " * max(fmt.column - dash, 0)
                base = dash = fmt.column
                col = fmt.item_column if fmt.item_column is not None else dash + 2
        else:
            raw_ok = False
            tokens = keep_text
        if fmt is not None and (fmt.start_dirty or not (raw_ok or root)):
            self.comment_lines(fmt.start, dash, out)
        previous: int | None = None
        for index, item in enumerate(value):
            entry, same, value_same, in_place = (
                entries[index] if index < len(entries) else (None, False, False, False)
            )
            lead = first if index == 0 and first is not None else None
            if raw_ok and same and entry is not None and self.fits(entry, item):
                self.raw_entry(entry.source, out, dash, lead, compact)  # type: ignore[arg-type]
                continue
            below = self.partly(entry, item, raw_ok and in_place)
            if below is not None and entry is not None and entry.source is not None:
                span = entry.source
                if below.line == span.key:
                    # A compact collection: the '-' and what precedes the first entry.
                    assert self.doc is not None
                    self.raw_comments(range(span.start, span.key), out)
                    line = self.doc.raw[span.key]
                    head = (lead if lead is not None else " " * dash) + line[dash : below.column]
                    if isinstance(item, dict):
                        self.mapping(item, below.column, out, head, raw_ok=True, compact=True)
                    else:
                        self.sequence(item, below.column, out, head, raw_ok=True, compact=True)
                else:
                    self.raw_entry(
                        Span(span.start, span.key, span.key + 1), out, dash, lead, compact
                    )
                    if isinstance(item, dict):
                        self.mapping(item, col, out, raw_ok=True)
                    else:
                        self.sequence(item, col, out, raw_ok=True)
                continue
            if entry is not None:
                self.comment_lines(entry.before, dash, out)
            keep = self.keeps_value(entry, item, tokens and value_same)
            token = entry.value_token if keep and entry is not None else None
            prefix = f"{lead if lead is not None else ' ' * base}{' ' * (dash - base)}-"
            start = len(out)
            self.item(item, dash, col, prefix, out, entry, token, keep_text=tokens and value_same)
            if entry is not None and entry.eol is not None:
                previous = self.add_eol(out, start, entry.eol, dash, previous)
        self.end(fmt, raw_ok, root, dash, out)

    def document(self, tree: Tree) -> str:
        text = self.layout(tree)
        if self.continued:
            # A line after the document's last one would give the block scalar there a
            # line break its value does not have: write that entry by the settings.
            self.close_last, self.after_block = True, None
            text = self.layout(tree)
        return text

    def layout(self, tree: Tree) -> str:
        doc = self.doc
        keep = doc is not None and self.doc_same
        if doc is not None:
            if keep and not self.explicit:
                return ("\ufeff" if doc.bom else "") + "".join(doc.raw)
            found = self.formats.get(id(tree)) if isinstance(tree, (dict, list)) else None
            fmt = found[0] if found else None
            if (
                isinstance(tree, (dict, list))
                and tree
                and fmt is not None
                and fmt.column is not None
                and not fmt.dirty
                and not ("default_flow_style" in self.explicit and self.wants_flow(tree))
            ):
                return self.write_back(tree, doc, fmt)
            root = doc.root
            if keep and root is not None and root.source and root.value_style != "block":
                span = root.source
                if self.fits(root, tree) and not self.needs_marker(span, doc):
                    # An unchanged scalar or flow root that no setting governs.
                    out: list[str] = []
                    self.raw(0, span.stop, out, span.block_tail)
                    self.raw_comments(range(span.stop, len(doc.raw)), out)
                    return self.join(self.marked(out, doc), doc)
                # A setting rewrites it: in place, keeping the lines around it.
                new = self.written(tree, keep)
                block = (
                    bool(tree) and not self.use_flow(tree)
                    if isinstance(tree, (dict, list))
                    else new[0][:1] in ("|", ">")
                )
                return self.join(self.marked(self.splice(doc, new, block), doc), doc)
        out = self.written(tree, keep)
        if doc is not None:
            return self.join(self.marked(out, doc), doc)
        if self.options.explicit_start:
            out.insert(0, "---")
        if self.options.explicit_end:
            out.append("...")
        return "\n".join(out) + "\n"

    def needs_marker(self, span: Span, doc: Document) -> bool:
        """Whether only a `...` that a setting removes keeps the comments after a
        root block scalar out of it: its content starts in the first column."""
        tail = span.block_tail
        after = doc.raw[span.stop :]
        return self.unmarked and tail is not None and tail.column <= 0 and "#" in "".join(after)

    def written(self, tree: Tree, keep: bool) -> list[str]:
        """The root's lines as the settings write it; ``keep``: unchanged, so its
        scalars keep their text where no setting governs them."""
        out: list[str] = []
        if isinstance(tree, (dict, list)):
            if not tree or self.use_flow(tree):
                out.extend(self.flow(tree, "", 0, keep))
            elif isinstance(tree, dict):
                self.mapping(tree, 0, out, keep_text=keep)
            else:
                self.sequence(tree, 0, out, keep_text=keep)
        else:
            head, lines = self.block_scalar_or_inline(tree, -1, self.map_indent)
            out.append(head)
            self.block_lines(head, lines, out, -1, self.map_indent)
        return out

    def splice(self, doc: Document, new: list[str], block: bool) -> list[str]:
        """The document's lines with the root's text replaced by ``new``: what
        precedes it on its first line and follows it on its last are kept, on
        lines of their own if ``new`` is a block (API.md, "Settings that win")."""
        line, column, end_line, end_column = doc.region
        raw = doc.raw
        last_block = self.outside_block(new)
        header_comment = ""
        if doc.root is not None and doc.root.value_style in ("|", ">"):
            # A block scalar's header line: its comment stays on the new header.
            header = raw[line].rstrip("\r\n")
            hash_at = header.find("#", column)
            if hash_at >= 0:
                header_comment = header[hash_at:]
                new = [new[0].ljust(hash_at - column - 1) + " " + header_comment, *new[1:]]
        before = raw[line][:column]
        after = raw[end_line].rstrip("\r\n")[end_column:] if end_column >= 0 else ""
        middle: list[str]
        if block or before.strip():
            middle = [before.rstrip()] if before.strip() else []
            if after.strip() and not header_comment:
                middle.append(after.strip())  # the comment that followed it
            middle.extend(new)
        else:
            middle = [before + new[0], *new[1:]]
            middle[-1] += after
        out: list[str] = [_Raw(text) for text in raw[:line]]
        out.extend(middle)
        self.after_block = last_block and last_block._replace(index=len(out))
        self.raw_comments(range(end_line + 1, len(raw)), out)
        return out

    def marked(self, out: list[str], doc: Document) -> list[str]:
        """The document markers: as read, unless ``explicit_start`` or
        ``explicit_end`` is set, which adds the marker line or removes it with any
        comment on it (API.md, "Settings that win")."""
        for name, marker, at_start in (
            ("explicit_start", "---", True),
            ("explicit_end", "...", False),
        ):
            read = any(is_marker(line.rstrip("\r\n"), marker) for line in doc.raw)
            want = getattr(self.options, name) if name in self.explicit else read
            found = [
                index
                for index, line in enumerate(out)
                if isinstance(line, _Raw) and is_marker(line.rstrip("\r\n"), marker)
            ]
            if want and not found:
                if at_start:
                    out.insert(0, marker)
                else:
                    out.append(marker)
            elif not want and found:
                out = [line for index, line in enumerate(out) if index not in found]
        return out

    def write_back(self, tree: dict | list, doc: Document, fmt: Format) -> str:
        """A loaded root block collection: its head and tail lines as read, its
        entries as :meth:`mapping` and :meth:`sequence` write them back."""
        head = [_Raw(line) for line in doc.raw[: doc.head]]
        if fmt.start_dirty:
            head = [line for line in head if is_marker(line.rstrip("\r\n"), "---")]
        out: list[str] = list(head)
        if isinstance(tree, dict):
            self.mapping(tree, 0, out, raw_ok=True, root=True)
        else:
            self.sequence(tree, 0, out, raw_ok=True, root=True)
        self.raw_comments(range(doc.tail, len(doc.raw)), out)
        return self.join(self.marked(out, doc), doc)

    def join(self, out: list[str], doc: Document) -> str:
        """The lines with their line breaks: a line written back keeps its own, a
        new line gets the document's (API.md, "Line for line"); a set
        ``line_break`` makes them all LF."""
        lf = "line_break" in self.explicit
        newline = "\n" if lf else doc.newline
        parts: list[str] = []
        for line in out:
            if parts and not parts[-1].endswith("\n"):
                parts[-1] += newline  # a line written back without a break, followed by more
                self.continued = True
            if isinstance(line, _Raw):
                text = str(line)
                if lf and text.endswith("\r\n"):
                    text = text[:-2] + "\n"
                parts.append(text)
            else:
                parts.append(line + newline)
        return ("\ufeff" if doc.bom else "") + "".join(parts)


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
        if isinstance(value, str):
            return self.string(value)
        if isinstance(value, dict):
            items = [
                f"{_key_length_check(self.string(str(key)))}: {self.node(item, level + 1)}"
                for key, item in value.items()
            ]
            opener, closer = "{", "}"
        elif isinstance(value, list):
            items = [self.node(item, level + 1) for item in value]
            opener, closer = "[", "]"
        else:
            return scalar_text(value)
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
