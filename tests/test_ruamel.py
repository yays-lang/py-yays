# SPDX-License-Identifier: LGPL-3.0-or-later
"""Cross-check with ruamel.yaml's pure-Python parser, a YAML 1.2 processor.

SPEC §2.1: every YAYS document is a YAML 1.2 document with the same structure
and scalar content. ruamel.yaml's ``compose`` gives the structure and scalar text
without applying a schema, so both are compared directly. Known ruamel.yaml
deviations from YAML 1.2 are avoided here and listed in ``KNOWN_DIFFERENCES``.
"""

from __future__ import annotations

import random

import pytest

from helpers import dump, load
from test_roundtrip import OPTIONS, TRICKY, expected, random_data

ruamel_yaml = pytest.importorskip("ruamel.yaml")
PARSER = ruamel_yaml.YAML(typ="safe", pure=True)
NULLS = {"", "null", "Null", "NULL", "~"}


def composed(text: str) -> object:
    """The data a YAYS loader would build from ruamel.yaml's node tree."""

    def build(node, is_key=False):
        kind = type(node).__name__
        if kind == "MappingNode":
            return {build(k, True): build(v) for k, v in node.value}
        if kind == "SequenceNode":
            return [build(v) for v in node.value]
        if node.style is None and not is_key and node.value in NULLS:
            return None
        return node.value

    return build(PARSER.compose(text))


CORPUS = [
    # SPEC §7.2, §7.3, §8, §9 examples and variations.
    "name: example        # c\n\"quoted key\": 'value'\nnested:\n  inner: value\n"
    "list:\n- a\n- b\nempty:\n",
    '- plain\n- "quoted"\n- key: value\n  other: value\n- - nested\n  - sequence\n-\n  key: value\n'
    "- [flow, sequence]\n- |\n  block scalar\n-\n",
    "[a, \"b\", 'c', [nested], {k: v}]",
    '- {a: 1, "b": "two", \'c\': [3]}\n- {"json":"style","n":-1}\n',
    'servers: [\n    "alpha",          # c\n    "beta"\n  ]\n',
    "plain: hello world\nurl: https://example.com/a#b\nnegative: -1\nversion: 1.2.3\n",
    "- 'it''s'\n- 'C:\\path'\n",
    "literal: |\n  line one\n  line two\nfolded: >-\n  folded into\n  one line\n",
    'e: "\\0\\a\\b\\t\\n\\v\\f\\r\\e\\ \\"\\/\\\\\\N\\_\\L\\P\\x41\\u00e9\\U0001F600"',
    "k: >\n  a\n  b\n\n  c\n    d\n  e\n",
    "a: |2-\n    x\n   y\nb: |+\n  z\n\n\nc: >\n\n  lead\n",
    "-   a: 1\n    b: 2\n- - - x\n    - y\n  - z\n",
    "---  # start\na: b\n...  # end\n# trailing\n",
    "  a: 1\n  b:\n    - c\n",
    "---\n|\n%!PS-Adobe-2.0\n...\n",
    "200: a\ntrue: b\nnull: c\n~: d\n1.5: e\n0o17: f\n'': g\n",
    "{a: 1,}\n",
    "[a:b, 'c', http://x/y, -x, :x, a?b]",
    "a: x\U00002028y\nb: \U0001f600\nc: café\n",
    "a: b#c\nd: '#tag'\ne: 'x #y'\n",
    "k: |\n  # x\n  'y\n  - z: [\n",
]

# ruamel.yaml 0.19 deviations from YAML 1.2, seen with documents py-yays accepts:
KNOWN_DIFFERENCES = {
    "a: x\x85y": "U+0085 is treated as a line break (YAML 1.1), not content",
    "a:\tb": "tabs as separation after ':' or '-' are rejected",
    "k: a\tb": "tabs inside plain scalars are rejected",
    "[?x]": "'?' followed by a non-space starts an explicit key in flow context",
    '"\\ud83d\\ude00"': "surrogate pairs are not combined (two surrogate code points)",
    "|1\nx\n": "a root indentation indicator is counted from 0, not -1 (rejected)",
}


@pytest.mark.parametrize("text", CORPUS)
def test_ruamel_reads_valid_documents_the_same(text):
    assert composed(text) == load(text)


@pytest.mark.parametrize("text", list(KNOWN_DIFFERENCES), ids=list(KNOWN_DIFFERENCES.values()))
def test_known_differences_still_differ(text):
    """If ruamel.yaml changes, these entries (and SPEC §2.4 notes) need revisiting."""
    try:
        theirs = composed(text)
    except ruamel_yaml.YAMLError:
        return
    assert theirs != load(text)


@pytest.mark.parametrize(
    "options", OPTIONS, ids=lambda o: ",".join(f"{k}={v}" for k, v in o.items()) or "default"
)
def test_ruamel_reads_dumper_output_the_same(options):
    rng = random.Random(7)
    samples = [random_data(rng) for _ in range(200)]
    samples += TRICKY + [{t: t} for t in TRICKY] + [[{"k": t}] for t in TRICKY]
    for data in samples:
        out = dump(data, **options)
        assert composed(out) == expected(data), out
