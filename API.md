# py-yays API Reference

The public API of py-yays: functions, classes, keyword arguments, exceptions,
warnings and log records, and how each relates to PyYAML. For a task-oriented
guide, see [USAGE.md](USAGE.md); for the internals, [ARCHITECTURE.md](ARCHITECTURE.md).

**Status: in development.** Phase 1 is implemented on `develop`; there is no
release yet. Items marked **Proposed** are implemented as described but may still
change; they are tracked in `yays-project/py-yays/TODO.md`.

**Import name.** The import package is `yays`. This document writes it as
`yaml`, which is how code switching from PyYAML would import it
(`import yays as yaml`).

## At a glance

| PyYAML | py-yays |
|--------|--------|
| `safe_load`, `load`, `full_load`, `unsafe_load` and their `*_all` forms | Supported. All load YAYS the same way. |
| `safe_dump`, `dump` and their `*_all` forms | Supported, with the keyword differences below. |
| Loader and Dumper classes, including the `C*` names | Supported. All variants behave the same. |
| Exception classes | Same names and hierarchy. |
| `add_implicit_resolver`, `add_path_resolver` | Not supported. |
| `add_constructor`, `add_representer` and their `multi` forms | Not supported. |
| `YAMLObject` | Not supported. |
| `scan`, `parse`, `compose`, `emit`, `serialize` | Not supported; `compose` and `compose_all` are planned (Phase 2), returning PyYAML-shaped nodes. |
| `warnings()` | Planned (Phase 2): returns `{}`, as PyYAML's leftover does. |
| — | New: `CastWarning`, `SurrogatePairWarning`, the `allow_surrogate_pairs`, `mode` and `quote_typed_strings` keywords. |

## Loading

### `safe_load(stream, *, allow_surrogate_pairs=True)`

Parses one YAYS document and returns it as Python data.

- **stream**: a `str`, `bytes` (UTF-8, with or without a byte order mark), or a
  file object opened in text or binary mode.
- **allow_surrogate_pairs**: if `False`, a `\u` surrogate
  pair in a double-quoted scalar is an error instead of a reported character
  (SPEC §11.5).
- **Returns** `dict` (keys in document order), `list`, `str` or `None`, nested.
  Every scalar is a `str` except null (`null`, `Null`, `NULL`, `~` or empty, when
  plain and not a key), which is `None`. Keys are always `str`.
- **Raises** a `YAMLError` subclass if the input is not a YAYS document. No data
  is returned in that case.
