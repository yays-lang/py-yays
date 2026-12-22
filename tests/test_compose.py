# SPDX-License-Identifier: LGPL-3.0-or-later
"""compose, compose_all and the node classes (API.md, "Composing"), and the rest
of PyYAML's surface that py-yays refuses (API.md, "Not supported")."""

from __future__ import annotations

import inspect
import warnings

import pytest

import yays
from helpers import load, reports
from test_api import DUMPERS, LOADERS
from test_ruamel import CORPUS

yaml = pytest.importorskip("yaml")

PREFIX = "tag:yaml.org,2002:"
STR = "tag:yaml.org,2002:str"
NULL = "tag:yaml.org,2002:null"
SEQ = "tag:yaml.org,2002:seq"
MAP = "tag:yaml.org,2002:map"


def compose(text: object, **kwds: object) -> yays.Node:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", yays.CastWarning)
        warnings.simplefilter("ignore", yays.SurrogatePairWarning)
        return yays.compose(text, **kwds)


# Documents whose marks show each rule of API.md, "Nodes" (start_mark, end_mark).
MARKS = [
    "a:\n  b: c\n# x\nd: e\n",  # a block collection ends at the next key, past comments
    "a:\n  b:\n    - x\n  c: y\n",  # ... at an indented key
    "a:\n- x\n-\n- \nb:\n",  # empty values after '-' and ':'; an indentless sequence
    "a: |\n  x",  # a block scalar with no final line break ends at the end of the stream
    "a: >\n  x\n\n\nb: c\n",  # trailing blank lines belong to a clipped block scalar
    "a: |+\n  x\n\n# c\nb: c\n",  # ... but not a comment after them
    "a: |-\n  x\n\n",
    "x: 1\n...\n",  # a root collection ends at '...'
    "x: 1\n\n# trailing\n\n",  # ... or at the end of the stream, past comments
    "a: 'q'\r\nb: c\r\n",  # CRLF counts two characters in index
    "- a\n-\n- [b, {c: d}]\n",
    'key: "v"   # c\n',
    "- - x\n  - y\n- z\n",
    "plain\n",
    "[a,\n  b]\n",
]


def expected_tag(node) -> str:
    """The tag YAYS gives a node PyYAML composed (API.md, "Nodes", tag)."""
    if isinstance(node, yaml.MappingNode):
        return MAP
    if isinstance(node, yaml.SequenceNode):
        return SEQ
    if node.style is None:
        value = load(node.value) if node.value else None
        return PREFIX + ("null" if value is None else type(value).__name__)
    return STR


def mark(m) -> tuple[int, int, int]:
    return (m.index, m.line, m.column)


def same_tree(ours, theirs) -> None:
    where = f"node at {mark(theirs.start_mark)}"
    assert type(ours).__name__ == type(theirs).__name__, where
    assert ours.tag == expected_tag(theirs), where
    assert mark(ours.start_mark) == mark(theirs.start_mark), where
    assert mark(ours.end_mark) == mark(theirs.end_mark), where
    if isinstance(theirs, yaml.ScalarNode):
        assert ours.value == theirs.value, where
        assert ours.style == theirs.style, where
    elif isinstance(theirs, yaml.SequenceNode):
        assert ours.flow_style == theirs.flow_style, where
        assert len(ours.value) == len(theirs.value), where
        for a, b in zip(ours.value, theirs.value, strict=True):
            same_tree(a, b)
    else:
        assert ours.flow_style == theirs.flow_style, where
        assert len(ours.value) == len(theirs.value), where
        for (ka, va), (kb, vb) in zip(ours.value, theirs.value, strict=True):
            same_tree(ka, kb)
            same_tree(va, vb)


# Documents both accept would compare; these two PyYAML (YAML 1.1) rejects.
PYYAML_REJECTS = {
    "---\n|\n%!PS-Adobe-2.0\n...\n",
    "[a:b, 'c', http://x/y, -x, :x, a?b]",
}


def walk(node):
    yield node
    if isinstance(node.value, list):
        for child in node.value:
            for part in child if isinstance(child, tuple) else (child,):
                yield from walk(part)


