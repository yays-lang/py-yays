# py-yays Architecture

How py-yays is put together, for contributors. [API.md](API.md) describes what
users see, [DESIGN.md](DESIGN.md) why it behaves that way, and the specification
(`SPEC.md` in the `yays-spec` repository) what the format is.

**Status: in development.** The code under `yays/` follows this structure;
keep this document current as it changes.

## Overview

```text
load:  str / bytes / file ─▶ Reader ─▶ Parser ─▶ nodes ─▶ Constructor ─▶ dict, list, str, int, float, bool, None
                               │          │                    │
                               └──────────┴─── Reporter ───────┘ ─▶ warnings, logging
                                                   │
dump:  dict, list, ... ─▶ Representer ─▶ nodes ─▶ Emitter ─▶ str / bytes / file
```

Each call to a public function creates a **context** that holds the call's options
and its **Reporter**, and passes it through the stages. Nothing is kept in global
state, so concurrent calls do not affect each other, and "one warning per call"
(SPEC §11.5, §12.3) falls out of the design.

## Principles

py-yays follows the processing model in `IMPLEMENTING.md` in the `yays-spec`
repository, and its advice on positions, reporting and pitfalls. This document
covers how py-yays realizes it in Python. In particular:

- **One home for each spec rule.** The scalar rules that both directions depend on
  (which strings can be plain scalars where, which type a plain scalar has, in YAYS and in
  YAML 1.1, how a number is written;
  IMPLEMENTING.md, "Share the scalar rules") live in one module, `schema`. The
  emitter asks the same functions the loader uses, so the dumper cannot write
  something that loads back differently (SPEC §12.4 rule 2).
- **Positions everywhere.** Every node records where it starts: 1-based line and
  column, counted in code points (SPEC §11.3). Errors and reports cite it.
- **Errors, not repairs.** Input outside the subset raises an exception at the
  first problem. Nothing is returned for a rejected document (SPEC §11.4).
- **Messages name the rule.** Each error says which rule was broken, with its spec
  section where that helps (SPEC §11.4 rule 2).

## Load pipeline

1. **Input.** `str`, `bytes` and text or binary file objects are accepted, as in
   PyYAML. Bytes are decoded as strict UTF-8. A UTF-8 byte order mark is skipped;
   UTF-16 and UTF-32 byte order marks are refused (SPEC §4.1).
2. **Reader.** Checks every character (SPEC §4.2, a byte order mark only at the
   start, no lone CR), splits the text into lines on LF and CRLF, and tracks
   positions. It splits lines itself: `str.splitlines()` also splits on U+0085,
   U+2028 and other characters that are content in YAYS.
3. **Parser.** A hand-written recursive-descent parser over those lines, following
   the grammar in SPEC Appendix A: block mappings and sequences by indentation,
   flow collections, the three flow scalar styles (plain and quoted, on one line or
   several) and block scalars. It
   builds the node tree and decodes escapes in double-quoted scalars, including
   surrogate pairs, which it reports (or rejects, with `allow_surrogate_pairs=False`)
   because it knows their position. It recognizes the constructs YAYS excludes
   (anchors, tags, `?` keys, directives, ...) so it can say what is not permitted
   rather than reporting a generic syntax error.
4. **Tree.** Internal types in `tree.py`: `MappingNode`, `SequenceNode` and
   `ScalarNode` (text, style, flow or block, start and end position). They are
   not PyYAML's `yaml.nodes`; `compose` converts them into those (step 6).
5. **Constructor.** Walks the nodes and builds Python data. A plain scalar gets the
   value of its type (SPEC §11.2), and every other scalar is a `str`. It logs each
   scalar that YAML 1.1 reads differently (SPEC §11.3), rejects duplicate keys, compared by
   value (SPEC §3.2), citing the second key's position, and rejects what Python cannot
   hold (SPEC §13.4). For `BaseLoader` it builds the data with every scalar as its
   text after the same check for duplicate keys, without Python's limits.
6. **Composing.** `compose` runs steps 1 to 5, so it accepts, rejects and
   reports exactly as `load` does with the same Loader, then converts the tree
   into the public node classes of `nodes.py`, with YAYS's tags and PyYAML's marks,
   and discards the data. The constructor and the converter decide types the same way, through
   `schema.py` (`core_type`). Building the data it does
   not return costs time, but keeps one place that decides what is a valid
   document.
