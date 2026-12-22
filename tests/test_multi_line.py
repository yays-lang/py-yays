# SPDX-License-Identifier: LGPL-3.0-or-later
"""Plain and quoted scalars on several lines (SPEC §9.6; API.md, "Round-trip mode")."""

from __future__ import annotations

import io
import random

import pytest

import yays
from helpers import dump, load, rejects, reports
from test_compose import compose, same_tree

yaml = pytest.importorskip("yaml")
ruamel_yaml = pytest.importorskip("ruamel.yaml")

#: Documents with the text they load, for each rule of SPEC §9.6. PyYAML reads
#: them the same way.
READ = [
    # Rule 1: folding.
    ("k: one\n  two\n", "one two"),
    ("k: one   \n     two\n", "one two"),
    ("k: one\n\n  two\n", "one\ntwo"),
    ("k: one\n\n   \n  two\n", "one\n\ntwo"),
    ("k: 'one  \n   two'\n", "one two"),
    ("k: 'one\n\n  two'\n", "one\ntwo"),
    ("k: 'it''s \n  it''s'\n", "it's it's"),
    ("k: 'a  b\n  c  d'\n", "a  b c  d"),
    ('k: "one\n\n\n  two"\n', "one\n\ntwo"),
    ('k: " \n  b\n  "\n', " b "),
    ("k: '\n\n  '\n", "\n"),
    ('k: "a\\t \n  b"\n', "a\t b"),
    ("k: 'one\u00a0\n  \u00a0two'\n", "one\u00a0 \u00a0two"),  # not white space to YAML
    ("k: 'one\t\n  two'\n", "one two"),
    # Rule 2: indentation.
    ("k: one\n two\n", "one two"),
    ("k:\n    one\n  two\n", "one two"),
    # Rule 3: where a plain scalar ends.
    ("k: one\n  - two\n", "one - two"),
    ("k: one\n  ? two\n  &three\n  [four], {five}\n", "one ? two &three [four], {five}"),
    ("k: one\n  'two'\n  | three\n  !four %five @six\n", "one 'two' | three !four %five @six"),
    ("k: one\n  two#x\n", "one two#x"),
    ("k: one\n  :two\n", "one :two"),
    ("k: one\n\n\n", "one"),
    # Rule 4: comments.
    ("k: one\n  two # c\n", "one two"),
    ("k: one\n  # c\n", "one"),
    ("k: 'one # x\n  # y'\n", "one # x # y"),
    ('k: "one\n  # y" # c\n', "one # y"),
    # Rule 5: escaped line breaks.
    ('k: "one\\\n   two"\n', "onetwo"),
    ('k: "one \\\n   two"\n', "one two"),
    ('k: "one\\\n   \\  two"\n', "one  two"),
    ('k: "one\\ \n  two"\n', "one  two"),
    ('k: "one\\\n  \\\ttwo"\n', "one\ttwo"),
    ('k: "one\\\n\n\n  two"\n', "one\n\ntwo"),
    ('k: "one\\\n  "\n', "one"),
    # Rule 7: the result is a string.
    ("k: null\n  x\n", "null x"),
    ("k: 1\n  2\n", "1 2"),
]


@pytest.mark.parametrize(("text", "value"), READ)
def test_values(text: str, value: str) -> None:
    with reports() as (warned, logged):
        assert yays.safe_load(text) == {"k": value}
    assert not warned and not logged  # rule 7: always a string, so nothing to report
    assert load(text.replace("\n", "\r\n")) == {"k": value}
    assert yaml.safe_load(text) == {"k": value}


