# SPDX-License-Identifier: LGPL-3.0-or-later
"""SPEC §5 (comments) and §6 (document structure)."""

from __future__ import annotations

import pytest

from helpers import load, rejects


class TestComments:
    """SPEC §5."""

    def test_comments_are_not_data(self):
        text = """\
# leading comment
a: b   # trailing comment
  # indented comment line
c: |   # after a block scalar header
  # content, not a comment
d: [e,   # inside a flow collection
  f]
"""
        assert load(text) == {"a": "b", "c": "# content, not a comment\n", "d": ["e", "f"]}

    def test_hash_without_preceding_whitespace_is_content(self):
        # SPEC §5 rule 2.
        assert load("a: b#c\nd: \"#tag\"\ne: 'x #y'") == {"a": "b#c", "d": "#tag", "e": "x #y"}

    def test_comment_must_follow_whitespace_after_a_quoted_scalar(self):
        rejects("a: 'b'#c", r"separated .* by whitespace \(SPEC §5 rule 2\)")


class TestMarkers:
    """SPEC §6.2."""

    def test_document_start_marker(self):
        assert load("# c\n---   # start\na: b") == {"a": "b"}

    def test_document_end_marker(self):
        assert load("a: b\n...  # end\n# trailing\n\n") == {"a": "b"}

    def test_both_markers(self):
        assert load("---\n- a\n...\n") == ["a"]

    def test_content_on_start_line_is_an_error(self):
        rejects("--- a: b", r"content is not permitted on the '---' line \(SPEC §6\.2 rule 1\)")

    def test_block_scalar_on_start_line_is_an_error(self):
        rejects("--- |\n  text", r"'---' line")

    def test_repeated_start_marker_is_an_error(self):
        rejects("---\n---\na: b", r"multiple documents are not permitted \(SPEC §6\.1\)")

    def test_start_marker_after_content_is_an_error(self):
        rejects("a: b\n---\nc: d", r"multiple documents")

    def test_repeated_end_marker_is_an_error(self):
        rejects("a: b\n...\n...", r"'\.\.\.' may appear only once")

    def test_content_after_end_marker_is_an_error(self):
        rejects("a: b\n...\nc: d", r"only comments and blank lines may follow")

    def test_content_after_end_marker_on_its_line_is_an_error(self):
        rejects("a: b\n... c", r"only a comment may follow '\.\.\.'")

    def test_marker_inside_block_scalar_ends_it(self):
        # SPEC §6.2 rule 4: "---" at column 1 is always a marker.
        rejects("a: |\n  x\n---\n  y", r"multiple documents")

    def test_marker_lookalikes_are_content(self):
        assert load("a: ---x\nb: ...\n'---': c") == {"a": "---x", "b": "...", "---": "c"}

    def test_marker_inside_flow_collection_is_unterminated(self):
        rejects("[a,\n...\n", r"unterminated flow sequence")


class TestDirectives:
    """SPEC §6.3."""

    @pytest.mark.parametrize(
        "text", ["%YAML 1.2\n---\na: b", "%TAG ! tag:x,2000:\n---\na", "%FOO\na: b"]
    )
    def test_directives_are_errors(self, text):
        rejects(text, r"directives are not permitted \(SPEC §6\.3\)")


class TestRoot:
    """SPEC §6.4 and §6.5."""

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("a: b", {"a": "b"}),
            ("- a", ["a"]),
            ("[a, b]", ["a", "b"]),
            ("{a: b}", {"a": "b"}),
            ("text", "text"),
            ("'text'", "text"),
            ('"text"', "text"),
            ("|\n  text\n", "text\n"),
            (">-\n  folded\n  text\n", "folded text"),
            ("null", None),
            ("~", None),
            ('""', ""),
            ("'null'", "null"),
        ],
    )
    def test_root_kinds(self, text, expected):
        assert load(text) == expected

    def test_indented_root(self):
        assert load("  a: 1\n  b:\n    - c") == {"a": "1", "b": ["c"]}

    def test_indented_root_flow(self):
        assert load("   [a,\nb]") == ["a", "b"]

    def test_root_block_scalar_content_at_column_one(self):
        # YAML 1.2.2 Example 9.5: the root node is at indentation -1.
        assert load("---\n|\n%!PS-Adobe-2.0\n...\n") == "%!PS-Adobe-2.0\n"

    def test_line_less_indented_than_root_is_an_error(self):
        rejects("  a: 1\nb: 2", r"indented less than the root collection")

    def test_second_root_node_is_an_error(self):
        rejects("[a]\n[b]", r"exactly one root node")

    def test_multi_line_root_plain_scalar_is_an_error(self):
        rejects("one\ntwo", r"multi-line plain scalars are not permitted \(SPEC §9\.1 rule 1\)")

    @pytest.mark.parametrize(
        "text",
        [
            "",
            "\n",
            "   \n\n",
            "# only a comment\n",
            "---\n",
            "---\n...\n",
            "...\n",
            "\ufeff",
            "\ufeff# c",
        ],
    )
    def test_empty_documents_are_errors(self, text):
        rejects(text, r"empty documents are not permitted \(SPEC §6\.5\)")
