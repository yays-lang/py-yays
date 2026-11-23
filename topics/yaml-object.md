# Topic: yaml-object

ruamel.yaml's `YAML` object for the common uses (API.md, "ruamel.yaml"):
`typ`, `load`, `load_all`, `dump(data, stream)`, `dump_all`, the settings as
attributes, `indent(mapping=, sequence=, offset=)` with ruamel.yaml's layout,
`typ="safe"` writing collections of scalars in flow style, and refusals for
what YAYS cannot honor. Round-trip mode (comments, styles) is its own topic,
round-trip, built on this one.

- Stages: `spec/yaml-object`, `tests/yaml-object`, `feature/yaml-object`.
- Needs: none.
