# Topic: tabs-after-block-scalar

A tab in the indentation of the line after a block scalar is an error on load, and
round-trip edits do not write one (SPEC §9.4 rule 5).

- Stages: `bugfix/tabs-after-block-scalar` (tests, then the fix).
- Needs: `yays-spec:spec/tabs-after-block-scalars`.