- **Warns** `CastWarning` once if any scalar would have been a boolean, integer or
  float in YAML 1.2, and `SurrogatePairWarning` once if any surrogate pair was
  combined. Each one is also logged (see [Logging](#logging)).

### `load(stream, Loader, *, allow_surrogate_pairs=True)`

As `safe_load`. `Loader` is required, as in PyYAML 6. Every Loader class loads
YAYS the same way, because a YAYS document has nothing unsafe to
construct.

### `full_load(stream)`, `unsafe_load(stream)`

The same as `safe_load`. They exist so existing code keeps working.

### `safe_load_all`, `load_all`, `full_load_all`, `unsafe_load_all`

Return a generator, as in PyYAML. A YAYS stream holds exactly one document, so it
yields exactly one value. A stream with more than one document is an error.

## Dumping

### `safe_dump(data, stream=None, **kwds)`

Writes `data` as one YAYS document.

- **Returns** a `str` if `stream` is `None` and no `encoding` is given, `bytes` if
  `encoding` is given, or `None` after writing to `stream`.
- **Raises** `RepresenterError` for input that cannot be written (see below), and
  `ValueError` for keyword values YAYS cannot honor.
- **Warns** `CastWarning` once if any value or key was cast, and logs each cast.

### `dump(data, stream=None, Dumper=Dumper, **kwds)`

As `safe_dump`. Every Dumper class writes YAYS the same way.

### `safe_dump_all(documents, stream=None, **kwds)`, `dump_all(...)`

`documents` must hold exactly one item, since a YAYS stream holds exactly one
document. None raises `ValueError`, and more than one `NotImplementedError`
(DESIGN.md, "More than one document is not implemented").

### Accepted data

| Python type | Written as | Cast reported |
|-------------|------------|---------------|
| `str` | string | no |
| `int` | its decimal string, e.g. `8080` | yes |
| `float` | `repr(value)`, e.g. `3.14`, `1e+100`, `nan`, `inf`, `-inf` | yes |
| `bool` | `true` or `false` | yes |
| `None` | `null` | no |
| `dict` | mapping | no |
| `list`, `tuple` | sequence | no |

- Mapping keys may be `str`, `int`, `float` or `bool`. Non-string keys are cast
  and reported like values. Other keys, including `None`, raise
  `RepresenterError`, and so do two keys that are equal after casting (`1` and
  `"1"`).
- Any other type (`Decimal`, `datetime`, `bytes`, `set`, custom classes, ...)
  raises `RepresenterError`. So do subclasses of the types above (`OrderedDict`,
  `defaultdict`, `IntEnum`, named tuples, ...), as in PyYAML's `safe_dump`
  (DESIGN.md).
- Reference cycles raise `RepresenterError`. A list or dict that appears more than
  once is written each time it appears; anchors and aliases are never written.
- Strings that contain unpaired surrogates raise `RepresenterError`.
- A key whose written form is longer than 1024 characters raises
  `RepresenterError` (SPEC §12.4 rule 6).

### Keyword arguments

PyYAML's keywords, with py-yays's treatment:

| Keyword | PyYAML default | py-yays |
|---------|----------------|--------|
| `default_flow_style` | `False` | yays mode: as PyYAML. `True` writes flow style throughout; `None` writes flow style for collections that hold only scalars. |
| `default_style` | `None` | yays mode: the preferred scalar style (`'"'`, `"'"`, `'|'`, `'>'`), used where it represents the string exactly. `'>'` writes a folded block scalar, folded at `width`, where one represents the string simply (DESIGN.md, "`default_style='>'` writes folded block scalars"), and a literal one otherwise. |
| `canonical` | `None` | Only `None` or `False`. PyYAML's canonical form uses tags and explicit keys. |
| `indent` | `None` (2) | yays mode: block indentation, as PyYAML. json mode: as `json.dumps` (`None` writes one line). |
| `width` | `None` (80) | yays mode: the line width for flow collections, as PyYAML: once a line has passed `width` columns, the next entry of a flow collection starts a new line (DESIGN.md, "Flow collections wrap at `width`"). `None`, 0, a negative value, or one of at most twice the indentation, means 80; `float("inf")` never wraps. Plain and quoted scalars are never broken, since YAYS keeps them single-line (SPEC §9.1-§9.3); folded block scalars (`default_style='>'`) are folded at `width`. json mode: ignored; its layout follows `indent`. |
| `allow_unicode` | `None` (false) | yays mode: as PyYAML; when false, non-ASCII characters are escaped (`\xE9`, `\U0001F600`). json mode: BMP characters as `\uHHHH`; characters above U+FFFF are written raw, since JSON can only escape them as surrogate pairs, which SPEC §12.6 rule 5 forbids (**Proposed**). |
| `line_break` | `None` | Only `None` or `"\n"`. YAYS output uses LF (SPEC §4.3). |
| `encoding` | `None` | `None` or `"utf-8"`. YAYS is UTF-8 only (SPEC §4.1). |
| `explicit_start` | `None` | yays mode: writes `---`. Not allowed in json mode. |
| `explicit_end` | `None` | yays mode: writes `...`. Not allowed in json mode. |
| `version` | `None` | Only `None`. YAYS has no directives (SPEC §6.3). |
| `tags` | `None` | Only `None` or empty. |
| `sort_keys` | `True` | Default `False`: input order, as SPEC §3.3 recommends, where PyYAML sorts. `True` sorts after casting, so mixed `int` and `str` keys sort as strings. |

py-yays's own keywords:

| Keyword | Default | Meaning |
|---------|---------|---------|
| `mode` | `"yays"` | `"yays"` or `"json"` (SPEC §12.5, §12.6). The values follow the spec's mode names. |
| `quote_typed_strings` | `False` | yays mode: quote strings that YAML 1.2 would read as a boolean, integer or float (`"8080"`, `"true"`), so other YAML tools read them as strings too (SPEC §12.5 rule 4). json mode always quotes them. |

Values outside these limits raise `ValueError`.

## Loader and Dumper classes

| Classes | py-yays |
|---------|--------|
| `BaseLoader`, `SafeLoader`, `FullLoader`, `Loader`, `UnsafeLoader` | All load YAYS the same way. Constructor: `Loader(stream, *, allow_surrogate_pairs=True)`; methods `get_single_data()` and `dispose()`. Unlike PyYAML's `BaseLoader`, which loads null as the string `"null"` or `""`, py-yays's loads it as `None`. |
| `BaseDumper`, `SafeDumper`, `Dumper` | All write YAYS the same way. Constructor: `Dumper(stream, **kwds)`, with the keywords above. |
| `CBaseLoader`, `CSafeLoader`, `CFullLoader`, `CLoader`, `CUnsafeLoader`, `CBaseDumper`, `CSafeDumper`, `CDumper` | Aliases of the classes above, so `from yaml import CSafeLoader` keeps working. py-yays has no C extension, and `__with_libyaml__` is `False`. |

## Exceptions

The same names and hierarchy as PyYAML, so existing `except` clauses work:

```text
YAMLError
├── MarkedYAMLError          problem, problem_mark, context, context_mark, note
│   ├── ScannerError
│   ├── ParserError
│   ├── ComposerError
│   └── ConstructorError
├── ReaderError
├── RepresenterError
├── EmitterError
├── SerializerError
└── ResolverError
```

- **Load:** encoding and character errors raise `ReaderError`. Other errors raise
  a `MarkedYAMLError` subclass: `ScannerError` for malformed
  scalars, escapes, block scalar headers and tabs in indentation; `ParserError`
  for document structure and excluded YAML features; `ConstructorError` for
  duplicate keys. Catch `YAMLError` or `MarkedYAMLError` to handle them all.
  Messages say which rule was broken.
- **Dump:** input that cannot be written raises `RepresenterError`.
- `Mark` has PyYAML's attributes (`name`, `index`, `line`, `column`, `buffer`,
  `pointer`). `line` and `column` are 0-based, as in PyYAML; messages show them
  1-based.

## Warnings

| Class | Issued |
|-------|--------|
| `CastWarning(UserWarning)` | Once per load or dump call that casts at least one value or key. |
| `SurrogatePairWarning(UserWarning)` | Once per load call that combines at least one surrogate pair. |

Both are attributed to the line that called py-yays. They can be filtered or
turned into errors with the `warnings` module; as an error, the call stops at the
first cast or pair. The message text is not part of the API.

## Logging

Every cast and every surrogate pair is logged at `INFO` on the package's logger,
which is named after the package: `yays`. The
message is for people and may change. The details are attributes of the log
record:

- `record.cast`, for a cast:
  - `direction`: `"load"` or `"dump"`;
  - `position`: `(line, column)`, 1-based, columns counted in code points (load);
  - `path`: a tuple of the keys and indexes from the root, e.g.
    `("servers", 0, "port")`; for a cast key, the path of its mapping (dump);
  - `is_key`: whether a key (rather than a value) was cast;
  - `value`: the scalar text (load) or the original Python value (dump);
  - `type`: the type the core schema would have given it, `"bool"`, `"int"`,
    `"float"` or `"null"` (load), or the original Python type (dump).
- `record.surrogate_pair`, for a surrogate pair:
  - `position`: of the first `\u`, as above;
  - `escape`: the escape text as written, e.g. `\ud83d\ude00`;
  - `code_point`: the resulting code point, e.g. `0x1F600`.

## Not supported

| PyYAML | Why |
|--------|-----|
| `add_implicit_resolver`, `add_path_resolver` | Resolving scalars to other types is what YAYS rules out (SPEC §11.1). They raise `NotImplementedError`. |
| The same methods on the Loader and Dumper classes: `add_constructor`, `add_multi_constructor`, `add_implicit_resolver`, `add_path_resolver` on the Loaders; `add_representer`, `add_multi_representer`, `add_implicit_resolver`, `add_path_resolver` on the Dumpers | Missing today (`AttributeError`); planned for Phase 2 to raise `NotImplementedError`, as the module-level functions do. |
| `YAMLObject`, `YAMLObjectMetaclass` | They work through tags, which YAYS does not have. They do not exist, so a class that derives from `yaml.YAMLObject` fails when it is defined. Instances of other classes are refused on dump like any other unknown type. |
| `add_constructor`, `add_multi_constructor` | Not supported. Constructors for custom tags could never run, since YAYS has no tags; constructors for standard tags would bring back typed scalars. They raise `NotImplementedError`. |
| `add_representer`, `add_multi_representer` | Not supported: the dumper writes only the accepted types, so callers convert other values first. They raise `NotImplementedError`. |
| `scan`, `parse`, `compose`, `compose_all`, `emit`, `serialize`, `serialize_all`, and the token and event classes (`ScalarToken`, `ScalarEvent`, ...) | Not supported, except `compose` and `compose_all`, planned for Phase 2 to return nodes shaped like PyYAML's (DESIGN.md, "No extension hooks, and `compose` as the only low-level API"). py-yays's parser does not produce PyYAML's tokens or events (ARCHITECTURE.md). The functions are missing today; Phase 2 makes them raise `NotImplementedError`. The token and event classes do not exist. |
| PyYAML's submodules | `yaml.resolver`, `yaml.scanner`, `yaml.composer`, `yaml.serializer`, `yaml.tokens`, `yaml.events` and `yaml.cyaml` do not exist. `yays.constructor`, `yays.representer`, `yays.parser`, `yays.reader`, `yays.emitter`, `yays.loader`, `yays.dumper`, `yays.error` and `yays.nodes` have PyYAML's module names but are internal, with other contents (`yays.nodes` becomes public in Phase 2, with PyYAML's node classes). Import public names from `yays` itself. |
| Overriding PyYAML's internal methods in a Loader or Dumper subclass (`increase_indent`, `construct_mapping`, `represent_str`, `ignore_aliases`, ...) | Has no effect: py-yays's classes do not call these methods. Use the keyword arguments instead (`indent`, ...); aliases are never written. |
| Options to `dump_all` as positional arguments | Not supported: pass them as keywords, as is usual. |

## ruamel.yaml

Phase 2. The plan is the common `YAML` object surface: `YAML(typ=..., pure=...)`
with `load`, `load_all`, `dump(data, stream)` and `dump_all`, the usual settings
as attributes (`width`, `default_flow_style`, `explicit_start`,
`allow_unicode`, `preserve_quotes`, ...), and `indent(mapping=, sequence=,
offset=)`. Its defaults are those of `safe_dump`, not ruamel.yaml's, except that
`typ="safe"` writes collections that hold only scalars in flow style, as
ruamel.yaml does (DESIGN.md); `quote_typed_strings=True` quotes typed-looking
strings as ruamel.yaml does. The default `typ` is `"rt"`, as in ruamel.yaml: it
keeps comments, key order, collection and block-scalar styles, and with
`preserve_quotes=True` quote styles, through a load and dump (DESIGN.md,
"Comments are kept by `YAML()` in round-trip mode"). `typ` accepts `"rt"`,
`"safe"`, `"base"`, `"unsafe"` and `"full"`; those other than `"rt"` all behave
as `"safe"`, unlike ruamel.yaml's `base`.

## Module attributes

- `__version__`: py-yays's version.
- `__with_libyaml__`: always `False`.

Python 3.12 or later is required (DESIGN.md).
