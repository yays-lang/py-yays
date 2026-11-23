# SPDX-License-Identifier: LGPL-3.0-or-later
"""YAML() round-trip mode: comments and styles through a load and dump (API.md,
"Round-trip mode"). SPEC §12.4 rule 8 leaves keeping comments to implementations."""

from __future__ import annotations

import copy
import io
import random

import pytest

import yays
from helpers import load
from test_roundtrip import random_data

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
    # A tab before a comment is whitespace (SPEC §5).
    "a: 1\t# tab\n",
    # A root sequence and indented comment lines.
    "# items\n- a\n  # about b\n- b\n",
]


class TestTypes:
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

    def test_allow_unicode_defaults(self):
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
    @pytest.mark.parametrize("text", UNCHANGED)
    def test_byte_for_byte(self, text):
        # API.md, "Byte for byte".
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
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            # Indentation follows the layout; comment lines keep their relative column.
            (
                "a:\n    b: c   # x\n    # before d\n    d: e\n",
                "a:\n  b: c   # x\n  # before d\n  d: e\n",
            ),
            # Spacing around ':' and inside flow collections.
            ("a:   b\nc: [ x ,y ]\n", "a: b\nc: [x, y]\n"),
            # Quotes without preserve_quotes; escapes for printable characters.
            ("a: 'x'\nb: \"\\x41\"\n", "a: x\nb: A\n"),
            # Markers and trailing spaces.
            ("---\na: b   \n...\n", "a: b\n"),
            # A comment after a key whose value is on the next line is not kept.
            ("a:  # gone\n  [1, 2]  # kept\n", "a: [1, 2]  # kept\n"),
            ("a:\n  # gone\n  x\n", "a: x\n"),
            # Comments inside a flow collection are not kept.
            ("a: [x,  # gone\n  y]\n", "a: [x, y]\n"),
            # Comments around a scalar root or a flow root are not kept.
            ("# gone\nx  # gone\n", "x\n"),
            ("# gone\n{a: b}\n", "{a: b}\n"),
        ],
    )
    def test_rewritten(self, text, expected):
        assert again(text) == expected

    def test_long_flow_is_wrapped(self):
        words = ", ".join(f"w{i:02d}" for i in range(30))
        out = again(f"a: [{words}]\n")
        assert out.count("\n") > 1 and load(out) == {"a": [f"w{i:02d}" for i in range(30)]}

    def test_changed_folded_scalar_is_refolded(self):
        y = rt(width=20)
        data = y.load("f: >\n  one two\n  three\n")
        data["f"] = "alpha beta gamma delta epsilon zeta\n"
        out = text_of(y, data)
        assert out.startswith("f: >\n") and load(out) == {"f": data["f"]}
        assert type(data["f"]) is yays.scalarstring.FoldedScalarString


class TestPlacement:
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
        assert text_of(y, data) == "a: 1\nb: 2\n# tail\n"

    def test_comment_lines_move_with_their_entry(self):
        y = rt()
        data = y.load("# about a\na: 1\n# about b\nb: 2\n")
        value = data.pop("a")
        data["a"] = value
        assert text_of(y, data) == "# about b\nb: 2\n# about a\na: 1\n"

    def test_blank_lines_after_a_block_scalar(self):
        text = "a: |\n  x\n\n\nb: c\n"
        assert again(text) == text


class TestEdits:
    def test_changed_value_keeps_its_comment_column(self):
        y = rt()
        data = y.load("a: 1      # x\nbbb: 22   # y\n")
        data["a"] = "1000"
        assert text_of(y, data) == "a: 1000   # x\nbbb: 22   # y\n"
        data["a"] = "a long value"
        assert text_of(y, data) == "a: a long value # x\nbbb: 22   # y\n"

    def test_new_key_has_no_comment(self):
        y = rt()
        data = y.load("a: 1   # x\n")
        data["b"] = "2"
        assert text_of(y, data) == "a: 1   # x\nb: 2\n"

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
        out = text_of(y, data)
        assert load(out) == {"q": "two\nlines"}

    def test_replaced_collection_uses_the_settings(self):
        y = rt()
        data = y.load("a: {b: c}   # x\n")
        data["a"] = {"d": "e"}
        assert text_of(y, data) == "a:   # x\n  d: e\n"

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

    def test_copies(self):
        y = rt()
        data = y.load("# head\na: 1   # x\n")
        assert text_of(y, copy.deepcopy(data)) == "# head\na: 1   # x\n"
        assert text_of(y, dict(data)) == "a: 1\n"


class TestMethods:
    def test_insert(self):
        y = rt()
        data = y.load("a: 1\nc: 3\n")
        data.insert(1, "b", "2", comment="the b")
        assert list(data) == ["a", "b", "c"]
        assert text_of(y, data) == "a: 1\nb: 2  # the b\nc: 3\n"

    def test_add_eol_comment(self):
        y = rt()
        data = y.load("a: 1\nbb: 2\n")
        data.yaml_add_eol_comment("see #12", "a")
        assert text_of(y, data) == "a: 1  # see #12\nbb: 2\n"
        data.yaml_add_eol_comment("#raw", "bb")
        assert text_of(y, data) == "a: 1  # see #12\nbb: 2 #raw\n"  # aligned with a's
        data.yaml_add_eol_comment("at ten", "a", column=10)
        assert text_of(y, data).splitlines()[0] == "a: 1      # at ten"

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
    def test_safe_dump_refuses_the_commented_types(self):
        data = rt().load("a: b\n")
        with pytest.raises(yays.RepresenterError):
            yays.safe_dump(data)

    @pytest.mark.parametrize("typ", ["safe", "base"])
    def test_every_typ_writes_comments(self, typ):
        data = rt().load("a: b   # c\n")
        assert text_of(yays.YAML(typ=typ), data) == "a: b   # c\n"

    def test_edited_output_is_always_yays(self):
        # SPEC §12: random replacements keep the document loadable as the data.
        rng = random.Random(20261123)
        y = rt()
        for text in UNCHANGED:
            data = y.load(text)
            target = data if isinstance(data, dict) else {}
            for key in list(target)[:2]:
                target[key] = random_data(rng)
            out = text_of(y, data)
            assert load(out) == load(text_of(yays.YAML(typ="safe"), data)), out
