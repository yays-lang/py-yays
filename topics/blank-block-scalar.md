# Topic: blank-block-scalar

A block scalar with only blank lines is empty, however long they are, when more of
the document follows it (SPEC §9.4 rule 4; YAML 1.2.2 §8.1.1.1). It loaded the spaces
past the first column as text.

- Stages: `bugfix/blank-block-scalar` (tests, then the fix).
- Needs: none.
