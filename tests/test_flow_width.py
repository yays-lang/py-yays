# SPDX-License-Identifier: LGPL-3.0-or-later
"""Flow collections wrap at `width` (DESIGN.md, "Flow collections wrap at `width`"; SPEC §8.3)."""

from __future__ import annotations

import pytest

from helpers import dump, load

WORDS = [f"w{i}" for i in range(30)]
CASES = [
    ({"k": WORDS, "m": {"a": "x" * 10, "b": ["y" * 12] * 3}}, True, 30),
    ({"top": {"k": WORDS[:25]}}, None, 30),
    ({"k": [WORDS[:25]]}, None, 30),
    (WORDS, True, 30),
    ({"a" * 31: "x", "b": "y"}, True, 20),
    ({"k": WORDS}, True, 50),
    ({"k": [[WORDS[:8], {"p": WORDS[:6]}], WORDS[:12]]}, True, 24),
    ({"k": WORDS[:20]}, True, None),
    ({"k": ["\u00e9" * 2] * 12}, True, 30),  # columns count after escaping
    ([WORDS[:25]], None, 30),  # root sequence: indentation from 0
    ([[WORDS[:20]]], None, 30),  # "- - [...]"
    ({"a" * 40: [], "b": {}}, True, 20),  # empty collections are never broken
    ({"k": WORDS[:20]}, True, 5),  # 5 is more than twice the indentation: honored
]


class TestAsPyYAML:
    @pytest.mark.parametrize(("data", "flow", "width"), CASES)
    def test_same_layout_as_pyyaml(self, data, flow, width):
        # Strings that no YAML schema types, so PyYAML writes them plain as py-yays does.
        yaml = pytest.importorskip("yaml")
        expected = yaml.safe_dump(data, default_flow_style=flow, width=width, sort_keys=False)
        assert dump(data, default_flow_style=flow, width=width) == expected

    @pytest.mark.parametrize(("data", "flow", "width"), CASES)
    def test_round_trip(self, data, flow, width):
        assert load(dump(data, default_flow_style=flow, width=width)) == data


class TestWidth:
    def test_exact_nested_layout(self):
        # One flow level per step, from the enclosing block indentation (DESIGN.md).
        out = dump({"k": [WORDS[:8], {"p": WORDS[:6]}]}, default_flow_style=True, width=24)
        assert out == (
            "{k: [[w0, w1, w2, w3, w4,\n"
            "      w5, w6, w7], {p: [w0,\n"
            "        w1, w2, w3, w4, w5]}]}\n"
        )

    def test_indentless_sequence_under_a_key(self):
        out = dump({"k": [WORDS[:20]]}, default_flow_style=None, width=30)
        assert out.splitlines()[2].startswith("  w") and not out.splitlines()[2].startswith("   ")

    def test_empty_collections_stay_whole(self):
        out = dump({"a" * 40: [], "b": {}}, default_flow_style=True, width=20)
        assert out == "{" + "a" * 40 + ": [],\n  b: {}}\n"

    @pytest.mark.parametrize("flow", [True, False])
    def test_scalars_are_never_broken(self, flow):
        # SPEC §12.5 rule 6: a scalar stays on one line, though PyYAML would fold it.
        text = " ".join(WORDS)
        out = dump({"k": text}, default_flow_style=flow, width=20)
        assert out == ("{k: " + text + "}\n" if flow else "k: " + text + "\n")

    def test_twice_the_indentation_follows_indent(self):
        data = {"k": WORDS * 3}
        assert dump(data, default_flow_style=True, width=8, indent=4) == dump(
            data, default_flow_style=True, width=80, indent=4
        )

    def test_default_is_80(self):
        out = dump({"k": WORDS * 3}, default_flow_style=True)
        assert out == dump({"k": WORDS * 3}, default_flow_style=True, width=80)
        assert out.count("\n") > 1

    @pytest.mark.parametrize("width", [None, 0, -5, 4])
    def test_small_or_missing_width_means_80(self, width):
        data = {"k": WORDS * 3}
        assert dump(data, default_flow_style=True, width=width) == dump(
            data, default_flow_style=True, width=80
        )

    def test_infinite_width_never_wraps(self):
        out = dump({"k": WORDS * 3}, default_flow_style=True, width=float("inf"))
        assert out.count("\n") == 1

    def test_no_break_between_key_and_value(self):
        out = dump({"a" * 40: "v" * 40, "b": "c"}, default_flow_style=True, width=20)
        assert out == "{" + "a" * 40 + ": " + "v" * 40 + ",\n  b: c}\n"

    def test_no_trailing_space_and_closing_bracket_stays(self):
        out = dump({"k": WORDS}, default_flow_style=True, width=30)
        assert not any(line.endswith(" ") for line in out.splitlines())
        assert not any(line.lstrip().startswith(("]", "}")) for line in out.splitlines())

    def test_continuation_indented_past_parent(self):
        # SPEC §8.3 rule 2: past the block indentation that contains the collection.
        out = dump({"top": {"k": WORDS}}, default_flow_style=None, width=30)
        for line in out.splitlines()[2:]:
            assert line.startswith("    ")

    def test_json_mode_ignores_width(self):
        assert dump({"k": WORDS}, mode="json", width=20) == dump({"k": WORDS}, mode="json")

    def test_block_style_is_unchanged(self):
        data = {"k": WORDS[:3]}
        assert dump(data, width=10) == "k:\n- w0\n- w1\n- w2\n"
