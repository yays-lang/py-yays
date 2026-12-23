# py-yays API Reference

The public API of py-yays: functions, classes, keyword arguments, exceptions,
warnings and log records, and how each relates to PyYAML. For a task-oriented
guide, see [USAGE.md](USAGE.md); for the internals, [ARCHITECTURE.md](ARCHITECTURE.md).

**Status: beta.** This document describes the version it comes with, which implements
YAYS `0.1.x`. Items marked **Proposed** are implemented as described but may still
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
| `add_constructor`, `add_representer` and their `multi` forms, also as methods of the Loader and Dumper classes | Not supported. |
| `YAMLObject` | Not supported. |
| `compose`, `compose_all` and the node classes | Supported, with PyYAML's node shapes; scalars get the tags of YAYS's types. |
| `scan`, `parse`, `emit`, `serialize`, `serialize_all` | Not supported; they raise `NotImplementedError`. |
| `warnings()` | Supported: returns `{}`, as PyYAML's leftover does. |
| ruamel.yaml's `YAML` | Supported for the common uses: see [ruamel.yaml](#ruamelyaml). |
| — | New: `CastWarning`, `SurrogatePairWarning`, the `allow_surrogate_pairs` and `mode` keywords. |

## Loading

### `safe_load(stream, *, allow_surrogate_pairs=True)`

Parses one YAYS document and returns it as Python data.

- **stream**: a `str`, `bytes` (UTF-8, with or without a byte order mark), or a
  file object opened in text or binary mode.
- **allow_surrogate_pairs**: if `False`, a `\u` surrogate
  pair in a double-quoted scalar is an error instead of a reported character
  (SPEC §11.5).
- **Returns** `dict` (keys in document order), `list`, `str`, `int`, `float`, `bool` or
  `None`, nested. Plain scalars, keys included, have the types of SPEC §11.2 (USAGE.md,
  "Loading"); quoted and block scalars are `str`.
- **Raises** a `YAMLError` subclass if the input is not a YAYS document, and
  `ConstructorError` for what Python cannot hold: a finite number too large for a
  `float` (`1e999`), an `int` with more digits than `sys.get_int_max_str_digits()`, and a
  mapping with two keys that Python treats as one (`1` and `true`). No data is
  returned in that case.
