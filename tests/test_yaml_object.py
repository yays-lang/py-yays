# SPDX-License-Identifier: LGPL-3.0-or-later
"""ruamel.yaml's YAML object (API.md, "ruamel.yaml")."""

from __future__ import annotations

import inspect
import io
import random
import warnings

import pytest

import yays
from helpers import dump, load, reports
from test_roundtrip import expected, random_data

ruamel_yaml = pytest.importorskip("ruamel.yaml")
from ruamel.yaml.scalarstring import LiteralScalarString  # noqa: E402

pytestmark = pytest.mark.filterwarnings("ignore::yays.CastWarning")

SAFE_LIKE = ["safe", "base", "unsafe", "full"]

# Nested data whose strings every writer keeps plain: ASCII, no typed-looking
# text, no line breaks. No None: ruamel.yaml's rt mode writes it as an empty
# value, py-yays as null (DESIGN.md).
NESTED = {
    "name": "alpha",
    "servers": [
        "web",
        {"host": "a", "roles": ["x", "y"], "meta": {"zone": "z"}},
        ["n1", "n2"],
        [],
        {},
    ],
    "deep": {"inner": {"leaf": "v", "list": ["p", {"q": "r"}]}},
}
ROOT_SEQUENCE = ["a", {"b": "c", "d": ["e"]}, ["f", ["g"]]]

# (mapping, sequence, offset) with an item at least two columns after its '-',
# where ruamel.yaml's output is valid YAML and py-yays matches it.
LAYOUTS = [
    (2, 2, 0),
    (2, 4, 2),
    (4, 4, 2),
    (4, 6, 4),
    (3, 3, 1),
    (2, 3, 1),
    (4, 2, 0),
    (9, 9, 0),
    (2, 9, 7),
]
# Layouts where sequence - offset < 2: py-yays starts the item two columns after
# its '-' (API.md); ruamel.yaml misaligns the keys of a mapping in an item.
CLAMPED = [(2, 2, 2), (1, 1, 0), (2, 4, 3), (3, 1, 0)]


def ruamel_dump(data: object, typ: str = "rt", **settings: object) -> str:
    y = ruamel_yaml.YAML(typ=typ, pure=True)
    layout = settings.pop("indent", None)
    if layout is not None:
        y.indent(mapping=layout[0], sequence=layout[1], offset=layout[2])
    for name, value in settings.items():
        setattr(y, name, value)
    out = io.StringIO()
    y.dump(data, out)
    return out.getvalue()


def ours(data: object, typ: str | None = None, **settings: object) -> str:
    y = yays.YAML() if typ is None else yays.YAML(typ=typ)
    layout = settings.pop("indent", None)
    if layout is not None:
        y.indent(mapping=layout[0], sequence=layout[1], offset=layout[2])
    for name, value in settings.items():
        setattr(y, name, value)
    out = io.StringIO()
    assert y.dump(data, out) is None
    return out.getvalue()


def literal(value: object) -> object:
    """``value`` with multi-line strings marked literal for ruamel.yaml."""
    if isinstance(value, dict):
        return {k: literal(v) for k, v in value.items()}
    if isinstance(value, list):
        return [literal(v) for v in value]
    if isinstance(value, str) and "\n" in value:
        return LiteralScalarString(value)
    return value


class TestConstructor:
    def test_default_is_rt(self):
        assert yays.YAML().typ == ["rt"]
        assert yays.YAML(typ=None).typ == ["rt"]

    @pytest.mark.parametrize("typ", ["rt", *SAFE_LIKE, ["safe"], ["rt"]])
    def test_typ_values(self, typ):
        y = yays.YAML(typ=typ, pure=True)
        assert y.load("a: 1") == {"a": "1"}

    @pytest.mark.parametrize(
        ("typ", "flow"), [(["safe", "rt"], False), (["rt", "unsafe"], False), (["full"], None)]
    )
    def test_typ_lists(self, typ, flow):
        # API.md: a list that holds "rt" means "rt", as in ruamel.yaml.
        assert yays.YAML(typ=typ).default_flow_style is flow

    @pytest.mark.parametrize(
        "typ", ["string", "jinja2", "", [], ["safe", "nope"], ["rt", "nope"], ["nope"], 1]
    )
    def test_other_typ_values_are_refused(self, typ):
        with pytest.raises(ValueError, match="typ"):
            yays.YAML(typ=typ)

    @pytest.mark.parametrize("pure", [False, True])
    def test_pure_is_ignored(self, pure):
        assert yays.YAML(pure=pure).load("- a") == ["a"]

    @pytest.mark.parametrize("name", ["output", "plug_ins"])
    def test_output_and_plug_ins_must_be_none(self, name):
        with pytest.raises(ValueError, match=name):
            yays.YAML(**{name: io.StringIO() if name == "output" else ["x"]})

    def test_keywords_only(self):
        with pytest.raises(TypeError):
            yays.YAML("safe")  # type: ignore[misc]

    def test_exported(self):
        assert "YAML" in yays.__all__


