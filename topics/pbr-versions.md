# Topic: pbr-versions

pbr builds py-yays and takes its version from the git tags: development versions count
the commits after the last release, and no file holds a version (the owner, 2026-12-22;
RELEASING.md, "Versions").

- Stages: `feature/pbr-versions` (a test, then the rest).
- Needs: none. It replaces the versions written by hand of the dev-versions topic.
