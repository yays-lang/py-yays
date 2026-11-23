# Topic: not-implemented

`dump_all`/`safe_dump_all` with more than one document raise
`NotImplementedError` (zero stays `ValueError`), and `add_constructor`,
`add_multi_constructor`, `add_representer` and `add_multi_representer` exist
and raise `NotImplementedError`, as decided in `DESIGN.md` (topic
phase-1-decisions, landed e24e186).

- Stages: `tests/not-implemented`, `feature/not-implemented`.
- Needs: none (the spec stage landed with phase-1-decisions).