- **Warns** `SurrogatePairWarning` once if any surrogate pair was combined. Each one is
  logged, and so is each scalar that YAML 1.1 reads differently (see
  [Logging](#logging)).

### `load(stream, Loader, *, allow_surrogate_pairs=True)`

As `safe_load`. `Loader` is required, as in PyYAML 6. Every Loader class loads
YAYS the same way, because a YAYS document has nothing unsafe to
construct, except `BaseLoader`, which loads every scalar as a string, as PyYAML's does
(see [Loader and Dumper classes](#loader-and-dumper-classes)).

### `full_load(stream)`, `unsafe_load(stream)`

The same as `safe_load`. They exist so existing code keeps working.

### `safe_load_all`, `load_all`, `full_load_all`, `unsafe_load_all`

Return a generator, as in PyYAML. A YAYS stream holds exactly one document, so it
yields exactly one value. A stream with more than one document is an error.

## Composing

### `compose(stream, Loader=Loader, *, allow_surrogate_pairs=True)`

Parses one YAYS document and returns its root node, without building Python
data, as PyYAML's `compose` does. Use it when the positions of values matter,
for example to point a user at the line of a bad setting.

- **stream** and **allow_surrogate_pairs** as for `safe_load`; **Loader** any
  Loader class. They all behave the same except `BaseLoader`, with which
  `compose` accepts, rejects and reports what `load(stream, BaseLoader)` does.
- **Returns** a `MappingNode`, `SequenceNode` or `ScalarNode` (see
  [Nodes](#nodes)).
- **Raises** exactly what `load` raises for the same input and Loader, including
  `ConstructorError` for a duplicate key, which PyYAML's `compose` accepts: a
  document with a duplicate key is not a YAYS document (SPEC §3.2), and
  `compose` accepts exactly the documents `load` does.
- **Warns and logs** exactly as `load` does for the same input and Loader.

### `compose_all(stream, Loader=Loader, *, allow_surrogate_pairs=True)`

A generator, as in PyYAML. It yields exactly one node; a stream with more than
one document is an error, as for `load_all`.

### Nodes

The classes of PyYAML's `yaml.nodes`, importable from `yays.nodes` and from
`yays` itself:

| Class | Constructor | `id` |
|-------|-------------|------|
| `Node` | `Node(tag, value, start_mark, end_mark)` | |
| `ScalarNode(Node)` | `ScalarNode(tag, value, start_mark=None, end_mark=None, style=None)` | `"scalar"` |
| `CollectionNode(Node)` | `CollectionNode(tag, value, start_mark=None, end_mark=None, flow_style=None)` | |
| `SequenceNode(CollectionNode)` | as `CollectionNode` | `"sequence"` |
| `MappingNode(CollectionNode)` | as `CollectionNode` | `"mapping"` |

`repr()` is PyYAML's (`ScalarNode(tag='tag:yaml.org,2002:str', value='a')`).

- **`value`**: for a `ScalarNode`, the scalar's text (`str`), with escapes
  decoded and block scalars folded and chomped, even when it is tagged null
  (`'~'`, `'null'`, `''`); for a `SequenceNode`, a
  list of nodes; for a `MappingNode`, a list of `(key_node, value_node)`
  tuples, in document order.
- **`tag`**: `tag:yaml.org,2002:` and the node's type, `map`, `seq`, `str`, `int`,
  `float`, `bool` or `null`, as `safe_load` types it, keys included. PyYAML gives other
  tags to YAML 1.1 forms (`yes` is a `bool` there and a `str` here). With
  `Loader=BaseLoader`, every scalar is a `str`.
- **`style`** (scalars): `None` for plain and empty scalars, `"'"`, `'"'`,
  `"|"` or `">"` otherwise, as PyYAML.
- **`flow_style`** (collections): `True` for `[...]` and `{...}`, `False` for
  block collections, and `None` for a block sequence at the indentation of its
  key (`a:` then `- x` in the same column), as PyYAML gives it.
- **`start_mark`, `end_mark`**: `Mark`s (see [Exceptions](#exceptions)) with
  `index`, `line` and `column` 0-based and counted in code points, as in the
  `Mark` of an error; `name` as PyYAML's (`<unicode string>`, `<byte string>`,
  `<file>` or the file's name). `buffer` and `pointer` are `None`. They are
  where PyYAML puts them:
  - a plain or quoted scalar: from its first character (the opening quote) to
    just after its last (the closing quote);
  - an empty value: both just after its `:` or `-`;
  - a block scalar: from its `|` or `>` to the start of the line after the
    last line it takes up, which includes its trailing blank lines whatever
    its chomping, but not a comment line after them; at the end of a stream
    with no final line break, the end of the stream;
  - a flow collection: from its `[` or `{` to just after its `]` or `}`;
  - a block collection: from its first key or `-` to the start of what follows
    it, skipping comment and blank lines: the next key or `-`, the `...`
    marker, or the end of the stream.

  For every document that both py-yays and PyYAML accept, the marks equal
  PyYAML's, with two exceptions: a leading byte order mark is not counted
  (SPEC Q12), and U+0085, U+2028 and U+2029, which PyYAML counts as line
  breaks, are content in YAYS (SPEC §4.3), so lines and columns after one
  differ (indexes do not).
- **Equality**: nodes compare by identity, as PyYAML's do. Their attributes
  are plain and can be changed.

## Dumping

### `safe_dump(data, stream=None, **kwds)`

Writes `data` as one YAYS document.

- **Returns** a `str` if `stream` is `None` and no `encoding` is given, `bytes` if
  `encoding` is given, or `None` after writing to `stream`.
- **Raises** `RepresenterError` for input that cannot be written (see below), and
  `ValueError` for keyword values YAYS cannot honor.
- **Warns** `CastWarning` once if any key was cast (json mode only), and logs each
  cast.

### `dump(data, stream=None, Dumper=Dumper, **kwds)`

As `safe_dump`. Every Dumper class writes YAYS the same way.

### `safe_dump_all(documents, stream=None, **kwds)`, `dump_all(...)`

`documents` must hold exactly one item, since a YAYS stream holds exactly one
document. None raises `ValueError`, and more than one `NotImplementedError`
(DESIGN.md, "More than one document is not implemented").

### Accepted data

| Python type | Written as |
|-------------|------------|
| `str` | string |
| `int` | its decimal digits, e.g. `8080` |
| `float` | the digits of `repr(value)`, with `.0` where YAML 1.1 needs it: `3.14`, `100.0`, `1.0e+100`; `.nan`, `.inf` and `-.inf` |
| `bool` | `true` or `false` |
| `None` | `null` |
| `dict` | mapping |
| `list`, `tuple` | sequence |

- Mapping keys may be `str`, `int`, `float`, `bool` or `None`, and keep their types: `1`
  is written `1:` and `"1"` is written `'1':`. Other keys raise `RepresenterError`.
- A string that would load as another type is quoted (`'8080'`, `'true'`), and so is one
  that YAML 1.1 would type (`'yes'`, `'2026-12-22'`), as in PyYAML.
- In json mode numbers, booleans and null are JSON's own. A number or boolean key is
  cast to a string (`"1"`, `"true"`) and reported; two keys that become the same string
  (`1` and `"1"`) raise `RepresenterError`, and so do a `None` key, infinities and NaN
  (SPEC §12.6 rules 3 and 8).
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
| `default_style` | `None` | yays mode: the preferred scalar style (`'"'`, `"'"`, `'|'`, `'>'`), used for strings, where it represents the string exactly; numbers, booleans and null stay plain, so that they keep their types. `'>'` writes a folded block scalar, folded at `width`, where one represents the string simply (DESIGN.md, "`default_style='>'` writes folded block scalars"), and a literal one otherwise. |
| `canonical` | `None` | Only `None` or `False`. PyYAML's canonical form uses tags and explicit keys. |
| `indent` | `None` (2) | yays mode: block indentation, as PyYAML. json mode: as `json.dumps` (`None` writes one line). |
| `width` | `None` (80) | yays mode: the line width for flow collections, as PyYAML: once a line has passed `width` columns, the next entry of a flow collection starts a new line (DESIGN.md, "Flow collections wrap at `width`"). `None`, 0, a negative value, or one of at most twice the indentation, means 80; `float("inf")` never wraps. Plain and quoted scalars are never broken (SPEC §12.5 rule 6); folded block scalars (`default_style='>'`) are folded at `width`. json mode: ignored; its layout follows `indent`. |
| `allow_unicode` | `None` (false) | yays mode: as PyYAML; when false, non-ASCII characters are escaped (`\xE9`, `\U0001F600`). json mode: BMP characters as `\uHHHH`; characters above U+FFFF are written raw, since JSON can only escape them as surrogate pairs, which SPEC §12.6 rule 5 forbids (**Proposed**). |
| `line_break` | `None` | Only `None` or `"\n"`. YAYS output uses LF (SPEC §4.3). |
| `encoding` | `None` | `None` or `"utf-8"`. YAYS is UTF-8 only (SPEC §4.1). |
| `explicit_start` | `None` | yays mode: writes `---`. Not allowed in json mode. |
| `explicit_end` | `None` | yays mode: writes `...`. Not allowed in json mode. |
| `version` | `None` | Only `None`. YAYS has no directives (SPEC §6.3). |
| `tags` | `None` | Only `None` or empty. |
| `sort_keys` | `True` | Default `False`: input order, as SPEC §3.3 recommends, where PyYAML sorts. `True` sorts by the keys' values, or, where Python cannot compare them (`int` and `str`), by the text they are written as. |

py-yays's own keywords:

| Keyword | Default | Meaning |
|---------|---------|---------|
| `mode` | `"yays"` | `"yays"` or `"json"` (SPEC §12.5, §12.6). The values follow the spec's mode names. |

Values outside these limits raise `ValueError`.

## Loader and Dumper classes

| Classes | py-yays |
|---------|--------|
| `BaseLoader`, `SafeLoader`, `FullLoader`, `Loader`, `UnsafeLoader` | All but `BaseLoader` load YAYS the same way. `BaseLoader` loads every scalar as a `str` with the text it was written with, null and empty values too (`"null"`, `""`), as PyYAML's does, and logs no YAML 1.1 differences; it refuses `1` beside `"1"` in one mapping (SPEC §11.1), and accepts what only Python's types cannot hold (`1` beside `true`, `1e999`). Constructor: `Loader(stream, *, allow_surrogate_pairs=True)`; methods `check_data()`, `get_data()`, `get_single_data()`, `check_node()`, `get_node()`, `get_single_node()` and `dispose()`, as PyYAML's. A Loader reads its one document once, as data or as a node: then `check_data()` and `check_node()` return `False`, and a second `get_*` call raises `ValueError`. |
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
  duplicate keys and for what Python cannot hold. Catch `YAMLError` or `MarkedYAMLError` to handle them all.
  Messages say which rule was broken.
- **Dump:** input that cannot be written raises `RepresenterError`.
- `Mark` has PyYAML's attributes (`name`, `index`, `line`, `column`, `buffer`,
  `pointer`). `line` and `column` are 0-based, as in PyYAML; messages show them
  1-based.

## Warnings

| Class | Issued |
|-------|--------|
| `CastWarning(UserWarning)` | Once per json-mode dump that casts at least one key to a string. |
| `SurrogatePairWarning(UserWarning)` | Once per load call that combines at least one surrogate pair. |

Both are attributed to the line that called py-yays. They can be filtered or
turned into errors with the `warnings` module; as an error, the call stops at the
first cast or pair. The message text is not part of the API.

## Logging

Every scalar that YAML 1.1 reads differently, every cast, every surrogate pair, and every round-trip dump whose settings
reformat the document is logged at `INFO` on the package's logger, which is
named after the package: `yays`. The message is for people and may change. The
details are attributes of the log record:

- `record.yaml11`, for a plain scalar that YAML 1.1 reads with another type or value
  (SPEC §11.3), such as `yes`, `2026-12-22` or `0777`:
  - `position`: `(line, column)`, 1-based, columns counted in code points;
  - `text`: the scalar as written;
  - `yaml11_type`: its YAML 1.1 type, `"bool"`, `"int"`, `"float"`, `"timestamp"`,
    `"merge"`, `"value"` or `"str"`;
  - `type`: the type it loaded as, `"str"`, `"int"` or `"float"`.
- `record.cast`, for a key cast to a string in json mode:
  - `path`: a tuple of the keys and indexes from the root to its mapping, e.g.
    `("servers", 0)`;
  - `key`: the original key, and `type`: its Python type.
- `record.surrogate_pair`, for a surrogate pair:
  - `position`: of the first `\u`, as above;
  - `escape`: the escape text as written, e.g. `\ud83d\ude00`;
  - `code_point`: the resulting code point, e.g. `0x1F600`.
- `record.reformatted`, when the settings of a round-trip dump change lines the
  program did not change: the sorted list of those settings (API.md,
  "Round-trip mode", "Settings that win").

## Not supported

| PyYAML | Why |
|--------|-----|
| `add_implicit_resolver`, `add_path_resolver` | YAYS has one fixed set of types (SPEC §11.2). They raise `NotImplementedError`. |
| `YAMLObject`, `YAMLObjectMetaclass` | They work through tags, which YAYS does not have. They do not exist, so a class that derives from `yaml.YAMLObject` fails when it is defined. Instances of other classes are refused on dump like any other unknown type. |
| `add_constructor`, `add_multi_constructor` | Not supported. Constructors for custom tags could never run, since YAYS has no tags; constructors for standard tags would change YAYS's types. They raise `NotImplementedError`. |
| `add_representer`, `add_multi_representer` | Not supported: the dumper writes only the accepted types, so callers convert other values first. They raise `NotImplementedError`. |
| The same methods on the Loader and Dumper classes: `add_constructor`, `add_multi_constructor`, `add_implicit_resolver`, `add_path_resolver` on the Loaders; `add_representer`, `add_multi_representer`, `add_implicit_resolver`, `add_path_resolver` on the Dumpers | Class methods that raise `NotImplementedError`, as the module-level functions do. |
| `scan`, `parse`, `emit`, `serialize`, `serialize_all`, and the token and event classes (`ScalarToken`, `ScalarEvent`, ...) | Not supported: py-yays's parser does not produce PyYAML's tokens or events (ARCHITECTURE.md; DESIGN.md, "No extension hooks, and `compose` as the only low-level API"). The functions take PyYAML's arguments and raise `NotImplementedError`; the token and event classes do not exist. `compose` and `compose_all` are supported (see [Composing](#composing)). |
| PyYAML's submodules | `yaml.resolver`, `yaml.scanner`, `yaml.composer`, `yaml.serializer`, `yaml.tokens`, `yaml.events` and `yaml.cyaml` do not exist. `yays.nodes` is public, with PyYAML's node classes. `yays.constructor`, `yays.representer`, `yays.parser`, `yays.reader`, `yays.emitter`, `yays.loader`, `yays.dumper` and `yays.error` have PyYAML's module names but are internal, with other contents. Import public names from `yays` itself. |
| Overriding PyYAML's internal methods in a Loader or Dumper subclass (`increase_indent`, `construct_mapping`, `represent_str`, `ignore_aliases`, ...) | Has no effect: py-yays's classes do not call these methods. Use the keyword arguments instead (`indent`, ...); aliases are never written. |
| Options to `dump_all` as positional arguments | Not supported: pass them as keywords, as is usual. |

## ruamel.yaml

`yays.YAML` is ruamel.yaml's `YAML` object, for the common uses: change `from
ruamel.yaml import YAML` to `from yays import YAML`. It loads and dumps YAYS as
the functions above do, and in round-trip mode keeps comments and styles besides
(see [Round-trip mode](#round-trip-mode)). Its defaults are those of
`safe_dump`, not ruamel.yaml's, with two exceptions: the flow style of
`typ="safe"`, and `allow_unicode`, on in round-trip mode (DESIGN.md, "The
ruamel.yaml-style `YAML()` uses PyYAML's defaults, with two exceptions").

### `YAML(*, typ=None, pure=False, output=None, plug_ins=None)`

- **typ**: `"rt"` (the default, also for `None`), `"safe"`, `"base"`,
  `"unsafe"` or `"full"`, or a non-empty list of them, as ruamel.yaml takes it;
  a list that holds `"rt"` means `"rt"`, as in ruamel.yaml. Every entry of a
  list must be one of these values. `"base"` loads every scalar as a string,
  as `BaseLoader` does, and otherwise the values other than `"rt"` behave as `"safe"`. Any other value raises `ValueError`, where ruamel.yaml raises
  `NotImplementedError` (and accepts unknown entries beside `"rt"`). The
  object's `typ` attribute is the list, as in ruamel.yaml.
- **pure**: accepted and ignored; py-yays is pure Python.
- **output**, **plug_ins**: only `None`; anything else raises `ValueError`.

`typ="rt"` keeps comments and styles through a load and dump (see [Round-trip
mode](#round-trip-mode)); the other `typ` values load plain `dict` and
`list` values.

### Methods

| Method | py-yays |
|--------|---------|
| `load(stream)` | As `safe_load`, with this object's `allow_surrogate_pairs`; in round-trip mode the commented types (see [Round-trip mode](#round-trip-mode)). **stream** may also be a `pathlib.Path`, which is read as UTF-8 bytes. |
| `load_all(stream)` | A generator that yields the one document, as `safe_load_all`; **stream** as for `load`. |
| `dump(data, stream, *, transform=None)` | Writes `data` as `safe_dump` would with this object's settings, with the comments and styles of the commented types, and returns `None`. **stream** is required, as in ruamel.yaml: `None` raises `TypeError`. A `pathlib.Path` is written as UTF-8. Otherwise, as in ruamel.yaml: with `encoding=None` the stream receives `str`; with `"utf-8"`, a stream that is an `io.TextIOBase` or has an `encoding` attribute receives `str`, and any other stream UTF-8 `bytes`. **transform**, if given, is called with the document's text and its result is written instead. |
| `dump_all(documents, stream, *, transform=None)` | As `dump` for the one document of `documents`; none raises `ValueError`, more than one `NotImplementedError`, as `safe_dump_all`. |
| `indent(mapping=None, sequence=None, offset=None)` | Sets `map_indent`, `sequence_indent` and `sequence_dash_offset`; an argument left `None` keeps the current value. Assigning a number, `yaml.indent = 4`, sets the indentation used for `map_indent` and `sequence_indent` while they are `None`, as ruamel.yaml does; it changes neither attribute. |
| `compose(stream)`, `compose_all(stream)` | As `compose` and `compose_all`, with this object's `allow_surrogate_pairs`, `allow_duplicate_keys` and `version`; **stream** as for `load`. |
| `register_class(cls)` | Raises `NotImplementedError`, as `add_representer` does. |
| `representer.add_representer(...)`, `constructor.add_constructor(...)` and their `multi` forms | Raise `NotImplementedError`, as the module-level functions do. Other attributes can be set on `representer` and `constructor` with no effect, so `yaml.representer.ignore_aliases = lambda data: True` keeps working; py-yays never writes aliases. |
| `scan`, `parse`, `emit`, `serialize`, `serialize_all` | Raise `NotImplementedError`, as the module-level functions do. |

### Settings

Attributes, read at each `load` or `dump`:

| Attribute | Default | py-yays |
|-----------|---------|---------|
| `default_flow_style` | `False`; `None` for `typ="safe"` and the values that behave as it | As the `safe_dump` keyword. `None` writes collections that hold only scalars in flow style (`a: [1, 2]`), as ruamel.yaml's `typ="safe"` does. |
| `width` | `None` (80) | As the `safe_dump` keyword; `YAML()` refuses a value that is not `None`, an `int` or a `float` (a `bool` included), where `safe_dump` passes it through. |
| `allow_unicode` | `True` for `typ="rt"`, as in ruamel.yaml; `False` for the others | As the `safe_dump` keyword. |
| `explicit_start`, `explicit_end` | `None` | As the `safe_dump` keywords. |
| `default_style` | `None` | As the `safe_dump` keyword. |
| `encoding` | `"utf-8"` | Only `"utf-8"` or `None`; see `dump` for which streams receive `str`. |
| `line_break` | `None` | Only `None` or `"\n"`. |
| `map_indent` | `None` (2) | The indentation of a mapping's keys under their parent key. |
| `sequence_indent` | `None` (2) | The column where a sequence item starts, counted from its parent key's column, from 0 at the root, or from the column of the item that holds the sequence. |
| `sequence_dash_offset` | `0` | The column of a sequence item's `-`, counted the same way. `block_seq_indent` is the same attribute under its older name. |
| `preserve_quotes` | `None` | Round-trip mode: when true, quoted scalars load as `SingleQuotedScalarString` or `DoubleQuotedScalarString` and are written back in their quotes. |
| `allow_duplicate_keys` | `False` | Only `False`: a mapping with a duplicate key is not YAYS (SPEC §3.2). |
| `version` | `None` | Only `None`: YAYS has no `%YAML` directive (SPEC §6.3). |
| `mode`, `allow_surrogate_pairs`, `sort_keys` | `"yays"`, `True`, `False` | py-yays's own, as the `safe_dump` and `safe_load` keywords. |

A setting outside its allowed values raises `ValueError`, naming it: `load`
checks `allow_duplicate_keys` and `version`; `dump` checks `version`,
`encoding`, `line_break`, `default_style`, `mode`, `width`, `map_indent`,
`sequence_indent`, `sequence_dash_offset` and a number assigned to `indent`.
The other settings (`default_flow_style`, `allow_unicode`, `explicit_start`,
`explicit_end`, `sort_keys`, `allow_surrogate_pairs`,
`preserve_quotes`) are read as true or false, as `safe_dump` and `safe_load`
read their keywords, and take any value. ruamel.yaml's other
settings (`canonical`, `top_level_colon_align`, `prefix_colon`,
`compact_seq_seq`, `compact_seq_map`, ...) are not read; setting one has no
effect on the output. As in ruamel.yaml, a misspelled attribute (`yaml.widht`)
is accepted and has no effect.

Indentation follows ruamel.yaml. Under a key at column *c*, a nested
mapping's keys are at *c* + `map_indent`, and a nested sequence's `-` is at *c*
+ `sequence_dash_offset`. Each item starts at its *item column*: *c* +
`sequence_indent`, but at least two columns after its `-` (SPEC §7.3 rule 1).
A sequence at the root counts from column 0. Everything in an item counts from
the item column: a scalar or flow collection is written there on the line of
the `-`; a mapping starts there on that line, with its other keys below it at
that column; a sequence in the item starts on that line too, with its own `-`
at the item column + `sequence_dash_offset`; and a block scalar's lines are at
the item column, or at its key's column + `map_indent` under a key.
`indent(mapping=2, sequence=4, offset=2)` writes `a:` then `  - x`;
`indent(mapping=2, sequence=2, offset=2)` writes `a:` then `  - x`, the item two
columns after its `-`. Where `sequence_indent - sequence_dash_offset` is less
than 2, ruamel.yaml writes the first key of a mapping in an item there but its
other keys at *c* + `sequence_indent`, which is not valid YAML, and starts a
sequence in an item on the next line; py-yays writes both as above, from the
item column on the line of the `-`. Each of the three values is an integer from 0 to 9
(`map_indent` and `sequence_indent` from 1); `None` keeps the default.

The PyYAML-style `indent=n` keyword of `safe_dump` keeps PyYAML's layout, which
differs from `YAML()`'s `indent(mapping=n, sequence=n, offset=0)` for scalars
and nested sequences in items: PyYAML writes `- x` and `-   - y` where
ruamel.yaml writes `-   x` and `-   -   y`.

A wrapped flow collection's continuation lines are indented `map_indent` per
level of flow nesting past the column of the key or `-` before it (DESIGN.md,
"Flow collections wrap at `width`"); a folded block scalar's lines start where
a literal one's would. In json mode (`mode = "json"`) the layout is
`json.dumps`'s: `map_indent`, or the number assigned to `indent`, is its indent
(one line while both are `None`), and the sequence settings are not used.

### Round-trip mode

`YAML()` with `typ="rt"` (the default) keeps what a person wrote around the
data, so a program can load a file, change a value and write it back without
changing anything else: a document it does not change comes back line for line
as it was read (DESIGN.md, "Round-trip mode writes back what it did not
change"). In this mode `allow_unicode` defaults to `True`, so non-ASCII text comes back
as written.

**What `load` returns.** Mappings load as `yays.comments.CommentedMap` (a
`dict` subclass) and sequences as `yays.comments.CommentedSeq` (a `list`
subclass), in document order. Literal and folded block scalars load as
`yays.scalarstring.LiteralScalarString` and `FoldedScalarString` (`str`
subclasses); with `preserve_quotes` true, single- and double-quoted scalars and
keys load as `SingleQuotedScalarString` and `DoubleQuotedScalarString`. Other
scalars load as everywhere, numbers as plain `int` and `float`, without ruamel.yaml's
`ScalarInt` and `ScalarFloat`. The values compare
equal to what `safe_load` returns. An unchanged number keeps its text (`0x1F`, `1.10`,
`+1`), as do `True`, `~` and an unquoted `yes`; a changed one is written by the
settings. ruamel.yaml's module names are kept, so
`from ruamel.yaml.comments import CommentedMap` becomes
`from yays.comments import CommentedMap`.

**Where a comment goes.** An *entry* is a key and its value in a block mapping,
or an item of a block sequence. A comment belongs to an entry, so that it stays
with it through edits; an unchanged entry is written with its comments as they
were (see "Line for line"), and these rules say where the comments of a changed
entry are written.

- *End-of-line comment*: a comment on the line where an entry starts (its key,
  or its `-`) belongs to that entry. A `-` with an end-of-line comment and a
  block collection below it is written that way, with the collection on the
  following lines, so the two lines' comments stay apart. Where several entries start on one line
  (`- a: 1  # c`, `- - x  # c`), it belongs to the innermost, as in ruamel.yaml.
  Its column is kept relative to the entry's column. A comment after the last
  line of a flow collection or of a plain or quoted scalar on several lines belongs
  to the entry too; when the entry is written again, it follows the new value.
- *Comment lines and blank lines before an entry* belong to the entry that
  follows them, with each comment's column relative to that entry's; on a line
  where several entries start, to the outermost (the sequence item before
  `- a: 1`).
- *A comment line after the last entry of a nested collection*, before the next
  entry of an enclosing collection, belongs to the next entry when it is
  indented no further than that entry, which is the one it lines up with.
  Otherwise it belongs to the deepest of the collections that end there whose
  entries it is indented at least as far as, and is written after that
  collection's last entry. An entry's column is its key's, or its `-`'s for a
  sequence item, so in `s:` then `- x` then `# about b` then `b: 1` the comment
  belongs to `b`. A collection that a comment line does not belong to has ended
  there: a later, deeper line belongs to the same owner as that line, or to one
  further out. ruamel.yaml always gives such a line to the nested collection.
- *Head comments*: the comment lines and blank lines before the first entry of
  the document belong to the root collection, not to its first entry, so
  deleting that entry keeps them, as in ruamel.yaml.
- *Tail comments*: those after the last entry of the document belong to the
  root collection and are written at the end, at their columns.
- Blank lines after a literal or folded scalar count as blank lines before the
  next entry.

Not kept when the entry or the document is written by the settings, as in
ruamel.yaml: a comment after a key or `-` whose scalar or flow value is on the
next line, and the comment lines between them (the value is written on the
key's line); comments inside a flow collection, and in the head or tail of a
document whose root is a flow collection or a scalar the program changed;
comments on the `---` and `...` lines. Comments after `...` are then written before
it. (An unchanged root that a setting rewrites keeps the lines around it: see
"Settings that win".)

**Styles kept**: each collection's flow or block style; each block scalar's
style (`|` or `>`), and for a folded scalar the places its lines were folded,
while its text is unchanged; each null's spelling (`null`, `~`, `Null`, `NULL`
or empty); the text of each number, boolean and null that is a key or an unchanged
item, also where the value or the flow collection around it changed (`0x1F: a`, and
`3.10` in `[3.10, 3.11]`), and so for an unquoted string (`on: push`); and with `preserve_quotes` each quoted scalar's and quoted key's
quotes.

A plain or quoted scalar on several lines (SPEC §9.6) loads as its folded text, a
`str` like any other. Its lines are kept while its entry is written back as read
("Line for line"); when a setting re-indents or rewrites the entry, or its value
changes, it is written on one line or as a block scalar.

**Line for line.** An entry (a key and its value, or a sequence item) that the
program has not changed, and that is still where it was read, is written
exactly as it was read: its lines and the comment and blank lines before it,
with their spacing, quotes, escapes, block scalar headers, flow collections and
the comments inside them, line breaks (LF or CR LF) and trailing spaces. The
text before the first entry (head comments, `---`) and after the last (tail
comments, `...`) is kept too, and so are a leading byte order mark (SPEC §4.1,
§12.4 rule 3) and a missing final line break. A document whose root is a scalar
or a flow collection comes back whole while it is unchanged. So a document the
program loads and dumps without changing anything comes back line for line,
byte for byte.

*Unchanged* means, for an entry: its value has the same contents, key order and
types at every depth as when it was loaded (a `str` where a
`LiteralScalarString` was is a change; a plain assignment keeps the type, see
"Changes to the data"), no method changed its comments (setting a comment
counts, even to the same text), `fa` changed no style in it, and its item
comments were not dropped. The root is unchanged in the same way, when it is
the very object the document was last loaded as. *Still where it was read* means: in the same
collection object it was loaded in, and that collection still under the same
key or item of the same parent, up to the root the document was loaded as. A
value moved to another key or depth, or dumped on its own, is written by the
settings.

A block collection whose entries changed is not rewritten as a whole: its key
line (or `-` line) and its end comment lines are kept, and each of its entries
is judged on its own. A flow collection or a scalar is judged whole. In a
compact item (`- a: 1`, `- - x`), the `- ` belongs to the item: if another
entry comes first after an edit, the moved entry's first line is kept with
spaces in place of the `- `, and the new first entry is written after it.

A changed or new entry is written by the settings and the rules above for its comments, at its collection's own
indentation as read: a mapping's key column; for a sequence, its `-` column and
the item column of the item it replaces, or of its first item for a new one. A
new collection is indented by the settings. New lines take the line break of
the document's first line, or LF when it has none.

**Settings that win.** A layout setting the program sets on the object (any
assignment after the object is made, even of the default value, and any call
of `indent()`) wins over the document, but only over what it governs and only
where the document differs from it:

| Setting | Where the document differs, it rewrites |
|---------|----------------------------------------|
| `indent()`, `indent`, `map_indent`, `sequence_indent`, `sequence_dash_offset` | the indentation of each block collection indented otherwise, and of the collections in it |
| `width` | each flow collection with a line longer than `width` (it is wrapped), and each folded scalar folded past it |
| `default_flow_style` | each collection whose flow or block style is not the one the setting gives it |
| `default_style` | each string, key or value, not in that style, where the style can hold it, in block and flow collections alike; a scalar loaded as a `LiteralScalarString`, `FoldedScalarString` or (with `preserve_quotes`) quoted scalar string keeps the style of its type |
| `explicit_start`, `explicit_end` | the `---` or `...` line: added, or removed with any comment on it |
| `sort_keys` | each mapping whose keys are out of order: its entries are reordered, each with its own lines |
| `line_break` | every line break that is not LF |

A setting changes only what it governs. An entry it re-indents keeps the rest
as written: its scalars and keys with their quotes and escapes, its block
scalars (their lines moved with it), its flow collections, and its comments at
their columns relative to it. A collection it restyles or wraps keeps its
scalars and keys as written, where no setting governs them. A scalar or flow
root it rewrites is rewritten in place: the lines before and after it are kept,
and so is the comment after it, on its line, or, when the root becomes a block
collection, on a line of its own before it.

When settings change lines the program did not change, one INFO record on the
`yays` logger says so, with `record.reformatted` the sorted list of the settings
that did, named as in the table's first column by their first name (`indent`,
`width`, ...).

`allow_unicode` and `preserve_quotes` shape only changed
and new entries. In json mode nothing is written back: the document is written
as JSON, with LF line breaks and no byte order mark (SPEC §12.6, §12.4 rule 3).

What a changed entry does not keep: indentation other than its collection's (or
the settings'), spacing other than one space after `:`, after `-` (or the
layout's) and after `,` in a flow collection, a flow collection's line breaks
(it is wrapped at `width`), quotes without `preserve_quotes`, escapes for
printable characters, an unneeded block scalar indentation indicator, a tab
before a comment (written as spaces), a comment that no longer fits after its
value (written one space after it), and anything listed below as not kept.

**Changes to the data.** A new key or item is written with the object's settings
and no comments. A deleted key or item takes its comments with it, except the
head comments, which stay with the root. A scalar replaced under the same key or
index keeps the entry's comments and its scalar style: assigning a plain `str`
where a `LiteralScalarString` was stores a `LiteralScalarString`, as in
ruamel.yaml, and a `None` keeps the null's spelling. A collection replaced by a
plain `dict` or `list` is written by the object's settings. `CommentedSeq`'s
`insert`, `append`, `extend`, `pop`, `remove`, `del` of one index, `sort` and
`reverse` keep each item's comments with it; slice assignment, `del` of a slice,
and any other change of a sequence's length (`*=`) drop that sequence's item
comments, and its items are then written by the settings. `+` and slices give
plain lists. `CommentedMap`'s `update` and `setdefault` change entries as a
`dict`'s do, keeping each remaining entry's comments. `copy.deepcopy` keeps
comments and styles; `dict(...)` and `list(...)` copies do not.

**Changing comments and styles.** As in ruamel.yaml:

| Method | py-yays |
|--------|---------|
| `cm.insert(pos, key, value, comment=None)` | Inserts `key` at position `pos` of a `CommentedMap`, with `comment` as its end-of-line comment. |
| `cm.yaml_add_eol_comment(comment, key, column=None)` | Sets the end-of-line comment of entry `key` (a key of a `CommentedMap`, an index of a `CommentedSeq`). `# ` is put before `comment` unless it starts with `#`. `column` is the column of the `#`; without it, the column of the previous entry's end-of-line comment in the same collection, if the value ends before it, else two spaces after the value. |
| `cm.yaml_set_start_comment(comment, indent=0)` | Sets the comment lines before the first entry: one per line of `comment`, at column `indent`. On the root collection these are the head comments. |
| `cm.yaml_set_comment_before_after_key(key, before=None, indent=0)` | Sets the comment lines before entry `key`, at column `indent`. Its `after` argument raises `NotImplementedError`. |
| `cm.fa.set_flow_style()`, `cm.fa.set_block_style()`, `cm.fa.flow_style()` | Set the collection's style, or return `True`, `False` or `None` (not set: the object's `default_flow_style` decides). |

Not provided: ruamel.yaml's comment attribute `ca`, through which ruamel.yaml
code reads and removes comments (its layout is internal to ruamel.yaml and has
changed between its versions); line-and-column data `lc` (the positions stop
being true after the first edit); anchors and tags (`yaml_set_anchor`,
`yaml_set_ctag`), which YAYS does not have. Unlike ruamel.yaml, which raises
`IndexError`, setting an end-of-line comment to the empty string removes it.

**Dumping.** `YAML().dump`, whatever its `typ`, writes these types with their
comments and styles; the PyYAML-style functions refuse them with
`RepresenterError`, as they refuse every subclass (DESIGN.md). Output is always
YAYS (SPEC §12): a style that cannot represent a changed value is replaced by
one that can, a comment is always written after whitespace (SPEC §5), and a
comment or blank line that comes to stand right after a block scalar is written
where it cannot be read as part of it: a comment line goes left of the scalar's
lines, a blank line loses its whitespace if it reaches past the scalar's indentation
or has a tab (SPEC §9.4 rule 5), and no blank lines are written after a keep (`|+`,
`>+`) scalar. A block scalar that ends the document without a final line break is
written by the settings once a line follows it, since its last line would gain a break
that its value does not have; so is a moved entry that holds it. A comment given to a method is one line per
line of its text; an end-of-line comment with a line break raises `ValueError`.

## Module attributes

- `__version__`: py-yays's version, as installed; `"0+unknown"` in a checkout that is
  not installed.
- `__with_libyaml__`: always `False`.
- `warnings(settings=None)`: returns `{}`. PyYAML keeps it from a removed
  warnings setting; py-yays keeps it so calls do not break.

Python 3.12 or later is required (DESIGN.md). The package has type annotations and a
`py.typed` marker, so type checkers use them.
