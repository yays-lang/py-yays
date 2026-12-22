# Topic: multi-line-scalars

Plain and quoted values on several lines are read, folded as YAML folds them, so that
files PyYAML and ruamel.yaml wrote load; round-trip mode writes them back as read
(SPEC §9.6; API.md, "Round-trip mode"; DESIGN.md, "Multi-line strings are literal
block scalars").

- Stages: `spec/multi-line-scalars`, `tests/multi-line-scalars`,
  `feature/multi-line-scalars`.
- Needs: `yays-spec:spec/multi-line-scalars@4ef271a` (landed).
- Also fixed here, since both come from the lines inside a value: a blank line inside a
  flow collection on several lines was written again before the next entry when that
  entry changed.
