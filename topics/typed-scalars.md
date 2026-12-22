# Topic: typed-scalars

Plain scalars, keys included, load as `int`, `float`, `bool` and `None`; YAML 1.1 forms
load as strings and are logged; dumping keeps types, and only json mode casts, and only
keys; `BaseLoader` loads strings; `quote_typed_strings` is gone (API.md, "Loading",
"Dumping", "Logging"; DESIGN.md, "Plain scalars have their types").

- Stages: `spec/typed-scalars`, `tests/typed-scalars`, `feature/typed-scalars`.
- Needs: `yays-spec:spec/typed-scalars@1374c5f` (landed), and this repository's
  `multi-line-scalars`.
