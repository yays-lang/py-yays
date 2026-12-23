# Changelog

All notable changes to py-yays. Versions follow [PEP 440](https://peps.python.org/pep-0440/);
before 1.0, a minor version may change the API.

## 0.1.0 (in development)

The first release. It implements version `0.1.x` of the
[YAYS specification](https://github.com/yays-lang/yays-spec).

### Added

- PyYAML's functions, Loader and Dumper classes, exceptions and nodes: `safe_load`,
  `load`, `safe_dump`, `dump`, `compose` and their `*_all` forms.
- ruamel.yaml's `YAML` class, which keeps comments, key order and formatting when a
  document is loaded, changed and written back.
- Input outside the YAYS subset is an error with its position.
- `mode="json"` writes JSON text.
- What PyYAML loads differently is logged at `INFO`: YAML 1.1 forms that are strings
  here (`yes`, dates), and numbers with another value or type (`0777`, `1e3`).
- Annotations for type checkers (`py.typed`).

What differs from PyYAML and ruamel.yaml, and what is not supported, is in USAGE.md
and API.md.
