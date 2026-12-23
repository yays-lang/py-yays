# SPDX-License-Identifier: LGPL-3.0-or-later
"""A recursive-descent parser for the YAYS subset of YAML 1.2.

It follows SPEC Appendix A over the lines produced by the reader: document
markers (§6), block collections by indentation (§7), flow collections (§8)
and scalars (§9). It decodes escapes, combines and reports surrogate pairs,
and names the YAML features YAYS excludes (§10) in its errors.

Block-context nodes always end at the end of a line. Each ``parse_*`` method
for one of them leaves ``self.ln`` at the first line after the node.
"""

from __future__ import annotations

from .error import ParserError, ScannerError
from .reader import Source
from .reporting import Reporter, SurrogatePair
from .schema import FLOW_INDICATORS, WHITE, is_marker, plain_end, plain_first_ok
from .tree import MappingNode, Node, ScalarNode, SequenceNode

__all__ = ["MAX_DEPTH", "MAX_KEY_LENGTH", "Parser"]

#: Deepest nesting of collections accepted (SPEC §13.4).
MAX_DEPTH = 127

#: Longest key, counted from its first character up to and including the
#: whitespace before its ``:`` (SPEC §9.5 rule 2).
MAX_KEY_LENGTH = 1024

_ESCAPES = {
    "0": "\x00",
    "a": "\x07",
    "b": "\x08",
    "t": "\t",
    "\t": "\t",
    "n": "\n",
    "v": "\x0b",
    "f": "\x0c",
    "r": "\r",
    "e": "\x1b",
    " ": " ",
    '"': '"',
    "/": "/",
    "\\": "\\",
    "N": "\x85",
    "_": "\xa0",
    "L": "\U00002028",
    "P": "\U00002029",
}
_HEX_LENGTH = {"x": 2, "u": 4, "U": 8}
_HEX_DIGITS = frozenset("0123456789abcdefABCDEF")


def _blank_or_comment(line: str) -> bool:
    stripped = line.lstrip(WHITE)
    return stripped == "" or stripped[0] == "#"


def _ws_or_eol(line: str, index: int) -> bool:
    return index >= len(line) or line[index] in WHITE


def _skip_white(line: str, index: int) -> int:
    while index < len(line) and line[index] in WHITE:
        index += 1
    return index


def _seq_entry(line: str, index: int) -> bool:
    return index < len(line) and line[index] == "-" and _ws_or_eol(line, index + 1)


def _is_hex(text: str, length: int) -> bool:
    return len(text) == length and all(char in _HEX_DIGITS for char in text)


