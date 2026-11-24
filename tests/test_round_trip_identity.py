# SPDX-License-Identifier: LGPL-3.0-or-later
"""Round-trip mode writes back what the program did not change, line for line
(API.md, "Round-trip mode", "Line for line" and "Settings that win"; SPEC §12.4
rules 3 and 8)."""

from __future__ import annotations

import io
import logging
import pathlib
import random
import re
import warnings

import pytest

import yays
from helpers import dump, load
from test_compose import MARKS
from test_round_trip_mode import UNCHANGED
from test_roundtrip import OPTIONS, random_data
from test_ruamel import CORPUS

pytestmark = pytest.mark.filterwarnings("ignore::yays.CastWarning")

ROOT = pathlib.Path(__file__).parent.parent
#: The spec, beside the main checkout or beside a worktree under ``work/``.
SPEC = next(
    (
        path
        for path in (
            ROOT.parent / "yays-spec" / "SPEC.md",
            ROOT.parent.parent / "yays-spec" / "SPEC.md",
        )
        if path.is_file()
    ),
    None,
)


def _spec_examples() -> list[str]:
    """The ```yaml blocks of the spec that are YAYS documents, when the spec is
    beside this repository (the corpus floor does not count them)."""
    if SPEC is None:
        return []
    found = []
    for block in re.findall(r"```yaml\n(.*?)```", SPEC.read_text(encoding="utf-8"), re.S):
        try:
            load(block)
        except yays.YAMLError:
            continue
        found.append(block)
    return found


def _random_documents() -> list[str]:
    rng = random.Random(20261123)
    docs = []
    for index in range(80):
        options = OPTIONS[index % len(OPTIONS)]
        if options.get("mode") == "json":
            continue
        try:
            docs.append(dump(random_data(rng), **options))
        except yays.RepresenterError:
            continue
    return docs


