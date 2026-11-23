# Topic: round-trip-identity

Round-trip mode writes back what the program did not change, line for line:
unchanged entries as read (spacing, quotes, escapes, comments, CR LF, a BOM),
changed and new ones by the settings at their collection's indentation;
`quote_typed_strings` on; settings set on purpose win and are logged at INFO
(API.md, "Round-trip mode"; DESIGN.md, "Round-trip mode writes back what it did
not change").

- Stages: `spec/round-trip-identity`, `tests/round-trip-identity`,
  `feature/round-trip-identity`.
- Needs: `yays-spec:spec/line-breaks-on-dump@145ae3e` (landed) and
  `yays-spec:spec/quote-on-write-back@6229247` (landed; SPEC §12.5 rule 4).
- The architecture document's description of the emitter's raw lines follows
  the feature stage.
