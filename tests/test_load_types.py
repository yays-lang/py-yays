# SPDX-License-Identifier: LGPL-3.0-or-later
"""SPEC §11: loading, types, YAML 1.1 differences and surrogate pairs."""

from __future__ import annotations

import logging
import math
import random
import sys

import pytest

import yays
from helpers import load, rejects, reports, typed

yaml = pytest.importorskip("yaml")


class TestResult:
    """SPEC §11.1."""

    def test_python_types(self):
        data = load("a: [1, 2.5, true, null, '', ~]\nb: {c: 0x1F}\nd:")
        assert typed(data) == typed(
            {"a": [1, 2.5, True, None, "", None], "b": {"c": 31}, "d": None}
        )

    def test_mapping_order_is_preserved(self):
        # SPEC §3.3.
        assert list(load("z: 1\na: 2\nm: 3")) == ["z", "a", "m"]


#: Plain scalars with their values (SPEC §11.2) and the type YAML 1.1 gives them if it
#: reads them differently (SPEC §11.3).
SCALARS = [
    *[(text, True, None) for text in ["true", "True", "TRUE"]],
    *[(text, False, None) for text in ["false", "False", "FALSE"]],
    *[(text, None, None) for text in ["null", "Null", "NULL", "~", ""]],
    *[("0", 0, None), ("42", 42, None), ("-1", -1, None), ("+1", 1, None), ("00", 0, None)],
    *[("0x1F", 31, None), ("0xff", 255, None), ("07", 7, None), ("-0", 0, None)],
    *[("0777", 777, "int"), ("-010", -10, "int"), ("08", 8, "str"), ("0o17", 15, "str")],
    *[(".5", 0.5, None), ("1.", 1.0, None), ("1.5", 1.5, None), ("-2.5E-3", -0.0025, None)],
    *[("1e3", 1000.0, "str"), ("+1e+3", 1000.0, "str"), ("1.0e3", 1000.0, "str")],
    *[("+.5", 0.5, "str"), ("-0.0", -0.0, None), ("08.5", 8.5, None)],
    *[(".inf", math.inf, None), ("-.Inf", -math.inf, None), ("+.INF", math.inf, None)],
    *[(text, math.nan, None) for text in [".nan", ".NaN", ".NAN"]],
    *[(text, text, "bool") for text in ["yes", "No", "ON", "off"]],
    *[(text, text, "int") for text in ["1_000", "1:30", "0b101", "-0x1F", "0x_1"]],
    *[(text, text, "float") for text in ["1_0.5", "1:30.5", "1._5"]],
    *[(text, text, "timestamp") for text in ["2026-11-20", "2026-1-2t03:04:05.6 +01:00"]],
    *[("<<", "<<", "merge"), ("=", "=", "value")],
    *[
        (text, text, None)
        for text in ["y", "n", "yEs", "TrUe", "nan", "inf", "-inf", "+.nan", "-.nan", "1e", "e3"]
    ],
    *[(text, text, None) for text in ["0O17", "0X1F", "0o8", "0x", "+", "1.2.3", "٣", "2026-1-2"]],
]


@pytest.mark.parametrize(("text", "value", "yaml11"), SCALARS)
class TestPlainScalars:
    """SPEC §11.2 and §11.3."""

    def test_value_and_report(self, text, value, yaml11):
        with reports() as (caught, records):
            assert typed(yays.safe_load(f"k:  {text}")) == typed({"k": value})
        assert not caught
        found = [r.yaml11 for r in records]
        if yaml11 is None:
            assert not found
        else:
            (difference,) = found
            assert (difference.position, difference.text) == ((1, 5), text)
            assert (difference.yaml11_type, difference.type) == (yaml11, type(value).__name__)

    def test_as_a_key(self, text, value, yaml11):
        # SPEC §9.5 rule 4.
        if text:
            with reports() as (_, records):
                assert typed(yays.safe_load(f"{text}: v")) == typed({value: "v"})
            assert [r.yaml11.yaml11_type for r in records] == ([yaml11] if yaml11 else [])

    def test_quoted_is_a_string(self, text, value, yaml11):
        with reports() as (caught, records):
            data = yays.safe_load(f"['{text}', \"{text}\"]")
            assert data == [text, text]
            if text:
                assert yays.safe_load(f"|-\n  {text}") == text
        assert not caught and not records

    def test_pyyaml_agrees_about_yaml11(self, text, value, yaml11):
        """The third column is what PyYAML does."""
        tag = yaml.compose(text or "~").tag.rpartition(":")[2]
        ours = "null" if value is None else type(value).__name__
        assert tag == (yaml11 or ours)


