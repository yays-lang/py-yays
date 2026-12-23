# Topic: leading-tab-indicator

A block scalar whose text starts with a tab is written with an indentation
indicator, since libyaml rejects it without one (SPEC §12.4 rule 10); at the root,
where indicators are not written, such text is double-quoted (DESIGN.md, "Output
that YAML 1.1 processors read").

- Stages: `bugfix/leading-tab-indicator` (tests, then the fix).
- Needs: none.
