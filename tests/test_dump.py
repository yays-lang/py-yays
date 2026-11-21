# SPDX-License-Identifier: LGPL-3.0-or-later
"""SPEC §12: dumping."""

from __future__ import annotations

import collections
import datetime
import decimal
import io
import json
import sys

import pytest

import yays
from helpers import dump, load, reports


class TestAcceptedInput:
    """SPEC §12.1."""

    @pytest.mark.parametrize(
        "value",
        [
            decimal.Decimal("1.5"),
            datetime.date(2026, 11, 20),
            b"bytes",
            {1, 2},
            frozenset(),
            object(),
            1 + 2j,
            collections.OrderedDict(a=1),
            collections.namedtuple("Point", "x y")(1, 2),
        ],
    )
    def test_other_kinds_are_refused(self, value):
        # SPEC §12.1 rules 1 and 5 (subclasses are refused, DESIGN.md).
        with pytest.raises(
            yays.RepresenterError, match=r"cannot dump an object of type .* \(SPEC §12\.1 rule 1\)"
        ):
            dump({"k": [value]})

    def test_refusal_names_the_path(self):
        with pytest.raises(yays.RepresenterError, match=r"at \['a'\]\[1\]"):
            dump({"a": [1, b"x"]})

    @pytest.mark.parametrize("key", [None, (1, 2), b"k", frozenset()])
    def test_other_keys_are_refused(self, key):
        # SPEC §12.1 rule 2.
        with pytest.raises(yays.RepresenterError, match=r"SPEC §12\.1 rule 2"):
            dump({key: 1})

    @pytest.mark.parametrize(("a", "b"), [(1, "1"), (True, "true"), (1.5, "1.5"), (False, "false")])
    def test_colliding_keys_are_refused(self, a, b):
        # SPEC §12.1 rule 4.
        with pytest.raises(yays.RepresenterError, match=r"both become .* \(SPEC §12\.1 rule 4\)"):
            dump({"x": {a: 1, b: 2}})

    def test_int_and_float_keys_do_not_collide(self):
        assert load(dump({1: "a", 2.0: "b"})) == {"1": "a", "2.0": "b"}

    def test_bool_is_a_bool_not_an_int(self):
        # SPEC §12.1 rule 6.
        assert dump([True, 1]) == "- true\n- 1\n"

    def test_cycles_are_refused(self):
        # SPEC §12.1 rule 7.
        data: dict = {"a": []}
        data["a"].append(data)
        with pytest.raises(yays.RepresenterError, match=r"reference cycle at \['a'\]\[0\]"):
            dump(data)

    def test_shared_values_are_written_twice(self):
        shared = [1, 2]
        assert dump({"a": shared, "b": shared}) == "a:\n- 1\n- 2\nb:\n- 1\n- 2\n"

    def test_tuples_are_sequences(self):
        assert dump({"t": (1, "x")}) == "t:\n- 1\n- x\n"

    def test_huge_int_is_refused(self):
        digits = sys.get_int_max_str_digits()
        with pytest.raises(yays.RepresenterError, match=r"SPEC §13\.4"):
            dump(10 ** (digits + 1))


class TestCasting:
    """SPEC §12.2."""

    @pytest.mark.parametrize(
        ("value", "text"),
        [
            (0, "0"),
            (-42, "-42"),
            (10**30, "1" + "0" * 30),
            (True, "true"),
            (False, "false"),
            (3.14, "3.14"),
            (100.0, "100.0"),
            (1e100, "1e+100"),
            (-2.5e-3, "-0.0025"),
            (1e-7, "1e-07"),
            (-0.0, "-0.0"),
            (float("nan"), "nan"),
            (float("inf"), "inf"),
            (float("-inf"), "-inf"),
        ],
    )
    def test_cast_text(self, value, text):
        assert dump(value) == text + "\n"
        assert load(dump(value)) == text

    def test_float_round_trips_exactly(self):
        # SPEC §12.2.1 rule 3.
        for value in [0.1, 1 / 3, 2.0**-1074, 1.7976931348623157e308, 123456789.123456789]:
            assert float(load(dump(value))) == value


