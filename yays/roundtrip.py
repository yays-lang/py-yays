# SPDX-License-Identifier: LGPL-3.0-or-later
"""Round-trip mode's load: the commented data, with the comments found from the
positions the parser records (ARCHITECTURE.md, "Load pipeline", step 7; API.md,
"Round-trip mode")."""

from __future__ import annotations

from dataclasses import dataclass

from .comments import (
    BlockTail,
    CommentedMap,
    CommentedSeq,
    Document,
    Entry,
    Eol,
    Format,
    Line,
    Span,
    snapshot,
)
from .constructor import Scalar, construct
from .parser import Parser
from .reader import Source, read
from .reporting import Reporter
from .scalarstring import (
    DoubleQuotedScalarString,
    FoldedScalarString,
    LiteralScalarString,
    SingleQuotedScalarString,
)
from .schema import WHITE, core_type, in_key_order, is_marker, plain_value
from .tree import MappingNode, Node, ScalarNode, SequenceNode

__all__ = ["load"]

_HEADER = frozenset("|>+-0123456789")


@dataclass
class _Anchor:
    """An entry: where it starts, how deep it is, and where its comments go."""

    line: int
    column: int
    depth: int
    entry: Entry
    #: The collection the entry belongs to (its format and node).
    owner: Format
    owner_node: Node
    #: The value starts on a later line and is a scalar or a flow collection: a
    #: comment after the key or '-' is not kept (API.md, "Round-trip mode").
    value_below: bool
    #: The line where a scalar or flow value ends, if it is not this line.
    value_end_line: int | None
    #: The value's node, and the first line of the comment and blank lines that
    #: belong before the entry.
    value: Node | None = None
    before_start: int | None = None


def load(
    stream: object, *, allow_surrogate_pairs: bool, preserve_quotes: bool
) -> tuple[object, Document]:
    """Load one YAYS document into the commented types (API.md, "Round-trip mode"),
    and the document it was read from.

    It accepts, rejects and reports as :func:`yays.core.load` does."""
    source = read(stream)
    reporter = Reporter()
    root = Parser(source, reporter, allow_surrogate_pairs).parse()
    construct(root, source, reporter)  # the checks and reports of a plain load
    return _Builder(source, preserve_quotes).build(root)


def _raw_lines(text: str) -> list[str]:
    """The lines of ``text`` with their own line breaks (LF or CR LF; SPEC §4.3)."""
    pieces = text.split("\n")
    raw = [piece + "\n" for piece in pieces[:-1]]
    if pieces[-1]:
        raw.append(pieces[-1])
    return raw


