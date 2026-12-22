# Using py-yays

A guide to loading and dumping YAYS with py-yays, and to moving existing PyYAML
code over. [API.md](API.md) is the full reference.

**Status: in development.** These examples run against the Phase 1 code on
`develop` (the test suite checks them). Items marked **Proposed** in API.md may
still change, and warning and error messages are not part of the API.

**Import name.** The import package is `yays`. The examples call it `yaml`,
the way code switching from PyYAML would import it (`import yays as yaml`).

## Loading

```python
>>> yaml.safe_load("""
... name: example
... port: 8080
... debug: false
... timeout:
... tags: [web, api]
... """)
{'name': 'example', 'port': 8080, 'debug': False, 'timeout': None, 'tags': ['web', 'api']}
```

Plain (unquoted) scalars have YAML 1.2's core types, keys included:

| Written | Loads as |
|---------|----------|
| `8080`, `-1`, `0x1F`, `0o17` | `int` |
| `3.14`, `1e3`, `.inf`, `.nan` | `float` |
| `true`, `True`, `TRUE`, `false`, `False`, `FALSE` | `bool` |
| `null`, `Null`, `NULL`, `~`, or no value | `None` |
| anything else, and anything quoted | `str` |

A number's text is not kept, so quote what only looks like one:

```yaml
version: "1.10"     # without quotes this is the number 1.1
```

### YAML 1.1 forms

`yes`, `no`, `on`, `off`, dates, `1_000` and `1:30` are strings. PyYAML, which reads
YAML 1.1, gives them other types, and it reads some numbers differently (`0777` is
511 there and 777 here). py-yays logs each one at `INFO`, with its position, and issues
no warning:

```python
import logging
logging.basicConfig(level=logging.INFO)
```

Each record carries the details as attributes (`record.yaml11`, see API.md), so a
logging handler can collect them, for example to list every `yes` in a set of
configuration files.

### What is rejected

YAYS is a strict subset of YAML, so some YAML is an error:

```python
>>> try:
...     yaml.safe_load("base: &defaults {retries: 3}")
... except yaml.YAMLError as error:
...     print(error)
anchors are not permitted (SPEC §3.1)
  in "<unicode string>", line 1, column 7
```

Also rejected: tags (`!!int 3`), aliases and merge keys (`<<: *base`), multiple
documents, an empty or comment-only document, duplicate keys, `? ` keys, and
keys on several lines.
Catch `yaml.YAMLError` to handle all of them.

## Dumping

```python
>>> print(yaml.safe_dump({"debug": False, "name": None, "port": 8080, "ratio": 0.5}), end="")
debug: false
name: null
port: 8080
ratio: 0.5
```

Values keep their types: loading this output gives the same data. Strings that would load
as something else are quoted, and so are those that PyYAML would read as something
else:

```python
>>> print(yaml.safe_dump({"port": "8080", "version": "1.10", "legacy": "no"}), end="")
port: '8080'
version: '1.10'
legacy: 'no'
```

### Types that can't be dumped

Only `str`, `int`, `float`, `bool`, `None`, `dict`, `list` and `tuple` are
accepted. Anything else raises `yaml.RepresenterError` instead of being turned
into a string behind your back. Convert such values first:

| Value | Convert with, for example |
|-------|---------------------------|
| `Decimal` | `str(value)` |
| `datetime`, `date` | `value.isoformat()` |
| `set`, `frozenset` | `sorted(value)` |
| `bytes` | `base64.b64encode(value).decode("ascii")` |
| enums, dataclasses, custom objects | their value, or `dataclasses.asdict(obj)` |

Keys can be `str`, `int`, `float`, `bool` or `None`, and keep their types too: `1` is
written `1:` and `"1"` is written `'1':`.

### JSON output

The json mode writes a document that any JSON parser reads, and that is still
YAYS:

```python
>>> print(yaml.safe_dump({"name": None, "port": 8080}, mode="json"), end="")
{"name": null, "port": 8080}
```

JSON's keys are always strings, so a number or boolean key is **cast** to one (`1` is
written `"1"`). py-yays issues one `CastWarning` per call and logs every such key at
`INFO` with the path of its mapping. Two keys that become the same string (`1` and `"1"`)
are an error, not a silent overwrite, and so are a `None` key, infinities and NaN,
which JSON does not have. To refuse casts, or to accept them silently:

```python
import warnings
warnings.simplefilter("error", yaml.CastWarning)     # or "ignore"
```

## Reading JSON

Almost every JSON text is a YAYS document, so `safe_load` reads JSON files.
Values have the types `json.loads` gives them. The few JSON texts that are not YAYS documents (duplicate keys, keys over 1024
characters, a few raw control characters, ...) are listed in SPEC §2.3.

Python's `json.dumps` writes characters such as emoji as surrogate pairs
(`"\ud83d\ude00"`) unless given `ensure_ascii=False`. py-yays combines a pair into
the character it stands for and issues a `SurrogatePairWarning`, because other
YAML tools disagree about these escapes. To refuse them instead:

```python
yaml.safe_load(text, allow_surrogate_pairs=False)
```

## Migrating from PyYAML

1. **Change the import.** `import yaml` becomes `import yays as yaml`. The
   function, class and exception names stay the same.
2. **Load every document you depend on once, with INFO logging on.** Anything outside
   YAYS (anchors, tags, merge keys, multiple documents) fails with its position, and
   every value that PyYAML would type differently (`yes`, `2026-12-22`) is logged with
   its position. Write `true` for `yes`, and convert dates where they are used.