def comparable(text: str) -> bool:
    # API.md, "Nodes": PyYAML counts U+0085, U+2028 and U+2029 as line breaks
    # (SPEC §4.3), and a leading byte order mark (SPEC Q12).
    return not any(c in text for c in "\x85\U00002028\U00002029\ufeff")


class TestMarksAndShapes:
    @pytest.mark.parametrize("text", [t for t in CORPUS + MARKS if comparable(t)])
    def test_same_as_pyyaml(self, text):
        # API.md, "Nodes": shapes, values, styles and marks equal PyYAML's;
        # tags follow YAYS's schema.
        ours = compose(text)
        if text in PYYAML_REJECTS:
            with pytest.raises(yaml.YAMLError):
                yaml.compose(text)
            return
        same_tree(ours, yaml.compose(text))

    def test_indentless_sequence_has_no_flow_style(self):
        node = compose("a:\n- x\nb:\n  - y\nc: [z]\n")
        assert [v.flow_style for _, v in node.value] == [None, False, True]
        assert node.flow_style is False

    @pytest.mark.parametrize("char", ["\x85", "\U00002028", "\U00002029"])
    def test_marks_after_a_line_separator_differ_from_pyyaml(self, char):
        # API.md, "Nodes": these are content in YAYS (SPEC §4.3), so 'c' is on
        # line 1 and its column is not reset; indexes are the same as PyYAML's.
        text = f'm: {{a: "x{char}y", b: c}}\nd: e\n'
        ours, theirs = compose(text), yaml.compose(text)
        flow = ours.value[0][1]
        assert (flow.value[1][0].start_mark.line, flow.value[1][0].start_mark.column) == (0, 14)
        key = ours.value[1][0]
        assert (key.start_mark.line, key.start_mark.column) == (1, 0)
        assert [mark(n.start_mark)[0] for n in walk(ours)] == [
            mark(n.start_mark)[0] for n in walk(theirs)
        ]
        assert [mark(n.end_mark)[0] for n in walk(ours)] == [
            mark(n.end_mark)[0] for n in walk(theirs)
        ]

    def test_byte_order_mark_is_not_counted(self):
        # API.md, "Nodes"; SPEC Appendix B, Q12: marks as if there were no BOM.
        text = "a: b\nc: [d]\n"
        for ours, theirs in zip(walk(compose("\ufeff" + text)), walk(compose(text)), strict=True):
            assert mark(ours.start_mark) == mark(theirs.start_mark)
            assert mark(ours.end_mark) == mark(theirs.end_mark)
        same_tree(compose(("\ufeff" + text).encode()), yaml.compose(text))

    def test_mark_names_and_buffer(self):
        node = compose("a: b")
        assert node.start_mark.name == "<unicode string>"
        assert compose(b"a: b").start_mark.name == "<byte string>"
        assert node.start_mark.buffer is None and node.start_mark.pointer is None

    def test_mark_name_of_a_file(self, tmp_path):
        path = tmp_path / "doc.yays"
        path.write_text("a: b\n")
        with path.open() as ours, path.open() as theirs:
            assert compose(ours).start_mark.name == yaml.compose(theirs).start_mark.name