def _top_keys(text: str) -> int:
    """The number of keys of a document whose root is a block mapping (0 otherwise)."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", yays.CastWarning)
        data = yays.YAML().load(text)
    return len(data) if isinstance(data, dict) and not data.fa.flow_style() else 0


WORKFLOWS = [p.read_text(encoding="utf-8") for p in sorted((ROOT / ".github").rglob("*.yml"))]
OWN = list(dict.fromkeys(CORPUS + MARKS + UNCHANGED + WORKFLOWS))
BASE = list(dict.fromkeys(OWN + _spec_examples()))
RANDOM = _random_documents()
DOCUMENTS = BASE + RANDOM


def variants(text: str) -> list[str]:
    """The document as written, with CR LF line breaks, with a byte order mark,
    and without its final line break."""
    text = text.replace("\r\n", "\n")
    crlf = text.replace("\n", "\r\n")
    out = [text, crlf, "\ufeff" + text, "\ufeff" + crlf]
    if text.endswith("\n"):
        out.append(text[:-1])
    return out


ALL = [v for doc in DOCUMENTS for v in variants(doc)]


def roundtrip(text: str | bytes, **settings: object) -> str:
    y = yays.YAML()
    for name, value in settings.items():
        setattr(y, name, value)
    out = io.StringIO()
    y.dump(y.load(text), out)
    return out.getvalue()


def test_corpus_size():
    # At least 100 documents before their variants, without the spec's examples,
    # which are there only when the spec is beside this repository.
    assert len(OWN) + len(RANDOM) >= 100


@pytest.mark.parametrize("text", ALL)
def test_unedited_document_comes_back_line_for_line(text):
    # API.md, "Line for line": every YAYS document, its line breaks and a leading
    # byte order mark included (SPEC §12.4 rule 3).
    assert roundtrip(text) == text


def test_bytes_and_files_come_back_too(tmp_path):
    # API.md, "Line for line": through bytes and files as through text.
    text = "\ufeffa: 1   # c\r\nb: [x,\r\n  y]\r\n"
    path = tmp_path / "doc.yays"
    path.write_bytes(text.encode("utf-8"))
    y = yays.YAML()
    data = y.load(path)
    y.dump(data, path)
    assert path.read_bytes() == text.encode("utf-8")


class TestEdits:
    """API.md, "Line for line": changed entries by the settings, the rest as read."""

    @pytest.mark.parametrize("text", [t for t in BASE if _top_keys(t) >= 2])
    def test_unchanged_entries_keep_their_lines(self, text):
        # API.md, "Line for line": an unchanged entry's lines, in order, as read.
        rng = random.Random(len(text))
        y = yays.YAML()
        data = y.load(text)
        keys = list(data)
        changed = rng.choice(keys)
        data[changed] = "changed value"
        out = text_of(y, data)
        assert load(out) == {**load(text), changed: "changed value"}
        for key in keys:
            if key == changed:
                continue
            lines = entry_lines(text, key)
            assert lines, (key, text)
            written = out.splitlines()
            assert any(written[i : i + len(lines)] == lines for i in range(len(written))), (
                key,
                lines,
                out,
            )

    def test_nested_change_keeps_siblings_and_indentation(self):
        # API.md, "Line for line": a block collection whose entries changed.
        text = (
            "# config\n"
            "server:\n"
            "    host:   example   # where\n"
            "    ports: [ 80 ,443 ]\n"
            "    tls:\n"
            "        cert: 'a.pem'\n"
            '        key: "b.pem"\n'
            "other: x\n"
        )
        y = yays.YAML()
        data = y.load(text)
        data["server"]["tls"]["key"] = "c.pem"
        data["server"]["tls"]["new"] = "d"
        assert text_of(y, data) == (
            "# config\n"
            "server:\n"
            "    host:   example   # where\n"
            "    ports: [ 80 ,443 ]\n"
            "    tls:\n"
            "        cert: 'a.pem'\n"
            "        key: c.pem\n"
            "        new: d\n"
            "other: x\n"
        )

    def test_sequence_with_an_offset(self):
        # API.md, "Line for line": the `-` column and item column as read.
        text = "steps:\n  - name: a\n    run: x\n  - name: b\n"
        y = yays.YAML()
        data = y.load(text)
        data["steps"].append({"name": "c"})
        data["steps"][1]["name"] = "B"
        assert text_of(y, data) == ("steps:\n  - name: a\n    run: x\n  - name: B\n  - name: c\n")

    def test_compact_item_first_key(self):
        # API.md, "Line for line": in a compact item, the `- ` belongs to the item.
        y = yays.YAML()
        data = y.load("- a: 1   # one\n  b: 2\n- c: 3\n")
        data[0]["a"] = "9"
        assert text_of(y, data) == "- a: '9' # one\n  b: 2\n- c: 3\n"

    def test_deleted_entry_leaves_its_neighbours(self):
        # API.md, "Changes to the data": a deleted key takes its comments with it.
        y = yays.YAML()
        text = "# head\na: 1\n# about b\nb:   2\n\n# about c\nc: 'x'\n"
        data = y.load(text)
        del data["b"]
        assert text_of(y, data) == "# head\na: 1\n\n# about c\nc: 'x'\n"

    def test_sorted_items_keep_their_lines(self):
        # API.md, "Line for line": unchanged items keep their lines wherever they go.
        y = yays.YAML()
        data = y.load("- 'b'   # b\n- \"a\"   # a\n")
        data.sort()
        assert text_of(y, data) == "- \"a\"   # a\n- 'b'   # b\n"

    def test_changed_style_rewrites_the_collection(self):
        # API.md, "Line for line": `fa` changed a style in it.
        y = yays.YAML()
        data = y.load("a: [x,  y]\nb: 1\n")
        data["a"].fa.set_block_style()
        assert text_of(y, data) == "a:\n- x\n- y\nb: 1\n"

    def test_method_changed_comment_rewrites_the_entry(self):
        # API.md, "Line for line": setting a comment counts as a change.
        y = yays.YAML()
        data = y.load("a:   1   # old\nb: 2\n")
        data.yaml_add_eol_comment("new", "a")
        assert text_of(y, data) == "a: 1  # new\nb: 2\n"

    def test_type_change_counts_as_a_change(self):
        # API.md, "Line for line": a str where a LiteralScalarString was is a change;
        # the entry is written by the settings, keeping its comment's column.
        y = yays.YAML()
        data = y.load("a:   |2   # c\n  x\nb: 1\n")
        dict.__setitem__(data, "a", "x\n")  # a plain str where a LiteralScalarString was
        out = text_of(y, data)
        assert out == "a: |      # c\n  x\nb: 1\n" and load(out) == {"a": "x\n", "b": "1"}

    def test_reordering_counts_as_a_change(self):
        # API.md, "Line for line": same key order, or it changed.
        y = yays.YAML()
        data = y.load("a: 1   # a\nb: 2\n")
        data["a"] = data.pop("a")
        assert text_of(y, data) == "b: 2\na: '1'\n"

    def test_moved_value_is_written_by_the_settings(self):
        # API.md: kept only where it was read.
        y = yays.YAML()
        data = y.load("a:\n    x:\n        y: 1\nb: 2\n")
        data["b"] = data["a"]["x"]
        assert text_of(y, data) == "a:\n    x:\n        y: 1\nb:\n  y: '1'\n"
        assert text_of(y, data["a"]) == "x:\n  y: '1'\n"

    def test_dropped_item_comments_mean_the_settings(self):
        # API.md, "Line for line": its item comments were not dropped.
        y = yays.YAML()
        data = y.load("- 'a'   # a\n- b\n")
        data[:] = list(data)
        assert text_of(y, data) == "- a\n- b\n"

    def test_compact_first_entry_moved(self):
        # API.md, "Line for line": spaces in place of the `- `.
        y = yays.YAML()
        data = y.load("- a: 1   # one\n  b: 2\n")
        data[0].insert(0, "z", "0")
        assert text_of(y, data) == "- z: '0'\n  a: 1   # one\n  b: 2\n"
        data = y.load("- a: 1   # one\n  b: 2\n")
        del data[0]["a"]
        assert text_of(y, data) == "- b: 2\n"

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("a: 1", "a: 1\nb: x\n"),
            ("a: 1\r\n", "a: 1\r\nb: x\r\n"),
            ("\ufeffa: 1\r\n", "\ufeffa: 1\r\nb: x\r\n"),
        ],
    )
    def test_new_lines_take_the_first_line_break(self, text, expected):
        # API.md, "Line for line": the first line's break, or LF when it has none.
        y = yays.YAML()
        data = y.load(text)
        data["b"] = "x"
        assert text_of(y, data) == expected

    def test_new_item_takes_the_first_item_column(self):
        # API.md, "Line for line": of its first item for a new one.
        y = yays.YAML()
        data = y.load("-   x\n-   y\n")
        data.append("z")
        assert text_of(y, data) == "-   x\n-   y\n-   z\n"

    def test_only_the_last_document_loaded_is_written_back(self):
        # API.md, "Line for line": a value dumped on its own is written by the
        # settings, and a null root loaded before is no longer the root.
        y = yays.YAML()
        y.load("# only\n~\n")
        y.load("a: 1\n")
        assert text_of(y, None) == "null\n"
        root = y.load("old   # c\n")
        y.load("a: 1\n")
        assert text_of(y, root) == "old\n"

    def test_changed_scalar_root(self):
        # API.md, "Line for line": a scalar root too.
        y = yays.YAML()
        assert text_of(y, "new") == "new\n"
        assert roundtrip("# c\nold   # c\n") == "# c\nold   # c\n"


class TestSettingsThatWin:
    """API.md, "Settings that win"."""

    def test_explicit_indent_reindents_and_logs(self, caplog):
        # API.md, "Settings that win": indent() re-indents and logs once.
        text = "a:\n    b: 1\n    c:\n    - x\n"
        y = yays.YAML()
        y.indent(mapping=2, sequence=4, offset=2)
        with caplog.at_level(logging.INFO, logger="yays"):
            out = text_of(y, y.load(text))
        assert out == "a:\n  b: 1\n  c:\n    - x\n"
        records = [r for r in caplog.records if hasattr(r, "reformatted")]
        assert len(records) == 1 and records[0].levelno == logging.INFO
        assert records[0].name == "yays" and records[0].reformatted == ["indent"]

    def test_reindented_entries_keep_their_scalars_and_comments(self, caplog):
        # API.md: a setting changes only what it governs.
        text = "a:\n    b: 'x'   # c\n    d: \"\\x41\"\n    e: [ p ,q ]\n"
        y = yays.YAML()
        y.indent(mapping=2, sequence=2, offset=0)
        with caplog.at_level(logging.INFO, logger="yays"):
            out = text_of(y, y.load(text))
        assert out == "a:\n  b: 'x'   # c\n  d: \"\\x41\"\n  e: [ p ,q ]\n"
        assert reformatted(caplog) == [["indent"]]

    def test_matching_ruamel_boilerplate_keeps_the_file(self, caplog):
        # API.md, "Settings that win": only where the document differs.
        text = "steps:\n  - name: a\n    run: 'x'\n"
        y = yays.YAML()
        y.indent(mapping=2, sequence=4, offset=2)
        y.width = 4096
        with caplog.at_level(logging.INFO, logger="yays"):
            assert text_of(y, y.load(text)) == text
        assert reformatted(caplog) == []

    def test_explicit_settings_that_change_nothing_do_not_log(self, caplog):
        # API.md, "Settings that win": no record when no line changed.
        text = "a:\n  b: 1\n"
        y = yays.YAML()
        y.indent(mapping=2, sequence=2, offset=0)
        with caplog.at_level(logging.INFO, logger="yays"):
            assert text_of(y, y.load(text)) == text
        assert reformatted(caplog) == []

    @pytest.mark.parametrize(
        ("name", "value", "text", "expected"),
        [
            ("explicit_start", True, "a: 1\n", "---\na: 1\n"),
            ("explicit_end", False, "a: 1\n...\n", "a: 1\n"),
            ("width", 12, "a: [one, two, three, four]\n", "a: [one, two,\n  three, four]\n"),
            ("default_flow_style", False, "a: [x]\n", "a:\n- x\n"),
            ("default_style", '"', "a: x\n", '"a": "x"\n'),
            ("sort_keys", True, "b: 1   # b\na: 2\n", "a: 2\nb: 1   # b\n"),
            ("line_break", "\n", "a: 1\r\nb: 2\r\n", "a: 1\nb: 2\n"),
        ],
    )
    def test_layout_settings_win(self, name, value, text, expected, caplog):
        # API.md, "Settings that win": one row each.
        y = yays.YAML()
        setattr(y, name, value)
        with caplog.at_level(logging.INFO, logger="yays"):
            assert text_of(y, y.load(text)) == expected
        assert reformatted(caplog) == [[name]]

    @pytest.mark.parametrize(
        ("name", "value", "text", "expected"),
        [
            ("map_indent", 2, "a:\n    b: 1\n", "a:\n  b: 1\n"),
            ("sequence_indent", 4, "a:\n- x\n", "a:\n-   x\n"),
            ("sequence_dash_offset", 2, "a:\n- x\n", "a:\n  - x\n"),
            ("indent", 2, "a:\n    b: 1\n", "a:\n  b: 1\n"),
        ],
    )
    def test_indent_settings_are_named_indent(self, name, value, text, expected, caplog):
        # API.md, "Settings that win": named by the first name of their row.
        y = yays.YAML()
        if name == "sequence_dash_offset":
            y.sequence_indent = 4
        setattr(y, name, value)
        with caplog.at_level(logging.INFO, logger="yays"):
            assert text_of(y, y.load(text)) == expected
        assert reformatted(caplog) == [["indent"]]

    def test_record_names_are_sorted(self, caplog):
        y = yays.YAML()
        y.width = 12
        y.explicit_start = True
        with caplog.at_level(logging.INFO, logger="yays"):
            out = text_of(y, y.load("a: [one, two, three, four]\n"))
        assert out == "---\na: [one, two,\n  three, four]\n"
        assert reformatted(caplog) == [["explicit_start", "width"]]

    @pytest.mark.parametrize(
        ("name", "text", "expected"),
        [
            ("explicit_end", "a: 1\n...  # end\n", "a: 1\n"),
            ("explicit_start", "---  # start\na: 1\n", "a: 1\n"),
        ],
    )
    def test_markers_go_with_their_comments(self, name, text, expected, caplog):
        # API.md, "Settings that win": removed with any comment on it.
        y = yays.YAML()
        setattr(y, name, False)
        with caplog.at_level(logging.INFO, logger="yays"):
            assert text_of(y, y.load(text)) == expected
        assert reformatted(caplog) == [[name]]

    def test_width_refolds_a_folded_scalar_folded_past_it(self, caplog):
        # API.md, "Settings that win": each folded scalar folded past width.
        y = yays.YAML()
        y.width = 12
        with caplog.at_level(logging.INFO, logger="yays"):
            out = text_of(y, y.load("a: >\n  one two three four five six\nb: 1\n"))
        # Folded as safe_dump folds at width: at the first space past it (DESIGN.md,
        # "`default_style='>'` writes folded block scalars").
        assert out == "a: >\n  one two three\n  four five six\nb: 1\n"
        assert reformatted(caplog) == [["width"]]

    def test_default_style_only_where_it_can_hold_the_scalar(self, caplog):
        # API.md, "Settings that win": where the style can hold it. Single quotes
        # cannot hold U+0007, so its escape stays as written.
        y = yays.YAML()
        y.default_style = "'"
        with caplog.at_level(logging.INFO, logger="yays"):
            out = text_of(y, y.load('a: "\\x07"\nb: x\n'))
        assert out == "'a': \"\\x07\"\n'b': 'x'\n"
        assert reformatted(caplog) == [["default_style"]]

    @pytest.mark.parametrize(
        ("name", "value", "edit", "expected"),
        [
            (
                "allow_unicode",
                False,
                lambda d: d.__setitem__("c", "café"),
                "b: 'x'\nc: \"caf\\xE9\"\n",
            ),
            (
                "quote_typed_strings",
                False,
                lambda d: d.__setitem__("c", "8080"),
                "b: 'x'\nc: 8080\n",
            ),
            ("preserve_quotes", True, lambda d: d.__setitem__("c", d["b"]), "b: 'x'\nc: 'x'\n"),
            ("preserve_quotes", False, lambda d: d.__setitem__("c", d["b"]), "b: 'x'\nc: x\n"),
        ],
    )
    def test_other_settings_shape_only_changed_entries(self, name, value, edit, expected, caplog):
        # API.md, "Settings that win": they shape changed and new entries, and an
        # unchanged document comes back as read.
        text = "b: 'x'\n"
        y = yays.YAML()
        setattr(y, name, value)
        assert text_of(y, y.load(text)) == text
        data = y.load(text)
        edit(data)
        with caplog.at_level(logging.INFO, logger="yays"):
            assert text_of(y, data) == expected
        assert reformatted(caplog) == []

    @pytest.mark.parametrize(
        ("text", "name", "value", "expected", "logged"),
        [
            # Settings that match the document: it comes back as read, unlogged.
            ("{a: 1,   b: 2}  # c\n", "width", 4096, None, []),
            ("{a: 1,   b: [x]}  # c\n", "explicit_start", False, None, []),
            ('"x"  # c\n', "width", 4096, None, []),
            ("# h\n>  # c\n  one two\n\n# t\n", "width", 80, None, []),
            # Settings that differ: only what they govern changes, in place.
            ('"x"  # c\n', "default_style", "'", "'x'  # c\n", ["default_style"]),
            ('"x"  # c\n', "explicit_start", True, '---\n"x"  # c\n', ["explicit_start"]),
            (
                "---\n{a: 1,   b: [x]}  # c\n",
                "explicit_start",
                False,
                "{a: 1,   b: [x]}  # c\n",
                ["explicit_start"],
            ),
            ("{c: 1, b: 2}  # c\r\n", "sort_keys", True, "{b: 2, c: 1}  # c\r\n", ["sort_keys"]),
            (
                "# h\n{a: 1,   b: [x]}  # c\n# t\n",
                "default_flow_style",
                False,
                "# h\n# c\na: 1\nb:\n- x\n# t\n",
                ["default_flow_style"],
            ),
            (
                "# h\n>  # c\n  one two three four\n\n# t\n",
                "width",
                8,
                "# h\n>  # c\n  one two\n  three four\n\n# t\n",
                ["width"],
            ),
        ],
    )
    def test_scalar_and_flow_roots(self, text, name, value, expected, logged, caplog):
        # API.md, "Settings that win": a scalar or flow root is judged like an
        # entry; one a setting rewrites keeps the lines around it and its comment.
        y = yays.YAML()
        setattr(y, name, value)
        with caplog.at_level(logging.INFO, logger="yays"):
            assert text_of(y, y.load(text)) == (text if expected is None else expected)
        assert reformatted(caplog) == ([logged] if logged else [])

    @pytest.mark.parametrize(
        ("text", "name", "value", "expected"),
        [
            # default_style reaches into flow collections; a null keeps its spelling.
            ("a: {b: ~, c: 1}\n", "default_style", "'", "'a': {'b': ~, 'c': '1'}\n"),
            ("'a': [~,   x]\n", "default_style", "'", "'a': [~, 'x']\n"),
            # sort_keys reorders a flow mapping.
            ("a: {c: 1,   b: 2}\n", "sort_keys", True, "a: {b: 2, c: 1}\n"),
            # A restyled or rewrapped collection keeps its scalars as written.
            (
                "a: {b: 1,   c: [x, 2]}\nd: 3\n",
                "default_flow_style",
                False,
                "a:\n  b: 1\n  c:\n  - x\n  - 2\nd: 3\n",
            ),
            ("a: [one, 1, three, four]\n", "width", 12, "a: [one, 1, three,\n  four]\n"),
            ("a: 1\nb: 2\n", "default_flow_style", True, "{a: 1, b: 2}\n"),
        ],
    )
    def test_settings_inside_collections(self, text, name, value, expected, caplog):
        # API.md, "Settings that win": a setting changes only what it governs.
        y = yays.YAML()
        setattr(y, name, value)
        with caplog.at_level(logging.INFO, logger="yays"):
            assert text_of(y, y.load(text)) == expected
        assert reformatted(caplog) == [[name]]

    def test_scalar_string_types_keep_their_style(self, caplog):
        # API.md, "Settings that win": the default_style row.
        y = yays.YAML()
        y.default_style = '"'
        text = "a: |\n  x\n"
        with caplog.at_level(logging.INFO, logger="yays"):
            assert text_of(y, y.load("|\n  x\n")) == "|\n  x\n"
            assert text_of(y, y.load(text)) == '"a": |\n  x\n'

    def test_json_mode_writes_json(self):
        # API.md, "Settings that win": json mode; SPEC §12.4 rule 3, §12.6.
        y = yays.YAML()
        y.mode = "json"
        assert text_of(y, y.load("\ufeffa: 1   # c\r\n")) == '{"a": "1"}\n'


def text_of(y: yays.YAML, data: object) -> str:
    out = io.StringIO()
    y.dump(data, out)
    return out.getvalue()


def reformatted(caplog: pytest.LogCaptureFixture) -> list[list[str]]:
    """The reformatted names of each record on the ``yays`` logger."""
    return [r.reformatted for r in caplog.records if r.name == "yays" and hasattr(r, "reformatted")]


def entry_lines(text: str, key: str) -> list[str]:
    """The lines of a root block mapping entry: from its key to the next key at
    the root's column."""
    lines = text.lstrip("\ufeff").splitlines()
    content = [ln for ln in lines if ln.strip() and not ln.lstrip().startswith(("#", "---", "..."))]
    column = len(content[0]) - len(content[0].lstrip(" ")) if content else 0
    found: list[str] = []
    inside = False
    for line in lines:
        body = line[column:]
        starts = (
            line[:column] == " " * column
            and body[:1] not in ("", " ", "#", "-", "\t")
            and not line.startswith(("---", "..."))
        )
        if starts:
            inside = body.startswith((f"{key}:", f"'{key}':", f'"{key}":'))
        if inside:
            found.append(line)
    return found