class TestLoad:
    def test_load_as_safe_load(self):
        text = "a: 1\nb: [true, null]\nc:\n"
        assert yays.YAML().load(text) == yays.safe_load(text)
        assert type(yays.YAML(typ="safe").load(text)) is dict

    def test_streams(self, tmp_path):
        path = tmp_path / "doc.yays"
        path.write_bytes(b"\xef\xbb\xbfa: caf\xc3\xa9\n")
        y = yays.YAML()
        assert y.load(path) == {"a": "café"}
        with path.open("rb") as binary:
            assert y.load(binary) == {"a": "café"}
        with path.open(encoding="utf-8-sig") as text:
            assert y.load(text) == {"a": "café"}
        assert y.load(b"a: b") == {"a": "b"}

    def test_paths_for_load_all_and_compose(self, tmp_path):
        path = tmp_path / "doc.yays"
        path.write_bytes(b"a: b\n")
        y = yays.YAML()
        assert list(y.load_all(path)) == [{"a": "b"}]
        assert y.compose(path).value[0][1].value == "b"
        assert [n.value[0][1].value for n in y.compose_all(path)] == ["b"]

    def test_load_all_yields_one_document(self):
        generator = yays.YAML().load_all("a: b")
        assert inspect.isgenerator(generator)
        assert list(generator) == [{"a": "b"}]
        with pytest.raises(yays.YAMLError, match="multiple documents"):
            list(yays.YAML().load_all("a\n---\nb"))

    def test_errors_as_safe_load(self):
        for text in ["&a x", "a: 1\na: 2", ""]:
            with pytest.raises(yays.YAMLError) as loaded:
                load(text)
            with pytest.raises(type(loaded.value)) as theirs:
                yays.YAML().load(text)
            assert str(theirs.value) == str(loaded.value)

    def test_casts_are_reported(self):
        with reports() as (caught, records):
            yays.YAML().load("a: 42\nb: true\n")
        assert [w.category for w in caught] == [yays.CastWarning]
        assert caught[0].filename == __file__
        assert len(records) == 2

    def test_allow_surrogate_pairs(self):
        y = yays.YAML()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", yays.SurrogatePairWarning)
            assert y.load('"\\ud83d\\ude00"') == "\U0001f600"
        y.allow_surrogate_pairs = False
        with pytest.raises(yays.ScannerError):
            y.load('"\\ud83d\\ude00"')


