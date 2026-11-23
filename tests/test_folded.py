# SPDX-License-Identifier: LGPL-3.0-or-later
"""default_style='>' writes folded block scalars (DESIGN.md, "`default_style='>'` writes
folded block scalars"; SPEC §9.4)."""

from __future__ import annotations

import io
import random

import pytest

from helpers import dump, load

FOLDED = [
    ("a b\nc", ">-\n  a b\n\n  c\n"),
    ("a", ">-\n  a\n"),
    ("a\n", ">\n  a\n"),
    ("a\n\n", ">+\n  a\n\n"),
    ("a\n\n\nb", ">-\n  a\n\n\n\n  b\n"),
    (
        # "  one two three four" is exactly 20 columns: not past the width, so no break there.
        "one two three four five six seven eight nine ten eleven twelve",
        ">-\n  one two three four five\n  six seven eight nine\n  ten eleven twelve\n",
    ),
]


def value(text: str, **kwds: object) -> str:
    """The part of ``k: <value>`` after the key, with '>' asked for."""
    out = dump({"k": text}, default_style=">", width=20, **kwds)
    return out.split(": ", 1)[1]


class TestFolded:
    @pytest.mark.parametrize(("text", "expected"), FOLDED)
    def test_exact(self, text, expected):
        assert value(text) == expected
        assert load(dump({"k": text}, default_style=">", width=20)) == {"k": text}

    @pytest.mark.parametrize(("text", "expected"), FOLDED)
    def test_same_as_pyyaml(self, text, expected):
        yaml = pytest.importorskip("yaml")
        out = yaml.safe_dump({"k": text}, default_style=">", width=20)
        # PyYAML ends a keep-chomped last scalar with "...", which py-yays does not write.
        assert out.split(": ", 1)[1].removesuffix("...\n") == expected

    def test_root(self):
        assert dump("a b\nc", default_style=">") == ">-\n  a b\n\n  c\n"

    def test_nested_indentation(self):
        out = dump({"a": [{"b": "x y\nz"}]}, default_style=">")
        assert load(out) == {"a": [{"b": "x y\nz"}]}
        assert "    x y\n\n    z" in out

    def test_width_counts_from_column_0(self):
        out = dump(
            {"a": [{"b": "one two three four five six seven eight"}]}, default_style=">", width=20
        )
        assert out.endswith(": >-\n    one two three four\n    five six seven eight\n"), out

    def test_root_sequence_item(self):
        assert dump(["x y\nz"], default_style=">") == "- >-\n  x y\n\n  z\n"

    def test_keys_are_not_folded(self):
        out = dump({"a b c d e f g h i j k l m n o p": "v"}, default_style=">", width=10)
        assert out.splitlines()[0].startswith("'a b c d e f g h i j k l m n o p':")

    def test_json_mode_ignores_it(self):
        assert dump({"k": "a b\nc"}, mode="json", default_style=">") == '{"k": "a b\\nc"}\n'

    def test_long_word_and_runs_of_spaces_stay(self):
        word = "w" * 40
        assert value(f"{word} x") == f">-\n  {word}\n  x\n"
        assert value("aaaaaaaaaaaaaaaaaaaaaa  bb cc") == ">-\n  aaaaaaaaaaaaaaaaaaaaaa  bb\n  cc\n"

    def test_default_width(self):
        yaml = pytest.importorskip("yaml")
        text = " ".join(["word"] * 40)
        ours = dump({"k": text}, default_style=">").split(": ", 1)[1]
        assert ours == yaml.safe_dump({"k": text}, default_style=">").split(": ", 1)[1]
        assert len(ours.splitlines()) > 2


class TestFallback:
    @pytest.mark.parametrize(
        "text",
        [
            " lead\nx",
            "x\n  y",
            "tab\there",
            "\nstart",
            "end \nx",
            "x \n",
            "",
            "a\rb",
            "a\x85b",
            "a ",
            " a",
        ],
    )
    def test_written_as_with_literal(self, text):
        # Strings whose folding needs more-indented or leading-break rules, tabs,
        # or escapes: as with '|' (DESIGN.md).
        assert dump({"k": text}, default_style=">") == dump({"k": text}, default_style="|")
        assert load(dump({"k": text}, default_style=">")) == {"k": text}


class TestReaders:
    def test_round_trip_random(self):
        ruamel = pytest.importorskip("ruamel.yaml")
        yaml = pytest.importorskip("yaml")
        rng = random.Random(20261122)
        words = ["a", "bb", "ccc", "dddd", "e e"]
        for _ in range(300):
            parts = [rng.choice(words) for _ in range(rng.randint(1, 30))]
            text = "".join(p + rng.choice([" ", " ", " ", "\n", "\n\n"]) for p in parts)
            text = text.rstrip(" ")
            out = dump({"k": text}, default_style=">", width=rng.randint(10, 40))
            assert load(out) == {"k": text}, out
            assert yaml.safe_load(out) == {"k": text}, out
            assert ruamel.YAML(typ="safe", pure=True).load(io.StringIO(out)) == {"k": text}, out

    def test_same_folding_as_pyyaml_random(self):
        yaml = pytest.importorskip("yaml")
        rng = random.Random(20261123)
        words = ["a", "bb", "ccc", "dddd", "e e"]
        for _ in range(300):
            parts = [rng.choice(words) for _ in range(rng.randint(1, 30))]
            text = "".join(p + rng.choice([" ", " ", " ", "\n", "\n\n"]) for p in parts)
            text = text.rstrip(" ")
            width = rng.randint(10, 40)
            ours = dump({"k": text}, default_style=">", width=width).split(": ", 1)[1]
            theirs = yaml.safe_dump({"k": text}, default_style=">", width=width).split(": ", 1)[1]
            assert ours == theirs.removesuffix("...\n"), (text, width)
