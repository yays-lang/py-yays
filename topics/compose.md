# Topic: compose

`compose` and `compose_all` return PyYAML-shaped nodes (`yays.nodes`) with
YAYS's tags and PyYAML's marks; the rest of the PyYAML surface found missing by
the audit of 2026-11-22: `scan`, `parse`, `emit`, `serialize`, `serialize_all`
and the class-level extension hooks raise `NotImplementedError`, `warnings()`
returns `{}`, and the Loaders gain `check_node`, `get_node` and
`get_single_node` (API.md, "Composing", "Not supported"; DESIGN.md, "No
extension hooks, and `compose` as the only low-level API").

- Stages: `spec/compose`, `tests/compose`, `feature/compose`.
- Needs: none.
