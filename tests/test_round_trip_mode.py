# SPDX-License-Identifier: LGPL-3.0-or-later
"""YAML() round-trip mode: comments and styles through a load and dump (API.md,
"Round-trip mode"). SPEC §12.4 rule 8 leaves keeping comments to implementations."""

from __future__ import annotations

import copy
import io
import math
import random
import time

import pytest

import yays
from helpers import load, plain, typed
from test_roundtrip import random_data
from yays.scalarstring import LiteralScalarString

pytestmark = pytest.mark.filterwarnings("ignore::yays.CastWarning")


def rt(**settings: object) -> yays.YAML:
    y = yays.YAML()
    layout = settings.pop("indent", None)
    if layout is not None:
        y.indent(mapping=layout[0], sequence=layout[1], offset=layout[2])
    for name, value in settings.items():
        setattr(y, name, value)
    return y


def text_of(y: yays.YAML, data: object) -> str:
    out = io.StringIO()
    y.dump(data, out)
    return out.getvalue()


def again(text: str, **settings: object) -> str:
    y = rt(**settings)
    return text_of(y, y.load(text))


# Documents in the default layout (2, 2, 0) that come back byte for byte.
UNCHANGED = [
    # Head, end-of-line, before-entry, nested-end and tail comments, blank lines.
    "# head comment\n"
    "\n"
    "name: alpha   # the name\n"
    "servers:      # list\n"
    "- web       # first\n"
    "# before second\n"
    "- host: a\n"
    "  port: 8080\n"
    "  roles: [x, y]   # flow\n"
    "\n"
    "deep:\n"
    "  inner: |\n"
    "    text\n"
    "  # end of deep\n"
    "other: q\n"
    "# tail\n",
    # Null spellings.
    "a: ~\nb:\nc: Null\nd: NULL\ne: null\n",
    # Block scalars: literal, folded with its folds, keep and strip chomping.
    "lit: |\n  one\n  two\n"
    "fold: >\n  one two\n  three four\n"
    "keep: |+\n  x\n\n"
    "strip: >-\n  y\n"
    "after: z\n",
    # A comment after a block scalar header, and after a key with a nested value.
    "k: |  # header\n  text\nm:  # nested\n  n: o\n",
    # Compact entries: the end-of-line comment belongs to the innermost entry.
    "- a: 1  # c\n  b: 2\n- - x  # d\n  - y\n",
    # Flow style kept on nested collections, block elsewhere.
    "a: {b: c, d: [e, f]}\ng:\n- h\n- {i: j}\n",
    # Non-ASCII text (allow_unicode is on in round-trip mode).
    "name: café   # 日本語\n",
    # Aligned comments.
    "a: 1      # x\nbbb: 22   # y\n",
    # A root sequence and indented comment lines.
    "# items\n- a\n  # about b\n- b\n",
]


class TestTypes:
    """API.md, "Round-trip mode", "What load returns"."""

    def test_commented_types(self):
        data = rt().load("a: {b: c}\nl: [x]\nlit: |\n  t\nf: >\n  u\nq: 'v'\n")
        assert type(data) is yays.comments.CommentedMap
        assert type(data["a"]) is yays.comments.CommentedMap
        assert type(data["l"]) is yays.comments.CommentedSeq
        assert type(data["lit"]) is yays.scalarstring.LiteralScalarString
        assert type(data["f"]) is yays.scalarstring.FoldedScalarString
        assert type(data["q"]) is str  # quotes kept only with preserve_quotes
        assert data == yays.safe_load("a: {b: c}\nl: [x]\nlit: |\n  t\nf: >\n  u\nq: 'v'\n")

    def test_preserve_quotes(self):
        data = rt(preserve_quotes=True).load("'k': 'v'\n\"m\": \"w\"\np: plain\n")
        keys = list(data)
        assert type(keys[0]) is yays.scalarstring.SingleQuotedScalarString
        assert type(keys[1]) is yays.scalarstring.DoubleQuotedScalarString
        assert type(data["k"]) is yays.scalarstring.SingleQuotedScalarString
        assert type(data["m"]) is yays.scalarstring.DoubleQuotedScalarString
        assert type(data["p"]) is str

    @pytest.mark.parametrize("typ", ["safe", "base", "unsafe", "full"])
    def test_other_typ_values_load_plain_types(self, typ):
        data = yays.YAML(typ=typ).load("# c\na: |\n  t\nl: [x]\n")
        assert type(data) is dict and type(data["a"]) is str and type(data["l"]) is list

    def test_allow_unicode_default(self):
        # API.md, "Round-trip mode".
        assert yays.YAML().allow_unicode is True
        assert yays.YAML(typ="safe").allow_unicode is False

    def test_ruamel_module_names(self):
        from yays.comments import CommentedMap, CommentedSeq
        from yays.scalarstring import (
            DoubleQuotedScalarString,
            FoldedScalarString,
            LiteralScalarString,
            SingleQuotedScalarString,
        )

        assert issubclass(CommentedMap, dict) and issubclass(CommentedSeq, list)
        for cls in (
            DoubleQuotedScalarString,
            FoldedScalarString,
            LiteralScalarString,
            SingleQuotedScalarString,
        ):
            assert issubclass(cls, str)

    def test_not_provided(self):
        data = rt().load("a: b\n")
        assert not hasattr(data, "ca")
        assert not hasattr(data, "lc")