@pytest.mark.parametrize(
    ("text", "data"),
    [
        ("one\ntwo\n", "one two"),
        ("'one\n---x\n ---\n ...'\n", "one ---x --- ..."),  # none is a marker (§6.2 rule 4)
        ("'one\n\ntwo'\n", "one\ntwo"),
        ("---\n  one\ntwo\n...\n", "one two"),
        ("- one\n  two\n- 'three\n  four'\n", ["one two", "three four"]),
        ("- a: x\n   y\n  b: z\n", [{"a": "x y", "b": "z"}]),
        ("- one\n - two\n- three\n", ["one - two", "three"]),
        ("k:\n- one\n  two\n- three\nj: x\n", {"k": ["one two", "three"], "j": "x"}),
        ("k:\n- one\n two\n", {"k": ["one two"]}),
        ("[one\n two, three]\n", ["one two", "three"]),
        ("[one\n\n two]\n", ["one\ntwo"]),
        ("{a: one\n two, 'b': 'x\n  y'}\n", {"a": "one two", "b": "x y"}),
        ("[one\n, two\n]\n", ["one", "two"]),
        ("[one # c\n, two]\n", ["one", "two"]),
        ("k: [one\n  two]\n", {"k": ["one two"]}),
        ("a: x\n\n\nb: y\n", {"a": "x", "b": "y"}),
    ],
)
def test_places(text: str, data: object) -> None:
    """At the root, in sequences and in flow collections (SPEC §9.6 rules 2 and 3)."""
    assert load(text) == data
    assert yaml.safe_load(text) == data


def test_tabs_after_the_indentation_are_dropped() -> None:
    """SPEC §9.6 rule 2; PyYAML rejects the plain one (SPEC §2.3)."""
    assert load("k: one\n  \ttwo") == {"k": "one two"}
    assert load("'one\n\ttwo'") == "one two"
    assert load("k: 'one\n \t \n \ttwo'") == {"k": "one\ntwo"}
    assert load("k: one\n \t\n  two") == {"k": "one\ntwo"}


@pytest.mark.parametrize(
    ("text", "match", "line", "column"),
    [
        ("k: 'one\ntwo'", r"must be indented more .*\(SPEC §9\.6 rule 2\)", 1, 0),
        ("- a: 'one\n  two'", r"must be indented more .*\(SPEC §9\.6 rule 2\)", 1, 2),
        ('k: "one\n"', r"must be indented more .*\(SPEC §9\.6 rule 2\)", 1, 0),
        ("k: 'one\n\ttwo'", r"tabs are not permitted in indentation \(SPEC §9\.6 rule 2\)", 1, 0),
        ("k: 'one\n\t\n  two'", r"tabs are not permitted in indentation", 1, 0),
        ("k: one\n\t\n  two", r"tabs are not permitted in indentation", 1, 0),
        ("a:\n  k: one\n  two", r"expected a mapping entry", 2, 2),
        ("k: one\n  : two", r"unexpected indentation", 1, 2),
        ("k: [one\ntwo]", r"must be indented more .*\(SPEC §8\.3 rule 2\)", 1, 0),
        ("k: ['one\ntwo']", r"must be indented more .*\(SPEC §9\.6 rule 2\)", 1, 0),
        ("k: one # c\n  two", r"cannot continue after a comment \(SPEC §9\.6 rule 4\)", 1, 2),
        ("k: one\n  # c\n  two", r"cannot continue after a comment \(SPEC §9\.6 rule 4\)", 2, 2),
        ("one # c\ntwo", r"cannot continue after a comment \(SPEC §9\.6 rule 4\)", 1, 0),
        ("[one # c\n two]", r"cannot continue after a comment \(SPEC §9\.6 rule 4\)", 1, 1),
        ("k: one\n  two: x", r"':' followed by whitespace .*\(SPEC §9\.1 rule 3\)", 1, 5),
        ("k: one\n  two:", r"':' followed by whitespace .*\(SPEC §9\.1 rule 3\)", 1, 5),
        ("one\ntwo: x", r"':' followed by whitespace .*\(SPEC §9\.1 rule 3\)", 1, 3),
        ("'a\n b': c", r"a mapping key must be on a single line \(SPEC §9\.5 rule 1\)", 0, 0),
        ("k: x\n'a\n b': c", r"a mapping key must be on a single line \(SPEC §9\.5 rule 1\)", 1, 0),
        ("{'a\n b': c}", r"a mapping key must be on a single line \(SPEC §9\.5 rule 1\)", 0, 1),
        ("{a\n b: c}", r"a mapping key must be on a single line \(SPEC §9\.5 rule 1\)", 0, 1),
        ("{a\n b}", r"a mapping key must be on a single line \(SPEC §9\.5 rule 1\)", 0, 1),
        ('k: "one\n  \\q"', r"unknown escape sequence", 1, 2),
        ('"\\ud83d\\\n\\ude00"', r"lone surrogates are not permitted", 0, 1),
        # A missing ',' or ':' is not blamed on a comment, a tab or a line break.
        ('[a # c\n "b"]', r"expected ',' or '\]', found '\"'", 1, 1),
        ("{a: b # c\n [d]}", r"expected ',' or '}', found '\['", 1, 1),
        ("k: [a\n  \t\n  [b]]", r"expected ',' or '\]', found '\['", 2, 2),
        ('{"a"\n b: c}', r"expected ':' after the flow mapping key", 1, 1),
        ("{a # c\n b: d}", r"expected ':' after the flow mapping key", 1, 1),
        ("k: one\n  \t\n  # c\n  two", r"cannot continue after a comment", 3, 2),
        ("k: one\n  \t\n\t\n  two", r"tabs are not permitted in indentation", 2, 0),
        ("k: 'one\n  two", r"unterminated single-quoted scalar.*\(SPEC §9\.2\)", 0, 3),
        ('k: "one\n  two\n', r"unterminated double-quoted scalar.*\(SPEC §9\.3\)", 0, 3),
        ('k: "one\\', r"unterminated double-quoted scalar.*\(SPEC §9\.3\)", 0, 3),
        ("'one\n--- two'", r"multiple documents are not permitted", 1, 0),
        ("'one\n... two'", r"only a comment may follow '\.\.\.'", 1, 4),
    ],
)
def test_errors(text: str, match: str, line: int, column: int) -> None:
    mark = rejects(text, match).problem_mark
    assert (mark.line, mark.column) == (line, column)