class _Builder:
    def __init__(self, source: Source, preserve_quotes: bool) -> None:
        self.source = source
        self.lines = source.lines
        self.preserve_quotes = preserve_quotes
        self.anchors: list[_Anchor] = []
        #: Each block collection by id: (node, format, entry column, parent's id).
        self.collections: dict[int, tuple[Node, Format, int, int | None]] = {}
        #: For each line inside a flow collection that spans lines, the column
        #: ranges that are inside it (comments there are not kept).
        self.flow_ranges: dict[int, list[tuple[int, float]]] = {}
        self.ends: dict[int, int] = {}  # line -> where the content on it ends
        self.body: set[int] = set()  # lines inside a value, whose comments are not kept
        self.memo: dict[int, object] = {}  # snapshots of the collections built
        #: For each block scalar: its last raw line, and what may not follow it.
        self.block_last: dict[int, tuple[int, BlockTail | None]] = {}
        #: Lines between a key or '-' and its value on a later line: their comments
        #: are not kept (API.md, "Round-trip mode").
        self.between: set[int] = set()

    # -- data ------------------------------------------------------------------------

    def build(self, root: Node) -> tuple[object, Document]:
        data = self.value(root, 0, None)
        raw = _raw_lines(self.source.text)
        newline = "\r\n" if raw and raw[0].endswith("\r\n") else "\n"
        document = Document(raw, self.source.bom, newline, 0, len(raw))
        memo = self.memo
        document.original = snapshot(data, memo)
        document.root = Entry(original=document.original, loaded=data)
        end_line, end_column, tail = root.end_line, root.end_column, None
        if isinstance(root, ScalarNode) and root.style in ("|", ">"):
            end_line, tail = self.block_last[id(root)]
            end_column = -1
        document.root.source = Span(root.line, root.line, end_line + 1, tail)
        document.region = (root.line, root.column, end_line, end_column)
        self.describe(document.root, root)
        if isinstance(data, (CommentedMap, CommentedSeq)):
            data.yays_format.document = document
            if not _is_flow(root):
                self.attach(root, data.yays_format)
                self.spans(memo)
                if self.anchors:
                    document.head = min(a.entry.source.start for a in self.anchors)  # type: ignore[union-attr]
                    document.tail = max(a.entry.source.stop for a in self.anchors)  # type: ignore[union-attr]
        return data, document

    # -- where each entry was ------------------------------------------------------

    def spans(self, memo: dict[int, object]) -> None:
        last: dict[int, tuple[int, BlockTail | None]] = {}
        for anchor in sorted(self.anchors, key=lambda a: -a.depth):
            assert anchor.value is not None
            end, tail = self.last_line(anchor.value, last)
            start = anchor.line if anchor.before_start is None else anchor.before_start
            anchor.entry.source = Span(start, anchor.line, end + 1, tail)

    def last_line(
        self, node: Node, last: dict[int, tuple[int, BlockTail | None]]
    ) -> tuple[int, BlockTail | None]:
        """The last raw line a value takes up, and its block-scalar tail."""
        if isinstance(node, ScalarNode):
            if node.style in ("|", ">"):
                return self.block_last[id(node)]
            return (node.line if node.style == "" else node.end_line), None
        if _is_flow(node):
            return node.end_line, None
        found = last.get(id(node))
        if found is not None:
            return found
        assert isinstance(node, (MappingNode, SequenceNode))
        child = node.pairs[-1][1] if isinstance(node, MappingNode) else node.items[-1]
        end, tail = self.last_line(child, last)
        fmt = self.collections[id(node)][1]
        if fmt.end_lines and max(fmt.end_lines) > end:
            end, tail = max(fmt.end_lines), None
        last[id(node)] = (end, tail)
        return end, tail

    def scalar(self, node: ScalarNode, n: int) -> Scalar:
        """A scalar's value; ``n`` is the indentation of its parent."""
        self.mark_end(node, n)
        if node.style in ("plain", ""):
            return plain_value(node.value)
        if node.style == "|":
            return LiteralScalarString(node.value)
        if node.style == ">":
            folded = FoldedScalarString(node.value)
            folded.fold_lines = self.fold_lines(node)
            return folded
        if self.preserve_quotes and node.style == "'":
            return SingleQuotedScalarString(node.value)
        if self.preserve_quotes and node.style == '"':
            return DoubleQuotedScalarString(node.value)
        return node.value

    def flow(self, node: Node) -> None:
        self.mark(node.end_line, node.end_column)
        self.body.update(range(node.line + 1, node.end_line))
        if node.end_line > node.line:
            ranges = self.flow_ranges
            ranges.setdefault(node.line, []).append((node.column, float("inf")))
            for ln in range(node.line + 1, node.end_line):
                ranges.setdefault(ln, []).append((-1, float("inf")))
            ranges.setdefault(node.end_line, []).append((-1, node.end_column))

    def value(self, node: Node, depth: int, parent: int | None) -> object:
        if isinstance(node, ScalarNode):
            around = self.collections.get(parent) if parent is not None else None
            return self.scalar(node, around[2] if around is not None else -1)
        if isinstance(node, SequenceNode):
            seq = CommentedSeq()
            fmt = seq.yays_format
            fmt.flow = node.flow
            if not node.flow and node.items:
                fmt.column, fmt.line = node.column, node.item_lines[0]
                first = node.items[0]
                on_line = first.line == node.item_lines[0] and not (
                    isinstance(first, ScalarNode) and first.style == ""
                )
                fmt.item_column = first.column if on_line else node.column + 2
            if node.flow:
                self.flow(node)
            else:
                self.collections[id(node)] = (node, seq.yays_format, node.column, parent)
            for index, item in enumerate(node.items):
                child = self.value(item, depth + 1, id(node))
                list.append(seq, child)
                entry = Entry(null=_null(item), original=snapshot(child, self.memo), loaded=child)
                seq.yays_entries.append(entry)
                if not node.flow:
                    self.anchor(node.item_lines[index], node.column, depth, entry, seq, node, item)
                else:
                    self.describe(entry, item)
            return seq
        assert isinstance(node, MappingNode)
        mapping = CommentedMap()
        mapping.yays_format.flow = node.flow
        if not node.flow and node.pairs:
            mapping.yays_format.column = node.column
            mapping.yays_format.line = node.pairs[0][0].line
        if node.flow:
            self.flow(node)
        else:
            self.collections[id(node)] = (node, mapping.yays_format, node.column, parent)
        for key_node, value_node in node.pairs:
            key = self.scalar(key_node, node.column)
            child = self.value(value_node, depth + 1, id(node))
            dict.__setitem__(mapping, key, child)
            entry = mapping.yays_entries[key] = Entry(
                null=_null(value_node), original=snapshot(child, self.memo), loaded=child
            )
            if not node.flow:
                self.anchor(
                    key_node.line,
                    key_node.column,
                    depth,
                    entry,
                    mapping,
                    node,
                    value_node,
                    key_node,
                )
            else:
                self.describe(entry, value_node, key_node)
        return mapping

    def token(self, node: Node) -> str | None:
        """A single-line scalar's or flow collection's text as written."""
        if node.end_line != node.line or node.end_column < 0:
            return None
        return self.lines[node.line][node.column : node.end_column]

    def describe(self, entry: Entry, value: Node, key: ScalarNode | None = None) -> None:
        """Record how an entry's key and value were written."""
        if key is not None:
            entry.key_token = self.token(key)
        if isinstance(value, ScalarNode):
            entry.value_style = value.style
            if value.style not in ("|", ">", ""):
                entry.value_token = self.token(value)
        else:
            entry.value_style = "flow" if _is_flow(value) else "block"
            if _is_flow(value):
                entry.value_token = self.token(value)
                entry.in_order = _in_order(value)

    def anchor(
        self,
        line: int,
        column: int,
        depth: int,
        entry: Entry,
        owner: CommentedMap | CommentedSeq,
        owner_node: Node,
        value: Node,
        key: ScalarNode | None = None,
    ) -> None:
        self.describe(entry, value, key)
        simple = isinstance(value, ScalarNode) and value.style not in ("|", ">", "")
        simple = simple or _is_flow(value)
        below = simple and value.line > line
        if below:
            self.between.update(range(line + 1, value.line))
        end = value.end_line if simple and value.end_line != line else None
        self.anchors.append(
            _Anchor(line, column, depth, entry, owner.yays_format, owner_node, below, end, value)
        )

    def mark(self, line: int, column: int) -> None:
        if column > self.ends.get(line, 0):
            self.ends[line] = column

    def mark_end(self, node: ScalarNode, n: int) -> None:
        if node.style in ("|", ">"):
            header = node.column
            text = self.lines[node.line]
            while header < len(text) and text[header] in _HEADER:
                header += 1
            self.mark(node.line, header)
            self.mark_body(node, n)
        elif node.style != "":
            self.mark(node.end_line, node.end_column)
            if node.end_line > node.line:
                # The rest of its first line and its other lines are its text.
                self.mark(node.line, len(self.lines[node.line]))
                self.body.update(range(node.line + 1, node.end_line))

    def mark_body(self, node: ScalarNode, n: int) -> None:
        first, stop = node.line + 1, min(node.end_line, len(self.lines))
        header = self.lines[node.line][node.column : node.column + 3]
        keep = "+" in header
        rows = self.lines[first:stop]
        filled = next((row for row in rows if row.strip(" ")), None)
        indicator = next((int(char) for char in header if char.isdigit()), None)
        if indicator is not None:
            column = n + indicator
        elif filled is not None:
            column = len(filled) - len(filled.lstrip(" "))
        else:
            column = n + 1  # empty: any more indented line would be its first
        empty = filled is None and indicator is None
        last = stop - 1
        # Its blank lines at the end are not its text; one with more spaces is.
        while not keep and last >= first and not self.lines[last].strip(" "):
            if len(self.lines[last]) > column and not empty:
                break
            last -= 1
        self.body.update(range(first, last + 1))
        unbroken = (
            first <= last == len(self.lines) - 1
            and "-" not in header
            and not self.source.text.endswith("\n")
        )
        self.block_last[id(node)] = (max(last, node.line), BlockTail(column, keep, unbroken))

    def fold_lines(self, node: ScalarNode) -> list[str | None] | None:
        """The content lines of a folded scalar as loaded, or None when an
        indentation indicator makes them unsafe to reuse."""
        header = self.lines[node.line][node.column : node.column + 3]
        if any(char.isdigit() for char in header):
            return None
        rows = [self.lines[k] for k in range(node.line + 1, min(node.end_line, len(self.lines)))]
        filled = [row for row in rows if row.strip(" ")]
        if not filled:
            return None
        indent = len(filled[0]) - len(filled[0].lstrip(" "))
        out: list[str | None] = [row[indent:] if row.strip(" ") else None for row in rows]
        while out and out[-1] is None:
            out.pop()
        return out

    # -- comments --------------------------------------------------------------------

    def comment_at(self, ln: int) -> int | None:
        """The column of the comment on line ``ln``, or None (SPEC §5)."""
        text = self.lines[ln]
        j = self.ends.get(ln, 0)
        while j < len(text):
            if text[j] == "#" and (j == 0 or text[j - 1] in WHITE):
                return j
            j += 1
        return None

    def in_flow(self, ln: int, col: int) -> bool:
        return any(lo < col < hi for lo, hi in self.flow_ranges.get(ln, ()))

    def attach(self, root: Node, root_format: Format) -> None:
        anchors: dict[int, list[_Anchor]] = {}
        value_ends: dict[int, _Anchor] = {}
        for anchor in self.anchors:
            anchors.setdefault(anchor.line, []).append(anchor)
            if anchor.value_end_line is not None:
                value_ends[anchor.value_end_line] = anchor
        pending: list[tuple[int, int | None]] = []  # (line, comment column or None for blank)
        previous: _Anchor | None = None
        ended = False
        for ln, text in enumerate(self.lines):
            if ln in self.body or ln in self.between:
                continue
            if is_marker(text):
                if is_marker(text, "...") and previous is not None:
                    # What follows the marker belongs to no collection inside the root.
                    self.flush(pending, previous, None, root_format)
                    pending, ended = [], True
                continue
            stripped = text.strip(" \t")
            if not stripped:
                if ln not in self.body:
                    pending.append((ln, None))
                continue
            here = anchors.get(ln)
            col = self.comment_at(ln)
            if here is None:
                if col is None or self.in_flow(ln, col):
                    continue
                if ln in value_ends:
                    # The value moves up to its key's line, so the comment is placed
                    # as a new one would be.
                    value_ends[ln].entry.eol = Eol(self.lines[ln][col:].rstrip())
                elif stripped.startswith("#"):
                    pending.append((ln, col))
                continue
            self.flush(pending, previous, min(here, key=lambda a: a.depth), root_format)
            pending = []
            previous = max(here, key=lambda a: a.depth)
            if col is not None and not self.in_flow(ln, col):
                inner = previous
                if not inner.value_below:
                    inner.entry.eol = Eol(text[col:].rstrip(), col - inner.column)
        if ended:
            lines = [self.line_of(ln, col, 0) for ln, col in pending]
            self.before(None, lines, root_format, [ln for ln, _ in pending])
        else:
            self.flush(pending, previous, None, root_format)

    def flush(
        self,
        pending: list[tuple[int, int | None]],
        previous: _Anchor | None,
        following: _Anchor | None,
        root_format: Format,
    ) -> None:
        if not pending:
            return
        if previous is None:
            # Head comments belong to the root collection.
            root_format.start.extend(self.line_of(ln, col, 0) for ln, col in pending)
            return
        closing = self.closing(previous, following)
        groups: list[tuple[Format | None, list[int], list[Line]]] = []
        blanks: list[int] = []
        for ln, col in pending:
            if col is None:
                blanks.append(ln)
                continue
            # By column: no further than the next entry, it is that entry's; else
            # the deepest closing collection it lines up with, of those that no
            # comment line before it has closed (API.md).
            if following is not None and col <= following.column:
                closing = []
            while closing and closing[0][2] > col:
                del closing[0]
            target = closing[0] if closing else None
            fmt, base = (target[1], target[2]) if target else (None, -1)
            lines = [Line("", 0) for _ in blanks] + [self.line_of(ln, col, base)]
            groups.append((fmt, [*blanks, ln], lines))
            blanks = []
        for fmt, lns, lines in groups:
            if fmt is None:
                self.before(following, lines, root_format, lns)
            else:
                fmt.end.extend(lines)
                fmt.end_lines.extend(lns)
        if blanks:
            self.before(following, [Line("", 0) for _ in blanks], root_format, blanks)

    def before(
        self, following: _Anchor | None, lines: list[Line], root_format: Format, lns: list[int]
    ) -> None:
        if following is None:
            root_format.end.extend(lines)
            root_format.end_lines.extend(lns)
            return
        start = min(lns)
        if following.before_start is None or start < following.before_start:
            following.before_start = start
        for line in lines:
            if line.text:
                line.column -= following.column
        following.entry.before.extend(lines)

    def line_of(self, ln: int, col: int | None, base: int) -> Line:
        if col is None:
            return Line("", 0)
        return Line(self.lines[ln][col:].rstrip(), col - (base if base >= 0 else 0))

    def closing(
        self, previous: _Anchor, following: _Anchor | None
    ) -> list[tuple[Node, Format, int, int | None]]:
        """The block collections that hold ``previous`` but end before
        ``following``, deepest first: its collection and the ones around it."""
        stop = (following.line, following.column) if following else (len(self.lines) + 1, 0)
        found = []
        key: int | None = id(previous.owner_node)
        while key is not None:
            info = self.collections[key]
            node = info[0]
            if (node.end_line, node.end_column) > stop:
                break
            found.append(info)
            key = info[3]
        return found


def _is_flow(node: Node) -> bool:
    return isinstance(node, (MappingNode, SequenceNode)) and node.flow


def _in_order(node: Node) -> bool:
    """Whether every mapping in a collection has its keys in order."""
    if isinstance(node, MappingNode):
        keys = [
            plain_value(key.value) if key.style == "plain" else key.value for key, _ in node.pairs
        ]
        return keys == in_key_order(keys) and all(_in_order(value) for _, value in node.pairs)
    if isinstance(node, SequenceNode):
        return all(_in_order(item) for item in node.items)
    return True


def _null(node: Node) -> str | None:
    if isinstance(node, ScalarNode):
        if node.style == "":
            return ""
        if node.style == "plain" and core_type(node.value) == "null":
            return node.value
    return None