class TestTags:
    @pytest.mark.parametrize(
        ("text", "tag"),
        [
            ("a", STR),
            ("42", PREFIX + "int"),
            ("3.14", PREFIX + "float"),
            ("true", PREFIX + "bool"),
            ("yes", STR),  # PyYAML: bool (SPEC §11.3)
            ("null", NULL),
            ("Null", NULL),
            ("NULL", NULL),
            ("~", NULL),
            ('"null"', STR),  # quoted: a string (SPEC §2.2)
            ("'~'", STR),
            ("nil", STR),
        ],
    )
    def test_root_scalar_tags(self, text, tag):
        assert compose(text).tag == tag

    def test_empty_value_is_null(self):
        ((_, value),) = compose("a:\n").value
        assert value.tag == NULL and value.value == "" and value.style is None

    def test_keys_have_the_tags_of_their_types(self):
        node = compose("null: a\n200: c\ntrue: d\n'200': e\n")
        assert [k.tag for k, _ in node.value] == [
            NULL,
            PREFIX + "int",
            PREFIX + "bool",
            STR,
        ]

    def test_base_loader_gives_strings(self):
        node = yays.compose("1: null\nb:\n", yays.BaseLoader)
        assert {n.tag for pair in node.value for n in pair} == {STR}

    def test_null_tagged_value_keeps_its_text(self):
        # API.md, "Nodes", value: the text even when tagged null.
        node = compose("a: ~\nb: NULL\n")
        assert [(v.tag, v.value) for _, v in node.value] == [(NULL, "~"), (NULL, "NULL")]

    def test_collection_tags(self):
        node = compose("a: [x]\nb: {c: d}\n")
        assert node.tag == MAP
        assert [v.tag for _, v in node.value] == [SEQ, MAP]

    def test_styles(self):
        node = compose("a: p\nb: 's'\nc: \"d\"\nd: |\n  l\ne: >\n  f\n")
        assert [v.style for _, v in node.value] == [None, "'", '"', "|", ">"]

    def test_scalar_value_is_decoded(self):
        node = compose("a: \"x\\ty\"\nb: 'it''s'\nc: >-\n  one\n  two\n")
        assert [v.value for _, v in node.value] == ["x\ty", "it's", "one two"]


class TestAcceptsAndReportsAsLoad:
    @pytest.mark.parametrize(
        "text",
        [
            "&a x",
            "a: !tag b",
            "a: b\n---\nc: d",
            "? a\n: b",
            "a: 1\na: 2",  # duplicate key: PyYAML's compose accepts it (API.md, "Raises")
            "",
            "a: 'x",
            b"a: \xff",  # ReaderError
        ],
    )
    def test_same_errors_as_load(self, text):
        with pytest.raises(yays.YAMLError) as loaded:
            load(text)
        with pytest.raises(type(loaded.value)) as composed:
            compose(text)
        assert str(composed.value) == str(loaded.value)

    def test_bad_encoding_is_a_reader_error(self):
        with pytest.raises(yays.ReaderError):
            compose(b"a: \xff")

    def test_duplicate_key_is_a_constructor_error(self):
        with pytest.raises(yays.ConstructorError, match="duplicate key"):
            compose("a: 1\na: 2")

    @pytest.mark.parametrize("function", ["compose", "compose_all"])
    def test_yaml11_differences_are_reported_once(self, function):
        # API.md, "Warns and logs": as safe_load (SPEC §11.3).
        text = "a: 0777\nb: yes\n2026-12-22: c\n"
        with reports() as (loaded_warnings, loaded_records):
            yays.safe_load(text)
        with reports() as (caught, records):
            list(yays.compose_all(text)) if function == "compose_all" else yays.compose(text)
        assert not caught and not loaded_warnings
        assert [r.yaml11 for r in records] == [r.yaml11 for r in loaded_records]
        assert len(records) == 3

    def test_surrogate_pairs_are_reported(self):
        text = 'a: "\\ud83d\\ude00"'
        with reports() as (caught, records):
            node = yays.compose(text)
        assert node.value[0][1].value == "\U0001f600"
        assert [w.category for w in caught] == [yays.SurrogatePairWarning]
        assert caught[0].filename == __file__
        assert records[0].surrogate_pair.code_point == 0x1F600

    def test_surrogate_pairs_can_be_errors(self):
        # API.md, "compose": allow_surrogate_pairs as for safe_load (SPEC §11.5).
        text = 'a: "\\ud83d\\ude00"'
        with pytest.raises(yays.ScannerError) as loaded:
            yays.safe_load(text, allow_surrogate_pairs=False)
        with pytest.raises(yays.ScannerError) as composed:
            yays.compose(text, allow_surrogate_pairs=False)
        assert str(composed.value) == str(loaded.value)
        with pytest.raises(yays.ScannerError):
            list(yays.compose_all(text, allow_surrogate_pairs=False))


