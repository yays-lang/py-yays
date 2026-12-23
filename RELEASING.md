# Releasing py-yays

How a py-yays release reaches PyPI. The process around it (which commit is
released, maintenance branches, cherry-picks) is in
`yays-project/DEVELOPMENT.md`, "Releases".

## Contents

- [Where branches live](#where-branches-live)
- [Versions](#versions)
- [Making a release](#making-a-release)
- [The workflows](#the-workflows)
- [One-time setup](#one-time-setup)

## Where branches live

The upstream repository, `yays-lang/py-yays` on GitHub (the remote `upstream`),
holds only `develop`, `main` and the `release/<X.Y>` maintenance branches, and the
version tags. Every other branch (topics, candidates, work in progress) lives in
the owner's fork. CI runs in both; only the upstream publishes.

## Versions

`develop` carries a development version, `X.Y.Z.devN` as PEP 440 writes it, where
`X.Y.Z` is the next release and `N` counts up from 0 until then, when the owner says
so. After `0.1.0` that is `0.1.1.dev0`, and it becomes `0.2.0.dev0` when `develop` takes
a change that needs a minor version. A release gathers the development versions before
it, and so does its section of `CHANGELOG.md`, headed `X.Y.Z (in development)` until the
release; the heading changes with the version.

Development versions are not tagged or published. There are no alpha, beta or
candidate versions.

## Making a release

A minor release (`X.Y.0`):

1. In a topic that lands on `develop` by the landing cycle, set `__version__`
   in `yays/__init__.py` to the release's version (`0.2.0`), and drop
   "(in development)" from its section in `CHANGELOG.md`. The spec version that
   `README.md`, `API.md`, `DESIGN.md` and `CHANGELOG.md` name is tagged first.
2. The owner fast-forwards `main` to that commit of `develop`, makes `release/X.Y`
   there, and pushes both upstream.
3. The owner tags that commit with the same version, with no leading `v`, and
   pushes the tag upstream: `git tag 0.2.0 && git push upstream 0.2.0`.
4. The `Release` workflow tests, builds, checks and publishes it.
5. In a topic, set `__version__` on `develop` to the next development version
   (`0.2.1.dev0` after `0.2.0`), and start its section in `CHANGELOG.md`.

A patch release (`X.Y.Z`): the fixes land on `develop` and are copied with
`git cherry-pick -x` to `release/X.Y` (`yays-project/DEVELOPMENT.md`,
"Releases"); a commit on `release/X.Y` sets `__version__` to `X.Y.Z` and writes its
section in `CHANGELOG.md`, which the copied commits leave out; the owner tags that commit and pushes the branch and the tag
upstream. When the newest `release/*` branch was patched, the owner also fast-forwards
`main` to it, and the branch is merged back into `develop` by the landing cycle. The
merge conflicts on `__version__` and `CHANGELOG.md`: keep `develop`'s version, or the
next one (`0.1.2.dev0`) if the release was the version that `develop` was leading to,
and keep the released section below the one in development.

A tag that is not on `main` or a `release/*` branch, that fails the tests, or
that differs from `__version__`, fails the workflow before anything is
uploaded. PyPI refuses to replace a version once uploaded: a mistake is fixed
with a new version.

## The workflows

| Workflow | Runs on | Does |
|---|---|---|
| `.github/workflows/ci.yml` | every push and pull request, upstream and in forks | `ruff check`, `ruff format --check` and `pytest` on Python 3.12, 3.13 and 3.14 |
| `.github/workflows/release.yml` | a pushed tag that starts with a digit, upstream only | runs the lint and tests on the tagged commit, on the same Python versions; checks the tag is on `main` or `release/*`; builds the sdist and wheel; `twine check --strict`; checks the tag equals `yays.__version__` in the built wheel; uploads to PyPI by trusted publishing from the `pypi` environment |

No PyPI token is stored: trusted publishing gives the `publish` job a
short-lived token through GitHub's OpenID Connect.

Every action is pinned to a commit SHA, with its version as a comment
(`actions/checkout@<sha> # v7.0.1`), so a moved tag cannot change what runs.
Dependabot (`.github/dependabot.yml`) opens one grouped pull request into
`develop` each week for the actions and one for the Python test and lint
dependencies, keeping the pins in that form. Its branches and pull requests
live upstream on GitHub, outside the workspace's branch rule
(`yays-project/DEVELOPMENT.md`).

## One-time setup

Done by the owner, once:

1. Push `develop` (and `main`, once made) to `yays-lang/py-yays` on GitHub, the
   remote `upstream`. Fork it to the owner's account, add the fork as a remote of
   its own, and push the topic branches there.
2. In the upstream repository's settings, create the environment `pypi`.
   Under "Deployment branches and tags", allow only tags matching `[0-9]*`.
   Requiring the owner's approval for it is recommended: an upload cannot be
   undone, and the approval is the last check before it.
3. Add a tag ruleset targeting `[0-9]*` that restricts creating, updating and
   deleting those tags, with the owner as the only bypass. The workflow's own
   checks guard against accidents; these settings guard the upload against
   anyone else with write access, since a workflow file can be edited.
4. On PyPI, add a pending trusted publisher for the project `yays`: owner
   `yays-lang`, repository `py-yays`, workflow `release.yml`, environment
   `pypi`. The first tagged release then creates the project.
