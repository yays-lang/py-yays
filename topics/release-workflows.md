# Topic: release-workflows

GitHub Actions for py-yays: CI (ruff and pytest) on every push and pull request,
and a release published to PyPI by trusted publishing when the owner pushes a
version tag upstream (`RELEASING.md`). The upstream holds `develop`, `main` and
`release/*`; other branches live in the owner's fork
(`yays-project/DEVELOPMENT.md`).

- Stages: `feature/release-workflows` (infrastructure; no spec or tests stage,
  since it changes no library behavior).
- Needs: none.
- Not run on GitHub yet: the repositories do not exist. The build, `twine
  check`, the version check and the tag-on-branch check were run locally.
