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

import pytest

import yays
from helpers import dump, load
from test_compose import MARKS
from test_round_trip_mode import UNCHANGED
from test_roundtrip import OPTIONS, random_data
from test_ruamel import CORPUS

pytestmark = pytest.mark.filterwarnings("ignore::yays.CastWarning")

ROOT = pathlib.Path(__file__).parent.parent
SPEC = ROOT.parent.parent / "yays-spec" / "SPEC.md"


def _spec_examples() -> list[str]:
    """The ```yaml blocks of the spec that are YAYS documents, when the spec is
    beside this repository."""
    if not SPEC.is_file():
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
    for index in range(60):
        options = OPTIONS[index % len(OPTIONS)]
        if options.get("mode") == "json":
            continue
        try:
            docs.append(dump(random_data(rng), **options))
        except yays.RepresenterError:
            continue
    return docs


WORKFLOWS = [p.read_text(encoding="utf-8") for p in sorted((ROOT / ".github").rglob("*.yml"))]
BASE = list(dict.fromkeys(CORPUS + MARKS + UNCHANGED + WORKFLOWS + _spec_examples()))
DOCUMENTS = BASE + _random_documents()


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
    # The Prediction: at least 100 documents, before their variants.
    assert len(DOCUMENTS) >= 100


@pytest.mark.parametrize("text", ALL)
def test_unedited_document_comes_back_line_for_line(text):
    # API.md, "Line for line": every YAYS document, its line breaks and a leading
    # byte order mark included (SPEC §12.4 rule 3).
    assert roundtrip(text) == text


def test_bytes_and_files_come_back_too(tmp_path):
    text = "\ufeffa: 1   # c\r\nb: [x,\r\n  y]\r\n"
    path = tmp_path / "doc.yays"
    path.write_bytes(text.encode("utf-8"))
    y = yays.YAML()
    data = y.load(path)
    y.dump(data, path)
    assert path.read_bytes() == text.encode("utf-8")


class TestEdits:
    """API.md, "Line for line": changed entries by the settings, the rest as read."""

    @pytest.mark.parametrize("text", BASE)
    def test_unchanged_entries_keep_their_lines(self, text):
        rng = random.Random(len(text))
        y = yays.YAML()
        data = y.load(text)
        if not isinstance(data, dict) or len(data) < 2:
            return
        keys = list(data)
        changed = rng.choice(keys)
        data[changed] = "changed value"
        out = text_of(y, data)
        assert load(out) == {**load(text), changed: "changed value"}
        for key in keys:
            if key == changed:
                continue
            for line in entry_lines(text, key):
                assert line in out.splitlines(), (key, line, out)

    def test_nested_change_keeps_siblings_and_indentation(self):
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
        text = "steps:\n  - name: a\n    run: x\n  - name: b\n"
        y = yays.YAML()
        data = y.load(text)
        data["steps"].append({"name": "c"})
        data["steps"][1]["name"] = "B"
        assert text_of(y, data) == ("steps:\n  - name: a\n    run: x\n  - name: B\n  - name: c\n")

    def test_compact_item_first_key(self):
        y = yays.YAML()
        data = y.load("- a: 1   # one\n  b: 2\n- c: 3\n")
        data[0]["a"] = "9"
        assert text_of(y, data) == "- a: '9' # one\n  b: 2\n- c: 3\n"

    def test_deleted_entry_leaves_its_neighbours(self):
        y = yays.YAML()
        text = "# head\na: 1\n# about b\nb:   2\n\n# about c\nc: 'x'\n"
        data = y.load(text)
        del data["b"]
        assert text_of(y, data) == "# head\na: 1\n\n# about c\nc: 'x'\n"

    def test_sorted_items_keep_their_lines(self):
        y = yays.YAML()
        data = y.load("- 'b'   # b\n- \"a\"   # a\n")
        data.sort()
        assert text_of(y, data) == "- \"a\"   # a\n- 'b'   # b\n"

    def test_changed_style_rewrites_the_collection(self):
        y = yays.YAML()
        data = y.load("a: [x,  y]\nb: 1\n")
        data["a"].fa.set_block_style()
        assert text_of(y, data) == "a:\n- x\n- y\nb: 1\n"

    def test_method_changed_comment_rewrites_the_entry(self):
        y = yays.YAML()
        data = y.load("a:   1   # old\nb: 2\n")
        data.yaml_add_eol_comment("new", "a")
        assert text_of(y, data) == "a: 1  # new\nb: 2\n"

    def test_type_change_counts_as_a_change(self):
        y = yays.YAML()
        data = y.load("a: |\n  x\nb: 1\n")
        dict.__setitem__(data, "a", "x\n")  # a plain str where a LiteralScalarString was
        out = text_of(y, data)
        assert out == "a: |\n  x\nb: 1\n" and load(out) == {"a": "x\n", "b": "1"}

    def test_reordering_counts_as_a_change(self):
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
        y = yays.YAML()
        data = y.load("- 'a'   # a\n- b\n")
        data[:] = list(data)
        assert text_of(y, data) == "- a\n- b\n"

    def test_compact_first_entry_moved(self):
        y = yays.YAML()
        data = y.load("- a: 1   # one\n  b: 2\n")
        data[0].insert(0, "z", "0")
        assert text_of(y, data) == "- z: '0'\n  a: 1   # one\n  b: 2\n"
        data = y.load("- a: 1   # one\n  b: 2\n")
        del data[0]["a"]
        assert text_of(y, data) == "- b: 2\n"

    def test_changed_scalar_root(self):
        y = yays.YAML()
        assert text_of(y, "new") == "new\n"
        assert roundtrip("# c\nold   # c\n") == "# c\nold   # c\n"


