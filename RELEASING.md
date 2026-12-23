# Releasing py-yays

How a py-yays release reaches PyPI. The process around it (which commit is
released, maintenance branches, cherry-picks) is in
`yays-project/DEVELOPMENT.md`, "Releases".

## Contents

- [Where branches live](#where-branches-live)
- [Versions](#versions)
- [Making a release](#making-a-release)
- [Trying a release](#trying-a-release)
- [The workflows](#the-workflows)
- [One-time setup](#one-time-setup)

## Where branches live

The upstream repository, `yays-lang/py-yays` on GitHub (the remote `upstream`),
holds only `develop`, `main` and the `release/<X.Y>` maintenance branches, and the
version tags. Every other branch (topics, candidates, work in progress) lives in
the owner's fork. CI runs in both; only the upstream publishes.

## Versions

No file holds the version. [pbr](https://docs.openstack.org/pbr/latest/) takes it from
git when the package is built or installed: on a commit with a version tag it is the
tag, and after one it is the next release's version with `.devN`, where `N` grows with
the commits since the tag. A release gathers the development versions before it:

| Commit | Version |
|---|---|
| before the first tag, whatever that will be | `0.1.0.devN` |
| tagged `0.69.0`, the first release | `0.69.0` |
| the first and second after it | `0.69.1.dev1`, `0.69.1.dev2` |
| after one with the line `Sem-Ver: feature` in its message | `0.70.0.dev3` |
| tagged `0.70.0` | `0.70.0` |

The numbers are py-yays's own and do not follow the spec's: 0.69.0 implements YAYS
`0.1.x`.

The development versions after `0.69.0` lead to `0.69.1`, since `0.69.0.dev1` would sort
before `0.69.0` (PEP 440). A commit whose change needs a minor version has
`Sem-Ver: feature` among the last lines of its message; before 1.0 that includes a
change that breaks the API, since `Sem-Ver: api-break` leads to `1.0.0`. The version of
an editable install is the one of the commit it was installed at. A copy without git's
history, such as a source archive from GitHub, does not build; a clone and the source
distribution do.

Development versions are not tagged, and go to TestPyPI only, by a
[trial](#trying-a-release). There are no alpha, beta or
candidate versions.

## Making a release

A minor release (`X.Y.0`):

1. In a topic that lands on `develop` by the landing cycle, drop "(in development)" from
   the release's section in `CHANGELOG.md`. The spec version that `README.md`,
   `API.md`, `DESIGN.md` and `CHANGELOG.md` name is tagged first.
2. The owner fast-forwards `main` to that commit of `develop`, makes `release/X.Y`
   there, and pushes both upstream.
3. The owner tags that commit with the version, with no leading `v`, and
   pushes the tag upstream: `git tag 0.70.0 && git push upstream 0.70.0`.
4. The `Release` workflow tests and builds it, tries it on TestPyPI, and publishes it.

The first topic after it that belongs in `CHANGELOG.md` starts the next section, headed
`X.Y.Z (in development)`. A topic with `Sem-Ver: feature` changes the heading to the
minor version (`0.70.0`).

A patch release (`X.Y.Z`): the fixes land on `develop` and are copied with `git
cherry-pick -x` to `release/X.Y` (`yays-project/DEVELOPMENT.md`, "Releases"); a commit
on `release/X.Y` writes its section in `CHANGELOG.md`, headed `X.Y.Z`, which the copied
commits leave out; the owner tags that commit and pushes the branch and the tag
upstream. When the newest `release/*` branch was patched, the owner also fast-forwards
`main` to it, and the branch is merged back into `develop` by the landing cycle, which
brings the tag into `develop`'s history. If the merge conflicts in `CHANGELOG.md`, keep
the released section below the one in development.

A tag that is not on `main` or a `release/*` branch, that fails the tests, or that is
not the heading of the newest section of `CHANGELOG.md`, fails the workflow before
anything is uploaded. The heading guards against a mistaken tag, since the tag makes the
version. PyPI refuses to replace a version once uploaded: a mistake is fixed with a new
version.

## Trying a release

Every release goes to [TestPyPI](https://test.pypi.org/) first, is installed from there
and used, and goes to PyPI only if that works and the file there is the one built. To
try the same without a release, the owner runs the `Release` workflow by hand on
`develop` (on GitHub, "Actions", "Release", "Run workflow"), in the upstream repository,
since a fork skips every job: it uploads the development version to TestPyPI and stops
there. The first release is worth such a trial, since it also tries the setup below. To
look at the result:

```sh
pip install --index-url https://test.pypi.org/simple/ --pre yays
```

TestPyPI removes projects and versions from time to time, so nothing may depend on them.

If a run fails after an upload for a reason that has passed, such as an index that was
down, use "Re-run failed jobs", which uploads the same files. "Re-run all jobs" builds
new ones, and neither index takes another file for a version it has. If the commit is at
fault, make a new version.

## The workflows

| Workflow | Runs on | Does |
|---|---|---|
| `.github/workflows/ci.yaml` | every push and pull request, upstream and in forks | `ruff check`, `ruff format --check` and `pytest` on Python 3.12, 3.13 and 3.14 |
| `.github/workflows/release.yaml` | a pushed tag that starts with a digit, or by hand, upstream only | runs the lint and tests on the commit, on the same Python versions; checks the tag is on `main` or `release/*` and is the newest section of `CHANGELOG.md`; builds the sdist and wheel; `twine check --strict`; checks the tag equals `yays.__version__` in the built wheel; uploads to TestPyPI from the `testpypi` environment, downloads the wheel from there, compares it with the one built and uses it; uploads to PyPI from the `pypi` environment. By hand, it never uploads to PyPI, and without a tag it leaves out the checks of one |

No PyPI token is stored: trusted publishing gives the `testpypi` and
`publish` jobs a short-lived token through GitHub's OpenID Connect.

Every action is pinned to a commit SHA, with its version as a comment
(`actions/checkout@<sha> # v7.0.1`), so a moved tag cannot change what runs.
Dependabot (`.github/dependabot.yaml`) opens one grouped pull request into
`develop` each week for the actions and one for the Python test and lint
dependencies, keeping the pins in that form. Its branches and pull requests
live upstream on GitHub, outside the workspace's branch rule
(`yays-project/DEVELOPMENT.md`).

## One-time setup

Done by the owner, once:

1. Push `develop` (and `main`, once made) to `yays-lang/py-yays` on GitHub, the
   remote `upstream`. Fork it to the owner's account, add the fork as a remote of
   its own, and push the topic branches there. `develop` is the default branch, which
   "Run workflow" and Dependabot need.
2. In the upstream repository's settings, create the environment `pypi`.
   Under "Deployment branches and tags", allow only tags matching `[0-9]*`.
   Requiring the owner's approval for it is recommended: an upload cannot be
   undone, and the approval is the last check before it. Create `testpypi` too, for the
   branch `develop` and tags matching `[0-9]*`, with no approval. These are patterns
   for file names, not regular expressions: a `+` is itself.
3. Add a tag ruleset targeting `[0-9]*` that restricts creating, updating and
   deleting those tags, with the owner as the only bypass. The workflow's own
   checks guard against accidents; these settings guard the upload against
   anyone else with write access, since a workflow file can be edited.
4. On PyPI, add a pending trusted publisher for the project `yays`: owner
   `yays-lang`, repository `py-yays`, workflow `release.yaml`, environment
   `pypi`. The first tagged release then creates the project. On TestPyPI, which has
   its own accounts, add the same with the environment `testpypi`.