class TestDump:
    def test_stream_is_required(self):
        with pytest.raises(TypeError, match="stream"):
            yays.YAML().dump({"a": "b"})  # type: ignore[call-arg]
        with pytest.raises(TypeError, match="stream"):
            yays.YAML().dump({"a": "b"}, None)

    def test_rt_writes_as_safe_dump(self):
        data = {"a": [1, 2.5, True, None], "b": {"c": "d"}, "e": "x\ny\n"}
        # Round-trip mode quotes typed-looking strings and writes non-ASCII as is.
        assert ours(data) == dump(data, quote_typed_strings=True, allow_unicode=True)

    def test_text_binary_and_path(self, tmp_path):
        y = yays.YAML()
        y.allow_unicode = True
        text, binary = io.StringIO(), io.BytesIO()
        y.dump({"a": "café"}, text)
        y.dump({"a": "café"}, binary)
        assert text.getvalue() == "a: café\n"
        assert binary.getvalue() == "a: café\n".encode()
        path = tmp_path / "out.yays"
        y.dump({"a": "café"}, path)
        assert path.read_bytes() == "a: café\n".encode()

    def test_encoding_none_writes_str(self):
        y = yays.YAML()
        y.encoding = None
        written = []

        class Writer:
            def write(self, data):
                written.append(data)

        y.dump({"a": "b"}, Writer())
        assert written == ["a: b\n"]

    def test_a_stream_with_an_encoding_attribute_receives_str(self):
        written = []

        class Writer:
            encoding = "utf-8"

            def write(self, data):
                written.append(data)

        yays.YAML().dump({"a": "b"}, Writer())
        assert written == ["a: b\n"]

    def test_other_streams_receive_bytes(self):
        written = []

        class Writer:
            def write(self, data):
                written.append(data)

        yays.YAML().dump({"a": "b"}, Writer())
        assert written == [b"a: b\n"]

    def test_transform(self):
        out = io.StringIO()
        yays.YAML().dump({"a": "b"}, out, transform=str.upper)
        assert out.getvalue() == "A: B\n"

    def test_dump_all(self):
        out = io.StringIO()
        assert yays.YAML().dump_all([{"a": "b"}], out) is None
        assert out.getvalue() == "a: b\n"
        with pytest.raises(ValueError):
            yays.YAML().dump_all([], io.StringIO())
        with pytest.raises(NotImplementedError):
            yays.YAML().dump_all([1, 2], io.StringIO())
        out = io.StringIO()
        yays.YAML().dump_all(["x"], out, transform=lambda s: "# t\n" + s)
        assert out.getvalue() == "# t\nx\n"

    def test_casts_are_reported(self):
        with reports() as (caught, records):
            yays.YAML().dump({"a": 1, "b": False}, io.StringIO())
        assert [w.category for w in caught] == [yays.CastWarning]
        assert caught[0].filename == __file__
        assert len(records) == 2

    def test_refuses_other_types(self):
        with pytest.raises(yays.RepresenterError):
            yays.YAML().dump({"a": object()}, io.StringIO())


class TestFlowStyle:
    def test_rt_writes_block_style(self):
        assert yays.YAML().default_flow_style is False
        assert ours({"a": ["x", "y"]}) == "a:\n- x\n- y\n"

    @pytest.mark.parametrize("typ", SAFE_LIKE)
    def test_safe_writes_collections_of_scalars_in_flow_style(self, typ):
        # DESIGN.md: typ="safe" (and the values that behave as it) as ruamel.yaml.
        assert yays.YAML(typ=typ).default_flow_style is None
        data = {"a": ["x", "y"], "b": {"c": "d"}, "e": [{"f": "g"}, ["h"]], "i": []}
        assert ours(data, typ=typ) == ruamel_dump(data, typ="safe")

    def test_safe_flow_style_can_be_changed(self):
        y = yays.YAML(typ="safe")
        y.default_flow_style = False
        out = io.StringIO()
        y.dump({"a": ["x"]}, out)
        assert out.getvalue() == "a:\n- x\n"


