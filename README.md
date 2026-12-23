# py-yays

Python implementation of YAYS (pronounced *yays*, rhymes with *days*), intended as a
drop-in replacement for PyYAML and ruamel.yaml. YAYS is the strict subset of YAML 1.2
that lines up with JSON, plus end-of-line comments.

py-yays implements version `0.1.x` of the
[YAYS specification](https://github.com/yays-lang/yays-spec).

## Install

```sh
pip install yays
```

Python 3.12 or later is required. There are no other dependencies.

## Use

Change the import, and keep PyYAML's functions:

```python
>>> import yays as yaml
>>> yaml.safe_load("""
... name: example      # comments are fine
... port: 8080
... country: no        # a string, not False
... """)
{'name': 'example', 'port': 8080, 'country': 'no'}
>>> print(yaml.safe_dump({"tags": ["web", "api"], "version": "1.10"}), end="")
tags:
- web
- api
version: '1.10'
```

`yays.YAML` is ruamel.yaml's class, and keeps comments when a document is loaded,
changed and written back.

## Status

Beta: the API may still change before 1.0. The newest release is the supported one.
[CHANGELOG.md](https://github.com/yays-lang/py-yays/blob/main/CHANGELOG.md) lists what changed.

## Differences from PyYAML

**YAML 1.1 forms are strings.** `8080`, `3.14`, `true` and `null` load as `int`,
`float`, `bool` and `None`, but `yes`, `no`, `on`, `off` and dates such as `2026-12-22`
load as strings, as in YAML 1.2. PyYAML gives them other types, so py-yays logs each
one at `INFO`.

Documents outside the YAYS subset (anchors, tags, multiple documents, ...) are
rejected, and the dumper accepts fewer types.
[USAGE.md](https://github.com/yays-lang/py-yays/blob/main/USAGE.md#migrating-from-pyyaml) lists every
difference.

## Documentation

| Document | Contents |
|----------|----------|
| [USAGE.md](https://github.com/yays-lang/py-yays/blob/main/USAGE.md) | Guide: loading, dumping, JSON, migrating from PyYAML. |
| [API.md](https://github.com/yays-lang/py-yays/blob/main/API.md) | Reference: public functions, classes, keywords, exceptions, warnings, log records. |
| [CHANGELOG.md](https://github.com/yays-lang/py-yays/blob/main/CHANGELOG.md) | Changes in each release. |
| [ARCHITECTURE.md](https://github.com/yays-lang/py-yays/blob/main/ARCHITECTURE.md) | Internals, for contributors: pipeline, modules, where each rule is enforced. |
| [DESIGN.md](https://github.com/yays-lang/py-yays/blob/main/DESIGN.md) | Goals, decisions and their reasons, implementation-defined behavior. |
| [RELEASING.md](https://github.com/yays-lang/py-yays/blob/main/RELEASING.md) | For maintainers: where branches live, making a release, the CI and release workflows. |

## Development

```sh
python3 -m venv .venv
.venv/bin/pip install -e '.[test,lint]'
.venv/bin/pytest                  # tests, grouped by spec section
.venv/bin/ruff check yays tests    # lint
.venv/bin/ruff format yays tests   # format
```

## License

Copyright (C) 2026 K. Joni Harker

py-yays is free software: you can redistribute it and/or modify it under the
terms of the GNU Lesser General Public License as published by the Free Software
Foundation, either version 3 of the License, or (at your option) any later
version.

py-yays is distributed in the hope that it will be useful, but WITHOUT ANY
WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS FOR A
PARTICULAR PURPOSE. See the GNU Lesser General Public License for more details.

You should have received a copy of the GNU Lesser General Public License along
with py-yays (see `COPYING.LESSER` and `COPYING`). If not, see
<https://www.gnu.org/licenses/>.
