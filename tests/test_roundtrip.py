# SPDX-License-Identifier: LGPL-3.0-or-later
"""SPEC §12.4 rule 2: loading dumped output gives the input with casts applied.

Random data is generated from tricky strings and every accepted type, then
dumped in both modes with several options. The output is also checked with
``json.loads`` (json mode) and PyYAML's BaseLoader (yays mode).
"""

from __future__ import annotations

import json
import math
import random

import pytest

from helpers import dump, load, typed

TRICKY = [
    "",
    " ",
    "  ",
    "x",
    "hello world",
    "null",
    "Null",
    "NULL",
    "~",
    "true",
    "False",
    "8080",
    "-1",
    "0x1F",
    "0777",
    "1.5",
    ".inf",
    "-.Inf",
    ".nan",
    "nan",
    "yes",
    "1_000",
    "-",
    "- x",
    "-x",
    "?",
    "? x",
    "?x",
    ":",
    ":x",
    "a:",
    "a::",
    "a:b",
    "a: b",
    "a #b",
    "a#b",
    "#",
    "#x",
    "[",
    "]",
    "{",
    "}",
    ",",
    "a,b",
    "[a]",
    "{a: b}",
    "'",
    '"',
    "it's",
    '"quoted"',
    "\\",
    "\\n",
    "|",
    ">",
    "&a",
    "*a",
    "!tag",
    "%x",
    "@x",
    "`x",
    "---",
    "...",
    "--- x",
    "...x",
    "---x",
    "multi\nline",
    "\nlead",
    "trail\n",
    "trail\n\n",
    "\n",
    "\n\n",
    "  lead",
    "trail  ",
    "\t",
    "tab\tin",
    "\ttab",
    "a\r\nb",
    "\r",
    "cr\rx",
    "\x00",
    "\x01",
    "\x7f",
    "\x85",
    "\U00002028",
    "\U00002029",
    "\U0000feff",
    "\xa0",
    "é",
    "e\U00000301",
    "日本語",
    "\U0001f600",
    "\U0000fffd",
    "line\n  indented\n",
    " \nx",
    "x\n ",
    "  \n  ",
    "x\n\n\ny\n",
    "# not a comment\n",
    "key: value\n- item\n",
    "a" * 200,
    "k" * 1000,
]


def random_string(rng: random.Random) -> str:
    if rng.random() < 0.7:
        return rng.choice(TRICKY)
    return "".join(rng.choice(TRICKY) for _ in range(rng.randint(2, 4)))


def random_scalar(rng: random.Random) -> object:
    kind = rng.randrange(7)
    if kind == 0:
        return None
    if kind == 1:
        return rng.choice([True, False])
    if kind == 2:
        return rng.choice([0, -1, 7, 10**20, -(10**30)])
    if kind == 3:
        return rng.choice(
            [0.0, -0.0, 0.1, 1e100, -2.5e-8, float("inf"), float("-inf"), float("nan")]
        )
    return random_string(rng)


def random_key(rng: random.Random) -> object:
    kind = rng.randrange(8)
    if kind == 0:
        return rng.randint(-5, 5)
    if kind == 1:
        return rng.choice([0.5, -1.25, 1e300])
    if kind == 2:
        return rng.choice([True, False])
    return random_string(rng)


def random_data(rng: random.Random, depth: int = 0) -> object:
    kind = rng.randrange(4) if depth < 4 else 3
    if kind == 0:
        result = {}
        seen = set()
        for _ in range(rng.randint(0, 5)):
            key = random_key(rng)
            text = key_text(key)  # distinct as JSON keys too
            if text in seen:
                continue
            seen.add(text)
            result[key] = random_data(rng, depth + 1)
        return result
    if kind == 1:
        items = [random_data(rng, depth + 1) for _ in range(rng.randint(0, 5))]
        return tuple(items) if rng.random() < 0.2 else items
    return random_scalar(rng)


def key_text(key: object) -> object:
    """A key as json mode writes it (SPEC §12.6 rule 8)."""
    if isinstance(key, bool):
        return "true" if key else "false"
    if isinstance(key, float):
        text = repr(key)
        return text if "." in text else text.replace("e", ".0e")
    return key if isinstance(key, str) else str(key)


def expected(value: object, json: bool = False) -> object:
    """The data a YAYS loader returns for dumped ``value``: the same, with tuples as
    lists, and in json mode string keys and no infinities (SPEC §12.4 rule 2)."""
    if isinstance(value, dict):
        return {key_text(k) if json else k: expected(v, json) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [expected(item, json) for item in value]
    return finite(value) if json else value


def finite(value: object) -> object:
    """``value`` with 0.5 for each infinity and NaN, which json mode refuses."""
    if isinstance(value, dict):
        return {k: finite(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return type(value)(finite(item) for item in value)
    return value if not isinstance(value, float) or math.isfinite(value) else 0.5


OPTIONS = [
    {},
    {"allow_unicode": True},
    {"default_flow_style": True},
    {"default_flow_style": True, "width": 12},  # flow collections wrapped (DESIGN.md)
    {"default_flow_style": None, "width": 20},
    {"default_flow_style": None, "indent": 4},
    {"default_style": '"'},
    {"default_style": "'"},
    {"default_style": "|", "allow_unicode": True},
    {"explicit_start": True, "explicit_end": True, "sort_keys": True},
    {"mode": "json"},
    {"mode": "json", "indent": 2, "allow_unicode": True},
]


@pytest.mark.parametrize(
    "options", OPTIONS, ids=lambda o: ",".join(f"{k}={v}" for k, v in o.items()) or "default"
)
def test_round_trip(options):
    rng = random.Random(20261120)
    for _ in range(300):
        data = random_data(rng)
        in_json = options.get("mode") == "json"
        out = dump(finite(data) if in_json else data, **options)
        want = expected(data, in_json)
        in_order = not options.get("sort_keys")
        assert typed(load(out), in_order) == typed(want, in_order), out
        if in_json:
            assert typed(json.loads(out)) == typed(want)


def test_tricky_strings_everywhere():
    for text in TRICKY:
        for data in (text, [text], {"k": text}, {text: "v"}, {"k": [{text: text}]}):
            for options in OPTIONS:
                out = dump(data, **options)
                assert load(out) == data, (data, options, out)


@pytest.mark.parametrize("options", [{}, {"allow_unicode": True}, {"default_flow_style": True}])
def test_pyyaml_reads_the_same_data(options):
    """SPEC §12.4 rule 10: YAML 1.1 processors read the output as the same data."""
    yaml = pytest.importorskip("yaml")
    rng = random.Random(42)
    for _ in range(300):
        data = random_data(rng)
        out = dump(data, **options)
        assert typed(yaml.safe_load(out)) == typed(expected(data)), out
