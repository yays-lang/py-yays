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
{'name': 'example', 'port': '8080', 'debug': 'false', 'timeout': None, 'tags': ['web', 'api']}
```

Every scalar is a string, except null: `timeout:` with no value, and plain `null`
or `~`, load as `None`. `8080` is the string `"8080"`, and `false` is the string
`"false"`. py-yays never guesses whether something is a number, a boolean or a
date: the document can't change what type your program gets.

Because YAML would have read `8080` and `false` as an integer and a boolean, this
call also issues one `CastWarning` and logs both values (see [Casts](#casts)).

### Converting values

Your code decides what each value means:

```python
config = yaml.safe_load(text)

port = int(config["port"])
timeout = 30.0 if config["timeout"] is None else float(config["timeout"])
debug = as_bool(config["debug"])

def as_bool(text):
    if text in ("true", "True", "TRUE"):
        return True
    if text in ("false", "False", "FALSE"):
        return False
    raise ValueError(f"not a boolean: {text!r}")
```

A schema or validation library that converts strings (dataclass converters,
pydantic, attrs, ...) does the same job in one place.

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

## Casts

A **cast** is a value whose type changes between YAML and py-yays:

- on load, a plain scalar that YAML 1.2 would read as a boolean, integer or float
  (`8080`, `3.14`, `true`), or a plain key it would read as any non-string
  (`200:`, `null:`);
- on dump, an `int`, `float` or `bool` value or key written as a string.

py-yays reports casts in two ways:

- one `CastWarning` per call, through Python's `warnings` module;
- one log record per cast at `INFO`, with its position (on load) or its path
  (on dump), the value and the type it had or would have had.

### Choosing what happens

```python
import warnings

# You convert values yourself and don't need the reminder:
warnings.simplefilter("ignore", yaml.CastWarning)

# Every cast should be fixed in the file (by quoting it), so fail instead:
warnings.simplefilter("error", yaml.CastWarning)
```

By default, Python shows a warning once for each line of your code that triggers
it, so a loop of loads shows it once. To see every cast, turn on INFO logging:

```python
import logging
logging.basicConfig(level=logging.INFO)
```

Each record carries the details as attributes (`record.cast`, see API.md), so a
logging handler can collect them, for example to list every unquoted number in a
set of configuration files.

### Avoiding casts in files

Quoting a value doesn't change what py-yays loads, but it states that the value is
a string. py-yays doesn't report it, and other YAML tools read it as a string too:

```yaml
port: "8080"        # a string everywhere, not reported
version: "1.10"     # without quotes, YAML tools read this as the number 1.1
```

## Dumping

```python
>>> print(yaml.safe_dump({"debug": False, "name": None, "port": 8080, "ratio": 0.5}), end="")
debug: false
name: null
port: 8080
ratio: 0.5
```

`False`, `8080` and `0.5` were cast to strings (one `CastWarning`, three log
records). Loading this output gives `{'debug': 'false', 'name': None, 'port':
'8080', 'ratio': '0.5'}`: the original types are not stored in the document.
`None` stays `None`.

To make other YAML tools read such values as strings, quote them:

```python
>>> print(yaml.safe_dump({"port": 8080, "version": "1.10"}, quote_typed_strings=True), end="")
port: '8080'
version: '1.10'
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

Keys can be `str`, `int`, `float` or `bool`. Two keys that become the same string
(`1` and `"1"`) are an error, not a silent overwrite.

### JSON output

The json mode writes a document that any JSON parser reads, and that is still
YAYS:

```python
>>> print(yaml.safe_dump({"name": None, "port": 8080}, mode="json"), end="")
{"name": null, "port": "8080"}
```

Numbers and booleans are still written as strings, so the same data dumped in
either mode loads back the same.

## Reading JSON

Almost every JSON text is a YAYS document, so `safe_load` reads JSON files.
Numbers, `true` and `false` arrive as strings, and are reported as casts. The few
JSON texts that are not YAYS documents (duplicate keys, keys over 1024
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
2. **Find the typed values your code uses.** Run your tests with INFO logging on:
   every cast is logged with its position, which points at the values your code
   used as numbers or booleans. Convert them where they are used.
3. **Load every document you depend on once.** Anything outside YAYS (anchors,
   tags, merge keys, multiple documents) fails with its position.
4. **Check your dumps.** Output looks the same for plain data, but loads back as
   strings, and some types are refused.

The differences in one place:

| Area | PyYAML | py-yays |
|------|--------|--------|
| `8080`, `3.14`, `true` | `int`, `float`, `bool` | `str`, reported as a cast |
| YAML 1.1 forms: `yes`, `on`, `0777`, `2026-11-20` | `True`, `True`, `511`, `date` | `str` (`0777` is also reported as a cast) |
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
>>> data == {"servers": [{"name": "alpha", "port": "8080"}]}
True
>>> y.dump(data, sys.stdout)
servers:
  - name: alpha
    port: 8080

```

As everywhere in py-yays, `port` loads as the string `"8080"`, with a
`CastWarning` (see [Casts](#casts)). Output follows
PyYAML's defaults rather than ruamel.yaml's: non-ASCII characters are escaped
unless `allow_unicode` is set, and strings such as `8080` are written plain, as
`safe_dump` writes them. Round-trip mode, the default, turns both on, so a
document comes back as it was written and a new or changed `"8080"` is quoted
as ruamel.yaml quotes it.
`YAML(typ="safe")` (and `"base"`, `"unsafe"`, `"full"`, which behave the same)
writes collections of scalars in flow style, as ruamel.yaml does. The default,
`typ="rt"`, keeps comments, key order and styles through a load and dump, as
ruamel.yaml's does (DESIGN.md); the other `typ` values and the PyYAML-style
functions drop comments. `version`, `allow_duplicate_keys=True`, custom
representers and constructors, and `register_class` are refused (API.md,
"ruamel.yaml").

The differences in one place:

| Area | ruamel.yaml | py-yays |
|------|-------------|--------|
| `8080`, `3.14`, `true` | `int`, `float`, `bool` | `str`, reported as a cast |
| `typ="base"` | every scalar a string, null too; dumps a tagged string of the whole document | as `typ="safe"` |
| Anchors, aliases, merge keys, tags, `%YAML`, multiple documents | supported | error |
| Duplicate keys | error, or the first one is kept with `allow_duplicate_keys` | error; `allow_duplicate_keys=True` is refused |
| Typed-looking strings on dump (`"8080"`) | quoted, `'8080'` | quoted in round-trip mode (`quote_typed_strings`); plain with `typ="safe"` and the others unless it is set |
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
for line, and quotes a changed `"9090"` so other YAML tools read it as a string:

```python
>>> y = YAML()
>>> doc = y.load("# servers\nport: 8080   # local only\nhost: example\n")
>>> doc["port"] = "9090"
>>> y.dump(doc, sys.stdout)
# servers
port: '9090' # local only
host: example

```