class Parser:
    def __init__(self, source: Source, reporter: Reporter, allow_surrogate_pairs: bool) -> None:
        self.source = source
        self.lines = source.lines
        self.reporter = reporter
        self.allow_surrogate_pairs = allow_surrogate_pairs
        self.end = len(self.lines)
        self.ln = 0
        self.depth = 0
        # Quoted scalars may be scanned twice (once while looking for a key);
        # caching them keeps surrogate pairs from being reported twice.
        self._quoted: dict[tuple[int, int], tuple[ScalarNode, tuple[int, int]]] = {}

    # -- errors -----------------------------------------------------------------

    def error(
        self,
        problem: str,
        line: int,
        column: int,
        cls: type[ParserError] | type[ScannerError] = ParserError,
        context: str | None = None,
        context_at: tuple[int, int] | None = None,
    ) -> None:
        context_mark = self.source.mark(*context_at) if context_at else None
        raise cls(context, context_mark, problem, self.source.mark(line, column))

    def enter(self, line: int, column: int) -> None:
        self.depth += 1
        if self.depth > MAX_DEPTH:
            self.error(
                f"collections are nested more than {MAX_DEPTH} levels deep, "
                "py-yays's limit (SPEC §13.4)",
                line,
                column,
            )

    def leave(self) -> None:
        self.depth -= 1

    # -- document ----------------------------------------------------------------

    def parse(self) -> Node:
        """Parse the whole stream and return its root node."""
        lines = self.lines
        count = len(lines)
        i = 0
        while i < count:
            line = lines[i]
            if _blank_or_comment(line):
                i += 1
                continue
            if line.startswith("%"):
                self.error("directives are not permitted (SPEC §6.3)", i, 0)
            if is_marker(line, "---"):
                self._check_marker_line(i, "---")
                i += 1
            break
        start = i

        end = start
        while end < count:
            line = lines[end]
            if is_marker(line, "---"):
                self.error("multiple documents are not permitted (SPEC §6.1)", end, 0)
            if is_marker(line, "..."):
                break
            end += 1
        if end < count:
            self._check_marker_line(end, "...")
            for k in range(end + 1, count):
                line = lines[k]
                if _blank_or_comment(line):
                    continue
                if is_marker(line, "..."):
                    self.error(
                        "the document end marker '...' may appear only once (SPEC §6.2 rule 3)",
                        k,
                        0,
                    )
                if line.startswith("%"):
                    self.error("directives are not permitted (SPEC §6.3)", k, 0)
                self.error(
                    "only comments and blank lines may follow the document end marker; "
                    "multiple documents are not permitted (SPEC §6.1, §6.2 rule 2)",
                    k,
                    0,
                )
        self.end = end
        return self.parse_root(start)

    def _check_marker_line(self, ln: int, marker: str) -> None:
        rest = self.lines[ln][3:]
        if rest and not _blank_or_comment(rest):
            column = _skip_white(self.lines[ln], 3)
            if marker == "---":
                self.error(
                    "content is not permitted on the '---' line (SPEC §6.2 rule 1)", ln, column
                )
            self.error("only a comment may follow '...' on its line (SPEC §6.2 rule 2)", ln, column)

    def parse_root(self, start: int) -> Node:
        ln = self.next_content(start)
        if ln is None:
            self.error(
                "the document has no node; empty documents are not permitted (SPEC §6.5)",
                self.end,
                0,
            )
        indent = self.indent_of(ln)
        node = self.parse_block_node(ln, indent, -1, root=True)
        after = self.next_content(self.ln)
        if after is not None:
            self.check_continuation(node, after, self.indent_of(after), -1)
            if isinstance(node, (MappingNode, SequenceNode)) and self.lines[ln][indent] not in "[{":
                self.error(
                    "this line is indented less than the root collection (SPEC §6.4, §7.1)",
                    after,
                    self.indent_of(after),
                )
            self.error(
                "a document has exactly one root node; found more content after it (SPEC §6.1)",
                after,
                self.indent_of(after),
            )
        return node

    # -- lines and indentation -----------------------------------------------------

    def next_content(self, ln: int) -> int | None:
        """The first line at or after ``ln`` with content, or None."""
        while ln < self.end:
            if not _blank_or_comment(self.lines[ln]):
                return ln
            ln += 1
        return None

    def indent_of(self, ln: int) -> int:
        """The indentation of a block-context content line (SPEC §4.4)."""
        line = self.lines[ln]
        i = 0
        while i < len(line) and line[i] == " ":
            i += 1
        if i < len(line) and line[i] == "\t":
            self.error("tabs are not permitted in indentation (SPEC §4.4)", ln, i, ScannerError)
        return i

    # -- block nodes ----------------------------------------------------------------

    def parse_block_node(self, ln: int, col: int, n: int, root: bool = False) -> Node:
        """Parse a node that starts a line at column ``col`` > ``n``."""
        line = self.lines[ln]
        if _seq_entry(line, col):
            return self.parse_block_sequence(ln, col, shares_indent=False)
        key = self.try_implicit_key(ln, col, n)
        if key is not None:
            return self.parse_block_mapping(ln, col, key)
        if line[col] in "|>":
            if not root:
                self.error(
                    "a block scalar must start on the line of its key or '-' (SPEC §9.4 rule 3)",
                    ln,
                    col,
                )
            return self.parse_block_scalar(ln, col, n)
        return self.parse_flow_in_block(ln, col, n)

    def parse_flow_in_block(self, ln: int, col: int, n: int) -> Node:
        node, (end_ln, end_col) = self.parse_flow_node(ln, col, n, in_flow=False)
        self.expect_line_end(end_ln, end_col, node)
        self.ln = end_ln + 1
        return node

    def expect_line_end(self, ln: int, col: int, node: Node) -> None:
        """Only whitespace and a comment may follow a flow node on its line."""
        line = self.lines[ln]
        j = _skip_white(line, col)
        if j >= len(line):
            return
        char = line[j]
        if char == "#":
            if j > col:
                return
            self.error(
                "a comment must be separated from the content before it by whitespace "
                "(SPEC §5 rule 2)",
                ln,
                j,
                ScannerError,
            )
        if char == ":":
            if isinstance(node, (MappingNode, SequenceNode)):
                self.error(
                    "a flow collection cannot be a mapping key (SPEC §3.2 rule 1)",
                    node.line,
                    node.column,
                )
            if _ws_or_eol(line, j + 1):
                if node.end_line != node.line and isinstance(node, ScalarNode):
                    self.error(
                        "':' followed by whitespace is not permitted in a plain scalar "
                        "(SPEC §9.1 rule 3); check the indentation of this line, or quote "
                        "the value",
                        ln,
                        j,
                        ScannerError,
                    )
                self.error(
                    "a mapping cannot start on the same line as the key of its parent "
                    "mapping (SPEC §7.2 rule 8)",
                    node.line,
                    node.column,
                )
            self.error(
                "':' after a key must be followed by whitespace (SPEC §7.2 rule 3)",
                ln,
                j,
            )
        self.error(
            f"unexpected {char!r}; only a comment may follow the value on its line",
            ln,
            j,
        )

    def try_implicit_key(self, ln: int, col: int, n: int) -> tuple[ScalarNode, int] | None:
        """If a key followed by ``:`` and whitespace starts at (ln, col), return
        the key node and the column of the ``:``. ``n`` is the indentation of the
        block collection that would contain it as a value."""
        line = self.lines[ln]
        char = line[col]
        if char in "\"'":
            node, (end_ln, end) = self.scan_quoted(ln, col, n)
            line = self.lines[end_ln]
        elif plain_first_ok(line, col, False):
            end = plain_end(line, col, False)
            node = ScalarNode(ln, col, line[col:end], "plain", end_line=ln, end_column=end)
        else:
            return None
        colon = _skip_white(line, end)
        if colon >= len(line) or line[colon] != ":" or not _ws_or_eol(line, colon + 1):
            return None
        self.check_key(node, colon)
        return node, colon

    def check_key(self, key: ScalarNode, colon: int) -> None:
        if key.end_line != key.line:
            self.error(
                "a mapping key must be on a single line (SPEC §9.5 rule 1)", key.line, key.column
            )
        if key.style == "plain" and key.value.endswith(":"):
            self.error(
                "a plain scalar must not end with ':' (SPEC §9.1 rule 3); quote it",
                key.line,
                key.column,
                ScannerError,
            )
        if colon - key.column > MAX_KEY_LENGTH:
            self.error(
                f"a key may be at most {MAX_KEY_LENGTH} characters long, including "
                "any whitespace before its ':' (SPEC §9.5 rule 2)",
                key.line,
                key.column,
            )

    def not_a_key(self, ln: int, col: int) -> None:
        """Raise the most specific error for a mapping line without a valid key."""
        line = self.lines[ln]
        char = line[col]
        if char == ":" and _ws_or_eol(line, col + 1):
            self.error(
                "empty keys and explicit values (': value') are not permitted (SPEC §7.2 rule 2)",
                ln,
                col,
            )
        if _seq_entry(line, col):
            self.error(
                "expected a mapping key at this indentation, found a sequence entry (SPEC §7.1)",
                ln,
                col,
            )
        if char in "[{\"'":
            _, (end_ln, end_col) = self.parse_flow_node(ln, col, -1, in_flow=False)
            after = self.lines[end_ln]
            j = _skip_white(after, end_col)
            if j < len(after) and after[j] == ":":
                if char in "[{":
                    self.error(
                        "a flow collection cannot be a mapping key (SPEC §3.2 rule 1)", ln, col
                    )
                self.error(
                    "':' after a key must be followed by whitespace (SPEC §7.2 rule 3)",
                    end_ln,
                    j,
                )
        elif char in "|>":
            self.error("a block scalar cannot be a mapping key (SPEC §9.5 rule 1)", ln, col)
        else:
            self.check_node_start(ln, col, in_flow=False)
        hint = ""
        if char not in "\"'[{":
            text = line[col : plain_end(line, col, False)]
            if ":" in text:
                hint = "; ':' after a key must be followed by whitespace (SPEC §7.2 rule 3)"
        self.error(f"expected a mapping entry 'key: value' at this indentation{hint}", ln, col)

    def parse_block_mapping(self, ln: int, m: int, key: tuple[ScalarNode, int]) -> MappingNode:
        """Parse a block mapping whose entries start at column ``m``."""
        self.enter(ln, m)
        node = MappingNode(ln, m)
        while True:
            key_node, colon = key
            value = self.parse_map_value(ln, colon + 1, m)
            node.pairs.append((key_node, value))
            nxt = self.next_content(self.ln)
            if nxt is None:
                node.end_line, node.end_column = self.end, 0
                break
            indent = self.indent_of(nxt)
            if indent < m:
                node.end_line, node.end_column = nxt, indent
                self.ln = nxt
                break
            if indent > m:
                self.bad_indent(nxt, indent, value, m)
            ln = nxt
            found = self.try_implicit_key(ln, m, -1)
            if found is None:
                self.not_a_key(ln, m)
            key = found  # type: ignore[assignment]
        self.leave()
        return node

    def parse_map_value(self, ln: int, col: int, m: int) -> Node:
        """Parse the value after a block mapping key's ``:`` at (ln, col - 1)."""
        line = self.lines[ln]
        j = _skip_white(line, col)
        if j >= len(line) or line[j] == "#":
            return self.parse_next_line_value(ln, col - 1, m, in_sequence=False)
        char = line[j]
        if char in "|>":
            return self.parse_block_scalar(ln, j, m)
        if _seq_entry(line, j):
            self.error(
                "a block sequence cannot start on the same line as its key (SPEC §7.2 rule 4)",
                ln,
                j,
            )
        if self.try_implicit_key(ln, j, m) is not None:
            self.error(
                "a mapping cannot start on the same line as the key of its parent "
                "mapping (SPEC §7.2 rule 8)",
                ln,
                j,
            )
        return self.parse_flow_in_block(ln, j, m)

    def parse_next_line_value(self, ln: int, col: int, m: int, in_sequence: bool) -> Node:
        """Parse a value that starts on a following line, or the empty scalar."""
        # PyYAML puts an empty value just after its ':' or '-'.
        empty = ScalarNode(ln, col + 1, "", "", end_line=ln, end_column=col + 1)
        nxt = self.next_content(ln + 1)
        if nxt is None:
            self.ln = self.end
            return empty
        indent = self.indent_of(nxt)
        line = self.lines[nxt]
        if indent > m:
            return self.parse_block_node(nxt, indent, m)
        if not in_sequence and indent == m and _seq_entry(line, m):
            return self.parse_block_sequence(nxt, m, shares_indent=True)
        self.ln = nxt
        return empty

    def bad_indent(self, ln: int, indent: int, previous: Node, n: int) -> None:
        self.check_continuation(previous, ln, indent, n)
        self.error("unexpected indentation (SPEC §7.1)", ln, indent)

    def check_continuation(
        self, previous: Node, ln: int, col: int, n: int, in_flow: bool = False
    ) -> None:
        """Raise an error if (ln, col) would continue a plain scalar but for a
        comment or a tab in the indentation before it."""
        if (
            not isinstance(previous, ScalarNode)
            or previous.style != "plain"
            or (in_flow and not plain_first_ok(self.lines[ln], col, True))
        ):
            return
        between = range(previous.end_line + 1, ln)
        after = self.lines[previous.end_line][previous.end_column :]
        if any(
            text.lstrip(WHITE).startswith("#")
            for text in [after, *(self.lines[k] for k in between)]
        ):
            hint = "add a ',' before it" if in_flow else "use a block scalar"
            self.error(
                "a plain scalar cannot continue after a comment (SPEC §9.6 rule 4); "
                f"quote the value or {hint}",
                ln,
                col,
                ScannerError,
            )
        for k in between:
            if not self._blank_in_scalar(k, n):
                self.error(
                    "tabs are not permitted in indentation (SPEC §9.6 rule 2)",
                    k,
                    self.lines[k].index("\t"),
                    ScannerError,
                )

    def parse_block_sequence(self, ln: int, m: int, shares_indent: bool) -> SequenceNode:
        """Parse a block sequence whose ``-`` indicators are at column ``m``.

        ``shares_indent`` is true for a sequence at the indentation of its
        mapping key (SPEC §7.2 rule 6); it then ends at a line at that
        indentation that is not an entry, which belongs to the mapping.
        """
        self.enter(ln, m)
        node = SequenceNode(ln, m, indentless=shares_indent)
        while True:
            node.item_lines.append(ln)
            value = self.parse_seq_value(ln, m)
            node.items.append(value)
            nxt = self.next_content(self.ln)
            if nxt is None:
                node.end_line, node.end_column = self.end, 0
                break
            indent = self.indent_of(nxt)
            if indent < m:
                node.end_line, node.end_column = nxt, indent
                self.ln = nxt
                break
            if indent > m:
                self.bad_indent(nxt, indent, value, m)
            if not _seq_entry(self.lines[nxt], m):
                if shares_indent:
                    node.end_line, node.end_column = nxt, indent
                    self.ln = nxt
                    break
                self.error(
                    "expected a sequence entry '- ' at this indentation (SPEC §7.3)",
                    nxt,
                    m,
                )
            ln = nxt
        self.leave()
        return node

    def parse_seq_value(self, ln: int, m: int) -> Node:
        """Parse the value of the sequence entry whose ``-`` is at (ln, m)."""
        line = self.lines[ln]
        j = _skip_white(line, m + 1)
        if j >= len(line) or line[j] == "#":
            return self.parse_next_line_value(ln, m, m, in_sequence=True)
        char = line[j]
        if _seq_entry(line, j) or (char not in "|>" and self.try_implicit_key(ln, j, m)):
            if "\t" in line[m + 1 : j]:
                self.error(
                    "a compact collection must be separated from '-' by spaces only "
                    "(SPEC §7.3 rule 3)",
                    ln,
                    m + 1,
                    ScannerError,
                )
            if _seq_entry(line, j):
                return self.parse_block_sequence(ln, j, shares_indent=False)
            key = self.try_implicit_key(ln, j, m)
            return self.parse_block_mapping(ln, j, key)  # type: ignore[arg-type]
        if char in "|>":
            return self.parse_block_scalar(ln, j, m)
        return self.parse_flow_in_block(ln, j, m)

    # -- block scalars ------------------------------------------------------------------

    def parse_block_scalar(self, ln: int, col: int, n: int) -> ScalarNode:
        """Parse a literal or folded block scalar whose parent has indentation ``n``."""
        line = self.lines[ln]
        style = line[col]
        i = col + 1
        indicator: int | None = None
        chomping = ""
        for _ in range(2):
            if i >= len(line):
                break
            char = line[i]
            if char in "123456789" and indicator is None:
                indicator = int(char)
            elif char in "+-" and not chomping:
                chomping = char
            elif char == "0" and indicator is None:
                self.error(
                    "a block scalar's indentation indicator must be 1-9 (SPEC §9.4 rule 1)",
                    ln,
                    i,
                    ScannerError,
                )
            else:
                break
            i += 1
        rest = line[i:]
        if rest and not (rest[0] in WHITE and _blank_or_comment(rest)):
            self.error(
                "only whitespace and a comment may follow a block scalar header (SPEC §9.4 rule 2)",
                ln,
                i,
                ScannerError,
            )

        lines = self.lines
        first = ln + 1
        if indicator is not None:
            indent = n + indicator
        else:
            # YAML 1.2.2 §8.1.1.1: the first non-empty line sets the indentation.
            indent = None
            longest_empty = 0
            k = first
            while k < self.end:
                text = lines[k]
                spaces = len(text) - len(text.lstrip(" "))
                if spaces < len(text):
                    indent = spaces
                    break
                longest_empty = max(longest_empty, spaces)
                k += 1
            if indent is None or indent <= n:
                # That line is not in the scalar: the longest empty line sets it.
                indent = max(longest_empty, n + 1)
            elif longest_empty > indent:
                self.error(
                    "a leading empty line of a block scalar has more spaces than its "
                    "first content line (YAML 1.2.2 §8.1.1.1, SPEC §9.4 rule 4)",
                    ln,
                    col,
                    ScannerError,
                )

        body: list[str | None] = []  # None stands for an empty line
        k = first
        while k < self.end:
            text = lines[k]
            if len(text) <= indent and text.strip(" ") == "":
                body.append(None)
            elif len(text) - len(text.lstrip(" ")) >= indent:
                body.append(text[indent:])
            else:
                break
            k += 1
        self.ln = k
        if k < self.end and lines[k].lstrip(" ")[:1] == "\t" and _blank_or_comment(lines[k]):
            self.error(
                "a tab in the indentation of a blank or comment line right after a block "
                "scalar (SPEC §9.4 rule 5)",
                k,
                lines[k].index("\t"),
                ScannerError,
            )

        last = len(body) - 1
        while last >= 0 and body[last] is None:
            last -= 1
        trailing = len(body) - 1 - last
        content = body[: last + 1]
        if style == "|":
            value = "\n".join("" if text is None else text for text in content)
        else:
            value = self._fold(content)

        # The break after the last content line, and after each trailing empty
        # line, is missing only on an unterminated last line of the stream.
        final_newline = self.source.text.endswith("\n")
        line_count = len(lines)

        def has_break(index: int) -> bool:
            return first + index < line_count - 1 or final_newline

        if last >= 0 and chomping != "-" and has_break(last):
            value += "\n"
        if chomping == "+":
            value += "\n" * sum(1 for t in range(last + 1, last + 1 + trailing) if has_break(t))
        # It ends at the start of the line after it, or at the end of the stream.
        return ScalarNode(ln, col, value, style, end_line=k, end_column=0)

    @staticmethod
    def _fold(content: list[str | None]) -> str:
        """Fold the content lines of a folded block scalar (YAML 1.2.2 §8.1.3)."""
        chunks: list[str] = []
        index = 0
        breaks: list[str] = []
        while index < len(content) and content[index] is None:
            breaks.append("\n")
            index += 1
        while index < len(content):
            text = content[index]
            assert text is not None
            chunks.extend(breaks)
            normal = text[:1] not in (" ", "\t")
            chunks.append(text)
            index += 1
            breaks = []
            while index < len(content) and content[index] is None:
                breaks.append("\n")
                index += 1
            if index < len(content):
                following = content[index]
                assert following is not None
                if normal and following[:1] not in (" ", "\t"):
                    if not breaks:
                        chunks.append(" ")
                else:
                    chunks.append("\n")
        return "".join(chunks)

    # -- flow nodes -------------------------------------------------------------------

    def check_node_start(self, ln: int, col: int, in_flow: bool) -> None:
        """Raise a specific error if a plain scalar cannot start at (ln, col)."""
        line = self.lines[ln]
        char = line[col]
        following = line[col + 1] if col + 1 < len(line) else ""
        separated = following == "" or following in WHITE
        if char == "&":
            self.error("anchors are not permitted (SPEC §3.1)", ln, col)
        if char == "*":
            self.error("aliases are not permitted (SPEC §3.1)", ln, col)
        if char == "!":
            self.error("tags are not permitted (SPEC §3.1)", ln, col)
        if char == "?" and separated:
            self.error("explicit keys ('? key') are not permitted (SPEC §7.2 rule 2)", ln, col)
        if in_flow and char in "|>":
            self.error(
                "block scalars are not permitted inside flow collections (SPEC §8.3 rule 3)",
                ln,
                col,
            )
        if char == "-" and separated:
            if in_flow:
                self.error(
                    "block sequences are not permitted inside flow collections (SPEC §8.3 rule 3)",
                    ln,
                    col,
                )
            self.error("a block sequence cannot start here (SPEC §7.3)", ln, col)
        if char == ":" and (separated or (in_flow and following in FLOW_INDICATORS)):
            self.error("empty keys are not permitted (SPEC §7.2 rule 2, §8.2 rule 3)", ln, col)
        if char == "#":
            self.error(
                "a comment must be separated from the content before it by whitespace "
                "(SPEC §5 rule 2)",
                ln,
                col,
                ScannerError,
            )
        if char in ",]}" or char in "[{":
            self.error(f"unexpected {char!r}", ln, col)
        if not plain_first_ok(line, col, in_flow):
            self.error(
                f"a plain scalar cannot start with {char!r} (SPEC §9.1 rule 2); quote it",
                ln,
                col,
                ScannerError,
            )

    def parse_flow_node(
        self, ln: int, col: int, n: int, in_flow: bool
    ) -> tuple[Node, tuple[int, int]]:
        """Parse a flow node at (ln, col); return it and the position after it.

        ``n`` is the indentation of the enclosing block node (SPEC §8.3 rule 2).
        """
        char = self.lines[ln][col]
        if char == "[":
            return self.parse_flow_sequence(ln, col, n)
        if char == "{":
            return self.parse_flow_mapping(ln, col, n)
        if char in "\"'":
            return self.scan_quoted(ln, col, n)
        node, _ = self.scan_plain(ln, col, in_flow)
        return self.continue_plain(node, n, in_flow)

    def scan_plain(self, ln: int, col: int, in_flow: bool) -> tuple[ScalarNode, int]:
        """Scan one line of a plain scalar at (ln, col); return it and the column
        after it."""
        self.check_node_start(ln, col, in_flow)
        line = self.lines[ln]
        end = plain_end(line, col, in_flow)
        text = line[col:end]
        if text.endswith(":"):
            self.error(
                "a plain scalar must not end with ':' (SPEC §9.1 rule 3); quote it",
                ln,
                col,
                ScannerError,
            )
        return ScalarNode(ln, col, text, "plain", end_line=ln, end_column=end), end

    def continue_plain(
        self, node: ScalarNode, n: int, in_flow: bool
    ) -> tuple[ScalarNode, tuple[int, int]]:
        """Add the lines that continue a plain scalar (SPEC §9.6 rule 3)."""
        lines = self.lines
        ln, end = node.end_line, node.end_column
        parts = [node.value]
        while _skip_white(lines[ln], end) == len(lines[ln]):
            nxt = ln + 1
            while nxt < self.end and self._blank_in_scalar(nxt, n):
                nxt += 1
            if nxt >= self.end:
                break
            line = lines[nxt]
            start = _skip_white(line, 0)
            if not self._indented(nxt, n) or line[start] == "#":
                break
            if in_flow and line[start] in FLOW_INDICATORS:
                break
            if line[start] == ":" and not plain_first_ok(line, start, in_flow):
                break
            breaks = nxt - ln - 1
            ln, end = nxt, plain_end(line, start, in_flow)
            parts.append("\n" * breaks or " ")
            parts.append(line[start:end])
        node.value = "".join(parts)
        node.end_line, node.end_column = ln, end
        return node, (ln, end)

    def _indented(self, ln: int, n: int) -> bool:
        """Whether a line is indented as a continuation line inside a block
        collection at indentation ``n`` must be (SPEC §9.6 rule 2)."""
        return self.lines[ln].startswith(" " * (n + 1))

    def _blank_in_scalar(self, ln: int, n: int) -> bool:
        """Whether a line is a blank line of a scalar: spaces, and tabs only after
        the required indentation (SPEC §9.6 rule 2)."""
        line = self.lines[ln]
        return not line.strip(" ") or (not line.strip(WHITE) and self._indented(ln, n))

    def skip_sep(
        self, ln: int, col: int, n: int, opened: tuple[int, int], kind: str
    ) -> tuple[int, int]:
        """Skip whitespace, comments and line breaks inside a flow collection."""
        lines = self.lines
        required = n + 1 if n >= 0 else 0
        while True:
            line = lines[ln]
            j = _skip_white(line, col)
            if j < len(line) and (line[j] != "#" or (j > 0 and line[j - 1] not in WHITE)):
                return ln, j
            ln += 1
            while True:
                if ln >= self.end:
                    self.error(
                        f"unterminated flow {kind}; it reaches the end of the document (SPEC §8)",
                        *opened,
                    )
                if not _blank_or_comment(lines[ln]):
                    break
                ln += 1
            line = lines[ln]
            spaces = 0
            while spaces < len(line) and line[spaces] == " ":
                spaces += 1
            if spaces < required:
                self.error(
                    "a continuation line of a flow collection must be indented more "
                    "than the block node that contains it (SPEC §8.3 rule 2)",
                    ln,
                    spaces,
                    ScannerError,
                )
            col = spaces

    def _flow_followup(self, item: Node, found: tuple[int, int], closer: str, n: int) -> None:
        """Raise the error for an unexpected token after a flow entry."""
        ln, col = found
        char = self.lines[ln][col]
        self.check_continuation(item, ln, col, n, in_flow=True)
        self.error(f"expected ',' or {closer!r}, found {char!r}", ln, col)

    def parse_flow_sequence(
        self, ln: int, col: int, n: int
    ) -> tuple[SequenceNode, tuple[int, int]]:
        self.enter(ln, col)
        opened = (ln, col)
        node = SequenceNode(ln, col, flow=True)
        ln, col = self.skip_sep(ln, col + 1, n, opened, "sequence")
        if self.lines[ln][col] == "]":
            self.leave()
            node.end_line, node.end_column = ln, col + 1
            return node, (ln, col + 1)
        while True:
            char = self.lines[ln][col]
            if char == ",":
                self.error(
                    "empty entries are not permitted in flow sequences (SPEC §8.1 rules 2, 3)",
                    ln,
                    col,
                )
            item, item_end = self.parse_flow_node(ln, col, n, in_flow=True)
            ln, col = self.skip_sep(*item_end, n, opened, "sequence")
            char = self.lines[ln][col]
            if char == ":":
                self.error(
                    "single-pair entries ('[a: b]') are not permitted in flow sequences "
                    "(SPEC §8.1 rule 3)",
                    ln,
                    col,
                )
            node.items.append(item)
            if char == ",":
                ln, col = self.skip_sep(ln, col + 1, n, opened, "sequence")
                char = self.lines[ln][col]
                if char == "]":
                    break
                if char == ",":
                    self.error("repeated ',' in a flow sequence (SPEC §8.1 rule 2)", ln, col)
                continue
            if char == "]":
                break
            self._flow_followup(item, (ln, col), "]", n)
        self.leave()
        node.end_line, node.end_column = ln, col + 1
        return node, (ln, col + 1)

    def parse_flow_key(self, ln: int, col: int, n: int) -> tuple[ScalarNode, int]:
        line = self.lines[ln]
        char = line[col]
        if char in "\"'":
            key, (end_ln, end) = self.scan_quoted(ln, col, n)
            if end_ln != ln:
                self.error("a mapping key must be on a single line (SPEC §9.5 rule 1)", ln, col)
            return key, end
        if char in "[{":
            _, (end_ln, end_col) = self.parse_flow_node(ln, col, n, in_flow=True)
            after = self.lines[end_ln]
            j = _skip_white(after, end_col)
            if j < len(after) and after[j] == ":":
                self.error("a flow collection cannot be a mapping key (SPEC §3.2 rule 1)", ln, col)
            self.error("expected a key in the flow mapping", ln, col)
        return self.scan_plain(ln, col, in_flow=True)

    def parse_flow_mapping(self, ln: int, col: int, n: int) -> tuple[MappingNode, tuple[int, int]]:
        self.enter(ln, col)
        opened = (ln, col)
        node = MappingNode(ln, col, flow=True)
        ln, col = self.skip_sep(ln, col + 1, n, opened, "mapping")
        if self.lines[ln][col] == "}":
            self.leave()
            node.end_line, node.end_column = ln, col + 1
            return node, (ln, col + 1)
        while True:
            line = self.lines[ln]
            char = line[col]
            if char == ",":
                self.error(
                    "empty entries are not permitted in flow mappings (SPEC §8.2 rules 2, 5)",
                    ln,
                    col,
                )
            key, key_end = self.parse_flow_key(ln, col, n)
            colon = _skip_white(line, key_end)
            if colon < len(line) and line[colon] == ":":
                self.check_key(key, colon)
                following = line[colon + 1] if colon + 1 < len(line) else ""
                if key.style == "plain" and following not in ("", " ", "\t"):
                    if following in ",}":
                        self.error(
                            "every pair in a flow mapping must have a value; write null "
                            'or "" (SPEC §8.2 rule 5)',
                            ln,
                            colon,
                        )
                    self.error(
                        "':' after a plain key must be followed by whitespace (SPEC §8.2 rule 4)",
                        ln,
                        colon,
                    )
                vln, vcol = self.skip_sep(ln, colon + 1, n, opened, "mapping")
                if self.lines[vln][vcol] in ",}":
                    self.error(
                        "every pair in a flow mapping must have a value; write null "
                        'or "" (SPEC §8.2 rule 5)',
                        vln,
                        vcol,
                    )
                value, value_end = self.parse_flow_node(vln, vcol, n, in_flow=True)
            else:
                found_ln, found_col = self.skip_sep(ln, key_end, n, opened, "mapping")
                found = self.lines[found_ln][found_col]
                if found == ":":
                    self.error(
                        "a flow mapping key and its ':' must be on the same line "
                        "(SPEC §8.2 rule 3)",
                        found_ln,
                        found_col,
                    )
                if key.style == "plain" and colon >= len(line) and found not in ",}[]{":
                    self.error(
                        "a mapping key must be on a single line (SPEC §9.5 rule 1)",
                        key.line,
                        key.column,
                    )
                if found in ",}":
                    message = "every pair in a flow mapping must have a value (SPEC §8.2 rule 5)"
                    if key.style == "plain" and ":" in key.value:
                        message += (
                            f"; {key.value!r} is a single plain key: put whitespace "
                            "after ':' (SPEC §8.2 rule 4)"
                        )
                    self.error(message, key.line, key.column)
                self.error(
                    f"expected ':' after the flow mapping key, found {found!r}",
                    found_ln,
                    found_col,
                )
            node.pairs.append((key, value))
            ln, col = self.skip_sep(*value_end, n, opened, "mapping")
            char = self.lines[ln][col]
            if char == ",":
                ln, col = self.skip_sep(ln, col + 1, n, opened, "mapping")
                char = self.lines[ln][col]
                if char == "}":
                    break
                if char == ",":
                    self.error("repeated ',' in a flow mapping (SPEC §8.2 rule 2)", ln, col)
                continue
            if char == "}":
                break
            if char == ":":
                self.error(
                    "unexpected ':'; a flow mapping value cannot itself be a key (SPEC §8.2)",
                    ln,
                    col,
                )
            self._flow_followup(value, (ln, col), "}", n)
        self.leave()
        node.end_line, node.end_column = ln, col + 1
        return node, (ln, col + 1)

    # -- quoted scalars ------------------------------------------------------------

    def scan_quoted(self, ln: int, col: int, n: int) -> tuple[ScalarNode, tuple[int, int]]:
        """Scan a quoted scalar at (ln, col) inside a block collection at
        indentation ``n``; return it and the position after it."""
        cached = self._quoted.get((ln, col))
        if cached is None:
            scan = self._scan_single if self.lines[ln][col] == "'" else self._scan_double
            cached = self._quoted[(ln, col)] = scan(ln, col, n)
        return cached

    def _next_quoted_line(self, ln: int, opened: tuple[int, int], n: int) -> tuple[int, int, int]:
        """The line that continues a quoted scalar after line ``ln``, the column its
        text starts at, and the number of blank lines before it (SPEC §9.6)."""
        lines = self.lines
        nxt = ln + 1
        while nxt < self.end and self._blank_in_scalar(nxt, n):
            nxt += 1
        single = lines[opened[0]][opened[1]] == "'"
        if nxt >= self.end:
            self.error(
                f"unterminated {'single' if single else 'double'}-quoted scalar; it reaches "
                f"the end of the document (SPEC §9.{2 if single else 3})",
                *opened,
                ScannerError,
            )
        line = lines[nxt]
        if not self._indented(nxt, n):
            spaces = len(line) - len(line.lstrip(" "))
            self.error(
                "tabs are not permitted in indentation (SPEC §9.6 rule 2)"
                if line[spaces] == "\t"
                else "this line of the quoted scalar must be indented more than the block "
                "collection that contains it (SPEC §9.6 rule 2); is a closing quote missing?",
                nxt,
                spaces,
                ScannerError,
                "while scanning a quoted scalar",
                opened,
            )
        return nxt, _skip_white(line, 0), nxt - ln - 1

    def _scan_single(self, ln: int, col: int, n: int) -> tuple[ScalarNode, tuple[int, int]]:
        opened = (ln, col)
        line = self.lines[ln]
        parts = []
        i = col + 1
        while True:
            k = line.find("'", i)
            if k < 0:
                parts.append(line[i:].rstrip(WHITE))
                ln, i, blank = self._next_quoted_line(ln, opened, n)
                line = self.lines[ln]
                parts.append("\n" * blank or " ")
                continue
            parts.append(line[i:k])
            if k + 1 < len(line) and line[k + 1] == "'":
                parts.append("'")
                i = k + 2
                continue
            end = (ln, k + 1)
            return ScalarNode(*opened, "".join(parts), "'", end_line=ln, end_column=k + 1), end

    def _scan_double(self, ln: int, col: int, n: int) -> tuple[ScalarNode, tuple[int, int]]:
        opened = (ln, col)
        line = self.lines[ln]
        parts = []
        i = col + 1
        while True:
            length = len(line)
            k = i
            while k < length and line[k] != '"' and line[k] != "\\":
                k += 1
            if k >= length:
                # Whitespace written as an escape is a part of its own, so it stays.
                parts.append(line[i:].rstrip(WHITE))
                ln, i, blank = self._next_quoted_line(ln, opened, n)
                line = self.lines[ln]
                parts.append("\n" * blank or " ")
                continue
            parts.append(line[i:k])
            if line[k] == '"':
                end = (ln, k + 1)
                return ScalarNode(*opened, "".join(parts), '"', end_line=ln, end_column=k + 1), end
            if k + 1 >= length:
                # An escaped line break (SPEC §9.6 rule 5).
                ln, i, blank = self._next_quoted_line(ln, opened, n)
                line = self.lines[ln]
                parts.append("\n" * blank)
                continue
            code = line[k + 1]
            if code in _ESCAPES:
                parts.append(_ESCAPES[code])
                i = k + 2
                continue
            if code not in _HEX_LENGTH:
                self.error(
                    f"unknown escape sequence '\\{code}' (SPEC §9.3 rule 3)",
                    ln,
                    k,
                    ScannerError,
                )
            size = _HEX_LENGTH[code]
            digits = line[k + 2 : k + 2 + size]
            if not _is_hex(digits, size):
                self.error(
                    f"'\\{code}' must be followed by {size} hexadecimal digits (SPEC §9.3 rule 2)",
                    ln,
                    k,
                    ScannerError,
                )
            point = int(digits, 16)
            i = k + 2 + size
            if code == "u" and 0xD800 <= point <= 0xDBFF:
                low_digits = line[i + 2 : i + 6]
                if line.startswith("\\u", i) and _is_hex(low_digits, 4):
                    low = int(low_digits, 16)
                    if 0xDC00 <= low <= 0xDFFF:
                        combined = 0x10000 + ((point - 0xD800) << 10) + (low - 0xDC00)
                        self._surrogate_pair(ln, k, line[k : i + 6], combined)
                        parts.append(chr(combined))
                        i += 6
                        continue
                self.error(
                    f"'\\u{digits}' is a high surrogate that is not followed by a low "
                    "surrogate escape; lone surrogates are not permitted (SPEC §9.3 rule 4)",
                    ln,
                    k,
                    ScannerError,
                )
            if 0xD800 <= point <= 0xDFFF:
                if code == "u":
                    problem = (
                        f"'\\u{digits}' is a low surrogate without a high surrogate "
                        "before it; lone surrogates are not permitted (SPEC §9.3 rule 4)"
                    )
                else:
                    problem = (
                        f"'\\U{digits}' is a surrogate code point, not a character "
                        "(SPEC §9.3 rule 4)"
                    )
                self.error(problem, ln, k, ScannerError)
            if point > 0x10FFFF:
                self.error(
                    f"'\\U{digits}' is above U+10FFFF and does not denote a character "
                    "(SPEC §9.3 rule 5, Q11)",
                    ln,
                    k,
                    ScannerError,
                )
            parts.append(chr(point))

    def _surrogate_pair(self, ln: int, col: int, escape: str, code_point: int) -> None:
        if not self.allow_surrogate_pairs:
            self.error(
                f"surrogate pair escapes such as {escape} are not permitted with "
                f"allow_surrogate_pairs=False (SPEC §11.5 rule 3); write the character "
                f"itself or \\U{code_point:08X}",
                ln,
                col,
                ScannerError,
            )
        self.reporter.surrogate_pair(SurrogatePair((ln + 1, col + 1), escape, code_point))
