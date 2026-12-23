# SPDX-License-Identifier: LGPL-3.0-or-later
"""The PyYAML-compatible surface (API.md)."""

from __future__ import annotations

import doctest
import importlib.metadata
import importlib.resources
import io
import json
import pathlib
import re
import shutil
import subprocess
import sys
import warnings

import pytest

import yays
from helpers import load, reports, typed

yaml = pytest.importorskip("yaml")

LOADERS = [
    yays.BaseLoader,
    yays.SafeLoader,
    yays.FullLoader,
    yays.Loader,
    yays.UnsafeLoader,
    yays.CBaseLoader,
    yays.CSafeLoader,
    yays.CFullLoader,
    yays.CLoader,
    yays.CUnsafeLoader,
]
DUMPERS = [
    yays.BaseDumper,
    yays.SafeDumper,
    yays.Dumper,
    yays.CBaseDumper,
    yays.CSafeDumper,
    yays.CDumper,
]

ROOT = pathlib.Path(__file__).parent.parent

pytestmark = pytest.mark.filterwarnings("ignore::yays.CastWarning")


class TestLoading:
    @pytest.mark.parametrize("loader", LOADERS)
    def test_every_loader_loads_yays(self, loader):
        if issubclass(loader, yays.SafeLoader):
            assert yays.load("a: 1\nb: null", loader) == {"a": 1, "b": None}
        else:  # test_base_loader
            assert yays.load("a: 1\nb: null", loader) == {"a": "1", "b": "null"}

    def test_base_loader(self):
        """As PyYAML's: every scalar is its text (SPEC §11.1)."""
        text = "1: 0x1F\n'q': ~\nn:\nt: [true, yes, 2026-12-22, 'x', \"\\t\", {.5: 1e3}]\n"
        with reports() as (caught, records):
            data = yays.load(text, yays.BaseLoader)
        assert data == yaml.load(text, yaml.BaseLoader)
        assert data["1"] == "0x1F" and data["n"] == ""
        assert not caught and not records

    @pytest.mark.parametrize(
        ("text", "match"),
        [
            ("1: a\n01: b", r"duplicate key 1 \(SPEC §3\.2\)"),
            ("null: a\n~: b", r"duplicate key None \(SPEC §3\.2\)"),
            ("1: a\nx: b\n'1': c", r"same string '1' \(SPEC §11\.1\)"),
        ],
    )
    def test_base_loader_rejects(self, text, match):
        for function in (yays.load, yays.compose):
            with pytest.raises(yays.ConstructorError, match=match):
                function(text, yays.BaseLoader)
        # Different keys in YAYS and as text, though equal in Python.
        assert yays.load("1: a\ntrue: b", yays.BaseLoader) == {"1": "a", "true": "b"}

    def test_loader_is_required(self):
        with pytest.raises(TypeError):
            yays.load("a: b")  # type: ignore[call-arg]

    def test_full_and_unsafe_load(self):
        assert yays.full_load("a: 1") == yays.unsafe_load("a: 1") == {"a": 1}

    def test_load_all_yields_one_document(self):
        assert list(yays.safe_load_all("a: b")) == [{"a": "b"}]
        assert list(yays.load_all("- x", yays.SafeLoader)) == [["x"]]
        assert list(yays.full_load_all("x")) == list(yays.unsafe_load_all("x")) == ["x"]

    def test_load_all_rejects_multiple_documents(self):
        with pytest.raises(yays.YAMLError, match="multiple documents"):
            list(yays.safe_load_all("a\n---\nb"))

    def test_loader_protocol(self):
        loader = yays.SafeLoader(io.StringIO("k: v"))
        assert loader.check_data()
        assert loader.get_data() == {"k": "v"}
        assert not loader.check_data()
        loader.dispose()

    def test_no_partial_data(self):
        # SPEC §11.4 rule 3.
        with pytest.raises(yays.YAMLError):
            yays.safe_load("a: 1\nb: [2, 3\n")


class TestDumping:
    @pytest.mark.parametrize("dumper", DUMPERS)
    def test_every_dumper_writes_yays(self, dumper):
        assert yays.dump({"a": [1]}, Dumper=dumper) == "a:\n- 1\n"

    def test_dump_all_needs_exactly_one_document(self):
        # SPEC §6.1, §6.5; DESIGN.md, "More than one document is not implemented".
        assert yays.safe_dump_all([{"a": 1}]) == "a: 1\n"
        assert yays.dump_all(iter(["x"])) == "x\n"
        with pytest.raises(ValueError, match=r"exactly one document"):
            yays.dump_all([])

    @pytest.mark.parametrize("name", ["dump_all", "safe_dump_all"])
    def test_dump_all_more_than_one_document_is_not_implemented(self, name):
        with pytest.raises(NotImplementedError, match=r"more than one document"):
            getattr(yays, name)([1, 2])

    def test_dumper_class_protocol(self):
        stream = io.StringIO()
        dumper = yays.SafeDumper(stream, mode="json")
        dumper.open()
        dumper.represent([1])
        dumper.close()
        dumper.dispose()
        assert stream.getvalue() == "[1]\n"
        with pytest.raises(ValueError):
            dumper.represent([2])

    def test_pyyaml_positional_dumper_arguments(self):
        stream = io.StringIO()
        yays.SafeDumper(stream, None, True).represent({"a": [1]})
        assert stream.getvalue() == "{a: [1]}\n"