class TestFunctions:
    @pytest.mark.parametrize("loader", LOADERS)
    def test_every_loader_composes(self, loader):
        node = yays.compose("a: b", Loader=loader)
        assert isinstance(node, yays.MappingNode)
        assert yays.compose("a: b", loader).value[0][1].value == "b"

    def test_default_loader(self):
        assert isinstance(yays.compose("- a"), yays.SequenceNode)

    def test_compose_all_yields_one_node(self):
        generator = yays.compose_all("a: b")
        assert inspect.isgenerator(generator)
        nodes = list(generator)
        assert len(nodes) == 1 and isinstance(nodes[0], yays.MappingNode)

    @pytest.mark.parametrize("loader", LOADERS)
    def test_compose_all_takes_a_loader(self, loader):
        (node,) = yays.compose_all("- a", Loader=loader)
        assert isinstance(node, yays.SequenceNode)
        (node,) = yays.compose_all("- a", loader)
        assert isinstance(node, yays.SequenceNode)

    @pytest.mark.parametrize("text", ["&a x", "a: x\na: y", ""])
    def test_compose_all_errors_as_load_all(self, text):
        with pytest.raises(yays.YAMLError) as loaded:
            list(yays.safe_load_all(text))
        with pytest.raises(type(loaded.value)) as composed:
            list(yays.compose_all(text))
        assert str(composed.value) == str(loaded.value)

    def test_compose_all_rejects_multiple_documents(self):
        with pytest.raises(yays.YAMLError, match="multiple documents"):
            list(yays.compose_all("a\n---\nb"))

    def test_streams(self, tmp_path):
        path = tmp_path / "doc.yays"
        path.write_bytes(b"a: b\n")
        with path.open() as text, path.open("rb") as binary:
            assert compose(text).value[0][1].value == "b"
            assert compose(binary).value[0][1].value == "b"
            assert compose(b"a: b").value[0][1].value == "b"


class TestLoaderMethods:
    @pytest.mark.parametrize("loader", LOADERS)
    def test_get_single_node(self, loader):
        reader = loader("a: b")
        assert reader.check_node() is True
        node = reader.get_single_node()
        assert isinstance(node, yays.MappingNode)
        assert reader.check_node() is False
        assert reader.check_data() is False
        with pytest.raises(ValueError, match="one document"):
            reader.get_single_node()
        with pytest.raises(ValueError, match="one document"):
            reader.get_single_data()
        reader.dispose()

    def test_get_node(self):
        reader = yays.SafeLoader("- x")
        assert isinstance(reader.get_node(), yays.SequenceNode)
        assert reader.check_node() is False

    def test_data_then_node(self):
        reader = yays.SafeLoader("x")
        assert reader.get_single_data() == "x"
        assert reader.check_node() is False
        with pytest.raises(ValueError, match="one document"):
            reader.get_node()

    def test_loader_surrogate_pairs_keyword(self):
        reader = yays.SafeLoader('"\\ud83d\\ude00"', allow_surrogate_pairs=False)
        with pytest.raises(yays.ScannerError):
            reader.get_single_node()


class TestNodeClasses:
    def test_public_names(self):
        from yays import nodes

        names = {"Node", "ScalarNode", "CollectionNode", "SequenceNode", "MappingNode"}
        # DESIGN.md: yays.nodes holds only the public classes.
        assert set(nodes.__all__) == names
        for name in names:
            assert getattr(nodes, name) is getattr(yays, name)
            assert name in yays.__all__

    def test_hierarchy_and_ids(self):
        assert issubclass(yays.ScalarNode, yays.Node)
        assert issubclass(yays.CollectionNode, yays.Node)
        assert issubclass(yays.SequenceNode, yays.CollectionNode)
        assert issubclass(yays.MappingNode, yays.CollectionNode)
        assert yays.ScalarNode.id == "scalar"
        assert yays.SequenceNode.id == "sequence"
        assert yays.MappingNode.id == "mapping"

    def test_constructors_and_defaults(self):
        scalar = yays.ScalarNode(STR, "v")
        assert (scalar.start_mark, scalar.end_mark, scalar.style) == (None, None, None)
        seq = yays.SequenceNode(SEQ, [scalar], flow_style=True)
        assert seq.value == [scalar] and seq.flow_style is True
        mapping = yays.MappingNode(MAP, [(scalar, seq)])
        assert mapping.flow_style is None
        node = yays.Node(STR, "v", None, None)
        assert node.value == "v"

    def test_repr_as_pyyaml(self):
        assert repr(yays.ScalarNode(STR, "a")) == repr(yaml.ScalarNode(STR, "a"))
        inner = [(yays.ScalarNode(STR, "k"), yays.ScalarNode(STR, "v"))]
        theirs = [(yaml.ScalarNode(STR, "k"), yaml.ScalarNode(STR, "v"))]
        assert repr(yays.MappingNode(MAP, inner)) == repr(yaml.MappingNode(MAP, theirs))

    def test_equality_is_identity(self):
        # API.md, "Nodes", Equality: as PyYAML's.
        a, b = yays.ScalarNode(STR, "x"), yays.ScalarNode(STR, "x")
        assert a != b and a == a
        a.value = "y"
        assert a.value == "y"