7. **Round trip.** `YAML()` in round-trip mode runs steps 1 to 5 as well, then
   `roundtrip.py` finds the comments from the node positions the parser
   records. On a line outside a block scalar's body, a comment starts at the
   first `#` at or after the end of the last node that ends on the line (from
   the start of the line when none does) that starts the line or follows
   whitespace: YAYS allows only indicators and whitespace there (SPEC §5).
   Each comment attaches to an entry or to the root (API.md, "Round-trip
   mode"), and the commented types are built from the tree with the comments,
   styles and null spellings on them. The parser itself is unchanged, so
   `load` pays nothing for round-trip mode.
   The builder also records where each entry was (its raw lines, from the
   comment lines before it to the end of its value), each collection's columns,
   the document's head and tail lines, line breaks and byte order mark, and a
   snapshot of each entry's value.

**Why not PyYAML's scanner, parser and composer?** YAYS's grammar is small: no
tags, anchors, explicit keys or directives. A direct
parser is easier to audit (DESIGN.md goal: strict input), gives specific messages
for excluded YAML features, and avoids building token and event streams that
YAYS does not need. The cost is that PyYAML's low-level APIs (`scan`, `parse`,
`emit`, `serialize`) have no natural equivalent; see API.md. `compose` does,
since the parser builds a node tree; it is converted rather than exposed so
that the parser's tree can stay small and private.

## Dump pipeline

Round-trip mode passes the comments and styles of the commented types to the
emitter beside the data, keyed by the collection they belong to, with whether
each entry is unchanged since it was loaded. The emitter writes an unchanged
entry's raw lines, recurses into a block collection whose entries changed at its
own columns, and writes changed and new entries by the settings, a comment where
its entry is written and a style where the value can still be written in it.
Settings the program set are applied where the document differs from them.

1. **Representer.** Walks the input and builds nodes:
   - Dispatches on type, checking `bool` before `int` (SPEC §12.1 rule 6). Other
     types raise `RepresenterError`. Subclasses of the accepted types are refused too.
   - Keeps numbers, booleans and null as they are, for the emitter to write.
   - In json mode, casts each number or boolean key to a string and reports it with
     the path of its mapping (SPEC §12.3), and refuses null keys, infinities and NaN
     (SPEC §12.6). Refuses keys that collide, naming both (SPEC §12.1 rule 4).
   - Keeps a stack of the containers being visited (by `id()`) to refuse cycles
     (SPEC §12.1 rule 7). A container reached again by another path is simply
     written again, as a copy.
   - Refuses strings with unpaired surrogates (SPEC §12.4 rule 9).
2. **Emitter.** Writes the nodes in the chosen mode:
   - **yays mode** (SPEC §12.5): block style for non-empty collections unless the
     caller asks for flow style, `{}` and `[]` when empty, and PyYAML's layout
     (a sequence at its key's indentation, compact collections after `-`), or,
     for `YAML()`, ruamel.yaml's layout: a mapping indent, a sequence indent and
     a dash offset, with each item counted from its item column (API.md,
     "ruamel.yaml"). For
     each scalar, the first style that represents it exactly, in PyYAML's order
     of preference: plain, single-quoted, double-quoted with escapes; literal
     block scalars for multi-line values where SPEC §9.4 can represent them
     exactly. Plain is chosen only when `schema.can_be_plain` says the parser
     reads it back unchanged and neither YAYS nor YAML 1.1 gives it another type. DESIGN.md lists the extra quoting that keeps YAML 1.1 readers in step.
   - **json mode** (SPEC §12.6): a JSON text, with only the escapes JSON and YAML share.
   - In both: escapes characters that are not allowed raw (SPEC §12.4 rule 5,
     rule 10), refuses keys over 1024 characters once their written form is known
     (rule 6), and writes LF line breaks.
3. **Output.** Builds a `str`, then returns it, encodes it as UTF-8, or writes it
   to the stream.

## Reporting

A `Reporter` belongs to one call. It has one method per kind of report: casts,
surrogate pairs and YAML 1.1 differences, which have no warning.

- The first cast and the first pair call `warnings.warn` with `CastWarning` or
  `SurrogatePairWarning`, attributed to the caller's line with
  `skip_file_prefixes` (Python 3.12+), which skips every frame inside the package.
- Every report emits one INFO record on the package logger. The structured
  details go in the record's `extra` attributes (see API.md), so handlers do not
  need to parse the message.
- Reports are made as they are found: surrogate pairs by the parser, YAML 1.1
  differences by the constructor, which runs only after the whole document has parsed. A
  document rejected later in the same call (a duplicate key, or a surrogate pair
  followed by a syntax error) may therefore already have produced a warning and
  records, but no data is returned. If the caller's warning filter turns the
  warning into an error, the call stops at the first cast or pair.

## Errors

The `error` module mirrors PyYAML's exception names and hierarchy (`YAMLError`,
`MarkedYAMLError`, `ReaderError`, `ScannerError`, `ParserError`, ...), so existing
`except` clauses keep working. `Mark` keeps PyYAML's 0-based `line` and `column`
attributes for compatibility; messages show them 1-based, as PyYAML does.

