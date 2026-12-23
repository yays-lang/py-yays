# SPDX-License-Identifier: LGPL-3.0-or-later
"""SPEC §9 (scalars) and §3.2 (keys)."""

from __future__ import annotations

import pytest

import yays
from helpers import load, rejects, typed


class TestPlain:
    """SPEC §9.1."""

    def test_spec_example(self):
        text = "plain: hello world\nurl: https://example.com/a#b\nnegative: -1\nversion: 1.2.3\n"
        assert load(text) == {
            "plain": "hello world",
            "url": "https://example.com/a#b",
            "negative": -1,
            "version": "1.2.3",
        }

    @pytest.mark.parametrize(
        "value", ["-x", "?x", ":path", "a:b", "a#b", "a, b", "x[0]", "a{b}", "a ? b", "a\tb"]
    )
    def test_allowed_plain_values(self, value):
        assert load(f"k: {value}") == {"k": value}

    def test_surrounding_whitespace_is_not_part_of_the_value(self):
        # SPEC §9.1 rule 5.
        assert load("k:   a b  \t# c") == {"k": "a b"}

    @pytest.mark.parametrize("char", ["@", "`", "%", ","])
    def test_indicators_cannot_start_a_plain_scalar(self, char):
        # SPEC §9.1 rule 2.
        rejects(f"k: {char}x", r"plain scalar cannot start with|unexpected")

    def test_plain_scalar_must_not_end_with_colon(self):
        # SPEC §9.1 rule 3.
        rejects("k: v:", r"SPEC §7\.2 rule 8")
        rejects("a:: b", r"must not end with ':' \(SPEC §9\.1 rule 3\)")
        rejects("{a:: b}", r"must not end with ':'")


class TestSingleQuoted:
    """SPEC §9.2."""

    def test_spec_example(self):
        assert load("- 'it''s'          # it's\n- 'C:\\path'        # C:\\path\n") == [
            "it's",
            "C:\\path",
        ]

    def test_empty(self):
        assert load("''") == ""

    def test_unterminated_is_an_error(self):
        rejects("k: 'a\n  b", r"unterminated single-quoted scalar.*\(SPEC §9\.2\)")


class TestDoubleQuoted:
    """SPEC §9.3."""

    @pytest.mark.parametrize(
        ("escape", "char"),
        [
            ("\\0", "\x00"),
            ("\\a", "\x07"),
            ("\\b", "\x08"),
            ("\\t", "\t"),
            ("\\\t", "\t"),
            ("\\n", "\n"),
            ("\\v", "\x0b"),
            ("\\f", "\x0c"),
            ("\\r", "\r"),
            ("\\e", "\x1b"),
            ("\\ ", " "),
            ('\\"', '"'),
            ("\\/", "/"),
            ("\\\\", "\\"),
            ("\\N", "\x85"),
            ("\\_", "\xa0"),
            ("\\L", "\u2028"),
            ("\\P", "\u2029"),
            ("\\x41", "A"),
            ("\\xe9", "é"),
            ("\\u00E9", "é"),
            ("\\U0001F600", "\U0001f600"),
        ],
    )
    def test_escapes(self, escape, char):
        # SPEC §9.3 rule 2.
        assert load(f'"<{escape}>"') == f"<{char}>"

    @pytest.mark.parametrize("escape", ["\\q", "\\'", "\\X41"])
    def test_unknown_escapes_are_errors(self, escape):
        # SPEC §9.3 rule 3.
        rejects(f'"{escape}"', r"unknown escape sequence .* \(SPEC §9\.3 rule 3\)")

    @pytest.mark.parametrize("escape", ["\\x4", "\\u12G4", "\\U0001F60"])
    def test_short_hex_escapes_are_errors(self, escape):
        rejects(f'"{escape}"', r"hexadecimal digits")

    def test_unterminated_is_an_error(self):
        rejects('k: "a\n  b', r"unterminated double-quoted scalar.*\(SPEC §9\.3\)")

    def test_surrogate_pair_is_combined(self):
        # SPEC §9.3 rule 4.
        assert load(r'"\ud83d\ude00"') == "\U0001f600"

    @pytest.mark.parametrize(
        ("text", "match"),
        [
            (r'"\ud83d"', "high surrogate that is not followed"),
            (r'"\ud83dx"', "high surrogate that is not followed"),
            (r'"\ud83d\u0041"', "high surrogate that is not followed"),
            (r'"\ud83d\ud83d"', "high surrogate that is not followed"),
            (r'"\ude00"', "low surrogate without a high surrogate"),
            (r'"\ude00\ud83d"', "low surrogate without a high surrogate"),
            (r'"\U0000D800"', "surrogate code point"),
        ],
    )
    def test_lone_surrogates_are_errors(self, text, match):
        rejects(text, match + r".*\(SPEC §9\.3 rule 4\)")

    def test_escape_above_unicode_is_an_error(self):
        # SPEC §9.3 rule 5; Appendix B, Q11 provisional answer.
        rejects(r'"\U00110000"', r"above U\+10FFFF")


