# Topic: round-trip

`YAML()` in round-trip mode keeps comments, key order, collection and
block-scalar styles, null spellings, and with `preserve_quotes` quotes, through
a load and dump (API.md, "Round-trip mode"; DESIGN.md, "Comments are kept by
`YAML()` in round-trip mode").

- Stages: `spec/round-trip`, `tests/round-trip`, `feature/round-trip`.
- Needs: `spec/yaml-object` (and the tests and feature stages of yaml-object).