class TestErrors:
    def test_hierarchy(self):
        assert issubclass(yays.MarkedYAMLError, yays.YAMLError)
        for cls in (yays.ScannerError, yays.ParserError, yays.ComposerError, yays.ConstructorError):
            assert issubclass(cls, yays.MarkedYAMLError)
        for cls in (
            yays.ReaderError,
            yays.RepresenterError,
            yays.EmitterError,
            yays.SerializerError,
            yays.ResolverError,
        ):
            assert issubclass(cls, yays.YAMLError)
        assert issubclass(yays.CastWarning, UserWarning)
        assert issubclass(yays.SurrogatePairWarning, UserWarning)

    def test_marks_are_zero_based_and_messages_one_based(self):
        with pytest.raises(yays.MarkedYAMLError) as info:
            yays.safe_load("a: 1\nb: &x c")
        mark = info.value.problem_mark
        assert (mark.name, mark.line, mark.column, mark.index) == ("<unicode string>", 1, 3, 8)
        assert str(info.value).endswith('  in "<unicode string>", line 2, column 4')

    def test_byte_input_name(self):
        with pytest.raises(yays.YAMLError, match="<byte string>"):
            yays.safe_load(b"a: &x b")


class TestModule:
    def test_attributes(self):
        assert yays.__with_libyaml__ is False

    def test_version_is_the_installed_one(self):
        # pbr takes it from the git tags (RELEASING.md, "Versions").
        try:
            expected = importlib.metadata.version("yays")
        except importlib.metadata.PackageNotFoundError:
            expected = "0+unknown"
        assert yays.__version__ == expected

    def test_version_when_not_installed(self, tmp_path):
        shutil.copytree(ROOT / "yays", tmp_path / "yays")
        # -S leaves out site-packages, where the installed package's metadata is.
        command = [sys.executable, "-S", "-c", "import yays; print(yays.__version__)"]
        result = subprocess.run(command, cwd=tmp_path, capture_output=True, text=True, check=True)
        assert result.stdout == "0+unknown\n"

    def test_is_typed(self):
        # Type checkers use the annotations only with this marker (PEP 561).
        assert importlib.resources.files(yays).joinpath("py.typed").is_file()

    @pytest.mark.parametrize("name", ["add_implicit_resolver", "add_path_resolver"])
    def test_resolvers_are_not_supported(self, name):
        with pytest.raises(NotImplementedError, match="not supported"):
            getattr(yays, name)("!x", None, None)

    @pytest.mark.parametrize(
        "name",
        ["add_constructor", "add_multi_constructor", "add_representer", "add_multi_representer"],
    )
    def test_extension_hooks_are_not_supported(self, name):
        # DESIGN.md, "No extension hooks, and `compose` as the only low-level API".
        assert name in yays.__all__
        with pytest.raises(NotImplementedError, match="not supported"):
            getattr(yays, name)("!x", None)

    def test_all_names_exist(self):
        for name in yays.__all__:
            assert hasattr(yays, name), name


@pytest.mark.parametrize(("name", "examples"), [("USAGE.md", 5), ("README.md", 2)])
def test_document_examples(name, examples):
    """The ``>>>`` examples in USAGE.md and README.md run as written."""
    path = ROOT / name
    # Blank out the code fences so they are not read as expected output.
    text = re.sub(r"^```.*$", "", path.read_text(encoding="utf-8"), flags=re.MULTILINE)
    test = doctest.DocTestParser().get_doctest(text, {"yaml": yays}, name, str(path), 0)
    runner = doctest.DocTestRunner(optionflags=doctest.ELLIPSIS)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", yays.CastWarning)
        result = runner.run(test)
    assert result.attempted >= examples
    assert result.failed == 0


def test_readme_links_work_on_pypi():
    """PyPI shows README.md, where a relative link leads nowhere."""
    targets = re.findall(r"\]\(([^)]+)\)", (ROOT / "README.md").read_text(encoding="utf-8"))
    assert targets
    assert [target for target in targets if not target.startswith("https://")] == []


def test_loads_json():
    """USAGE.md, "Reading JSON": a JSON text is a YAYS document."""
    text = '{"a": [1, true, null, "x"], "b": {"c": -2.5e3}, "d": ""}'
    assert load(text) == {"a": [1, True, None, "x"], "b": {"c": -2500.0}, "d": ""}
    assert typed(load(text)) == typed(json.loads(text))