class TestUnchanged:
    """API.md, "Round-trip mode", "Line for line"."""

    @pytest.mark.parametrize("text", UNCHANGED)
    def test_line_for_line(self, text):
        # API.md, "Line for line".
        assert again(text) == text

    def test_in_a_wider_layout(self):
        text = (
            "# head\nservers:\n  - name: alpha   # n\n    port: 8080\n"
            "  # before beta\n  - name: beta\n"
        )
        assert again(text, indent=(2, 4, 2)) == text

    def test_preserved_quotes(self):
        text = "'k': 'v'   # c\n\"m\": \"w\"\nport: '8080'\n"
        assert again(text, preserve_quotes=True) == text

    def test_output_is_yays(self):
        for text in UNCHANGED:
            assert load(again(text)) == load(text)


class TestRewritten:
    """API.md, "Round-trip mode", "Line for line": what an unedited document keeps,
    and what a changed entry does not."""

    @pytest.mark.parametrize(
        "text",
        [
            "a:\n    b: c   # x\n    # before d\n    d: e\n",
            "a:   b\nc: [ x ,y ]\n",
            "a: 'x'\nb: \"\\x41\"\n",
            "---\na: b   \n...\n",
            "a:  # kept\n  [1, 2]  # kept\n",
            "a:\n  # kept\n  x\n",
            "a: [x,  # kept\n  y]\n",
            "# kept\nx  # kept\n",
            "# kept\n{a: b}\n",
            "{a: b}\n# kept\n",
            "a: 1\t# tab\n",
            "\ufeffa: 1   # c\r\nb: 2\r\n",
            "--- # start\na: b\n... # end\n",
            "a: |2\n  x\n",
            "-   x\n",
            "a: 1",
        ],
    )
    def test_unedited_comes_back_line_for_line(self, text):
        # Everything the earlier model rewrote is now kept while unchanged.
        y = rt()
        out = io.StringIO()
        y.dump(y.load(text), out)
        assert out.getvalue() == text

    @pytest.mark.parametrize(
        ("text", "key", "value", "expected"),
        [
            # A changed entry keeps its collection's indentation and comments.
            (
                "a:\n    b: c   # x\n    # before d\n    d: e\n",
                ("a", "d"),
                "E",
                "a:\n    b: c   # x\n    # before d\n    d: E\n",
            ),
            # Spacing and flow layout of a changed entry follow the settings.
            ("a:   b\nc: [ x ,y ]\n", ("c", 1), "z", "a:   b\nc: [x, z]\n"),
            # An unchanged neighbour keeps its quotes and escapes.
            ("a: 'x'\nb: \"\\x41\"\n", ("b",), "B", "a: 'x'\nb: B\n"),
            # Markers and the text around the entries stay.
            ("---\na: b   \n...\n", ("a",), "c", "---\na: c\n...\n"),
            # A changed value on the next line moves up; its key comment goes.
            ("a:  # gone\n  [x, y]  # kept\n", ("a", 1), "z", "a: [x, z]  # kept\n"),
            # Comments inside a changed flow collection are not kept.
            ("a: [x,  # gone\n  y]\n", ("a", 1), "z", "a: [x, z]\n"),
            # A tab before a changed entry's comment is written as spaces.
            ("a: 1\t# tab\nb: 2\n", ("a",), "9", "a: '9' # tab\nb: 2\n"),
            # New lines take the document's line break; the BOM stays.
            ("\ufeffa: 1   # c\r\nb: 2\r\n", ("b",), "3", "\ufeffa: 1   # c\r\nb: '3'\r\n"),
            # Text that starts with a tab gets an indicator (SPEC §12.4 rule 10).
            (
                "a: >\n  \tx\n  y\nb: 2\n",
                ("b",),
                LiteralScalarString("\tz\n"),
                "a: >\n  \tx\n  y\nb: |2\n  \tz\n",
            ),
            # An unchanged neighbour keeps its unneeded indicator.
            ("a: |2\n  x\nb: c\n", ("b",), "d", "a: |2\n  x\nb: d\n"),
            # A changed item keeps the sequence's item column.
            ("-   x\n-   y\n", (1,), "z", "-   x\n-   z\n"),
            # A changed typed-looking string keeps quotes (SPEC §12.4 rule 4).
            ("v: x\n", ("v",), "3.10", "v: '3.10'\n"),
        ],
    )
    def test_changed_entry(self, text, key, value, expected):
        y = rt()
        data = y.load(text)
        target = data
        for part in key[:-1]:
            target = target[part]
        target[key[-1]] = value
        assert text_of(y, data) == expected

    def test_comment_line_never_left_of_column_zero(self):
        text = "a:\n  b: 1\n# low\n  c: 2\n"
        assert again(text, indent=(1, 2, 0)) == "a:\n b: 1\n# low\n c: 2\n"

    def test_folded_with_a_more_indented_line(self):
        y = rt()
        text = "f: >\n  a\n   b\n"
        assert again(text) == text  # unchanged: written as loaded
        data = y.load(text)
        data["f"] = "x\n y\n"
        assert text_of(y, data) == "f: |\n  x\n   y\n"  # changed: written literal

    def test_changed_long_flow_is_wrapped(self):
        words = ", ".join(f"w{i:02d}" for i in range(30))
        text = f"a: [{words}]\n"
        assert again(text) == text  # unchanged: one line, as read
        y = rt()
        data = y.load(text)
        data["a"].append("w30")
        out = text_of(y, data)
        assert out.count("\n") > 1 and load(out) == {"a": [f"w{i:02d}" for i in range(31)]}

    def test_changed_folded_scalar_is_refolded(self):
        y = rt(width=20)
        data = y.load("f: >\n  one two\n  three\n")
        data["f"] = "alpha beta gamma delta epsilon zeta\n"
        out = text_of(y, data)
        assert out.startswith("f: >\n") and load(out) == {"f": data["f"]}
        # Re-folded at width: a line breaks once it has passed width (DESIGN.md,
        # "`default_style='>'` writes folded block scalars").
        body = out.splitlines()[1:]
        assert len(body) > 1 and all(len(line.rsplit(" ", 1)[0]) <= 20 for line in body)
        assert type(data["f"]) is yays.scalarstring.FoldedScalarString