class TestSettingsThatWin:
    """API.md, "Settings that win"."""

    def test_explicit_indent_reindents_and_logs(self, caplog):
        text = "a:\n    b: 1\n    c:\n    - x\n"
        y = yays.YAML()
        y.indent(mapping=2, sequence=4, offset=2)
        with caplog.at_level(logging.INFO, logger="yays"):
            out = text_of(y, y.load(text))
        assert out == "a:\n  b: 1\n  c:\n    - x\n"
        records = [r for r in caplog.records if hasattr(r, "reformatted")]
        assert len(records) == 1 and records[0].levelno == logging.INFO
        assert "indent" in records[0].reformatted

    def test_reindented_entries_keep_their_scalars_and_comments(self, caplog):
        # API.md: a setting changes only what it governs.
        text = "a:\n    b: 'x'   # c\n    d: \"\\x41\"\n    e: [ p ,q ]\n"
        y = yays.YAML()
        y.indent(mapping=2, sequence=2, offset=0)
        with caplog.at_level(logging.INFO, logger="yays"):
            out = text_of(y, y.load(text))
        assert out == "a:\n  b: 'x'   # c\n  d: \"\\x41\"\n  e: [ p ,q ]\n"
        assert [r.reformatted for r in caplog.records if hasattr(r, "reformatted")] == [["indent"]]

    def test_matching_ruamel_boilerplate_keeps_the_file(self, caplog):
        text = "steps:\n  - name: a\n    run: 'x'\n"
        y = yays.YAML()
        y.indent(mapping=2, sequence=4, offset=2)
        y.width = 4096
        with caplog.at_level(logging.INFO, logger="yays"):
            assert text_of(y, y.load(text)) == text
        assert not [r for r in caplog.records if hasattr(r, "reformatted")]

    def test_explicit_settings_that_change_nothing_do_not_log(self, caplog):
        text = "a:\n  b: 1\n"
        y = yays.YAML()
        y.indent(mapping=2, sequence=2, offset=0)
        with caplog.at_level(logging.INFO, logger="yays"):
            assert text_of(y, y.load(text)) == text
        assert not [r for r in caplog.records if hasattr(r, "reformatted")]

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
        y = yays.YAML()
        setattr(y, name, value)
        with caplog.at_level(logging.INFO, logger="yays"):
            assert text_of(y, y.load(text)) == expected
        records = [r for r in caplog.records if hasattr(r, "reformatted")]
        assert len(records) == 1 and name in records[0].reformatted

    @pytest.mark.parametrize(
        ("name", "value"),
        [("allow_unicode", False), ("quote_typed_strings", False), ("preserve_quotes", True)],
    )
    def test_other_settings_shape_only_changed_entries(self, name, value):
        text = "a: café\nb: '8080'\n"
        y = yays.YAML()
        setattr(y, name, value)
        assert text_of(y, y.load(text)) == text

    def test_json_mode_writes_json(self):
        y = yays.YAML()
        y.mode = "json"
        assert text_of(y, y.load("\ufeffa: 1   # c\r\n")) == '{"a": "1"}\n'


def text_of(y: yays.YAML, data: object) -> str:
    out = io.StringIO()
    y.dump(data, out)
    return out.getvalue()


def entry_lines(text: str, key: str) -> list[str]:
    """The lines of a top-level block mapping entry: from its key to the next
    key at column 0."""
    lines = text.splitlines()
    found: list[str] = []
    inside = False
    for line in lines:
        starts = line[:1] not in ("", " ", "#", "-", "\t") and not line.startswith(("---", "..."))
        if starts:
            inside = line.startswith((f"{key}:", f"'{key}':", f'"{key}":'))
        if inside:
            found.append(line)
    return found
