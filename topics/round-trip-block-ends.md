# Topic: round-trip-block-ends

Editing a loaded document never changes data the program did not touch, at the two
places where it did: after a block scalar, where a comment, a blank line or a final
line break could become its text, and after `...`, where an entry could be written
(SPEC §6.1, §9.4, §12.4 rules 1 and 2; API.md, "Dumping" and "Line for line").

- Stages: `bugfix/round-trip-block-ends` (tests, then the fixes).
- Needs: `bugfix/blank-block-scalar`, for how a block scalar of blank lines loads.