class TestPlacement:
    """API.md, "Round-trip mode", "Where a comment goes"."""

    def test_head_comments_belong_to_the_root(self):
        y = rt()
        data = y.load("# licence\n\nfirst: 1\nsecond: 2\n")
        del data["first"]
        assert text_of(y, data) == "# licence\n\nsecond: 2\n"

    def test_comment_line_after_a_nested_collection_goes_by_column(self):
        y = rt()
        text = "a:\n  x: 1\n  # end of a\n# about b\nb: 2\n"
        data = y.load(text)
        del data["b"]
        assert text_of(y, data) == "a:\n  x: 1\n  # end of a\n"
        data = y.load(text)
        del data["a"]
        assert text_of(y, data) == "# about b\nb: 2\n"

    def test_tail_comments_stay_at_the_end(self):
        y = rt()
        data = y.load("a: 1\n# tail\n")
        data["b"] = "2"
        assert text_of(y, data) == "a: 1\nb: '2'\n# tail\n"

    def test_comment_lines_move_with_their_entry(self):
        # "# about a" is a head comment; a key popped and added again is new.
        y = rt()
        data = y.load("# about a\na: 1\n# about b\nb: 2\n")
        value = data.pop("a")
        data["a"] = value
        assert text_of(y, data) == "# about a\n# about b\nb: 2\na: 1\n"
        data = y.load("x: 0\n# about a\na: 1\nb: 2\n")
        value = data.pop("a")
        assert text_of(y, data) == "x: 0\nb: 2\n"

    def test_comment_line_after_a_sequence_without_indentation(self):
        y = rt()
        text = "s:\n- x\n# about b\nb: 1\n"
        data = y.load(text)
        del data["s"]
        assert text_of(y, data) == "# about b\nb: 1\n"
        data = y.load(text)
        del data["b"]
        assert text_of(y, data) == "s:\n- x\n"

    def test_comment_line_between_depths(self):
        y = rt()
        text = "a:\n  x: 0\n  b:\n    c: 1\n  # mid\nd: 2\n"
        data = y.load(text)
        del data["d"]
        assert text_of(y, data) == "a:\n  x: 0\n  b:\n    c: 1\n  # mid\n"
        data = y.load(text)
        del data["a"]["b"]
        assert text_of(y, data) == "a:\n  x: 0\n  # mid\nd: 2\n"
        data["a"]["y"] = "1"
        assert text_of(y, data) == "a:\n  x: 0\n  y: '1'\n  # mid\nd: 2\n"
        deeper = y.load("a:\n  x: 0\n  b:\n    c: 1\n    # deep\nd: 2\n")
        del deeper["a"]["b"]
        assert text_of(y, deeper) == "a:\n  x: 0\nd: 2\n"

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("a:\n  b: 1\n# r\n  # n\n", "a:\n  b: 1\n  c: 2\n# r\n  # n\n"),
            (
                "a:\n  b: 1\n  # e\n# d\n\n  # n\nd: 1\n",
                "a:\n  b: 1\n  c: 2\n  # e\n# d\n\n  # n\nd: 1\n",
            ),
            (
                "a:\n  b:\n    x: 1\n  # b\n    # n\nd: 1\n",
                "a:\n  b:\n    x: 1\n  c: 2\n  # b\n    # n\nd: 1\n",
            ),
        ],
    )
    def test_comment_line_deeper_than_the_one_before_it(self, text, expected):
        # A collection that a comment line has closed takes no later one, so the
        # lines keep their order and each is written once.
        y = rt()
        data = y.load(text)
        data["a"]["c"] = 2
        assert text_of(y, data) == expected

    def test_comment_lines_inside_an_item_mapping(self):
        y = rt()
        text = "- a: 1\n  # about b\n  b: 2\n"
        assert again(text) == text
        data = y.load(text)
        del data[0]["b"]
        assert text_of(y, data) == "- a: 1\n"

    def test_compact_entries_own_their_comments(self):
        # The end-of-line comment is the innermost entry's, the lines before are
        # the outermost's.
        y = rt()
        data = y.load("- x\n# before\n- a: 1  # c\n  b: 2\n")
        del data[1]["a"]
        assert text_of(y, data) == "- x\n# before\n- b: 2\n"
        data = y.load("- x\n# before\n- a: 1  # c\n  b: 2\n")
        del data[1]
        assert text_of(y, data) == "- x\n"

    def test_blank_lines_after_a_block_scalar(self):
        text = "a: |\n  x\n\n\nb: c\n"
        assert again(text) == text
        y = rt()
        data = y.load(text)
        del data["b"]
        assert text_of(y, data) == "a: |\n  x\n"


