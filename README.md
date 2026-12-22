# py-yays

Python implementation of YAYS (pronounced *yays*, rhymes with *days*), intended as a drop-in replacement for PyYAML and
ruamel.yaml. YAYS is the strict subset of YAML 1.2 that lines up with JSON, plus
end-of-line comments. Its specification is in the `yays-spec` repository.

## Status

In development. The loader and dumper with PyYAML's functions, `compose`, and
ruamel.yaml's `YAML` class with comments kept in round trips are on `develop`. There is
no release yet, so no versions are supported. Python 3.12 or later is required.

## Differences from PyYAML

**YAML 1.1 forms are strings.** `8080`, `3.14`, `true` and `null` load as `int`,
`float`, `bool` and `None`, but `yes`, `no`, `on`, `off` and dates such as `2026-12-22`
load as strings, as in YAML 1.2. PyYAML gives them other types, so py-yays logs each
one at `INFO`.

Documents outside the YAYS subset (anchors, tags, multiple documents, ...) are
rejected, and the dumper accepts fewer types. [USAGE.md](USAGE.md#migrating-from-pyyaml)
lists every difference.

## Documentation

| Document | Contents |
|----------|----------|
| [USAGE.md](USAGE.md) | Guide: loading, dumping, JSON, migrating from PyYAML. |
| [API.md](API.md) | Reference: public functions, classes, keywords, exceptions, warnings, log records. |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Internals, for contributors: pipeline, modules, where each rule is enforced. |
| [DESIGN.md](DESIGN.md) | Goals, decisions and their reasons, implementation-defined behavior. |
| [RELEASING.md](RELEASING.md) | For maintainers: where branches live, making a release, the CI and release workflows. |

They describe the code on `develop`, which may still change until the first release.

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
