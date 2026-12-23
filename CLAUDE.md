# CLAUDE.md

Guidance for working in py-yays. The workspace `../CLAUDE.md` covers the YAYS
invariants, the repo layout and the branching process; read it first, and read
`DESIGN.md` and `ARCHITECTURE.md` before changing code.

## Commands

```sh
python3 -m venv .venv && .venv/bin/pip install -e '.[test,lint]'   # once
.venv/bin/pytest                    # all tests (warnings are errors)
.venv/bin/pytest tests/test_flow.py # one spec area
.venv/bin/ruff check yays tests      # lint
.venv/bin/ruff format yays tests     # format
```

## Layout

- `yays/`: the package (module map in `ARCHITECTURE.md`). Every source file
  starts with `# SPDX-License-Identifier: LGPL-3.0-or-later`.
- `tests/`: one file per spec area; `tests/helpers.py` has `load`, `dump`,
  `rejects` and `reports`. Each test cites the rule it checks (`SPEC §8.2 rule 4`).

## Rules of thumb

- A scalar rule used by both directions belongs in `schema.py`; the emitter may
  write a string plain only if `schema.can_be_plain` accepts it.
- Error messages name the rule broken, with its SPEC section.
- New dump behavior needs a round-trip case in `tests/test_roundtrip.py`.
- No file holds the version: pbr takes it from the git tags. A commit whose change
  needs a minor version has `Sem-Ver: feature` in its footer (`RELEASING.md`,
  "Versions").
- When writing escapes such as `\u2028` into files through tools, check the file
  afterwards: some tool layers decode `\uXXXX`. In Python source, prefer the
  8-digit `\U00002028` form, which survives.