class TestEdits:
    """API.md, "Round-trip mode", "Changes to the data"."""

    def test_changed_value_keeps_its_comment_column(self):
        y = rt()
        data = y.load("a: 1      # x\nbbb: 22   # y\n")
        data["a"] = "1000"
        assert text_of(y, data) == "a: '1000' # x\nbbb: 22   # y\n"  # a string
        data["a"] = "a long value"
        assert text_of(y, data) == "a: a long value # x\nbbb: 22   # y\n"

    def test_new_key_has_no_comment(self):
        y = rt()
        data = y.load("a: 1   # x\n")
        data["b"] = "2"
        assert text_of(y, data) == "a: 1   # x\nb: '2'\n"

    def test_deleted_key_takes_its_comments(self):
        y = rt()
        data = y.load("a: 1\n# about b\nb: 2   # x\nc: 3\n")
        del data["b"]
        assert text_of(y, data) == "a: 1\nc: 3\n"

    def test_replaced_scalar_keeps_its_style(self):
        y = rt(preserve_quotes=True)
        data = y.load("lit: |\n  old\nq: 'old'\nn: ~\n")
        data["lit"] = "new\nlines\n"
        data["q"] = "new"
        data["n"] = None
        assert type(data["lit"]) is yays.scalarstring.LiteralScalarString
        assert type(data["q"]) is yays.scalarstring.SingleQuotedScalarString
        assert text_of(y, data) == "lit: |\n  new\n  lines\nq: 'new'\nn: ~\n"

    def test_style_that_cannot_hold_the_value_is_replaced(self):
        y = rt(preserve_quotes=True)
        data = y.load("q: 'x'\n")
        data["q"] = "two\nlines"
        # Single quotes cannot hold a line break; a multi-line string is literal.
        assert text_of(y, data) == "q: |-\n  two\n  lines\n"

    def test_replaced_collection_uses_the_settings(self):
        y = rt()
        data = y.load("a: {b: c}   # x\n")
        data["a"] = {"d": "e"}
        assert text_of(y, data) == "a:          # x\n  d: e\n"  # the column is kept

    def test_sequence_edits_keep_comments(self):
        y = rt()
        data = y.load("- b   # b\n- a   # a\n- c   # c\n")
        data.sort()
        assert text_of(y, data) == "- a   # a\n- b   # b\n- c   # c\n"
        data.reverse()
        assert text_of(y, data) == "- c   # c\n- b   # b\n- a   # a\n"
        data.insert(1, "new")
        data.append("end")
        assert data.pop(0) == "c"
        data.remove("a")
        del data[0]
        assert text_of(y, data) == "- b   # b\n- end\n"

    def test_slice_assignment_drops_item_comments(self):
        y = rt()
        data = y.load("- a   # a\n- b   # b\n")
        data[:] = ["x", "y"]
        assert text_of(y, data) == "- x\n- y\n"
        data = y.load("- a   # a\n- b   # b\n- c   # c\n")
        del data[0:1]
        assert text_of(y, data) == "- b\n- c\n"

    def test_extend_keeps_item_comments(self):
        y = rt()
        data = y.load("- a   # a\n")
        data.extend(["b"])
        data += ["c"]
        assert text_of(y, data) == "- a   # a\n- b\n- c\n"

    def test_copies(self):
        y = rt()
        data = y.load("# head\na: 1   # x\n")
        assert text_of(y, copy.deepcopy(data)) == "# head\na: 1   # x\n"
        assert text_of(y, dict(data)) == "a: 1\n"  # a plain copy: written by the settings
        nested = y.load(UNCHANGED[0])
        assert text_of(y, copy.deepcopy(nested)) == UNCHANGED[0]


