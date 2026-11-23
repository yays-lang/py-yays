# Releasing py-yays

How a py-yays release reaches PyPI. The process around it (which commit is
released, maintenance branches, cherry-picks) is in
`yays-project/DEVELOPMENT.md`, "Releases".

## Contents

- [Where branches live](#where-branches-live)
- [Making a release](#making-a-release)
- [The workflows](#the-workflows)
- [One-time setup](#one-time-setup)

## Where branches live

The upstream repository, `yays-lang/py-yays` on GitHub, holds only `develop`,
`main` and the `release/<X.Y>` maintenance branches, and the version tags. Every
other branch (topics, candidates, work in progress) lives in the owner's fork.
CI runs in both; only the upstream publishes.

## Making a release

1. Set `__version__` in `yays/__init__.py` to the release's version, a bare
   version as PEP 440 writes it (`0.2.0`, `0.2.0b1`), in a commit that reaches
   `develop` by the landing cycle.
2. The owner fast-forwards `main` (or, for a patch, the `release/<X.Y>` branch)
   to that commit and pushes it upstream.
3. The owner tags that commit with the same version, with no leading `v`, and
   pushes the tag upstream: `git tag 0.2.0b1 && git push upstream 0.2.0b1`.
4. The `Release` workflow builds, checks and publishes it. Then set
   `__version__` on `develop` to the next development version (`0.2.0b2.dev0`).

A tag that is not on `main` or a `release/*` branch, or that differs from
`__version__`, fails the workflow before anything is uploaded. PyPI refuses to
replace a version once uploaded: a mistake is fixed with a new version.

## The workflows

| Workflow | Runs on | Does |
|---|---|---|
| `.github/workflows/ci.yml` | every push and pull request, upstream and in forks | `ruff check`, `ruff format --check` and `pytest` on Python 3.12 and 3.13 |
| `.github/workflows/release.yml` | a pushed tag that starts with a digit, upstream only | checks the tag is on `main` or `release/*`; builds the sdist and wheel; `twine check --strict`; checks the tag equals `yays.__version__` in the built wheel; uploads to PyPI by trusted publishing from the `pypi` environment |

No PyPI token is stored: trusted publishing gives the `publish` job a
short-lived token through GitHub's OpenID Connect.

## One-time setup

Done by the owner, once:

1. Create `yays-lang/py-yays` on GitHub and push `develop` (and `main`, once
   made) to it; fork it to the owner's account and push the topic branches
   there. Locally, name the remotes, for example `upstream` and `fork`.
2. In the upstream repository's settings, create the environment `pypi`;
   optionally require the owner's approval for it, so each upload waits for a
   click. Protect the tags matching `[0-9]*` so only the owner can push them.
3. On PyPI, add a pending trusted publisher for the project `yays`: owner
   `yays-lang`, repository `py-yays`, workflow `release.yml`, environment
   `pypi`. The first tagged release then creates the project.