class TestSettings:
    def test_defaults(self):
        y = yays.YAML()
        # allow_unicode is on in round-trip mode (API.md, "Round-trip mode").
        assert (y.width, y.allow_unicode, y.explicit_start, y.explicit_end) == (
            None,
            True,
            None,
            None,
        )
        assert (y.default_style, y.encoding, y.line_break, y.preserve_quotes) == (
            None,
            "utf-8",
            None,
            None,
        )
        assert (y.map_indent, y.sequence_indent, y.sequence_dash_offset) == (None, None, 0)
        assert (y.allow_duplicate_keys, y.version) == (False, None)
        # quote_typed_strings is on in round-trip mode (API.md, "Round-trip mode";
        # SPEC §12.5 rule 4 allows it for a write-back).
        assert (y.mode, y.quote_typed_strings, y.allow_surrogate_pairs, y.sort_keys) == (
            "yays",
            True,
            True,
            False,
        )

    @pytest.mark.parametrize(
        "settings",
        [
            {"width": 20, "default_flow_style": True},
            {"allow_unicode": True},
            {"explicit_start": True, "explicit_end": True},
            {"default_style": '"'},
            {"mode": "json"},
            {"mode": "json", "indent": 2},
            {"quote_typed_strings": True},
            {"sort_keys": True},
            {"encoding": None},
            {"line_break": "\n"},
        ],
    )
    def test_settings_as_safe_dump_keywords(self, settings):
        data = {"z": ["8080", "w" * 12, "é", None], "a": {"b": "true"}, "m": "x\ny"}
        y = yays.YAML()
        # safe_dump's defaults; round-trip mode's are True.
        y.allow_unicode = False
        y.quote_typed_strings = False
        keywords = dict(settings)
        for name, value in settings.items():
            if name == "indent":
                y.indent(mapping=value, sequence=value, offset=0)
            else:
                setattr(y, name, value)
        if keywords.get("encoding", "utf-8") is None:
            del keywords["encoding"]
        out = io.StringIO()
        y.dump(data, out)
        assert out.getvalue() == dump(data, **keywords)

    @pytest.mark.parametrize(
        ("name", "value"),
        [
            ("version", (1, 2)),
            ("version", "1.2"),
            ("encoding", "latin-1"),
            ("line_break", "\r\n"),
            ("map_indent", 0),
            ("map_indent", 10),
            ("sequence_indent", 0),
            ("sequence_indent", 10),
            ("sequence_dash_offset", -1),
            ("sequence_dash_offset", 10),
            ("mode", "xml"),
            ("width", "wide"),
            ("default_style", "x"),
            ("map_indent", True),
            ("map_indent", 2.0),
        ],
    )
    def test_values_yays_cannot_honor_are_refused_at_dump(self, name, value):
        y = yays.YAML()
        setattr(y, name, value)
        with pytest.raises(ValueError, match=name):
            y.dump({"a": ["b"]}, io.StringIO())

    @pytest.mark.parametrize(
        ("name", "value"), [("allow_duplicate_keys", True), ("version", (1, 2))]
    )
    def test_values_yays_cannot_honor_are_refused_at_load(self, name, value):
        y = yays.YAML()
        setattr(y, name, value)
        with pytest.raises(ValueError, match=name):
            y.load("a: b")

    def test_load_checks_only_its_own_settings(self):
        # API.md: load checks allow_duplicate_keys and version only.
        y = yays.YAML()
        y.width = "wide"
        y.map_indent = 99
        assert y.load("a: b") == {"a": "b"}

    def test_dump_does_not_check_allow_duplicate_keys(self):
        y = yays.YAML()
        y.allow_duplicate_keys = True
        y.dump({"a": "b"}, io.StringIO())

    def test_misspelled_settings_are_accepted(self):
        y = yays.YAML()
        y.widht = 10
        out = io.StringIO()
        y.dump(NESTED, out)
        assert out.getvalue() == dump(NESTED)

    @pytest.mark.parametrize(
        ("name", "value"),
        [
            ("top_level_colon_align", True),
            ("prefix_colon", " "),
            ("compact_seq_seq", False),
            ("compact_seq_map", False),
            ("canonical", None),
        ],
    )
    def test_layout_settings_are_not_read(self, name, value):
        y = yays.YAML()
        setattr(y, name, value)
        out = io.StringIO()
        y.dump(NESTED, out)
        assert out.getvalue() == dump(NESTED)

    def test_truth_values(self):
        # API.md: allow_surrogate_pairs and preserve_quotes are read as true or false.
        y = yays.YAML()
        y.allow_surrogate_pairs = 0
        with pytest.raises(yays.ScannerError):
            y.load('"\\ud83d\\ude00"')
        y.preserve_quotes = "x"
        y.dump({"a": "b"}, io.StringIO())

    @pytest.mark.parametrize(("layout", "indent"), [((3, 2, 2), 3), ((None, None, 0), None)])
    def test_json_mode_uses_map_indent(self, layout, indent):
        # API.md: json mode's indent is map_indent; the sequence settings are not used.
        y = yays.YAML()
        y.mode = "json"
        y.indent(mapping=layout[0], sequence=layout[1], offset=layout[2])
        out = io.StringIO()
        y.dump(NESTED, out)
        assert out.getvalue() == dump(NESTED, mode="json", indent=indent)
        y.map_indent = None
        y.indent = 4
        out = io.StringIO()
        y.dump(NESTED, out)
        assert out.getvalue() == dump(NESTED, mode="json", indent=4)

    def test_preserve_quotes_has_no_effect_yet(self):
        y = yays.YAML()
        y.preserve_quotes = True
        assert y.load("a: 'b'") == {"a": "b"}