class TestMethods:
    """API.md, "Round-trip mode", "Changing comments and styles"."""

    def test_insert(self):
        y = rt()
        data = y.load("a: 1\nc: 3\n")
        data.insert(1, "b", "2", comment="the b")
        assert list(data) == ["a", "b", "c"]
        assert text_of(y, data) == "a: 1\nb: '2'  # the b\nc: 3\n"

    def test_add_eol_comment(self):
        y = rt()
        data = y.load("a: 1\nbb: 2\n")
        data.yaml_add_eol_comment("see #12", "a")
        assert text_of(y, data) == "a: 1  # see #12\nbb: 2\n"
        data.yaml_add_eol_comment("#raw", "bb")
        assert text_of(y, data) == "a: 1  # see #12\nbb: 2 #raw\n"  # aligned with a's
        data.yaml_add_eol_comment("at ten", "a", column=10)
        assert text_of(y, data).splitlines()[0] == "a: 1      # at ten"

    def test_default_column_when_the_previous_comment_does_not_fit(self):
        y = rt()
        data = y.load("a: 1  # x\nlong_key: value\n")
        data.yaml_add_eol_comment("y", "long_key")
        assert text_of(y, data) == "a: 1  # x\nlong_key: value  # y\n"

    def test_add_eol_comment_to_an_item(self):
        y = rt()
        data = y.load("- x\n- y\n")
        data.yaml_add_eol_comment("second", 1)
        assert text_of(y, data) == "- x\n- y  # second\n"

    def test_remove_a_comment(self):
        y = rt()
        data = y.load("a: 1   # x\n")
        data.yaml_add_eol_comment("", "a")
        assert text_of(y, data) == "a: 1\n"

    def test_start_comment(self):
        y = rt()
        data = y.load("a:\n  b: 1\n")
        data.yaml_set_start_comment("top\nsecond")
        data["a"].yaml_set_start_comment("inner", indent=2)
        assert text_of(y, data) == "# top\n# second\na:\n  # inner\n  b: 1\n"

    def test_comment_before_key(self):
        y = rt()
        data = y.load("a: 1\nb: 2\n")
        data.yaml_set_comment_before_after_key("b", before="about b")
        assert text_of(y, data) == "a: 1\n# about b\nb: 2\n"
        nested = y.load("a:\n  b: 1\n  c: 2\n")
        nested["a"].yaml_set_comment_before_after_key("c", before="about c", indent=4)
        assert text_of(y, nested) == "a:\n  b: 1\n    # about c\n  c: 2\n"  # absolute
        with pytest.raises(NotImplementedError):
            data.yaml_set_comment_before_after_key("b", after="x")

    def test_flow_attribute(self):
        y = rt()
        data = y.load("a: [x]\nb:\n- y\n")
        assert data["a"].fa.flow_style() is True
        assert data["b"].fa.flow_style() is False
        data["a"].fa.set_block_style()
        data["b"].fa.set_flow_style()
        assert text_of(y, data) == "a:\n- x\nb: [y]\n"
        assert yays.comments.CommentedMap().fa.flow_style() is None