class TestBlockScalars:
    """SPEC §9.4."""

    def test_spec_example(self):
        text = "literal: |\n  line one\n  line two\nfolded: >-\n  folded into\n  one line\n"
        assert load(text) == {"literal": "line one\nline two\n", "folded": "folded into one line"}

    @pytest.mark.parametrize(
        ("header", "expected"),
        [
            ("|", "a\n\nb\n"),
            ("|-", "a\n\nb"),
            ("|+", "a\n\nb\n\n\n"),
            (">", "a\nb\n"),
            (">-", "a\nb"),
            (">+", "a\nb\n\n\n"),
        ],
    )
    def test_chomping(self, header, expected):
        assert load(f"k: {header}\n  a\n\n  b\n\n\nnext: x") == {"k": expected, "next": "x"}

    def test_unterminated_last_line(self):
        assert load("k: |\n  a") == {"k": "a"}
        assert load("k: |+\n  a\n  ") == {"k": "a\n"}

    @pytest.mark.parametrize("header", ["|2", "|2-", "|-2"])
    def test_indentation_indicator(self, header):
        # SPEC §9.4 rule 1: either order.
        assert load(f"k: {header}\n    a\n   b\n") == {
            "k": "  a\n b" + ("" if "-" in header else "\n")
        }

    def test_indentation_indicator_zero_is_an_error(self):
        rejects("k: |0\n  a", r"indentation indicator must be 1-9")

    def test_header_comment(self):
        # SPEC §9.4 rule 2.
        assert load("k: >   # note\n  a\n") == {"k": "a\n"}

    @pytest.mark.parametrize("header", ["| x", "|x", "|#c", "|1+2", "|++"])
    def test_header_junk_is_an_error(self, header):
        rejects(f"k: {header}\n  a", r"may follow a block scalar header|indentation indicator")

    def test_block_scalar_on_next_line_is_an_error(self):
        # SPEC §9.4 rule 3.
        rejects("k:\n  |\n  a", r"must start on the line of its key or '-' \(SPEC §9\.4 rule 3\)")

    def test_content_is_not_checked(self):
        # SPEC §9.4 rule 4.
        assert load("k: |\n  # x\n  'y\n  - z: [\n") == {"k": "# x\n'y\n- z: [\n"}

    def test_folding_keeps_more_indented_lines(self):
        text = "k: >\n  a\n  b\n\n  c\n    d\n  e\n"
        assert load(text) == {"k": "a b\nc\n  d\ne\n"}

    def test_leading_empty_lines(self):
        assert load("k: |\n\n  a\n") == {"k": "\na\n"}

    def test_leading_empty_line_with_more_spaces_is_an_error(self):
        rejects("k: |\n     \n  a\n", r"leading empty line")

    def test_empty_block_scalar(self):
        assert load("k: |\nn: x") == {"k": "", "n": "x"}
        assert load("k: |+\n\nn: x") == {"k": "\n", "n": "x"}

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("k: |\n   \nn: x", {"k": "", "n": "x"}),
            ("k: >-\n \n    \n  \nn: x", {"k": "", "n": "x"}),
            ("k: |+\n   \n  \nn: x", {"k": "\n\n", "n": "x"}),
            ("k: |\n   \n# c\nn: x", {"k": "", "n": "x"}),
            ("k: |\n   \n...\n", {"k": ""}),
            ("- |\n    \n- x", ["", "x"]),
            ("o:\n  k: |\n      \n  n: x\nm: y", {"o": {"k": "", "n": "x"}, "m": "y"}),
            ("o:\n  k: |\n      \nm: y", {"o": {"k": ""}, "m": "y"}),
        ],
    )
    def test_blank_lines_alone_are_not_content(self, text, expected):
        # The content line that follows is outside the scalar, so the longest blank
        # line gives its indentation (YAML 1.2.2 §8.1.1.1, SPEC §9.4 rule 4).
        assert load(text) == expected

    def test_indentation_indicator_makes_longer_blank_lines_content(self):
        assert load("k: |1\n   \nn: x") == {"k": "  \n", "n": "x"}

    def test_spaces_beyond_indentation_are_content(self):
        assert load("k: |\n  a\n     \n  b\n") == {"k": "a\n   \nb\n"}

    def test_less_indented_line_ends_the_scalar(self):
        assert load("- |\n  a\n- b") == ["a\n", "b"]

    def test_under_indented_content_is_an_error(self):
        rejects("k: |\n    a\n  b\n", r"unexpected indentation")

    @pytest.mark.parametrize("line", ["\t", " \t", "\t# c", " \t # c", "\n\t"])
    @pytest.mark.parametrize(
        "text",
        [
            "k: |\n  x\n{}\nn: x",
            "k: >+\n  x\n{}\n",
            "k: |2-\n  x\n{}\n...\n",
            "o:\n  k: |\n{}\n  n: x",
            "- |\n  x\n{}\n- x",
            "o:\n  k: |\n    x\n{}\nm: y",
            " |\n  x\n{}\n",
        ],
    )
    def test_tab_in_the_indentation_after_it_is_an_error(self, text, line):
        # SPEC §9.4 rule 5: between entries and at the end of the document.
        error = rejects(text.format(line), r"tab in the indentation .* block scalar")
        assert error.problem_mark.column == line.rpartition("\n")[2].index("\t")

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("k: |\n  x\n# c\n\t\n\t# d\nn: x", {"k": "x\n", "n": "x"}),
            ("k: |\n  x\n...\n\t\n\t# d\n", {"k": "x\n"}),
            ("k: |\n  x\n  \t\n  \t# d\nn: x", {"k": "x\n\t\n\t# d\n", "n": "x"}),
            ("k: |\n \t\nn: x", {"k": "\t\n", "n": "x"}),
            ("k: x\n\t\n\t# d\nn: x", {"k": "x", "n": "x"}),
        ],
    )
    def test_tab_elsewhere_after_or_in_it(self, text, expected):
        # SPEC §9.4 rule 5: after a comment line that ends the scalar, after the
        # end marker, in the content; and after another scalar (§4.4).
        assert load(text) == expected

    def test_in_compact_mapping(self):
        assert load("- a: |\n    x\n  b: y") == [{"a": "x\n", "b": "y"}]


