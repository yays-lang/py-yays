# py-yays Design

Why py-yays behaves the way it does, and the implementation-defined behavior the
specification requires implementations to document. The specification
(`SPEC.md` in the `yays-spec` repository) is normative.

**Status: in development.** There is no release yet. Decisions are
recorded here as they are made. Open ones are tracked in
`yays-project/py-yays/TODO.md`. The other documents are listed in the
[README](README.md#documentation).

## Goals

- **Drop-in compatibility.** Match the public APIs of PyYAML (`safe_load`, `load`,
  `safe_dump`, `dump`, the `*_all` variants, Loader/Dumper classes, exceptions),
  and of ruamel.yaml where practical, so existing code works by changing only the
  import. YAML 1.1 forms loading as strings (`yes`, dates) is the main known exception
  (USAGE.md, "Migrating from PyYAML").
- **Strict input.** Input outside the YAYS subset is an error, raised with a clear
  message and position. It is never silently accepted or reinterpreted.
- **Valid output.** Dumper output is always a YAYS document, and so valid YAML 1.2.
- **Documented divergence.** Where the PyYAML or ruamel.yaml API cannot be honored
  (tags, custom constructors for non-JSON types, ...), py-yays documents the
  difference rather than emulating it partially.

## Decisions

### Plain scalars have their types

`8080` loads as an `int` and `false` as `False` (SPEC §11.2). Until 2026-12-22 every
scalar but null loaded as a string with a warning, which made changing the import
unsafe: `if config["debug"]` was true for `debug: false`, and `config["port"] == 8080` was
false, with nothing at the wrong line. The owner chose the real types, for keys as
well. Numbers are plain `int` and `float`: subclasses that carry their text, as
ruamel.yaml's `ScalarFloat` does, would only serve a round trip, which keeps the
text by its position in the document instead.

What Python cannot hold is an error, never another value: `1e999` (PyYAML gives `inf`), an
integer past Python's digit limit, and a mapping with both `1` and `true`, which are
one key in a `dict` (SPEC §13.4, §3.2 rule 4).

`BaseLoader`, and `typ="base"`, load every scalar as a string, as in PyYAML and
ruamel.yaml, because that is the only reason to choose them (SPEC §11.1 allows it as an
option).

### Reports go through `warnings` and `logging`

The spec asks for a detail record for each scalar that YAML 1.1 reads differently
(SPEC §11.3), each cast key (§12.3) and each surrogate pair (§11.5), and for one warning
per call for the last two. In Python these are the `logging` and `warnings` modules:
callers already know how to filter, escalate and collect both, with no
py-yays-specific setup. `CastWarning` and `SurrogatePairWarning` are `UserWarning`
subclasses, so either can be handled without the other. Log records are at INFO, so
they stay quiet unless asked for (the owner, 2026-12-22, on YAML 1.1 forms: "log at
info").

A warning is issued at the first cast or pair. A caller who turns it into an error
stops the call there.

### Only JSON-shaped types are dumped

The dumper accepts `str`, `int`, `float`, `bool`, `None`, `dict`, `list` and
`tuple`, and raises `RepresenterError` for anything else, as PyYAML's `safe_dump`
does for types it does not know. Turning other values into strings with `str()`
would hide mistakes: a `Decimal`, a `datetime` or an object written that way
loads back as a string nobody asked for. `bool` is checked before `int`, because
it is a subclass of `int` (SPEC §12.1 rule 6).

### Floats are written with `repr()`'s digits

`repr()` gives the shortest text that converts back to exactly the same binary64
`float`, which is what SPEC §12.2.1 rule 3 recommends, and it is what Python users
already see.

### One way to load and dump

Every Loader class but `BaseLoader` and every load function behaves the same, and so
does every Dumper class. PyYAML's safe, full and unsafe loaders differ in which tags they
construct, and YAYS documents have no tags, so the distinction has nothing to act
on. Keeping all the names lets existing code run unchanged: `full_load` and
`unsafe_load` are `safe_load`, and the `C*` classes are aliases, since py-yays has
no C extension. A keyword value YAYS cannot honor (`canonical=True`,
`version=(1, 1)`) raises `ValueError` rather than being ignored. Decided
2026-11-22.

### A dedicated parser

py-yays parses YAYS directly, rather than adapting PyYAML's token and event
pipeline. YAYS's grammar is small enough for an auditable recursive-descent
parser, and a parser that knows the excluded features can name them in its
errors. See ARCHITECTURE.md.

### Python 3.12 or later

`warnings.warn(skip_file_prefixes=...)`, new in 3.12, attributes cast and
surrogate-pair warnings to the caller's line however deep inside py-yays they are
raised, without counting stack frames.

### Which error class

PyYAML's exception classes are kept so existing `except` clauses work (API.md).
Each load error raises the class nearest to PyYAML's for the same kind of problem:

| Class | Raised for |
|-------|------------|
| `ReaderError` | Encodings other than UTF-8, invalid UTF-8, characters not allowed raw, a byte order mark after the start, a lone CR |
| `ScannerError` | Malformed scalars (unterminated quotes, bad escapes, surrogates, plain scalars that end with `:` or that a comment interrupts, quoted scalars with a badly indented line), block scalar headers, tabs in indentation |
| `ParserError` | Document structure (markers, directives, empty documents, indentation, flow syntax) and the YAML features YAYS excludes (anchors, tags, explicit keys, ...) |
| `ConstructorError` | Duplicate keys, and numbers and key pairs that Python cannot hold |

### Keys are dumped in input order by default

`sort_keys` defaults to `False`, where PyYAML's default is `True`: SPEC §3.3 says
dumpers SHOULD keep the input's order unless the caller asks for another.
`sort_keys=True` sorts keys by value, as PyYAML does; where Python cannot compare them
(`int` and `str`), it sorts them by the text they are written as, where PyYAML leaves the
mapping unsorted.

### Output that YAML 1.1 processors read the same way

SPEC §12.4 rule 10 asks dumpers to prefer output that PyYAML and other YAML 1.1
processors read with the same structure. Beyond the escapes that rule names, the
yays mode therefore:

- never writes a raw tab outside a literal block scalar: such strings are
  double-quoted, with `\t`;
- quotes strings that contain `?` or start with `:` inside flow collections, where
  PyYAML ends a plain scalar at `?` and rejects a leading `:`;
- writes an indentation indicator on a block scalar whose text starts with a tab,
  which libyaml rejects without one;
- never writes an indentation indicator on a block scalar at the root, where
  PyYAML counts it from 0 rather than −1; such strings are double-quoted;
- quotes strings that YAML 1.1 gives another type (`'yes'`, `'2026-12-22'`), as PyYAML does (SPEC §12.4 rule 10), and writes `1e+100` as `1.0e+100`, which
  YAML 1.1 would otherwise read as a string.

The round-trip tests load the output with PyYAML to check this.

### Multi-line strings are literal block scalars

PyYAML writes a string with line breaks as a single-quoted scalar on several lines,
in which each line break is a blank line, or double-quoted with `\n` escapes when it
holds a character that needs one. py-yays reads both (SPEC §9.6) and writes a
literal block scalar (`|`) wherever one represents the string exactly, with the
chomping indicator that keeps its trailing line breaks, and double quotes
otherwise (for example when the string holds a CR or a character that needs an
escape).

### Flow collections wrap at `width`

In yays mode, a flow collection (written for an empty collection, or with
`default_flow_style`) is broken across lines the way PyYAML breaks it, so output
for the same data and `width` matches: after an opening `[` or `{`, and after
each `,`, if the line has already passed `width` columns, the next entry starts a
new line, and the line it leaves ends without a trailing space. Breaks come only
before a sequence item or a mapping key, never between a key and its value.
Columns count code points as written, after any escaping. A continuation line is
indented by one indentation step per level of flow nesting, counted from the
indentation of the enclosing block mapping or sequence (0 at the root, and 0 for
a sequence written without indentation under a key, as `k:` then `- [...]`),
which keeps it indented past its parent as SPEC §8.3 rule 2 requires. Under
`YAML()`'s layout the step is `map_indent`, counted from the column of the key
or `-` before the collection. A closing
bracket is never moved to a line of its own, and an empty `[]` or `{}` is never
broken. `width` defaults to 80; `None`, 0, a negative value or one of at most
twice the indentation means 80, and `float("inf")` never wraps, as in PyYAML.
Plain and quoted scalars are never broken: a dumper should not write them on several
lines (SPEC §12.5 rule 6), although loaders read them.
Decided 2026-11-22 (the owner: "respect input width, default to pyyaml width").

### `default_style='>'` writes folded block scalars

With `default_style='>'`, a string is written as a folded block scalar (SPEC
§9.4) when `'|'` would write it as a literal one (so not an empty string, nor one
holding a character that must be escaped, §12.4 rules 5 and 10), it holds no
tab, no line of it starts or ends with a space, and it does not start with a line
break. A line break between two content lines is written as an empty line (n
breaks as n empty lines); trailing line breaks are kept by the chomping
indicator, as for literal scalars (`'a'` is written `>-`, `'a\n'` `>`, `'a\n\n'`
`>+` with one empty line). Content is indented one step past its key or `-`
(one step at the root); under `YAML()`'s layout, where a literal block scalar's
lines start (API.md, "ruamel.yaml"). A line is broken only at a single space between two
non-blank characters, once the line, counted from column 0, has passed `width`,
as PyYAML folds; so a word longer than `width` and a run of spaces are never
broken. These are the strings whose folding needs none of YAML's rules for
more-indented lines or leading breaks, so every reader folds them the same way.
Any other string is written as with `'|'` (a literal block scalar, or double
quotes where a literal cannot represent it); PyYAML instead writes more-indented
lines into a folded scalar and falls back to double quotes. Decided 2026-11-22.

### Root scalars get no document end marker

PyYAML writes a root scalar followed by `...`. SPEC §6.2 rule 5 says dumpers
SHOULD NOT write markers unless asked, so py-yays writes `x` alone, unless
`explicit_end=True`.

### The ruamel.yaml-style `YAML()` uses PyYAML's defaults, with two exceptions

`YAML()` writes output with the same defaults as `safe_dump`, not ruamel.yaml's:
`allow_unicode` off, null written `null`, no `...` after a root scalar, input
key order. One set of defaults keeps the two APIs
from producing different documents for the same data, with two exceptions.
Round-trip mode turns on `allow_unicode` (below, "Round-trip mode writes back what it
did not change"): it writes back files, which should keep their non-ASCII text. The
second is the layout
of `YAML(typ="safe")`: as in ruamel.yaml, it writes collections that hold only
scalars in flow style (`a: [1, 2]`), as `default_flow_style=None` does.
ruamel.yaml users who load and dump with `typ="safe"` get the layout they had.
Decided 2026-11-22 (the owner: "Only safe flow style"), revising the earlier
decision that all of `YAML()` follows `safe_dump`.

`typ` accepts `"rt"` (the default), `"safe"`, `"base"`, `"unsafe"` and `"full"`;
anything else raises `ValueError`. As with the Loader classes (see "One way to
load and dump"), the values other than `"rt"` all behave as `"safe"`, except that
`"base"` loads every scalar as a string. This
matches ruamel.yaml's layout for `unsafe` and `full`, which also write flow
style. It does not match ruamel.yaml's `base`, which writes tags; YAYS has
none. `"rt"` writes block style, as ruamel.yaml's does.

### The `YAML()` object follows ruamel.yaml's settings

`YAML()` takes ruamel.yaml's settings as attributes, and its `indent(mapping=,
sequence=, offset=)`, with separate indentation for mappings and sequences and
the offset of the `-` within the sequence indentation (`indent(mapping=2,
sequence=4, offset=2)` is a common choice). In round-trip mode it keeps each
collection's flow or block style and each block scalar's style as loaded, and
with `preserve_quotes=True` each scalar's quote style. Decided 2026-11-22.

Settings YAYS cannot honor are refused rather than ignored where honoring them
would change what is read or written: `version` would write a `%YAML`
directive and `allow_duplicate_keys=True` would accept documents that are not
YAYS, so both raise `ValueError`. ruamel.yaml's layout settings that py-yays
does not implement (`top_level_colon_align`, `prefix_colon`, the `compact_*`
flags, ...) only change spacing, never what the document says, so they are
not read; refusing them would break programs for no gain in correctness. As
in ruamel.yaml, a sequence item starts at least two columns after its `-`,
whatever the offset: closer, the `-` would not be followed by whitespace (SPEC
§7.3 rule 1). Unlike ruamel.yaml, py-yays then counts the rest of the item from
that column too: ruamel.yaml writes the item's other lines at the unadjusted
column, which is not valid YAML, and py-yays's output must always be YAYS.

`safe_dump`'s `indent=n` keeps PyYAML's layout and `YAML()` follows
ruamel.yaml's, though the two differ for scalars in sequence items (`- x` and
`-   x` at `n=4`): each API keeps the output its users already have.

### More than one document is not implemented

A YAYS stream holds exactly one document (SPEC §6.1). `dump_all` and
`safe_dump_all` with more than one document raise `NotImplementedError`,
since a multi-document stream is a feature YAYS does not have rather than a bad
argument; an empty list stays a `ValueError`, since YAYS has no empty documents
(SPEC §6.5). Decided 2026-11-22.

### No extension hooks, and `compose` as the only low-level API

`add_constructor`, `add_representer` and their `multi` forms are not supported.
Constructors work through tags, which YAYS does not have, and a representer for
another type would let the dumper write something other than the accepted types
(see "Only JSON-shaped types are dumped"); callers convert such values before
dumping. They raise `NotImplementedError`, like `add_implicit_resolver`, and so
do the same methods on the Loader and Dumper classes: `add_constructor`,
`add_multi_constructor`, `add_implicit_resolver` and `add_path_resolver` on the
Loaders, and `add_representer`, `add_multi_representer`,
`add_implicit_resolver` and `add_path_resolver` on the Dumpers.

Of PyYAML's low-level API only `compose` (and `compose_all`) is offered, built from
the node tree the parser builds anyway. `scan`, `parse`, `emit` and `serialize`
are not: the parser produces no tokens or events (see "A dedicated parser"), and
emulating them would mean a second parser design. They raise
`NotImplementedError` with a message, like the extension hooks, rather than be
missing. Decided 2026-11-22.

The nodes `compose` returns have PyYAML's shape (`yaml.nodes`): `Node`,
`ScalarNode`, `CollectionNode`, `SequenceNode` and `MappingNode`, with `tag`,
`value`, `start_mark`, `end_mark`, and `style` or `flow_style`, so code that
walks PyYAML's nodes keeps working. They are public, in `yays.nodes` and at the
top level (`yays.ScalarNode`), as in PyYAML. `compose` converts the parser's own
tree, which is internal (`yays/tree.py`), into them, so `yays.nodes` holds only the
public classes. The tags of these nodes are the types `load` gives, so `42` composes as `tag:yaml.org,2002:int` and
`yes` as `tag:yaml.org,2002:str`. Decided 2026-11-22; numbers and booleans have had tags
of their own since they load with their types (2026-12-22).

### Comments are kept by `YAML()` in round-trip mode

Comments are not part of the data, and SPEC §12.4 rule 8 lets an implementation
offer a way to keep them. py-yays offers one that keeps comments and key
order through a load and dump, as ruamel.yaml's round-trip mode does, in the
same place: `YAML()`, whose default `typ` is `"rt"`, loads into dict and list
subclasses that carry the comments (and the styles above), and dumps them back.
The other `typ` values and the PyYAML-style functions return plain dicts and
lists and drop comments. `YAML().dump`, whatever its `typ`, accepts these two
subclasses as mappings and sequences, and the scalar string subclasses, an
exception to "Only JSON-shaped types are dumped" that `safe_dump` does not
share. ruamel.yaml users get the behavior they had without changing code.
Decided 2026-11-22.

What is kept is decided by what a person edits and reads (API.md, "Round-trip
mode"): end-of-line comments, the comment and blank lines before an entry, the
head comments of a file (a licence, a description), and the styles a person
chose (flow or block, `|` or `>` and where a folded scalar's lines break, the
spelling of null, quotes when asked). Comments attach to entries, so they move
with them when keys are added, removed or reordered; that is the model people
use when they write "# this is the port" above `port:`. Where a comment line
sits between two entries at different depths, its column says which it belongs
to: a person lines a comment up with what it describes. ruamel.yaml gives such
a line to the earlier, nested collection whatever its column, which moves a
comment about the next key away from it when the nested collection is deleted;
py-yays differs from ruamel.yaml here on purpose. A comment's column, at the
end of a line or on its own, is kept relative to its entry rather than
absolute, so a re-indented document keeps its comments in place and aligned
end-of-line comments stay aligned when a value changes length. These rules place
the comments of changed and new entries; an unchanged entry is written as it was
read (below). Comments inside a changed flow collection, and around a changed
scalar root, are dropped: keeping them would need a model of positions inside a
line that edits break. Round-trip mode turns
`allow_unicode` on, as ruamel.yaml's does, so that an unedited file comes back
unchanged (the owner, 2026-11-23); the other modes keep PyYAML's default.
Alternative rejected: ruamel.yaml's token-level comment attribute (`ca`), which
exposes an internal structure that has changed between its versions.

### Round-trip mode writes back what it did not change

A round trip writes each entry the program did not change, where it was read,
exactly as it was read, and writes only changed and new entries by the settings,
and what a layout setting the program set governs where the document differs
from it (API.md, "Round-trip mode", "Settings that win"). The owner asked for round trips to be line-for-line
identical (2026-11-23): a program that edits one value in a configuration file
should change one line of it, so that the diff a person reviews is the change.
That also keeps what the comment-attachment model cannot: comments inside flow
collections and around a scalar root, escapes, spacing, and CR LF line breaks
and a byte order mark, which SPEC §12.4 rule 3 allows in yays mode for this.

Settings the program sets on the object win, but only over what each governs and
only where the document differs (the owner: "settings win when set", and,
asked how far, "only where it differs"), and say so at INFO when they change
lines the program did not touch. So a program ported from ruamel.yaml that sets
`indent(mapping=2, sequence=4, offset=2)` or `width = 4096` on a file already in
that layout still gets the file back unchanged, and one that sets a different
indentation re-indents it on purpose, visibly. Unchanged scalars keep their text
whatever their type (`0x1F`, `1.10`, `yes`; SPEC §12.4 rule 11).

The unit is the entry, compared by value, key order and type with what was
loaded, and only at the place it was loaded: the comments of changed entries are
still placed by the attachment model, and an entry moved elsewhere is written by
the settings, so its old columns cannot break the new structure.

Alternatives: re-emitting everything by the settings, as before (simple, but a
one-value edit rewrites the file); inferring the document's layout and using it
as default settings (keeps indentation, still loses quotes, escapes, spacing and
comments inside flow collections); rendering both versions by the settings and
applying their diff to the source (exact, but a diff of rendered text cannot
tell a moved entry from an edited one, and it needs two full renders); keeping
whitespace and comments on every node as tomlkit does (exact, but every node
and every edit API would carry them, for no gain over entries). The cost: the
loader keeps the source lines and, for each entry, its line numbers and a
snapshot of its value's contents and types (a tuple per collection, sharing
the loaded strings, so linear in the document), and a dump compares each entry
with its snapshot. Round-trip loading takes more memory and time than a plain
load, which is unchanged. New collections in a document with another layout are
indented by the settings, so a document can end up with two layouts; the
settings say which one new parts get.

### Names

Public names that contain the format's name are costly to change, so they are
kept to the few that need it: the import package (`yays`, decided), the
distribution (`yays`, decided) and the logger (`yays`, decided). The project and
its repository are named py-yays; the import package drops the prefix, the way
PyYAML imports as `yaml`. Other public names avoid the format's name
(`CastWarning`, not `YaysCastWarning`). The warning `SurrogatePairWarning`, the
keywords `allow_surrogate_pairs` and `mode`, and the log record attributes
`record.cast` and `record.surrogate_pair` (API.md, "Logging")
were confirmed as named on 2026-11-22. `record.yaml11` (2026-12-22) names the YAML
version it reports on. `record.reformatted`, for a round-trip
dump whose settings reformat a document, was confirmed on 2026-11-23.

## Implementation-defined behavior

The spec leaves these to each implementation and requires them to be documented.

| Topic | Spec | py-yays |
|-------|------|--------|
| Float text | §12.2.1 | The digits of `repr()`, the fewest that convert back to exactly the same binary64 `float`, with `.0` before an exponent that has no point (`1.0e+100`) and `.inf`, `-.inf` and `.nan`. Meets rule 3. |
| Subclasses of accepted types (`OrderedDict`, `IntEnum`, ...) | §12.1 rule 5 | Refused with `RepresenterError`: only the exact types are accepted, as in PyYAML's `safe_dump`. `YAML().dump` accepts the round-trip types (`CommentedMap`, `CommentedSeq`, the scalar strings) as well (API.md, "Round-trip mode"). |
| Limits (document size, nesting depth, scalar length, ...) | §13.4 | Collections may be nested at most 127 levels deep, on load and on dump. Dumping an `int` with more digits than `sys.get_int_max_str_digits()` allows (4300 by default) raises `RepresenterError`, and loading one `ConstructorError`, as does a finite number too large for a `float` or a mapping with two keys that are equal in Python (`1` and `true`). Nothing else is limited, beyond available memory. |
| Line breaks and a byte order mark | §12.4 rule 3 | LF and no byte order mark, except that round-trip mode writes back a document's own CR LF line breaks and leading byte order mark, and gives new lines the line break of the document's first line (LF when it has none); `line_break='\n'` makes them all LF (API.md, "Round-trip mode"). |
| Keeping comments | §12.4 rule 8 | Discarded by the PyYAML-style functions and by `YAML()` with a `typ` other than `"rt"`; kept by `YAML()` in round-trip mode (API.md, "Round-trip mode"). |
| json-mode layout | §12.6 rule 7 | As `json.dumps`: one line with `, ` and `: ` separators when `indent` is `None` (the default), otherwise one entry per line indented by `indent` spaces. |
| Reports for a document that is then rejected | §11.3 (see IMPLEMENTING.md, "Reporting") | YAML 1.1 differences and pairs are reported as they are found, so some may be reported before the error. |
| Open spec questions | Appendix B | py-yays follows the provisional answers until they are decided: raw C1 controls and U+FEFF in quoted scalars are rejected (Q10); `\U` escapes above U+10FFFF are errors (Q11); a leading byte order mark does not count towards columns (Q12); tabs before a flow node on the line after its key or `-` are rejected (Q14). |