class TestDumping:
    """API.md, "Round-trip mode", "Dumping"."""

    @pytest.mark.parametrize(
        "text",
        [
            "- |\n  x\n-\n    # c\n  - y\n",
            "k: |+\n  x\n\nb: 1\n\nc: 2\n",
            "a: |\n  x\n    # deep\nb: 2\n",
        ],
    )
    def test_comments_after_a_block_scalar_stay_comments(self, text):
        # API.md, "Dumping": never read back as part of the block scalar.
        y = rt()
        data = y.load(text)
        out = text_of(y, data)
        assert load(out) == load(text), out
        if "b" in data and "c" in data:
            del data["b"]
            out = text_of(y, data)
            assert load(out) == {"k": "x\n\n", "c": 2}, out

    def test_method_comment_after_a_block_scalar(self):
        y = rt()
        data = y.load("a: |\n  x\nb: 1\n")
        data.yaml_set_comment_before_after_key("b", before="hey", indent=4)
        out = text_of(y, data)
        assert load(out) == {"a": "x\n", "b": 1}, out

    def test_dash_with_a_comment_keeps_its_collection_below(self):
        text = "-  # c1\n  k: v  # c2\n"
        first = again(text)
        assert first == text
        assert again(first) == first

    def test_eol_comment_with_a_line_break_is_refused(self):
        data = rt().load("a: 1\n")
        with pytest.raises(ValueError):
            data.yaml_add_eol_comment("#c\n- evil: 1", "a")

    def test_blank_line_inside_a_method_comment(self):
        y = rt()
        data = y.load("a: 1\nb: 2\n")
        data.yaml_set_comment_before_after_key("b", before="x\n\ny")
        assert text_of(y, data) == "a: 1\n# x\n\n# y\nb: 2\n"

    def test_load_time_grows_linearly(self):
        # Finding and attaching comments must not be quadratic (code review F4).
        def doc(n):
            return "".join(f"# c{i}\nk{i}: [a, b]   # e{i}\n" for i in range(n))

        def timed(n):
            text = doc(n)
            start = time.perf_counter()
            rt().load(text)
            return time.perf_counter() - start

        timed(500)
        assert timed(8000) < 8 * timed(2000) + 0.5

    def test_safe_dump_refuses_the_commented_types(self):
        data = rt().load("a: b\n")
        with pytest.raises(yays.RepresenterError):
            yays.safe_dump(data)

    @pytest.mark.parametrize("typ", ["safe", "base"])
    def test_every_typ_writes_comments(self, typ):
        data = rt().load("a: b   # c\n")
        assert text_of(yays.YAML(typ=typ), data) == "a: b   # c\n"

    def test_edited_output_is_always_yays(self):
        # SPEC §12: random replacements, at every depth, keep the document
        # loadable as the data.
        rng = random.Random(20261123)
        y = rt()

        def collections(node):
            if isinstance(node, (dict, list)):
                yield node
                for child in node.values() if isinstance(node, dict) else node:
                    yield from collections(child)

        for text in UNCHANGED:
            for _ in range(5):
                data = y.load(text)
                for target in list(collections(data)):
                    keys = list(target) if isinstance(target, dict) else range(len(target))
                    for key in list(keys)[:1]:
                        if rng.random() < 0.5:
                            target[key] = random_data(rng)
                out = text_of(y, data)
                assert typed(load(out)) == typed(plain(data)), out