class TestReporting:
    """SPEC §12.3."""

    def test_paths_and_kinds(self):
        with reports() as (caught, records):
            yays.safe_dump({"a": [1, {"b": True}], 8080: "x", "c": 2.5})
        assert len(caught) == 1 and caught[0].category is yays.CastWarning
        assert caught[0].filename == __file__
        details = [(r.cast.path, r.cast.is_key, r.cast.value, r.cast.type) for r in records]
        # A mapping's keys are cast (and checked for collisions) before its values.
        assert details == [
            ((), True, 8080, int),
            (("a", 0), False, 1, int),
            (("a", 1, "b"), False, True, bool),
            (("c",), False, 2.5, float),
        ]
        assert all(r.cast.direction == "dump" and r.cast.position is None for r in records)

    def test_no_report_without_casts(self):
        with reports() as (caught, records):
            yays.safe_dump({"a": ["x", None]})
        assert caught == [] and records == []


class TestOutput:
    """SPEC §12.4."""

    @pytest.mark.parametrize(
        ("value", "written"),
        [
            ("", "''"),
            ("null", "'null'"),
            ("Null", "'Null'"),
            ("~", "'~'"),
            (" x", "' x'"),
            ("x ", "'x '"),
            ("- x", "'- x'"),
            ("#x", "'#x'"),
            ("[x", "'[x'"),
            ("a: b", "'a: b'"),
            ("a #b", "'a #b'"),
            ("a:", "'a:'"),
            ("---", "'---'"),
            ("... x", "'... x'"),
            ("it's", "it's"),
            ("'q'", "'''q'''"),
            ("-x", "-x"),
            ("a#b", "a#b"),
            ("a\tb", '"a\\tb"'),
            ("multi\nline", "|-\n  multi\n  line"),
        ],
    )
    def test_scalar_styles(self, value, written):
        # SPEC §12.4 rule 4.
        assert dump({"k": value}) == f"k: {written}\n"
        assert load(dump({"k": value})) == {"k": value}

    @pytest.mark.parametrize(
        "char", ["\x00", "\x01", "\x7f", "\x80", "\x9f", "\ufeff", "\ufffe", "\uffff"]
    )
    def test_characters_not_allowed_raw_are_escaped(self, char):
        # SPEC §12.4 rule 5.
        for allow_unicode in (False, True):
            out = dump({"k": f"a{char}b"}, allow_unicode=allow_unicode)
            assert char not in out
            assert load(out) == {"k": f"a{char}b"}

    def test_long_keys_are_refused(self):
        # SPEC §12.4 rule 6.
        assert load(dump({"k" * 1024: 1})) == {"k" * 1024: "1"}
        for mode in ("yays", "json"):
            with pytest.raises(yays.RepresenterError, match=r"SPEC §12\.4 rule 6"):
                dump({"k" * 1025: 1}, mode=mode)
        with pytest.raises(yays.RepresenterError, match="1024"):
            dump({"\x01" * 300: 1})  # 1202 characters once escaped

    def test_astral_characters(self):
        # SPEC §12.4 rule 9.
        assert dump("\U0001f600", allow_unicode=True) == "\U0001f600\n"
        assert dump("\U0001f600") == '"\\U0001F600"\n'
        assert dump("\U0001f600", mode="json") == '"\U0001f600"\n'

    @pytest.mark.parametrize("value", ["\ud800", "a\udfffb", "\ud83d\ude00"])
    def test_unpaired_surrogates_are_refused(self, value):
        with pytest.raises(
            yays.RepresenterError, match=r"unpaired surrogate .* \(SPEC §12\.4 rule 9\)"
        ):
            dump([value])
        with pytest.raises(yays.RepresenterError, match=r"unpaired surrogate"):
            dump({value: 1})

    @pytest.mark.parametrize(
        ("char", "escape"), [("\x85", "\\N"), ("\u2028", "\\L"), ("\u2029", "\\P")]
    )
    def test_yaml11_line_breaks_are_escaped(self, char, escape):
        # SPEC §12.4 rule 10.
        assert dump(f"a{char}b", allow_unicode=True) == f'"a{escape}b"\n'
        assert dump(f"a{char}b", mode="json", allow_unicode=True) == f'"a\\u{ord(char):04x}b"\n'

    def test_utf8_lf_and_final_newline(self):
        # SPEC §12.4 rule 3, §4.3.
        out = yays.safe_dump({"a": ["x", "é"]}, encoding="utf-8", allow_unicode=True)
        assert isinstance(out, bytes)
        assert not out.startswith(b"\xef\xbb\xbf")
        assert out == "a:\n- x\n- é\n".encode()


