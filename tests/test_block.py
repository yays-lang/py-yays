# SPDX-License-Identifier: LGPL-3.0-or-later
"""SPEC §7: block collections."""

from __future__ import annotations

import pytest

from helpers import load, rejects


class TestBlockMappings:
    """SPEC §7.2."""

    def test_spec_example(self):
        text = """\
name: example        # plain key and value
"quoted key": 'value'
nested:
  inner: value
list:
- a                  # sequence at the key's indentation
- b
empty:               # loads as null
"""
        assert load(text) == {
            "name": "example",
            "quoted key": "value",
            "nested": {"inner": "value"},
            "list": ["a", "b"],
            "empty": None,
        }

    def test_whitespace_before_colon(self):
        # SPEC §7.2 rule 1.
        assert load("a : b\n'c'\t: d") == {"a": "b", "c": "d"}

    def test_colon_must_be_followed_by_whitespace(self):
        # SPEC §7.2 rule 3.
        rejects(
            "x: 1\na:b", r"expected a mapping entry .*followed by whitespace \(SPEC §7\.2 rule 3\)"
        )

    def test_colon_after_quoted_key_must_be_followed_by_whitespace(self):
        rejects('x: 1\n"a":b', r"':' after a key must be followed by whitespace")

    def test_value_on_following_line(self):
        # SPEC §7.2 rule 5.
        assert load("a:\n  b\nc:\n  [d]\ne:   # c\n\n  'f'") == {"a": "b", "c": ["d"], "e": "f"}

    def test_sequence_value_at_key_indentation(self):
        # SPEC §7.2 rule 6.
        assert load("a:\n- 1\n- 2\nb: 3") == {"a": ["1", "2"], "b": "3"}

    def test_empty_values(self):
        # SPEC §7.2 rule 7.
        assert load("a:\nb:\n  # c\nc:") == {"a": None, "b": None, "c": None}

    def test_mapping_on_key_line_is_an_error(self):
        # SPEC §7.2 rule 8.
        rejects(
            "a: b: c",
            r"cannot start on the same line as the key of its parent mapping \(SPEC §7\.2 rule 8\)",
        )

    def test_quoted_mapping_on_key_line_is_an_error(self):
        rejects("a: 'b': c", r"SPEC §7\.2 rule 8")

    def test_sequence_on_key_line_is_an_error(self):
        rejects("a: - b", r"block sequence cannot start on the same line as its key")

    def test_explicit_key_is_an_error(self):
        # SPEC §7.2 rule 2.
        rejects("? a\n: b", r"explicit keys \('\? key'\) are not permitted")

    def test_explicit_key_inside_mapping_is_an_error(self):
        rejects("x: 1\n? a\n: b", r"explicit keys")

    def test_empty_key_is_an_error(self):
        rejects("x: 1\n: b", r"empty keys")

    def test_key_without_colon_is_an_error(self):
        rejects("a: 1\nb", r"expected a mapping entry 'key: value'")

    def test_more_indented_entry_is_an_error(self):
        rejects("a: 'b'\n  c: d", r"unexpected indentation \(SPEC §7\.1\)")

    def test_less_indented_entry_ends_the_mapping(self):
        assert load("a:\n    b: 1\nc: 2") == {"a": {"b": "1"}, "c": "2"}

    def test_misaligned_entry_is_an_error(self):
        rejects("a:\n    b: 1\n  c: 2", r"unexpected indentation")

    def test_sequence_entry_after_mapping_entries_is_an_error(self):
        rejects("a: 1\n- b", r"found a sequence entry")

    def test_multi_line_plain_value_continues(self):
        assert load("a: b\n  c") == {"a": "b c"}  # SPEC §9.6; test_multi_line.py


class TestBlockSequences:
    """SPEC §7.3."""

    def test_spec_example(self):
        text = """\
- plain
- "quoted"
- key: value         # compact mapping
  other: value
- - nested           # compact sequence
  - sequence
-
  key: value         # nested collection on the following line
- [flow, sequence]
- |
  block scalar
-                    # loads as null
"""
        assert load(text) == [
            "plain",
            "quoted",
            {"key": "value", "other": "value"},
            ["nested", "sequence"],
            {"key": "value"},
            ["flow", "sequence"],
            "block scalar\n",
            None,
        ]

    def test_compact_collection_indentation_is_its_column(self):
        # SPEC §7.3 rule 3.
        assert load("-   a: 1\n    b: 2\n- c") == [{"a": "1", "b": "2"}, "c"]

    def test_compact_collection_after_tab_is_an_error(self):
        rejects("-\ta: b", r"separated from '-' by spaces only \(SPEC §7\.3 rule 3\)")

    def test_tab_before_scalar_entry_is_separation(self):
        assert load("-\ta\n-\t'b'") == ["a", "b"]

    def test_nested_collection_must_be_more_indented(self):
        # SPEC §7.3 rule 4.
        rejects("-\nkey: value", r"expected a sequence entry")

    def test_non_entry_at_sequence_indentation_is_an_error(self):
        rejects("a:\n  - b\n  c: d", r"expected a sequence entry '- '")

    def test_dash_without_space_is_a_plain_scalar(self):
        assert load("- -1\n- -x") == ["-1", "-x"]

    def test_deep_compact_nesting(self):
        assert load("- - - a\n    - b\n  - c\n- d") == [[["a", "b"], "c"], "d"]

    def test_compact_mapping_with_nested_values(self):
        text = "- a:\n    b: c\n  d:\n  - e\n"
        assert load(text) == [{"a": {"b": "c"}, "d": ["e"]}]


class TestIndentation:
    """SPEC §7.1."""

    @pytest.mark.parametrize("indent", [1, 2, 3, 8])
    def test_any_consistent_indentation(self, indent):
        pad = " " * indent
        assert load(f"a:\n{pad}b:\n{pad}{pad}c: d\n{pad}e: f") == {"a": {"b": {"c": "d"}, "e": "f"}}