# Arguments as PyYAML's class methods take them.
HOOK_ARGS = {
    "add_constructor": ("!x", None),
    "add_multi_constructor": ("!x", None),
    "add_implicit_resolver": ("!x", None, None),
    "add_path_resolver": ("!x", ["a"], dict),
    "add_representer": (object, None),
    "add_multi_representer": (object, None),
}


class TestNotSupported:
    @pytest.mark.parametrize("name", ["scan", "parse", "emit", "serialize", "serialize_all"])
    def test_low_level_functions(self, name):
        # DESIGN.md, "No extension hooks, and `compose` as the only low-level API".
        node = yays.ScalarNode(STR, "a")
        args = {"scan": ("a: b",), "parse": ("a: b",), "emit": ([],)}.get(
            name, (node,) if name == "serialize" else ([node],)
        )
        assert name in yays.__all__
        with pytest.raises(NotImplementedError, match="not supported"):
            getattr(yays, name)(*args)

    @pytest.mark.parametrize(
        ("name", "kwds"),
        [
            ("scan", {"Loader": yays.SafeLoader}),
            ("parse", {"Loader": yays.SafeLoader}),
            ("emit", {"stream": None, "Dumper": yays.SafeDumper, "indent": 2}),
            ("serialize", {"stream": None, "Dumper": yays.SafeDumper, "indent": 2}),
            ("serialize_all", {"stream": None, "Dumper": yays.SafeDumper, "indent": 2}),
        ],
    )
    def test_low_level_functions_take_pyyaml_keywords(self, name, kwds):
        with pytest.raises(NotImplementedError, match="not supported"):
            getattr(yays, name)("a: b", **kwds)

    @pytest.mark.parametrize(
        "name",
        ["Token", "ScalarToken", "Event", "ScalarEvent", "YAMLObject", "YAMLObjectMetaclass"],
    )
    def test_token_and_event_classes_do_not_exist(self, name):
        # API.md, "Not supported".
        assert not hasattr(yays, name)

    @pytest.mark.parametrize("loader", LOADERS)
    @pytest.mark.parametrize(
        "name",
        ["add_constructor", "add_multi_constructor", "add_implicit_resolver", "add_path_resolver"],
    )
    def test_loader_class_hooks(self, loader, name):
        with pytest.raises(NotImplementedError, match="not supported"):
            getattr(loader, name)(*HOOK_ARGS[name])

    @pytest.mark.parametrize("dumper", DUMPERS)
    @pytest.mark.parametrize(
        "name",
        [
            "add_representer",
            "add_multi_representer",
            "add_implicit_resolver",
            "add_path_resolver",
        ],
    )
    def test_dumper_class_hooks(self, dumper, name):
        with pytest.raises(NotImplementedError, match="not supported"):
            getattr(dumper, name)(*HOOK_ARGS[name])

    def test_warnings_returns_empty(self):
        # API.md, "Module attributes": PyYAML's leftover.
        assert "warnings" in yays.__all__
        assert yays.warnings() == {}
        assert yays.warnings({"YAMLLoadWarning": False}) == {}
