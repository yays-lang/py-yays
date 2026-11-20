# pyJAML Design

How pyJAML implements the JAML specification, and why. The specification
(`SPEC.md` in the `jaml-spec` repository) is normative. This document records
pyJAML's own choices, including the implementation-defined behavior the spec
requires implementations to document.

**Status: planned.** Nothing is implemented yet. This describes the intended
behavior and is updated as decisions are made. Open decisions are tracked in
`jaml-project/pyJAML/TODO.md`.

## Goals

- **Drop-in compatibility.** Match the public APIs of PyYAML (`safe_load`, `load`,
  `safe_dump`, `dump`, the `*_all` variants, Loader/Dumper classes, exceptions),
  and of ruamel.yaml where practical, so existing code works by changing only the
  import.
- **Strict input.** Input outside the JAML subset is an error, raised with a clear
  message and position. It is never silently accepted or reinterpreted.
- **Valid output.** Dumper output is always a JAML document, and so valid YAML 1.2.
- **Documented divergence.** Where the PyYAML or ruamel.yaml API cannot be honored
  (tags, custom constructors for non-JSON types, ...), pyJAML documents the
  difference rather than emulating it partially.

## Differences from PyYAML

**Scalars load as strings.** This is the main known exception to drop-in
compatibility. `port: 8080` loads as `{'port': '8080'}`, not `{'port': 8080}`, and
`enabled: true` as `{'enabled': 'true'}`. Only plain `null`, `Null`, `NULL`, `~`
and empty values load as `None`. Code that expects `int`, `float` or `bool` from a
load has to convert values itself.

Other differences:

- Documents outside the JAML subset are rejected: anchors and aliases, tags,
  directives, multiple or empty documents, explicit and collection keys, and the
  rest of SPEC §10. PyYAML accepts most of these.
- `int`, `float` and `bool` values and keys are written as strings, so a dump
  followed by a load gives strings back.
- Fewer types are accepted on dump. `bytes`, `set`, `datetime.date` and
  `datetime.datetime`, which PyYAML's `safe_dump` writes as `!!binary`, `!!set`
  and timestamps, raise `RepresenterError`.
- Shared lists and dicts are written as copies. PyYAML writes anchors and aliases
  (`&id001`, `*id001`).

## Loading

- Result types: `dict` (in document order), `list`, `str` and `None`.
- Casts (SPEC §11.2) are reported in two ways (SPEC §11.3):
  - `warnings.warn(...)` once per load call, the first time a cast occurs, with
    `CastWarning`, a `UserWarning` subclass, so callers can filter it or turn it
    into an error;
  - a `logging` record at INFO for every cast, with its position (1-based line
    and column, counted in code points), the original text and the core type it
    would have had.
- `\u` surrogate pairs (SPEC §9.3 rule 4, §11.5) are combined into one character
  and reported like casts, with a separate `UserWarning` subclass (proposed name
  `SurrogatePairWarning`) and an INFO record per pair giving its position, the
  escape text and the resulting code point. A keyword (proposed
  `allow_surrogate_pairs=True`) turns pairs into a positioned error when `False`.
  Lone surrogates are always errors.

## Dumping

- Accepted types: `str`, `int`, `float`, `bool`, `None`, `dict`, `list`, and
  `tuple` (written as a sequence). Anything else (`Decimal`, `datetime`, `bytes`,
  `set`, custom objects, ...) raises `RepresenterError`, as PyYAML's `safe_dump`
  does for types it does not know.
- Casts: `int` becomes its decimal string, `bool` becomes `"true"` or `"false"`,
  and `float` becomes `repr(value)` (`"3.14"`, `"1e+100"`, `"nan"`, `"inf"`,
  `"-inf"`). `bool` is a subclass of `int`, so it is checked first. `None` is not
  cast: it is written as `null`.
- Keys: `int`, `float` and `bool` keys are cast and reported like values. `None`
  and other key types are refused, as are keys that collide after casting
  (`1` and `"1"`).
- Casts are reported as on load, with the key path in place of a position.
- Two output modes, jaml (default) and json (SPEC §12.4–§12.6).
- No surrogate escapes are written, and strings that contain unpaired surrogates
  are refused (SPEC §12.4 rule 9).

## Implementation-defined behavior

The spec leaves these to each implementation and requires them to be documented.

| Topic | Spec | pyJAML |
|-------|------|--------|
| Float text | §12.2.1 | `repr()`: the shortest text that converts back to exactly the same binary64 `float`. Meets rule 3. |
| Subclasses of accepted types (`OrderedDict`, `IntEnum`, ...) | §12.1 rule 5 | Not decided yet. |
| Limits (document size, nesting depth, scalar length, ...) | §13.4 | Not decided yet. Python's own limit on converting large `int`s to strings (`sys.get_int_max_str_digits()`, 4300 digits by default) applies when dumping unless pyJAML works around it. |
| Keeping comments | §12.4 rule 8 | Not decided yet. |
| Open spec questions | Appendix B | pyJAML follows the provisional answers until they are decided. |

## Names

Public names that contain the format's name (the distribution, the import package
and the logger) wait for the final name, because they are costly to change. Other
public names avoid it (`CastWarning`, not `JamlCastWarning`).