class TestYaysMode:
    """SPEC §12.5."""

    def test_block_style_by_default(self):
        data = {"a": {"b": [1, {"c": "d"}], "e": [[1, 2], []]}, "f": {}}
        assert dump(data) == "a:\n  b:\n  - 1\n  - c: d\n  e:\n  - - 1\n    - 2\n  - []\nf: {}\n"

    def test_indent(self):
        assert (
            dump({"a": {"b": [{"c": 1, "d": 2}]}}, indent=4)
            == "a:\n    b:\n    -   c: 1\n        d: 2\n"
        )

    def test_null_is_written_null(self):
        # SPEC §12.5 rule 3.
        assert dump({"a": None, "b": [None]}) == "a: null\nb:\n- null\n"

    def test_quote_typed_strings(self):
        # SPEC §12.5 rule 4.
        data = {
            "port": 8080,
            "flag": "true",
            "ratio": "1.5",
            "name": "x",
            "nil": "null",
            "empty": "",
        }
        assert dump(data) == "port: 8080\nflag: true\nratio: 1.5\nname: x\nnil: 'null'\nempty: ''\n"
        assert dump(data, quote_typed_strings=True) == (
            "port: '8080'\nflag: 'true'\nratio: '1.5'\nname: x\nnil: 'null'\nempty: ''\n"
        )

    def test_quote_typed_strings_applies_to_keys(self):
        assert dump({1: "a"}, quote_typed_strings=True) == "'1': a\n"

    def test_null_like_keys_are_always_quoted(self):
        # SPEC Appendix B, Q9: py-yays quotes keys that YAML 1.2 would read as null.
        assert dump({"null": 1, "~": 2, "x": 3}) == "'null': 1\n'~': 2\nx: 3\n"

    def test_flow_styles(self):
        data = {"a": [1, "b c", None], "d": {"e": "f"}, "g": [[1], {}]}
        assert (
            dump(data, default_flow_style=True) == "{a: [1, b c, null], d: {e: f}, g: [[1], {}]}\n"
        )
        assert (
            dump(data, default_flow_style=None) == "a: [1, b c, null]\nd: {e: f}\ng:\n- [1]\n- {}\n"
        )
        assert load(dump(data, default_flow_style=True)) == load(dump(data))

    def test_flow_scalars_use_flow_rules(self):
        out = dump(["a,b", "[x]", "a: b", "c:d", "?x", ":x", "a?b"], default_flow_style=True)
        assert out == "['a,b', '[x]', 'a: b', c:d, '?x', ':x', 'a?b']\n"
        assert load(out) == ["a,b", "[x]", "a: b", "c:d", "?x", ":x", "a?b"]
        assert dump(["?x", ":x"]) == "- ?x\n- :x\n"

    def test_explicit_markers(self):
        assert dump({"a": 1}, explicit_start=True, explicit_end=True) == "---\na: 1\n...\n"

    def test_root_scalars_have_no_markers(self):
        assert dump("text") == "text\n"
        assert dump(None) == "null\n"
        assert dump("") == "''\n"

    def test_sort_keys(self):
        data = {"b": 1, "a": 2, 10: 3, 9: 4}
        assert dump(data) == "b: 1\na: 2\n10: 3\n9: 4\n"
        assert dump(data, sort_keys=True) == "10: 3\n9: 4\na: 2\nb: 1\n"

    def test_default_style(self):
        assert dump({"a": "x"}, default_style='"') == '"a": "x"\n'
        assert dump({"a": "x"}, default_style="'") == "'a': 'x'\n"
        assert dump({"a": "x\ny"}, default_style="|") == "'a': |-\n  x\n  y\n"

    def test_literal_block_scalars(self):
        cases = {
            "a\nb": "|-\n  a\n  b",
            "a\nb\n": "|\n  a\n  b",
            "a\n\n": "|+\n  a\n",
            "\nlead": "|-\n\n  lead",
            "  lead\nx": "|2-\n    lead\n  x",
            "x\n  \ny": "|-\n  x\n    \n  y",
            "\t\ntab": "|-\n  \t\n  tab",
        }
        for value, written in cases.items():
            out = dump({"k": value})
            assert out == f"k: {written}\n", value
            assert load(out) == {"k": value}

    def test_strings_a_literal_cannot_hold(self):
        for value in ["\n", "\n\n", "  \n", "a\r\nb", "a\nb\x01", "a\n\u2028"]:
            out = dump({"k": value}, allow_unicode=True)
            assert out.startswith('k: "'), value
            assert load(out) == {"k": value}

    def test_root_literal(self):
        assert dump("a\nb\n") == "|\n  a\n  b\n"
        assert dump(" a\nb") == '" a\\nb"\n'
        assert load(dump(" a\nb")) == " a\nb"

    def test_allow_unicode(self):
        assert dump({"k": "café\xa0"}) == 'k: "caf\\xE9\\_"\n'
        assert dump({"k": "café"}, allow_unicode=True) == "k: café\n"
        assert dump({"k": "日本"}) == 'k: "\\u65E5\\u672C"\n'


