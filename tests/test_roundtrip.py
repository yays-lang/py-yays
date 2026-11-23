# SPDX-License-Identifier: LGPL-3.0-or-later
"""SPEC §12.4 rule 2: loading dumped output gives the input with casts applied.

Random data is generated from tricky strings and every accepted type, then
dumped in both modes with several options. The output is also checked with
``json.loads`` (json mode) and PyYAML's BaseLoader (yays mode).
"""

from __future__ import annotations

import json
import random

import pytest

from helpers import dump, load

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
            text = expected(key)
            if text in seen:
                continue
            seen.add(text)
            result[key] = random_data(rng, depth + 1)
        return result
    if kind == 1:
        items = [random_data(rng, depth + 1) for _ in range(rng.randint(0, 5))]
        return tuple(items) if rng.random() < 0.2 else items
    return random_scalar(rng)


def expected(value: object) -> object:
    """The data a YAYS loader returns for dumped ``value`` (SPEC §12.2)."""
    if value is None or isinstance(value, str):
        return value
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, dict):
        return {expected(k): expected(v) for k, v in value.items()}
    return [expected(item) for item in value]


OPTIONS = [
    {},
    {"allow_unicode": True},
    {"quote_typed_strings": True},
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
        out = dump(data, **options)
        assert load(out) == expected(data), out
        if options.get("mode") == "json":
            assert json.loads(out) == expected(data)


def test_tricky_strings_everywhere():
    for text in TRICKY:
        for data in (text, [text], {"k": text}, {text: "v"}, {"k": [{text: text}]}):
            for options in OPTIONS:
                out = dump(data, **options)
                assert load(out) == data, (data, options, out)


def _base_loader_view(value: object) -> object:
    if value is None:
        return "null"
    if isinstance(value, dict):
        return {_base_loader_view(k): _base_loader_view(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_base_loader_view(v) for v in value]
    return value


@pytest.mark.parametrize("options", [{}, {"allow_unicode": True}, {"default_flow_style": True}])
def test_pyyaml_reads_the_same_structure(options):
    """SPEC §12.4 rule 10: YAML 1.1 processors read the output the same way."""
    yaml = pytest.importorskip("yaml")
    rng = random.Random(42)
    for _ in range(300):
        data = random_data(rng)
        out = dump(data, **options)
        assert yaml.load(out, Loader=yaml.BaseLoader) == _base_loader_view(expected(data)), out