## Compatibility layers

The PyYAML module functions, the Loader and Dumper classes and the
ruamel.yaml-style `YAML` class are thin wrappers around one core load
function and one core dump function. Behavior lives in the core, never in a
wrapper.

## Module layout

The import package is `yays`.

```text
yays/
    __init__.py       public API: PyYAML-compatible functions and re-exports
    core.py           the core load, compose and dump functions, dump keyword checks
    error.py          YAMLError hierarchy, Mark
    reporting.py      CastWarning, SurrogatePairWarning, Reporter, logger
    reader.py         decoding, character checks, lines and positions
    parser.py         recursive-descent parser, escapes, surrogate pairs
    tree.py           internal node tree built by the parser
    nodes.py          public node classes of PyYAML's shape, for compose
    schema.py         types of plain scalars, number text, plain-scalar rules (shared)
    constructor.py    nodes → Python data, types, duplicate keys
    representer.py    checked data for the emitter, casts of keys, cycles, key collisions
    emitter.py        nodes → text, yays and json modes
    loader.py         PyYAML-compatible Loader classes
    dumper.py         PyYAML-compatible Dumper classes
    unsupported.py    the PyYAML names py-yays refuses, and the reason for each
    ruamel_compat.py  ruamel.yaml-style YAML class
    roundtrip.py      round-trip mode: comments attached to nodes, commented data
    comments.py       CommentedMap and CommentedSeq (public, ruamel.yaml's names)
    scalarstring.py   the scalar string subclasses (public, ruamel.yaml's names)
```

The parser is a `Parser` class with one method per grammar production in SPEC
Appendix A. Block-context methods leave `self.ln` at the first line after their
node; flow-context methods return the position after theirs. Quoted scalars
are cached by position, because a line is scanned once to see whether it starts
with a key and again to parse it, and a surrogate pair must be reported once.

Every source file starts with `# SPDX-License-Identifier: LGPL-3.0-or-later`.

## Testing

- Tests are grouped by spec section, and each one cites the rule it checks
  (`SPEC §8.2 rule 4`), so they can later be matched against the shared
  conformance suite.
- Round trip: dumping and loading any accepted input gives the input, types
  included, with json mode's keys cast.
- Comparison with PyYAML: for documents that avoid the differences listed in
  SPEC §2.4, py-yays and PyYAML give the same nesting and the same sequence
  lengths.
- Reporting: exactly one warning per call and one record per cast, pair or YAML 1.1
  difference.
- Framework: pytest, with one test file per spec area under `tests/`. The round
  trip uses seeded random data built from awkward strings, in both modes and
  with several options, and checks json-mode output with `json.loads`. The
  `>>>` examples in USAGE.md run as doctests.
- Reference parsers: dumper output is loaded with PyYAML (YAML 1.1) and
  with ruamel.yaml's pure-Python parser (YAML 1.2), and a
  corpus of valid documents is compared with ruamel.yaml, types included
  (`tests/test_ruamel.py`, which also lists ruamel.yaml's known deviations).
  Both are optional test dependencies; their tests are skipped without them.
