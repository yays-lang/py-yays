# SPDX-License-Identifier: LGPL-3.0-or-later
"""SPEC §8: flow collections."""

from __future__ import annotations

import pytest

from helpers import load, rejects


class TestFlowSequences:
    """SPEC §8.1."""

    def test_spec_example(self):
        assert load("[a, \"b\", 'c', [nested], {k: v}]") == ["a", "b", "c", ["nested"], {"k": "v"}]

    def test_empty(self):
        assert load("a: []\nb: [ ]") == {"a": [], "b": []}

    def test_trailing_comma(self):
        # SPEC §8.1 rule 2.
        assert load("[a, b,]") == ["a", "b"]

    @pytest.mark.parametrize("text", ["[,]", "[a,,]", "[a,,b]", "[,a]"])
    def test_empty_entries_are_errors(self, text):
        rejects(text, r"empty entries|repeated ','")

    @pytest.mark.parametrize("text", ["[a: b]", '["a":b]', "[a, b: c]"])
    def test_single_pair_entries_are_errors(self, text):
        # SPEC §8.1 rule 3.
        rejects(text, r"single-pair entries .* \(SPEC §8\.1 rule 3\)")

    def test_plain_scalars_with_colons(self):
        assert load("[a:b, 'c', http://x/y]") == ["a:b", "c", "http://x/y"]

    def test_missing_comma_is_an_error(self):
        rejects("['a' 'b']", r"expected ',' or '\]'")


class TestFlowMappings:
    """SPEC §8.2."""

    def test_spec_example(self):
        text = '- {a: 1, "b": "two", \'c\': [3]}\n- {"json":"style","n":-1}     # JSON style\n'
        assert load(text) == [{"a": "1", "b": "two", "c": ["3"]}, {"json": "style", "n": "-1"}]

    def test_empty(self):
        assert load("{}") == {}

    def test_trailing_comma(self):
        assert load("{a: 1,}") == {"a": "1"}

    @pytest.mark.parametrize("text", ["{,}", "{a: 1,,}", "{a: 1,, b: 2}"])
    def test_empty_entries_are_errors(self, text):
        rejects(text, r"empty entries|repeated ','")

    def test_key_and_colon_on_different_lines_is_an_error(self):
        # SPEC §8.2 rule 3.
        rejects('{"a"\n : 1}', r"key and its ':' must be on the same line \(SPEC §8\.2 rule 3\)")

    def test_value_may_follow_on_next_line(self):
        assert load('{"a":\n  1, b:\n  2}') == {"a": "1", "b": "2"}

    def test_json_style_value_after_quoted_key(self):
        # SPEC §8.2 rule 4.
        assert load("{'a':b, \"c\":[d]}") == {"a": "b", "c": ["d"]}

    def test_plain_key_without_space_is_one_key(self):
        rejects("{a:1}", r"must have a value .*'a:1' is a single plain key")

    def test_plain_key_colon_before_indicator_is_an_error(self):
        rejects(
            "{a:[b]}", r"':' after a plain key must be followed by whitespace \(SPEC §8\.2 rule 4\)"
        )

    @pytest.mark.parametrize("text", ["{a}", "{a: }", "{a:,}", "{a:}", "{a, b: c}", '{"a"}'])
    def test_pairs_without_values_are_errors(self, text):
        # SPEC §8.2 rule 5.
        rejects(text, r"must have a value")

    def test_explicit_null_and_empty_values(self):
        assert load('{a: null, b: ""}') == {"a": None, "b": ""}

    def test_nested_key_is_an_error(self):
        rejects("{a: b: c}", r"unexpected ':'")

    @pytest.mark.parametrize("text", ["{[a]: b}", "{{a: b}: c}"])
    def test_collection_keys_are_errors(self, text):
        rejects(text, r"flow collection cannot be a mapping key")


class TestSeparation:
    """SPEC §8.3."""

    def test_spec_example(self):
        text = (
            "servers: [\n"
            '    "alpha",          # continuation lines indented more than "servers"\n'
            '    "beta"\n'
            "  ]\n"
        )
        assert load(text) == {"servers": ["alpha", "beta"]}

    def test_comments_and_blank_lines_inside(self):
        text = "a: {\n  # comment\n\n b: c,  # c\n# column-1 comment\n  d: [e]\n }"
        assert load(text) == {"a": {"b": "c", "d": ["e"]}}

    def test_continuation_must_be_indented(self):
        # SPEC §8.3 rule 2.
        rejects("key: [\na]", r"indented more than the block node .* \(SPEC §8\.3 rule 2\)")

    def test_closing_bracket_at_parent_indentation_is_an_error(self):
        rejects("key: [\n  a\n]", r"SPEC §8\.3 rule 2")

    def test_tabs_after_required_indentation(self):
        assert load("key: [\n \t a,\n  \tb]") == {"key": ["a", "b"]}

    def test_root_flow_continuation_at_any_indentation(self):
        assert load("[\na,\n\tb\n]") == ["a", "b"]

    def test_nested_in_sequence_entry(self):
        assert load("- [a,\n   b]\n- c") == [["a", "b"], "c"]

    @pytest.mark.parametrize(
        ("text", "match"),
        [
            ("[- a]", "block sequences are not permitted inside flow"),
            ("[a, |]", "block scalars are not permitted inside flow"),
            ("{a: >\n  b}", "block scalars are not permitted inside flow"),
        ],
    )
    def test_block_nodes_inside_flow_are_errors(self, text, match):
        rejects(text, match + r" collections \(SPEC §8\.3 rule 3\)")

    def test_multi_line_plain_scalar_is_an_error(self):
        rejects("[a\n b]", r"multi-line plain scalars are not permitted")

    def test_unterminated_is_an_error(self):
        error = rejects("a: [b,\n  c", r"unterminated flow sequence")
        assert (error.problem_mark.line, error.problem_mark.column) == (0, 3)

    def test_unterminated_mapping_is_an_error(self):
        rejects("{a: b", r"unterminated flow mapping")