class TestIndent:
    def test_method_sets_the_attributes(self):
        y = yays.YAML()
        assert y.indent(mapping=4, sequence=6, offset=2) is None
        assert (y.map_indent, y.sequence_indent, y.sequence_dash_offset) == (4, 6, 2)
        y.indent(sequence=4)
        assert (y.map_indent, y.sequence_indent, y.sequence_dash_offset) == (4, 4, 2)

    def test_assigning_a_number_is_a_fallback(self):
        # API.md: used for map_indent and sequence_indent while they are None.
        y = yays.YAML()
        y.indent = 4
        assert (y.map_indent, y.sequence_indent, y.sequence_dash_offset) == (None, None, 0)
        out = io.StringIO()
        y.dump(NESTED, out)
        assert out.getvalue() == ruamel_dump(NESTED, indent=(4, 4, 0))
        y.indent(mapping=2, sequence=4, offset=2)
        y.indent = 6
        out = io.StringIO()
        y.dump(NESTED, out)
        assert out.getvalue() == ruamel_dump(NESTED, indent=(2, 4, 2))

    def test_fallback_fills_only_what_is_none(self):
        y = yays.YAML()
        y.map_indent = 4
        y.indent = 6
        out = io.StringIO()
        y.dump({"a": {"b": ["c"]}}, out)
        assert out.getvalue() == "a:\n    b:\n    -     c\n"  # as ruamel.yaml 0.19

    def test_block_seq_indent_is_the_offset(self):
        y = yays.YAML()
        y.block_seq_indent = 2
        assert y.sequence_dash_offset == 2
        y.sequence_dash_offset = 1
        assert y.block_seq_indent == 1

    @pytest.mark.parametrize("layout", LAYOUTS)
    def test_layout_as_ruamel(self, layout):
        # API.md, "ruamel.yaml": indentation follows ruamel.yaml.
        assert ours(NESTED, indent=layout) == ruamel_dump(NESTED, indent=layout)
        assert ours(ROOT_SEQUENCE, indent=layout) == ruamel_dump(ROOT_SEQUENCE, indent=layout)

    def test_item_starts_two_columns_after_its_dash(self):
        # API.md, "ruamel.yaml": at least two columns after '-' (SPEC §7.3 rule 1).
        assert ours(ROOT_SEQUENCE, indent=(2, 2, 2)) == (
            "  - a\n  - b: c\n    d:\n      - e\n  -   - f\n      -   - g\n"
        )
        assert ours({"k": ["v", {"m": "n", "o": {"p": "q"}}]}, indent=(1, 1, 0)) == (
            "k:\n- v\n- m: n\n  o:\n   p: q\n"
        )
        assert ours(ROOT_SEQUENCE, indent=(2, 4, 3)) == (
            "   - a\n   - b: c\n     d:\n        - e\n   -    - f\n        -    - g\n"
        )
        assert ours(ROOT_SEQUENCE, indent=(3, 1, 0)) == (
            "- a\n- b: c\n  d:\n  - e\n- - f\n  - - g\n"
        )
        # The rest of the item counts from the item column (API.md), unlike
        # ruamel.yaml's invalid output.
        data = {"a": [{"k": "v", "m": "n"}, "t\nu\n"]}
        assert ours(data, indent=(2, 2, 2)) == ("a:\n  - k: v\n    m: n\n  - |\n    t\n    u\n")

    @pytest.mark.parametrize("layout", LAYOUTS)
    def test_block_scalars_as_ruamel(self, layout):
        data = {"a": ["x\ny\n", {"k": "v\nw\n"}], "b": {"c": "d\ne\n"}, "t": "top\n"}
        assert ours(data, indent=layout) == ruamel_dump(literal(data), indent=layout)

    @pytest.mark.parametrize("layout", [(2, 4, 2), (4, 4, 0), (3, 6, 2)])
    def test_safe_layout_as_ruamel(self, layout):
        data = {"a": ["x", "y"], "b": [{"c": "d"}, ["e"]], "f": {"g": ["h"]}}
        assert ours(data, typ="safe", indent=layout) == ruamel_dump(data, typ="safe", indent=layout)

    def test_wrapped_flow_under_a_layout(self):
        # API.md: continuation lines map_indent past the key or '-' before the collection.
        words = [f"w{i:02d}" for i in range(8)]
        y = yays.YAML(typ="safe")
        y.width = 20
        y.indent(mapping=4, sequence=4, offset=2)
        out = io.StringIO()
        y.dump({"k": words, "s": [words]}, out)
        assert out.getvalue() == (
            "k: [w00, w01, w02, w03,\n"
            "    w04, w05, w06, w07]\n"
            "s:\n"
            "  - [w00, w01, w02, w03,\n"
            "      w04, w05, w06, w07]\n"
        )

    @pytest.mark.parametrize("layout", LAYOUTS + CLAMPED)
    def test_folded_under_a_layout_loads_back(self, layout):
        data = {"a": ["one two three four five six\n", {"k": "seven eight nine ten\n"}]}
        text = ours(data, indent=layout, default_style=">", width=12)
        assert ">" in text and load(text) == data

    @pytest.mark.parametrize("n", range(2, 10))
    def test_same_number_everywhere_as_ruamel(self, n):
        assert ours(NESTED, indent=(n, n, 0)) == ruamel_dump(NESTED, indent=(n, n, 0))

    def test_safe_dump_indent_keeps_pyyaml_layout(self):
        # API.md: PyYAML writes '- x' and '-   - y' where ruamel.yaml writes
        # '-   x' and '-   -   y'.
        data = ["x", ["y"]]
        assert dump(data, indent=4) == "- x\n-   - y\n"
        assert ours(data, indent=(4, 4, 0)) == "-   x\n-   -   y\n"

    @pytest.mark.parametrize("typ", [None, "safe"])
    @pytest.mark.parametrize("layout", LAYOUTS + CLAMPED)
    def test_output_loads_back(self, layout, typ):
        # SPEC §12: whatever the layout, the output is YAYS with the same data.
        rng = random.Random(layout[0] * 100 + layout[1] * 10 + layout[2])
        for _ in range(40):
            data = random_data(rng)
            try:
                text = ours(data, typ=typ, indent=layout, width=20)
            except yays.RepresenterError as error:
                # A random key may exceed the key limit (SPEC §12.4 rule 6).
                assert "keys are limited" in str(error)
                continue
            assert load(text) == expected(data), text


