# py-yays Design

Why py-yays behaves the way it does, and the implementation-defined behavior the
specification requires implementations to document. The specification
(`SPEC.md` in the `yays-spec` repository) is normative.

**Status: planned.** Nothing is implemented yet. Decisions are recorded here as
they are made; open ones are tracked in `yays-project/py-yays/TODO.md`. The other
documents are listed in the [README](README.md#documentation).

## Goals

- **Drop-in compatibility.** Match the public APIs of PyYAML (`safe_load`, `load`,
  `safe_dump`, `dump`, the `*_all` variants, Loader/Dumper classes, exceptions),
  and of ruamel.yaml where practical, so existing code works by changing only the
  import. Scalars loading as strings is the main known exception (USAGE.md,
  "Migrating from PyYAML").
- **Strict input.** Input outside the YAYS subset is an error, raised with a clear
  message and position. It is never silently accepted or reinterpreted.
- **Valid output.** Dumper output is always a YAYS document, and so valid YAML 1.2.
- **Documented divergence.** Where the PyYAML or ruamel.yaml API cannot be honored
  (tags, custom constructors for non-JSON types, ...), py-yays documents the
  difference rather than emulating it partially.

## Decisions

### Casts are reported through `warnings` and `logging`

SPEC §11.3 asks for one warning per call through the host's warning mechanism,
plus a detail record per cast. In Python these are the `warnings` and `logging`
modules: callers already know how to filter, escalate and collect both, with no
py-yays-specific setup. A dedicated `UserWarning` subclass, `CastWarning`, lets
callers act on casts alone. Surrogate pairs get their own subclass (proposed
`SurrogatePairWarning`), so either can be handled without the other (SPEC §11.5).
Log records are at INFO, so they stay quiet unless asked for.

The warning is issued at the first cast. A caller who turns it into an error
stops the call there.

### Only JSON-shaped types are dumped

The dumper accepts `str`, `int`, `float`, `bool`, `None`, `dict`, `list` and
`tuple`, and raises `RepresenterError` for anything else, as PyYAML's `safe_dump`
does for types it does not know. Turning other values into strings with `str()`
would hide mistakes: a `Decimal`, a `datetime` or an object written that way
loads back as a string nobody asked for. `bool` is checked before `int`, because
it is a subclass of `int` (SPEC §12.1 rule 6).

### Floats are written with `repr()`

`repr()` gives the shortest text that converts back to exactly the same binary64
`float`, which is what SPEC §12.2.1 rule 3 recommends, and it is what Python users
already see.

### One way to load and dump (proposed)

Every Loader class and every load function behaves the same, and so does every
Dumper class. PyYAML's safe, full and unsafe loaders differ in which tags they
construct, and YAYS documents have no tags, so the distinction has nothing to act
on. Keeping all the names lets existing code run unchanged.

### A dedicated parser (proposed)

py-yays parses YAYS directly, rather than adapting PyYAML's token and event
pipeline. YAYS's grammar is small enough for an auditable recursive-descent
parser, and a parser that knows the excluded features can name them in its
errors. See ARCHITECTURE.md.

### Names

Public names that contain the format's name are costly to change, so they are kept
to the few that need it: the import package (`yays`, decided), the distribution
(`yays`, **Proposed**) and the logger (`yays`, **Proposed**). The project and its
repository are named py-yays; the import package drops the prefix, the way PyYAML
imports as `yaml`. Other public names avoid the format's name (`CastWarning`, not
`YaysCastWarning`).

## Implementation-defined behavior

The spec leaves these to each implementation and requires them to be documented.

| Topic | Spec | py-yays |
|-------|------|--------|
| Float text | §12.2.1 | `repr()`: the shortest text that converts back to exactly the same binary64 `float`. Meets rule 3. |
| Subclasses of accepted types (`OrderedDict`, `IntEnum`, ...) | §12.1 rule 5 | Not decided yet. |
| Limits (document size, nesting depth, scalar length, ...) | §13.4 | Not decided yet. Python's own limit on converting large `int`s to strings (`sys.get_int_max_str_digits()`, 4300 digits by default) applies when dumping unless py-yays works around it. |
| Keeping comments | §12.4 rule 8 | Not decided yet. |
| json-mode layout | §12.6 rule 7 | Proposed: as `json.dumps`, controlled by `indent` (API.md). |
| Reports for a document that is then rejected | §11.3 (see IMPLEMENTING.md, "Reporting") | Casts and pairs are reported as they are found, so some may be reported before the error. |
| Open spec questions | Appendix B | py-yays follows the provisional answers until they are decided. |
