# SPDX-License-Identifier: LGPL-3.0-or-later
"""SPEC §12: dumping."""

from __future__ import annotations

import collections
import datetime
import decimal
import io
import json
import sys
import warnings

import pytest

import yays
from helpers import dump, load, reports, typed

yaml = pytest.importorskip("yaml")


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

    @pytest.mark.parametrize("key", [(1, 2), b"k", frozenset()])
    def test_other_keys_are_refused(self, key):
        # SPEC §12.1 rule 2.
        with pytest.raises(yays.RepresenterError, match=r"SPEC §12\.1 rule 2"):
            dump({key: 1})

    def test_keys_keep_their_types(self):
        # SPEC §12.1 rule 3.
        data = {1: "a", "1": "b", 2.0: "c", None: "d", "null": "e", False: "f", "false": "g"}
        out = "1: a\n'1': b\n2.0: c\nnull: d\n'null': e\nfalse: f\n'false': g\n"
        assert dump(data) == out
        assert typed(load(out)) == typed(data)

    @pytest.mark.parametrize(("a", "b"), [(1, "1"), (True, "true"), (1.5, "1.5"), (False, "false")])
    def test_colliding_json_keys_are_refused(self, a, b):
        # SPEC §12.1 rule 4.
        for data in ({"x": {a: 1, b: 2}}, {"x": {b: 1, a: 2}}):
            with pytest.raises(yays.RepresenterError, match=r"\['x'\] both become .*§12\.1 rule 4"):
                dump(data, mode="json")

    def test_two_nan_keys_are_the_same_key(self):
        # SPEC §3.2 rule 2.
        with pytest.raises(yays.RepresenterError, match=r"SPEC §12\.1 rule 4"):
            dump({float("nan"): 1, float("nan"): 2})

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


class TestNumbers:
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
            (1e100, "1.0e+100"),  # "1e+100" is a string in YAML 1.1 (§12.2.1 rule 1)
            (1.5e300, "1.5e+300"),
            (-2.5e-3, "-0.0025"),
            (1e-7, "1.0e-07"),
            (-0.0, "-0.0"),
            (float("nan"), ".nan"),
            (float("inf"), ".inf"),
            (float("-inf"), "-.inf"),
        ],
    )
    def test_text(self, value, text):
        for data in (value, [value], {value: value}):
            assert typed(load(dump(data))) == typed(data)
            assert typed(yaml.safe_load(dump(data))) == typed(data)
        assert dump(value) == text + "\n"
        assert dump(value, default_style='"') == text + "\n"  # a style never makes it a string

    def test_float_round_trips_exactly(self):
        # SPEC §12.2.1 rule 3.
        for value in [0.1, 1 / 3, 2.0**-1074, 1.7976931348623157e308, 123456789.123456789]:
            assert load(dump(value)) == load(dump(value, mode="json")) == value