3. **Check your dumps.** Output looks the same for plain data, but some types are
   refused.

The differences in one place:

| Area | PyYAML | py-yays |
|------|--------|--------|
| `8080`, `3.14`, `true` | `int`, `float`, `bool` | the same |
| `yes`, `no`, `on`, `off`, `2026-11-20`, `1_000`, `1:30` | `bool`, `date`, `int` | `str`, logged at INFO |
| `0777`, `0o17`, `08`, `1e3` | `511`, `"0o17"`, `"08"`, `"1e3"` | `777`, `15`, `8`, `1000.0`, logged at INFO |
| `1e999`, `1.0e+999` | `"1e999"`, `inf` | error: too large for a `float` |
| `1` and `true` as keys of one mapping | one entry is lost | error: Python cannot hold both |
| `null`, `~`, empty value | `None` | `None` |
| Anchors, aliases, merge keys, tags, directives | supported | error |
| Multiple documents; empty document | supported; `None` | error |
| Duplicate keys | the last one wins | error |
| Encodings | UTF-8, UTF-16, UTF-32 | UTF-8 only |
| Dumping `bytes`, `set`, `date`, `datetime` | `!!binary`, `!!set`, timestamps | `RepresenterError` |
| Dumping the same list or dict twice | anchor and alias (`&id001`) | written twice |
| Long strings on dump | folded across lines at `width` | kept on one line; folded ones are read |
| Key order on dump | sorted (`sort_keys=True`) | input order (`sort_keys=False`) |
| Strings with line breaks on dump | single-quoted over several lines, each line break a blank line; double-quoted with `\n` if a character needs an escape | literal block scalar (`\|`) |
| A root scalar on dump | followed by `...` | no document end marker |
| `add_constructor`, `add_representer`, `YAMLObject` | supported | not supported (API.md) |

## Migrating from ruamel.yaml

Change the import; the `YAML` object works as before for loading and dumping:

```python
>>> from yays import YAML   # was: from ruamel.yaml import YAML
>>> import sys
>>> y = YAML()
>>> y.indent(mapping=2, sequence=4, offset=2)
>>> data = y.load("servers:\n- name: alpha\n  port: 8080\n")
>>> data == {"servers": [{"name": "alpha", "port": 8080}]}
True
>>> y.dump(data, sys.stdout)
servers:
  - name: alpha
    port: 8080

```

Output follows PyYAML's defaults rather than ruamel.yaml's: non-ASCII characters are
escaped unless `allow_unicode` is set. Round-trip mode, the default, turns it on, so a
document comes back as it was written.
`YAML(typ="safe")` (and `"base"`, `"unsafe"`, `"full"`)
writes collections of scalars in flow style, as ruamel.yaml does. The default,
`typ="rt"`, keeps comments, key order and styles through a load and dump, as
ruamel.yaml's does (DESIGN.md); the other `typ` values and the PyYAML-style
functions drop comments. `version`, `allow_duplicate_keys=True`, custom
representers and constructors, and `register_class` are refused (API.md,
"ruamel.yaml").

The differences in one place:

| Area | ruamel.yaml | py-yays |
|------|-------------|--------|
| `8080`, `3.14`, `true` | `int`, `float`, `bool`; in round-trip mode, subclasses that keep the text (`ScalarFloat`, ...) | `int`, `float`, `bool` |
| `2026-11-20`, `1_000` | `date`, `int` | `str`, logged at INFO |
| `typ="base"` | every scalar a string, null too; dumps a tagged string of the whole document | loads the same; dumps as `typ="safe"` |
| Anchors, aliases, merge keys, tags, `%YAML`, multiple documents | supported | error |
| Duplicate keys | error, or the first one is kept with `allow_duplicate_keys` | error; `allow_duplicate_keys=True` is refused |
| An unchanged document in round-trip mode | indentation, quotes and escapes normalized; a byte order mark dropped | written back line for line, CR LF and a byte order mark included; settings the program sets change only what they govern (API.md, "Round-trip mode") |
| Non-ASCII text on dump | written as is | written as is in round-trip mode; escaped with `typ="safe"` and the others unless `allow_unicode` |
| Null on dump | an empty value in round-trip mode, `null` otherwise | `null`; in round-trip mode the spelling it was loaded with, if any |
| Strings with line breaks on dump | double-quoted with `\n` | literal block scalar (`\|`) |
| Long strings on dump | folded across lines at `width` | kept on one line; folded ones are read |
| `indent()` with `sequence - offset < 2` | invalid YAML for a mapping in an item | the item starts two columns after its `-` |
| A comment line before the next outer key | kept with the nested collection | kept by its column (API.md, "Round-trip mode") |
| `ca`, `lc`, anchors and tags on the commented types | provided | not provided |
| `yaml_add_eol_comment("", key)` | `IndexError` | removes the comment |
| `register_class`, `representer.add_representer`, `constructor.add_constructor` | supported | `NotImplementedError` |
| Dumping `datetime`, `set`, other classes | supported | `RepresenterError` |

Round-trip mode, the default, writes back what the program did not change, line
for line, and only that:

```python
>>> y = YAML()
>>> doc = y.load("# servers\nport: 8080   # local only\nhost: example\n")
>>> doc["port"] = 9090
>>> y.dump(doc, sys.stdout)
# servers
port: 9090   # local only
host: example

```