class TestJsonMode:
    """SPEC §12.6."""

    def test_output_is_json_with_strings(self):
        data = {"a": [1, 2.5, True, None, "x"], "b": {}, "c": [], 3: "y"}
        out = dump(data, mode="json")
        assert out == '{"a": ["1", "2.5", "true", null, "x"], "b": {}, "c": [], "3": "y"}\n'
        assert json.loads(out) == load(out)

    def test_indent(self):
        out = dump({"a": [1, {"b": None}], "c": []}, mode="json", indent=2)
        assert out == '{\n  "a": [\n    "1",\n    {\n      "b": null\n    }\n  ],\n  "c": []\n}\n'
        assert load(out) == json.loads(out)
        assert dump([1], mode="json", indent=0) == '[\n"1"\n]\n'

    def test_escapes(self):
        value = 'q"b\\s/\b\f\n\r\t\x00\x1f\x7f\x85\x9f\ufeff\ufffe\uffff\u2028é\U0001f600'
        out = dump(value, mode="json", allow_unicode=True)
        assert out == (
            '"q\\"b\\\\s/\\b\\f\\n\\r\\t\\u0000\\u001f\\u007f\\u0085\\u009f\\ufeff\\ufffe\\uffff'
            '\\u2028é\U0001f600"\n'
        )
        assert json.loads(out) == load(out) == value

    def test_non_ascii_without_allow_unicode(self):
        # Characters above U+FFFF are written raw anyway (SPEC §12.6 rule 5).
        assert dump("é\U0001f600", mode="json") == '"\\u00e9\U0001f600"\n'

    def test_typed_strings_are_quoted(self):
        assert (
            dump({"a": "1", "b": "true", "c": "null"}, mode="json")
            == '{"a": "1", "b": "true", "c": "null"}\n'
        )

    def test_markers_are_refused(self):
        with pytest.raises(ValueError, match=r"SPEC §12\.6 rule 6"):
            dump({}, mode="json", explicit_start=True)


class TestKeywords:
    @pytest.mark.parametrize(
        "kwds",
        [
            {"mode": "xml"},
            {"canonical": True},
            {"line_break": "\r\n"},
            {"encoding": "utf-16"},
            {"version": (1, 2)},
            {"tags": {"!": "tag:x"}},
            {"default_style": "x"},
            {"mode": "json", "indent": -1},
        ],
    )
    def test_values_yays_cannot_honor(self, kwds):
        with pytest.raises(ValueError):
            dump({"a": "b"}, **kwds)

    def test_accepted_compatibility_values(self):
        assert (
            dump({"a": "b"}, canonical=False, line_break="\n", encoding=None, width=10, tags={})
            == "a: b\n"
        )
        assert dump({"a": "b"}, encoding="UTF8") == b"a: b\n"

    def test_streams(self):
        text = io.StringIO()
        assert yays.safe_dump({"a": "b"}, text) is None
        assert text.getvalue() == "a: b\n"
        binary = io.BytesIO()
        yays.safe_dump({"a": "b"}, binary, encoding="utf-8")
        assert binary.getvalue() == b"a: b\n"

    def test_nothing_written_on_error(self):
        stream = io.StringIO()
        with pytest.raises(yays.RepresenterError):
            yays.safe_dump({"a": "b", "c": object()}, stream)
        assert stream.getvalue() == ""
