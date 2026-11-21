# SPDX-License-Identifier: LGPL-3.0-or-later
"""SPEC §10: one invalid document for each YAML feature YAYS excludes.

Each error must name the rule broken (SPEC §11.4 rule 2) and return no data
(rule 3). The rows follow the table in SPEC §10.
"""

from __future__ import annotations

import pytest

from helpers import rejects

ROWS = [
    # (table row, document, expected message)
    ("encodings other than UTF-8", "a: b".encode("utf-16"), r"UTF-8 \(SPEC §4\.1\)"),
    ("BOM not at the start", "a: b\n\ufeff", r"byte order mark"),
    ("BOM inside a quoted scalar", "a: '\ufeff'", r"byte order mark"),
    ("raw character outside c-printable in quotes", 'a: "\x80"', r"SPEC §4\.2"),
    ("lone CR line break", "a: b\rc: d", r"SPEC §4\.3"),
    ("tab in indentation", "a:\n\tb: c", r"SPEC §4\.4"),
    ("%YAML directive", "%YAML 1.2\n---\na: b", r"SPEC §6\.3"),
    ("%TAG directive", "%TAG !e! tag:e.com,2000:\n---\na: b", r"SPEC §6\.3"),
    ("multiple documents", "a: b\n---\nc: d", r"SPEC §6\.1"),
    ("repeated ---", "---\n---\na", r"SPEC §6\.1"),
    ("repeated ...", "a\n...\n...", r"SPEC §6\.2 rule 3"),
    ("empty document", "# nothing\n", r"SPEC §6\.5"),
    ("content on the --- line", "--- text", r"SPEC §6\.2 rule 1"),
    ("node tag", "a: !foo b", r"tags are not permitted \(SPEC §3\.1\)"),
    ("secondary tag", "a: !!str 1", r"tags are not permitted"),
    ("verbatim tag", "!<tag:yaml.org,2002:str> a", r"tags are not permitted"),
    ("tag on a key", "!!str a: b", r"tags are not permitted"),
    ("anchor", "a: &x b", r"anchors are not permitted \(SPEC §3\.1\)"),
    ("anchor on a collection", "a: &x\n  b: c", r"anchors are not permitted"),
    ("alias", "a: b\nc: *x", r"aliases are not permitted \(SPEC §3\.1\)"),
    ("alias as a key", "*x : b", r"aliases are not permitted"),
    ("merge key with alias", "<<: *base", r"aliases are not permitted"),
    ("explicit key", "? a\n: b", r"explicit keys"),
    ("explicit key in flow", "{? a: b}", r"explicit keys"),
    ("collection key", "[a]: b", r"cannot be a mapping key \(SPEC §3\.2 rule 1\)"),
    ("empty key", "a: 1\n: b", r"empty keys"),
    ("empty key in flow", "{: b}", r"empty keys"),
    ("flow key over 1024 characters", "{" + "k" * 1025 + ": v}", r"SPEC §9\.5 rule 2"),
    ("line break between flow key and ':'", "{a\n: b}", r"SPEC §8\.2 rule 3"),
    ("duplicate keys", "a: 1\na: 2", r"duplicate key .* \(SPEC §3\.2\)"),
    ("multi-line plain scalar", "a: b\n  c", r"SPEC §9\.1 rule 1"),
    ("multi-line single-quoted scalar", "a: 'b\n  c'", r"SPEC §9\.2 rule 1"),
    ("multi-line double-quoted scalar", 'a: "b\n  c"', r"SPEC §9\.3 rule 1"),
    ("lone surrogate escape", r'a: "\ud800"', r"SPEC §9\.3 rule 4"),
    ("block scalar on the next line", "a:\n  |\n  b", r"SPEC §9\.4 rule 3"),
    ("block scalar after - on the next line", "-\n  >\n  b", r"SPEC §9\.4 rule 3"),
    ("flow single-pair entry", "[a: b]", r"SPEC §8\.1 rule 3"),
    ("flow entry without a value", "{a}", r"SPEC §8\.2 rule 5"),
    ("flow entry with an empty value", "{a: }", r"SPEC §8\.2 rule 5"),
    ("repeated , in flow", "[a,,b]", r"SPEC §8\.1 rule 2"),
    ("lone , in flow", "{,}", r"SPEC §8\.2 rules 2, 5"),
    ("block collection inside flow", "[- a]", r"SPEC §8\.3 rule 3"),
    ("block scalar inside flow", "[|\n  a]", r"SPEC §8\.3 rule 3"),
]


@pytest.mark.parametrize(
    ("document", "match"), [row[1:] for row in ROWS], ids=[row[0] for row in ROWS]
)
def test_excluded_feature_is_rejected(document, match):
    error = rejects(document, match)
    # SPEC §11.4 rule 2: the position is given.
    assert " line " in str(error)