def test_a_missing_quote_is_named() -> None:
    """The error is on the next line, so it also says where the scalar starts."""
    error = rejects("a: 'one\nb: two", r"is a closing quote missing\?", yays.error.ScannerError)
    assert (error.context_mark.line, error.context_mark.column) == (0, 3)
    assert (error.problem_mark.line, error.problem_mark.column) == (1, 0)


def test_surrogate_pairs_are_reported_once() -> None:
    with pytest.warns(yays.SurrogatePairWarning) as caught:
        assert yays.safe_load('- "a\n  \\ud83d\\ude00"') == ["a \U0001f600"]
    assert len(caught) == 1


@pytest.mark.parametrize(
    "text", [text for text, _ in READ] + ["one\n two\n", "- [one\n  two, 'x\n\n  y']\n- z\n"]
)
def test_nodes(text: str) -> None:
    """compose gives PyYAML's marks for them (API.md, "Nodes")."""
    same_tree(compose(text), yaml.compose(text))


def test_what_other_libraries_write_loads() -> None:
    """Both wrap long strings; PyYAML writes line breaks as blank lines."""
    rng = random.Random(96)
    words = [
        "word",
        "it's",
        "a:b",
        "#x",
        "-",
        "naïve",
        "x" * 30,
        " ",
        "\n",
        "\n\n",
        '"',
        "\\",
        "\t",
    ]
    for _ in range(400):
        text = " ".join(rng.choice(words) for _ in range(rng.randrange(1, 60)))
        data = {"k": text, "l": [text, {"m": text}]}
        style = rng.choice([None, "'", '"'])
        flow = rng.choice([True, False])
        written = yaml.safe_dump(
            data, default_style=style, default_flow_style=flow, width=rng.choice([20, 80])
        )
        assert load(written) == data, written
        out = io.StringIO()
        ruamel = ruamel_yaml.YAML()
        ruamel.default_style, ruamel.width = style, rng.choice([20, 80])
        ruamel.dump(data, out)
        assert load(out.getvalue()) == data, out.getvalue()