class TestKeys:
    """SPEC §9.5 and §3.2."""

    def test_quoted_keys_may_be_empty(self):
        assert load("'': a\n\"x\": b") == {"": "a", "x": "b"}

    def test_keys_have_types(self):
        # SPEC §9.5 rule 4.
        data = load("200: a\ntrue: b\nnull: c\n1.5: d\n'200': e\nyes: f")
        assert typed(data) == typed(
            {200: "a", True: "b", None: "c", 1.5: "d", "200": "e", "yes": "f"}
        )

    @pytest.mark.parametrize("template", ["{k}: v", "{{{k}: v}}", "- {k}: v"])
    def test_key_length_limit(self, template):
        # SPEC §9.5 rule 2.
        assert load(template.format(k="k" * 1024))
        rejects(template.format(k="k" * 1025), r"at most 1024 characters .* \(SPEC §9\.5 rule 2\)")

    def test_key_length_includes_quotes_and_whitespace(self):
        load(f"'{'k' * 1021}' : v")
        rejects(f"'{'k' * 1021}'  : v", r"1024")

    def test_block_scalar_key_is_an_error(self):
        rejects("x: y\n|: z", r"block scalar cannot be a mapping key")

    def test_collection_keys_are_errors(self):
        # SPEC §3.2 rule 1.
        rejects("[a]: b", r"flow collection cannot be a mapping key")
        rejects("x: y\n{a: b}: c", r"flow collection cannot be a mapping key")

    @pytest.mark.parametrize(
        "text",
        [
            "a: 1\na: 2",
            "1: x\n01: y",
            "1: x\n1.0: y",
            "31: x\n0x1F: y",
            "0.0: x\n-0.0: y",
            "0.1: x\n0.10000000000000001: y",
            "true: x\nTrue: y",
            "null: x\n~: y",
            ".nan: x\n.NaN: y",
            ".inf: x\n+.inf: y",
            "'é': 1\n\"\\u00e9\": 2",
            "{a: 1, 'a': 2}",
            "- x: 1\n  x: 2",
        ],
    )
    def test_duplicate_keys_are_errors(self, text):
        # SPEC §3.2 rule 2.
        rejects(text, r"found duplicate key .* \(SPEC §3\.2\)", yays.ConstructorError)

    def test_duplicate_key_positions(self):
        error = rejects("a: 1\nb: 2\na: 3", "duplicate")
        assert error.problem_mark.line == 2
        assert "first appears at line 1, column 1" in str(error)

    def test_no_unicode_normalization(self):
        assert load("é: 1\ne\u0301: 2") == {"é": 1, "e\u0301": 2}

    def test_different_types_are_different_keys(self):
        # SPEC §3.2 rule 2.
        text = "1: a\n'1': b\nnull: c\n'null': d\ntrue: e\n'true': f".replace("true", "false")
        assert typed(load(text)) == typed(
            {1: "a", "1": "b", None: "c", "null": "d", False: "e", "false": "f"}
        )
        assert len(load("9007199254740993: a\n9007199254740993.0: b")) == 2

    @pytest.mark.parametrize("text", ["1: a\ntrue: b", "true: a\n1.0: b", "{0: a, x: b, False: c}"])
    def test_keys_python_cannot_tell_apart_are_errors(self, text):
        # SPEC §3.2 rule 4: neither entry may be dropped.
        error = rejects(
            text, r"Python treats them as the same key \(SPEC §3\.2 rule 4\)", yays.ConstructorError
        )
        assert "at line 1, column" in str(error)