SPELLINGS = (
    "hex: 0x1F   # h\noct: 0o17\nzeros: 007\nplus: +1\nversion: 1.10\nexp: 1E3\nneg: -0.0\n"
    "inf: -.INF\nnan: .NaN\nyes: no\ndate: 2026-12-22\nTrue: TRUE\n~: Null\nempty:\n0x2A: k\n"
    "1.50: [0x1, +2,   {True: 1.0e+3}]\n"
)


class TestTypedScalars:
    """SPEC §12.4 rule 11: a number, boolean or null that did not change keeps its text."""

    def test_unchanged_spellings_are_kept(self):
        y = rt()
        assert text_of(y, y.load(SPELLINGS)) == SPELLINGS
        assert typed(y.load(SPELLINGS)) == typed(load(SPELLINGS))

    def test_spellings_are_kept_beside_a_change(self):
        y = rt()
        data = y.load(SPELLINGS)
        data["oct"] = 16
        data[1.5][1] = 3
        out = SPELLINGS.replace("0o17", "16").replace("+2,   {", "3, {")
        assert text_of(y, data) == out

    @pytest.mark.parametrize(
        ("text", "edit", "out"),
        [
            ("0x1F: b  # c\n", lambda d: d.update({31: "z"}), "0x1F: z  # c\n"),
            ("~: b\nTRUE: c\n", lambda d: d.update({None: "z", True: 1}), "~: z\nTRUE: 1\n"),
            ("v: [3.10, 3.11]\n", lambda d: d["v"].append(3.12), "v: [3.10, 3.11, 3.12]\n"),
            ("v: [3.10, 3.11]\n", lambda d: d["v"].insert(0, 3.9), "v: [3.9, 3.10, 3.11]\n"),
            ("v: [3.10, 3.11]\n", lambda d: d["v"].pop(0), "v: [3.11]\n"),
            (
                "v: {0x1: 'a', b: +2}\n",
                lambda d: d["v"].update({"c": 1}),
                "v: {0x1: a, b: +2, c: 1}\n",
            ),
            ("v: [[0x1, 'a'], 2]\n", lambda d: d["v"].append(3), "v: [[0x1, a], 2, 3]\n"),
            ("v:\n- 3.10\n- 3.11\n", lambda d: d["v"].append(3.12), "v:\n- 3.10\n- 3.11\n- 3.12\n"),
            # So is other plain text, which the settings would quote.
            ("on: 1  # c\n", lambda d: d.update({"on": 2}), "on: 2  # c\n"),
            ("on: [push, no]\n", lambda d: d["on"].append("no"), "on: [push, no, 'no']\n"),
            ("k: {yes: 1, 'no': 2}\n", lambda d: d["k"].update(yes=3), "k: {yes: 3, 'no': 2}\n"),
            ("k: [a, 'b']\n", lambda d: d["k"].append("c"), "k: [a, b, c]\n"),
            # A key taken out and added again is new.
            ("0x1: b\nc: d\n", lambda d: d.__setitem__(1, d.pop(1)), "c: d\n1: b\n"),
            ("0x1: b\nc: d\n", lambda d: d.__setitem__(True, d.pop(1)), "c: d\ntrue: b\n"),
        ],
    )
    def test_spellings_are_kept_in_a_changed_entry(self, text, edit, out):
        y = rt()
        data = y.load(text)
        edit(data)
        assert text_of(y, data) == out
        assert typed(load(out)) == typed(data)

    @pytest.mark.parametrize(
        ("old", "new", "text"),
        [
            ("1", True, "true"),
            ("true", 1, "1"),
            ("1", 1.0, "1.0"),
            ("1.0", 1, "1"),
            ("0.0", -0.0, "-0.0"),
            ("0", False, "false"),
            ("1", "1", "'1'"),
            ("'1'", 1, "1"),
            ("yes", True, "true"),
            ("null", "null", "'null'"),
            ("0x1F", 31, "0x1F"),  # the same value: no change
            ("1.10", 1.1, "1.10"),
            (".NaN", float("nan"), ".NaN"),
        ],
    )
    def test_change_of_type_is_a_change(self, old, new, text):
        # Python holds 1, 1.0 and True to be equal.
        y = rt()
        for template, path in (("k: {}\n", "k"), ("- {}\n", 0), ("k: [{}]\n", None)):
            data = y.load(template.format(old))
            if path is None:
                data["k"][0] = new
            else:
                data[path] = new
            assert text_of(y, data) == template.format(text)

    @pytest.mark.parametrize("by_setting", [True, False])
    @pytest.mark.parametrize(
        ("text", "out"),
        [
            ("a,b: 1\nc: d\n", "{'a,b': 1, c: d}\n"),
            ("a[b: p, q\n'{': yes\n", "{'a[b': 'p, q', '{': yes}\n"),
            ("- p, q\n- 0x1\n- ']'\n", "['p, q', 0x1, ']']\n"),
        ],
    )
    def test_plain_block_text_in_a_flow_collection(self, text, out, by_setting):
        # "," "[" "]" "{" "}" are plain text only outside flow collections (SPEC §9.1).
        y = rt()
        data = y.load(text)
        if by_setting:
            y.default_flow_style = True
        else:
            data.fa.set_flow_style()
        assert text_of(y, data) == out
        assert typed(load(out)) == typed(data)

    @pytest.mark.parametrize(
        ("text", "key", "out"),
        [
            ("1: a  # c\n", True, "true: x\n"),
            ("true: a\n", 1.0, "1.0: x\n"),
            ("k: {1: a}\n", True, "k: {true: x}\n"),
            ("0.0: a\n", -0.0, "-0.0: x\n"),
            ("0x1: a  # c\n", 1, "0x1: x  # c\n"),
            (".NaN: a\n", math.nan, ".NaN: x\n"),
        ],
    )
    def test_insert_over_a_key_python_holds_equal(self, text, key, out):
        y = rt()
        data = y.load(text)
        (data["k"] if "k" in data else data).insert(0, key, "x")
        assert text_of(y, data) == out
        assert typed(load(out)) == typed(data)

    def test_sign_of_a_zero_key(self):
        y = rt()
        data = y.load("k:\n  0.0: a\n")
        data["k"][-0.0] = data["k"].pop(0.0)
        assert text_of(y, data) == "k:\n  -0.0: a\n"

    def test_nan_key_is_found(self):
        y = rt()
        data = y.load(".nan: a\nb: c\n")
        assert data == load(".nan: a\nb: c\n")
        data[math.nan] = "z"
        assert text_of(y, data) == ".nan: z\nb: c\n"
        del data[math.nan]
        assert text_of(y, data) == "b: c\n"

    def test_arithmetic(self):
        y = rt()
        data = y.load("port: 8080   # p\nratio: 0.5\n")
        data["port"] += 1
        data["ratio"] *= 3
        assert text_of(y, data) == "port: 8081   # p\nratio: 1.5\n"

    @pytest.mark.parametrize("text", ["0x1F   # c\n", "~\n", "1.10", "# c\nyes\n"])
    def test_root_scalar_loads(self, text):
        y = rt()
        assert typed(y.load(text)) == typed(load(text))

    def test_json_mode_from_a_loaded_document(self):
        y = rt()
        data = y.load("a: 0x1F   # c\n1: [1.10, ~, yes]\n")
        y.mode = "json"
        with pytest.warns(yays.CastWarning):
            assert text_of(y, data) == '{"a": 31, "1": [1.1, null, "yes"]}\n'

    def test_colliding_keys_after_an_edit(self):
        # SPEC §12.1 rule 4: 1 and "1" are two keys, except in json mode.
        y = rt()
        data = y.load("1: a\n")
        data["1"] = "b"
        assert text_of(y, data) == "1: a\n'1': b\n"
        y.mode = "json"
        with pytest.raises(yays.RepresenterError, match=r"SPEC §12\.1 rule 4"):
            text_of(y, data)

    def test_base_loads_text(self):
        y = yays.YAML(typ="base")
        assert y.load("a: 0x1F\n1: ~\n") == {"a": "0x1F", "1": "~"}