def test_dumps_write_one_line_or_a_block_scalar() -> None:
    """SPEC §12.5 rule 6."""
    long = "word " * 40 + "end"
    assert dump({"k": long}) == f"k: {long}\n"
    assert dump({"k": "one\ntwo"}) == "k: |-\n  one\n  two\n"


# -- round-trip mode ------------------------------------------------------------------


def edit(text: str, change=None, **settings: object) -> str:
    y = yays.YAML()
    for name, value in settings.items():
        setattr(y, name, value)
    data = y.load(text)
    if change:
        change(data)
    out = io.StringIO()
    y.dump(data, out)
    return out.getvalue()


DOCUMENT = """\
# head
a: one   # not a comment of b
b: "x # y

  # z"   # end
c: one
     two

d:
  - 'p
    q'  # q
  - [r

     s, t]
e: last
"""


@pytest.mark.parametrize("text", [text for text, _ in READ] + [DOCUMENT, "one\n  two # c\n"])
def test_unchanged_is_identical(text: str) -> None:
    for unchanged in (text, text.replace("\n", "\r\n")):
        assert edit(unchanged) == unchanged


def test_another_entry_changed() -> None:
    """Only the changed entry's lines differ (API.md, "Line for line")."""
    assert edit(DOCUMENT, lambda d: d.update(a="1st")) == DOCUMENT.replace("a: one", "a: 1st")
    assert edit(DOCUMENT, lambda d: d.update(e="new")) == DOCUMENT.replace("last", "new")
    assert edit(DOCUMENT, lambda d: d["d"].__setitem__(1, "new")) == DOCUMENT.replace(
        "[r\n\n     s, t]", "new"
    )


def test_changed_value_keeps_its_comment() -> None:
    assert edit(DOCUMENT, lambda d: d.update(b="new")) == DOCUMENT.replace(
        '"x # y\n\n  # z"   # end', "new  # end"
    )


@pytest.mark.parametrize(
    "value", ['"x # y\n  z"', "'x\n  # y\n  z'", "'x\n  # y'", "[x, 'y # z\n  # w\n  v']"]
)
def test_a_hash_inside_quotes_is_no_comment(value: str) -> None:
    text = f"a: one\nb: {value}\nc: two\n"
    assert edit(text, lambda d: d.update(b="new")) == "a: one\nb: new\nc: two\n"
    assert edit(text, lambda d: d.update(c="new")) == text.replace("two", "new")


def test_a_changed_item_beside_it() -> None:
    text = "- a: x\n   y\n  b: z\n- [p\n  q, r]\n"
    assert edit(text, lambda d: d[0].update(b="new")) == text.replace("z", "new")
    assert edit(text, lambda d: d[0].update(a="new")) == text.replace("x\n   y", "new")
    assert edit(text, lambda d: d[1].__setitem__(1, "new")) == text.replace(
        "[p\n  q, r]", "[p q, new]"
    )


def test_settings_that_rewrite_it() -> None:
    text = "k:\n  a: 'one\n    two'\n  b: [x\n    y, z]\n"
    assert edit(text, indent=4, preserve_quotes=True) == ("k:\n    a: 'one two'\n    b: [x y, z]\n")
    assert edit(text, width=200) == text


def test_deleting_it() -> None:
    data = yays.YAML().load(DOCUMENT)
    del data["b"]
    out = io.StringIO()
    yays.YAML().dump(data, out)
    assert out.getvalue() == DOCUMENT.replace('b: "x # y\n\n  # z"   # end\n', "")


def test_a_setting_that_reindents_writes_it_on_one_line() -> None:
    text = "k:\n  a: one\n    two\n  b: 'x\n\n    y'\n"
    assert edit(text, indent=4) == "k:\n    a: one two\n    b: |-\n        x\n        y\n"


@pytest.mark.parametrize("line", ["", "  # c"])
def test_lines_inside_a_flow_collection_stay_in_it(line: str) -> None:
    """A blank line inside a flow collection is not one before the next entry."""
    text = f"a: [p,\n{line}\n  q]\nb: x\n"
    assert edit(text, lambda d: d.update(b="y")) == text.replace("x", "y")
