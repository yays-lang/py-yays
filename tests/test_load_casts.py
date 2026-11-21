# SPDX-License-Identifier: LGPL-3.0-or-later
"""SPEC §11: loading, casts, reporting and surrogate pairs."""

from __future__ import annotations

import logging
import warnings

import pytest

import yays
from helpers import load, rejects, reports


class TestResult:
    """SPEC §11.1."""

    def test_only_dict_list_str_and_none(self):
        data = load("a: [1, 2.5, true, null, '', ~]\nb: {c: 0x1F}\nd:")
        assert data == {"a": ["1", "2.5", "true", None, "", None], "b": {"c": "0x1F"}, "d": None}

    def test_mapping_order_is_preserved(self):
        # SPEC §3.3.
        assert list(load("z: 1\na: 2\nm: 3")) == ["z", "a", "m"]


CASTS = [
    *[(text, "bool") for text in ["true", "True", "TRUE", "false", "False", "FALSE"]],
    *[(text, "int") for text in ["0", "42", "-1", "+1", "0777", "0o17", "0x1F", "0xff"]],
    *[
        (text, "float")
        for text in [
            ".5",
            "1.",
            "1.5",
            "-2.5E-3",
            "1e3",
            "+1e+3",
            ".inf",
            "-.Inf",
            "+.INF",
            ".nan",
            ".NaN",
            ".NAN",
        ]
    ],
]

NOT_CASTS = [
    "yes",
    "no",
    "on",
    "off",
    "y",
    "1_000",
    "1:30",
    "0b101",
    "0O17",
    "0X1F",
    "0o8",
    "nan",
    "inf",
    "-inf",
    "1e",
    "e3",
    "+.nan",
    "-.nan",
    "TrUe",
    "2026-11-20",
    "1.2.3",
    "٣",
    "0x",
    ".",
    "+",
]


class TestCastDetection:
    """SPEC §11.2."""

    @pytest.mark.parametrize(("text", "kind"), CASTS)
    def test_values_that_are_casts(self, text, kind):
        with reports() as (caught, records):
            assert yays.safe_load(f"k: {text}") == {"k": text}
        assert [record.cast.type for record in records] == [kind]
        assert [warning.category for warning in caught] == [yays.CastWarning]

    @pytest.mark.parametrize("text", NOT_CASTS)
    def test_values_that_are_not_casts(self, text):
        with reports() as (caught, records):
            assert yays.safe_load(f"k: {text}") == {"k": text}
        assert records == [] and caught == []

    @pytest.mark.parametrize("text", ["null", "Null", "NULL", "~", ""])
    def test_null_values_are_not_casts(self, text):
        with reports() as (caught, records):
            assert yays.safe_load(f"k: {text}") == {"k": None}
        assert records == [] and caught == []

    @pytest.mark.parametrize("text", ["'1'", '"true"', "|\n  1", ">\n  2.5", "'null'"])
    def test_quoted_and_block_scalars_are_never_casts(self, text):
        with reports() as (caught, records):
            yays.safe_load(f"k: {text}")
        assert records == [] and caught == []

    @pytest.mark.parametrize(
        ("key", "kind"),
        [("200", "int"), ("true", "bool"), ("null", "null"), ("~", "null"), ("1.5", "float")],
    )
    def test_typed_plain_keys_are_casts(self, key, kind):
        # SPEC §9.5 rule 4.
        with reports() as (_, records):
            assert yays.safe_load(f"{key}: v") == {key: "v"}
        (record,) = records
        assert (record.cast.type, record.cast.is_key, record.cast.value) == (kind, True, key)

    def test_casts_inside_flow_collections(self):
        with reports() as (_, records):
            yays.safe_load("{a: [1, x, 2], 3: y}")
        assert [r.cast.value for r in records] == ["1", "2", "3"]


class TestReporting:
    """SPEC §11.3."""

    def test_one_warning_per_call_and_one_record_per_cast(self):
        with reports() as (caught, records):
            yays.safe_load("a: 1\nb: [true, 2.5]\n3: x")
        assert len(caught) == 1
        assert caught[0].category is yays.CastWarning
        assert len(records) == 4

    def test_one_warning_per_call_across_calls(self):
        with reports() as (caught, _):
            yays.safe_load("a: 1")
            yays.safe_load("a: 1")
        assert len(caught) == 2

    def test_record_details(self):
        with reports() as (_, records):
            yays.safe_load("name: x\nport:   8080\n")
        (record,) = records
        assert record.levelno == logging.INFO
        assert record.name == "yays"
        cast = record.cast
        assert cast.direction == "load"
        assert cast.position == (2, 9)
        assert cast.value == "8080"
        assert cast.type == "int"
        assert cast.is_key is False
        assert cast.path is None

    def test_warning_points_at_the_caller(self):
        with reports() as (caught, _):
            yays.safe_load("a: 1")
        assert caught[0].filename == __file__

    def test_warning_as_error_stops_the_call(self):
        with warnings.catch_warnings():
            warnings.simplefilter("error", yays.CastWarning)
            with pytest.raises(yays.CastWarning):
                yays.safe_load("a: 1")

    def test_casts_reported_in_document_order(self):
        with reports() as (_, records):
            yays.safe_load("- 1\n- k: 2\n  3: v\n- [4]")
        assert [r.cast.value for r in records] == ["1", "2", "3", "4"]

    def test_reporting_does_not_change_data(self):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            quiet = yays.safe_load("a: 1")
        with reports():
            noisy = yays.safe_load("a: 1")
        assert quiet == noisy == {"a": "1"}


class TestSurrogatePairs:
    """SPEC §11.5."""

    def test_pair_is_reported_separately_from_casts(self):
        with reports() as (caught, records):
            data = yays.safe_load('a: "\\ud83d\\ude00 \\uD83D\\uDE01"\nb: 1')
        assert data == {"a": "\U0001f600 \U0001f601", "b": "1"}
        assert sorted(w.category.__name__ for w in caught) == [
            "CastWarning",
            "SurrogatePairWarning",
        ]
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