class TestReporting:
    """SPEC §12.3."""

    def test_cast_keys(self):
        with reports() as (caught, records):
            yays.safe_dump({"a": [1, {2: True}], 8080: "x", "c": {1.5: 1, False: 2}}, mode="json")
        assert len(caught) == 1 and caught[0].category is yays.CastWarning
        assert caught[0].filename == __file__
        # A mapping's keys are cast (and checked for collisions) before its values.
        assert [(r.cast.path, r.cast.key, r.cast.type) for r in records] == [
            ((), 8080, int),
            (("a", 1), 2, int),
            (("c",), 1.5, float),
            (("c",), False, bool),
        ]

    def test_yays_mode_casts_nothing(self):
        with reports() as (caught, records):
            yays.safe_dump({1: [2, 2.5, True, None], "yes": "no"})
        assert caught == [] and records == []

    def test_warning_as_error_stops_the_call(self):
        with warnings.catch_warnings():
            warnings.simplefilter("error", yays.CastWarning)
            with pytest.raises(yays.CastWarning):
                yays.safe_dump({1: 2}, mode="json")

    def test_no_report_without_casts(self):
        with reports() as (caught, records):
            yays.safe_dump({"a": ["x", None, 1]}, mode="json")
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
        assert load(dump({"k" * 1024: 1})) == {"k" * 1024: 1}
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

    @pytest.mark.parametrize(
        "text",
        [
            *["8080", "0x1F", "0777", "true", "1.5", "1e3", ".inf", "null", "~"],
            # YAML 1.1 only (§11.3):
            *["yes", "No", "off", "2026-12-22", "2026-1-2 03:04:05", "1_000", "1:30", "0b1"],
            *["<<", "="],
        ],
    )
    def test_strings_that_look_typed_are_quoted(self, text):
        # SPEC §12.4 rules 4 and 10.
        assert dump({text: text}) == f"'{text}': '{text}'\n"
        assert dump([text], default_flow_style=True) == f"['{text}']\n"

    @pytest.mark.parametrize("text", ["y", "n", "nil", "1.2.3", "v1", "0o8", "1e", "+", "Yes!"])
    def test_other_strings_are_plain(self, text):
        assert dump({text: text}) == f"{text}: {text}\n"

    def test_null_like_keys_are_always_quoted(self):
        # SPEC §12.4 rule 4.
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

    def test_sort_keys_by_value(self):
        # API.md: by value where Python can compare the keys, else by text.
        assert dump({10: 1, 9: 2, 9.5: 3}, sort_keys=True) == "9: 2\n9.5: 3\n10: 1\n"
        assert dump({10: 1, 9: 2}, sort_keys=True, mode="json") == '{"9": 2, "10": 1}\n'
        assert dump({None: 1, "b": 2, True: 3}, sort_keys=True) == "b: 2\nnull: 1\ntrue: 3\n"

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
            # libyaml reads a first line that starts with a tab only with an
            # indicator (SPEC §12.4 rule 10).
            "\t\ntab": "|2-\n  \t\n  tab",
            "\tlead\n": "|2\n  \tlead",
            "\n\tlead\n\n": "|2+\n\n  \tlead\n",
            "x\n\ty": "|-\n  x\n  \ty",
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
        assert dump("\ta\nb") == '"\\ta\\nb"\n'

    def test_allow_unicode(self):
        assert dump({"k": "café\xa0"}) == 'k: "caf\\xE9\\_"\n'
        assert dump({"k": "café"}, allow_unicode=True) == "k: café\n"
        assert dump({"k": "日本"}) == 'k: "\\u65E5\\u672C"\n'


class TestJsonMode:
    """SPEC §12.6."""

    def test_output_is_json_with_its_types(self):
        data = {"a": [1, 2.5, True, None, "x", 1e100], "b": {}, "c": [], 3: "y", 0.5: False}
        out = dump(data, mode="json")
        assert out == (
            '{"a": [1, 2.5, true, null, "x", 1.0e+100], "b": {}, "c": [], "3": "y", "0.5": false}\n'
        )
        assert typed(json.loads(out)) == typed(load(out))

    @pytest.mark.parametrize("value", [float("inf"), float("-inf"), float("nan")])
    def test_what_json_does_not_have_is_refused(self, value):
        # SPEC §12.6 rule 3 and §12.1 rule 2.
        for data in ({"a": [value]}, {"a": {value: 1}}):
            with pytest.raises(yays.RepresenterError, match=r"\['a'\].*SPEC §12\.6 rule 3"):
                dump(data, mode="json")
        with pytest.raises(yays.RepresenterError, match=r"key None.*SPEC §12\.1 rule 2"):
            dump({None: 1}, mode="json")

    def test_indent(self):
        out = dump({"a": [1, {"b": None}], "c": []}, mode="json", indent=2)
        assert out == '{\n  "a": [\n    1,\n    {\n      "b": null\n    }\n  ],\n  "c": []\n}\n'
        assert load(out) == json.loads(out)
        assert dump([1], mode="json", indent=0) == "[\n1\n]\n"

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