def test_yaml11_types_are_pyyamls():
    """SPEC §11.3's table against PyYAML's resolver, on generated text."""
    from yays.schema import core_type, yaml11_type

    rng = random.Random(1122)
    resolver = yaml.resolver.Resolver()
    for _ in range(60_000):
        text = "".join(
            rng.choice("0123456789017__..::--++eExXoObBaftTZnN <=~")
            for _ in range(rng.randrange(1, 9))
        )
        if rng.random() < 0.2:
            text = f"20{rng.randrange(100):02}-{rng.randrange(13)}-{rng.randrange(32)}{text}"
        theirs = resolver.resolve(yaml.ScalarNode, text, (True, False)).rpartition(":")[2]
        kind = core_type(text) or "str"
        ours = yaml11_type(text) or kind
        assert ours == theirs, text


@pytest.mark.parametrize(
    ("text", "match"),
    [
        ("k: 1e999", r"1e999 is too large for a Python float \(SPEC §13\.4\)"),
        ("k: -1.0e+999", r"too large for a Python float"),
        ("k: " + "1" * 5000, r"more digits than Python converts .*SPEC §13\.4"),
        # Hexadecimal has no digit limit in Python, but could not be written again.
        ("k: 0x" + "f" * 4000, r"more digits than Python converts"),
        ("{ 1e999: v }", r"1e999 is too large for a Python float"),
    ],
)
def test_numbers_python_cannot_hold_are_errors(text, match):
    error = rejects(text, match, yays.ConstructorError)
    assert (error.problem_mark.line, error.problem_mark.column) == (0, 3 if text[0] == "k" else 2)
    # As text there is nothing to hold (SPEC §11.1).
    assert yays.load("1e999: [-1e999, 1]", yays.BaseLoader) == {"1e999": ["-1e999", "1"]}
    assert yays.load("1" * 5000, yays.BaseLoader) == "1" * 5000


def test_a_lower_digit_limit():
    limit = sys.get_int_max_str_digits()
    sys.set_int_max_str_digits(640)
    try:
        rejects("0x" + "f" * 1000 + ": 1", "more digits than Python converts", yays.YAMLError)
    finally:
        sys.set_int_max_str_digits(limit)


def test_integers_are_exact():
    assert load("[9007199254740993, 0xFFFFFFFFFFFFFFFFFF]") == [2**53 + 1, 2**72 - 1]


class TestReporting:
    """SPEC §11.3."""

    def test_no_warning_and_one_record_each_in_order(self):
        with reports() as (caught, records):
            yays.safe_load("- no\n- k: 2026-12-22\n  on: 1\n- [0777, x, yes]")
        assert not caught
        assert [r.yaml11.text for r in records] == ["no", "2026-12-22", "on", "0777", "yes"]

    def test_record_details(self):
        with reports() as (_, records):
            yays.safe_load("name: x\nlegacy:   no\n")
        (record,) = records
        assert (record.levelno, record.name) == (logging.INFO, "yays")
        found = record.yaml11
        assert (found.position, found.text) == ((2, 11), "no")
        assert (found.yaml11_type, found.type) == ("bool", "str")
        assert "'no' at line 2, column 11 loads as str; YAML 1.1 reads it as bool" in (
            record.getMessage()
        )


class TestSurrogatePairs:
    """SPEC §11.5."""

    def test_pair_is_reported(self):
        with reports() as (caught, records):
            data = yays.safe_load('a: "\\ud83d\\ude00 \\uD83D\\uDE01"\nb: no')
        assert data == {"a": "\U0001f600 \U0001f601", "b": "no"}
        assert [w.category for w in caught] == [yays.SurrogatePairWarning]
        pairs = [r.surrogate_pair for r in records if hasattr(r, "surrogate_pair")]
        assert [(p.position, p.escape, p.code_point) for p in pairs] == [
            ((1, 5), "\\ud83d\\ude00", 0x1F600),
            ((1, 18), "\\uD83D\\uDE01", 0x1F601),
        ]

    def test_opt_out_makes_pairs_errors(self):
        rejects(
            '"\\ud83d\\ude00"',
            r"allow_surrogate_pairs=False \(SPEC §11\.5 rule 3\)",
            allow_surrogate_pairs=False,
        )

    def test_opt_out_on_loader_class(self):
        with pytest.raises(yays.ScannerError):
            yays.load('"\\ud83d\\ude00"', yays.SafeLoader, allow_surrogate_pairs=False)

    def test_pair_in_key_reported_once(self):
        with reports() as (caught, records):
            assert yays.safe_load('"\\ud83d\\ude00": x') == {"\U0001f600": "x"}
        assert len(caught) == 1 and len(records) == 1
