# SPDX-License-Identifier: LGPL-3.0-or-later
"""SPEC §4: character stream."""

from __future__ import annotations

import io

import pytest

import yays
from helpers import load, rejects, reports


class TestEncoding:
    """SPEC §4.1."""

    def test_leading_bom_is_ignored_in_str(self):
        assert load("\ufeffa: b") == {"a": "b"}

    def test_leading_bom_is_ignored_in_bytes(self):
        assert load(b"\xef\xbb\xbfa: b") == {"a": "b"}

    def test_bom_elsewhere_is_an_error(self):
        rejects("a: b\n\ufeffc: d", r"byte order mark .* only permitted at the start")

    def test_bom_inside_quoted_scalar_is_an_error(self):
        rejects('a: "x\ufeffy"', r"byte order mark")

    def test_bom_column_does_not_count(self):
        # SPEC Appendix B, Q12 provisional answer: column 1 follows the BOM.
        error = rejects("\ufeffa: &x b", "anchors")
        assert (error.problem_mark.line, error.problem_mark.column) == (0, 3)

    @pytest.mark.parametrize("encoding", ["utf-16", "utf-16-be", "utf-32", "utf-32-le"])
    def test_utf16_and_utf32_are_refused(self, encoding):
        rejects(
            "a: b".encode(encoding), r"UTF-8 \(SPEC §4\.1\).*UTF-16 or UTF-32", yays.ReaderError
        )

    def test_invalid_utf8_is_refused_with_position(self):
        error = rejects(b"a: b\nc: \xff", r"invalid UTF-8", yays.ReaderError)
        assert (error.mark.line, error.mark.column) == (1, 3)

    def test_utf8_encoded_surrogate_is_refused(self):
        rejects(b'a: "\xed\xa0\x80"', r"invalid UTF-8", yays.ReaderError)


class TestCharacters:
    """SPEC §4.2."""

    @pytest.mark.parametrize(
        "char", ["\x00", "\x07", "\x1b", "\x7f", "\x80", "\x9f", "\ufffe", "\uffff"]
    )
    def test_raw_characters_outside_c_printable_are_errors(self, char):
        rejects(f"a: x{char}y", r"not permitted raw \(SPEC §4\.2\)", yays.ReaderError)

    @pytest.mark.parametrize("char", ["\x7f", "\x80", "\x9f", "\ufffe"])
    def test_raw_c1_controls_inside_quotes_are_errors(self, char):
        # SPEC Appendix B, Q10 provisional answer: rejected.
        rejects(f'a: "x{char}y"', r"not permitted raw", yays.ReaderError)

    def test_lone_surrogate_in_str_input_is_an_error(self):
        rejects("a: \ud800", r"lone surrogate", yays.ReaderError)

    def test_allowed_characters(self):
        text = "a: \x85\xa0\ud7ff\ue000\ufffd\U00010000\U0010ffff"
        assert load(text) == {"a": text[3:]}

    def test_escapes_may_produce_any_character(self):
        assert load(r'a: "\0\x7F\uFEFF"') == {"a": "\x00\x7f\ufeff"}


class TestLineBreaks:
    """SPEC §4.3."""

    def test_crlf_is_a_line_break(self):
        assert load("a: b\r\nc: d\r\n") == {"a": "b", "c": "d"}

    def test_crlf_in_block_scalar_loads_as_lf(self):
        assert load("a: |\r\n  x\r\n  y\r\n") == {"a": "x\ny\n"}

    def test_lone_cr_is_an_error(self):
        error = rejects(
            "a: b\rc: d", r"carriage return .* followed by a line feed", yays.ReaderError
        )
        assert (error.mark.line, error.mark.column) == (0, 4)

    @pytest.mark.parametrize("char", ["\x85", "\u2028", "\u2029"])
    def test_nel_ls_ps_are_content(self, char):
        assert load(f"a: x{char}y\nb: c") == {"a": f"x{char}y", "b": "c"}


class TestIndentation:
    """SPEC §4.4."""

    def test_tab_indentation_is_an_error(self):
        rejects("a:\n\tb: c", r"tabs are not permitted in indentation \(SPEC §4\.4\)")

    def test_tab_after_spaces_in_indentation_is_an_error(self):
        rejects("a:\n  \tb: c", r"tabs are not permitted in indentation")

    def test_tab_as_separation(self):
        assert load("a:\tb\t# c\nd: [e,\tf]") == {"a": "b", "d": ["e", "f"]}

    def test_any_indentation_per_collection(self):
        assert load("a:\n     b: 1\nc:\n d: 2") == {"a": {"b": 1}, "c": {"d": 2}}


class TestStreams:
    def test_text_file(self):
        assert load(io.StringIO("a: b")) == {"a": "b"}

    def test_binary_file(self):
        assert load(io.BytesIO(b"\xef\xbb\xbfa: b")) == {"a": "b"}

    def test_file_name_in_errors(self, tmp_path):
        path = tmp_path / "config.yays"
        path.write_text("a: &x b\n", encoding="utf-8")
        with path.open("rb") as stream, pytest.raises(yays.YAMLError, match=r"config\.yays"):
            load(stream)

    def test_unsupported_input_type(self):
        with pytest.raises(TypeError):
            load(42)

    def test_reported_position_counts_code_points(self):
        with reports() as (_, records):
            load("\U0001f600: yes")
        assert records[0].yaml11.position == (1, 4)