class TestNotSupported:
    def test_register_class(self):
        with pytest.raises(NotImplementedError, match="not supported"):
            yays.YAML().register_class(object)

    @pytest.mark.parametrize(
        ("attribute", "method"),
        [
            ("representer", "add_representer"),
            ("representer", "add_multi_representer"),
            ("constructor", "add_constructor"),
            ("constructor", "add_multi_constructor"),
        ],
    )
    def test_representer_and_constructor_hooks(self, attribute, method):
        with pytest.raises(NotImplementedError, match="not supported"):
            getattr(getattr(yays.YAML(), attribute), method)(object, None)

    def test_other_attributes_of_representer_have_no_effect(self):
        y = yays.YAML()
        y.representer.ignore_aliases = lambda data: True
        y.constructor.something = 1
        shared = ["x"]
        out = io.StringIO()
        y.dump({"a": shared, "b": shared}, out)
        assert out.getvalue() == "a:\n- x\nb:\n- x\n"

    @pytest.mark.parametrize("name", ["scan", "parse", "emit", "serialize", "serialize_all"])
    def test_low_level_methods(self, name):
        with pytest.raises(NotImplementedError, match="not supported"):
            getattr(yays.YAML(), name)("a: b")


class TestCompose:
    def test_compose(self):
        node = yays.YAML().compose("a: 1")
        assert isinstance(node, yays.MappingNode)
        assert node.value[0][1].tag == "tag:yaml.org,2002:str"

    def test_compose_all(self):
        (node,) = yays.YAML().compose_all("- a")
        assert isinstance(node, yays.SequenceNode)
