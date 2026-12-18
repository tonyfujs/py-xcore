# Releasing Py xcore

Releases are automated. You never edit the version number by hand, and you never
write the changelog by hand — [python-semantic-release][psr] derives both from
Conventional Commit messages.

[psr]: https://python-semantic-release.readthedocs.io/

## The short version

Merge to `main`. That is the release.

`.github/workflows/release.yml` then:

1. Reads the commits since the last `v*` tag and computes the next version.
2. Stamps `project.version` in `pyproject.toml`.
3. Inserts a new section into `CHANGELOG.md` directly under the
   `<!-- version list -->` marker.
4. Commits `chore(release): X.Y.Z [skip ci]` and tags `vX.Y.Z`.
5. Creates the GitHub Release.
6. Builds the sdist and wheel **from that tag** with `uv build`, checks the
   metadata, verifies the wheel is importable, and attaches both to the Release.
7. Writes `constraints.txt` from that tag's `uv.lock` and attaches it too (see
   *The tested dependency versions* below).

If there are no `feat:`, `fix:` or `perf:` commits since the last tag, the run
succeeds and does nothing. That is the expected outcome of a docs-only merge.

## Published tags never move

Other projects install py-xcore from the address of a release tag, for example
`https://github.com/tonyfujs/py-xcore/archive/refs/tags/v0.7.0.zip`, and pin
it. That address has to serve the same code for good.

- A published `v*` tag is never moved, re-created or deleted, and neither are
  its GitHub Release and the files attached to it. This holds for `v0.7.0` and
  every later tag.
- A release that turns out to be wrong is fixed by a new release. Say so in
  the bad release's notes; do not delete it.
- The repository stays public. Its official home is
  `https://github.com/tonyfujs/py-xcore`.
- If the repository moves to another owner, it moves by a GitHub transfer,
  never by a fresh copy: a transfer keeps the old tag addresses redirecting, a
  copy does not. Announce the move in an issue before it happens, and leave
  the old name unused afterwards, because creating a repository under it
  breaks the redirect.

A tag ruleset on `v*` that blocks updates and deletions makes the first rule
hold by itself (Settings, Rules, Rulesets). The release workflow only ever
creates tags, so the ruleset does not get in its way.

## What each commit type does

| Commit | Version effect | In the changelog? |
|---|---|---|
| `fix:` | patch — 0.3.1 → 0.3.2 | yes |
| `perf:` | patch | yes |
| `feat:` | minor — 0.3.1 → 0.4.0 | yes |
| `feat!:` / `BREAKING CHANGE:` footer | **minor** while on 0.x | yes |
| `docs:` `test:` `chore:` `ci:` `build:` `refactor:` `style:` | none | no |

Breaking changes bump only the minor version because `major_on_zero = false` is
set while the package is pre-1.0. When you are ready to ship 1.0.0, set
`major_on_zero = true` in `pyproject.toml` (and optionally drop
`allow_zero_version`).

What counts as breaking is not a judgement call:
`user_guide/04-public-interface.qmd` lists the public interface, and a change
that can break code using it is breaking. `tests/test_public_interface.py`
fails when the code stops matching that list.

Dependabot's dependency bumps land as `build:`/`chore:`/`ci:` and deliberately
release nothing — when a security fix must reach users, see *Releasing a
dependency fix* in `SECURITY.md`.

## The tested dependency versions

`pyproject.toml` declares the runtime dependencies as ranges, so a plain
install takes the newest pandas, pyarrow and pysdmx those ranges allow, which
are not necessarily the versions the release was tested with. Those are the
ones in `uv.lock`, and every release publishes them as `constraints.txt`: the
runtime dependencies only, pinned exactly, with their environment markers, in
the format `pip install -c` and `uv pip install -c` read.

The file always has that name, so its address follows from the tag:

```
https://github.com/tonyfujs/py-xcore/releases/download/vX.Y.Z/constraints.txt
```

A wrapper that pins one release installs that release's tested set with:

```bash
uv pip install "https://github.com/tonyfujs/py-xcore/archive/refs/tags/vX.Y.Z.zip" -c "https://github.com/tonyfujs/py-xcore/releases/download/vX.Y.Z/constraints.txt"
```

`make constraints` is the command that writes it, and `make constraints-check`
proves that the wheel installed with it gets exactly the versions
`uv sync --locked` installs. CI runs that check in its build job on every pull
request, so a file that does not do its job fails before a release, not at one.
The first release to carry the file is the one after `v0.7.0`. An older tag has
no such target: on a checkout of it, run the `uv export` line of the
`constraints` recipe in today's `Makefile`.

The file pins what was tested. It is not a promise that nothing newer works:
the weekly `upstream-drift.yml` run tests the newest release of every runtime
dependency, and an upper bound goes into `pyproject.toml` only when that run
shows a break (see `docs/upstream/README.md`).

## Dry runs

Always worth doing before your first real release.

**In CI** — Actions → *Release* → *Run workflow* → tick `noop`. It reports the
version it would produce and changes nothing. Note the workflow only appears in
the Actions tab once `release.yml` exists on the default branch.

**Locally**:

```bash
make release-dry
```

Expect output like `The next version is: 0.4.0!` alongside `[NOP]` lines.

Two things this needs to work: an `origin` remote (it fails with
`No such remote 'origin'` in a repository that has never been pushed), and a
branch inside a release group. Since only `main` is configured as a release
branch, running it from a feature branch reports *"branch ... isn't in any release
groups; no release will be made"* — that is the configuration working, not a
fault. To evaluate a feature branch, point a throwaway local `main` at it:

```bash
git checkout -B main-dryrun-check && uv run --group release python -m semantic_release -v --noop version
```

## Towards 1.0.0

On 0.x the version cannot tell a user whether an upgrade breaks them: a
feature and a breaking change both raise the minor number, so they have to
read the changelog. 1.0.0 fixes that. Ship it when all of these hold:

- The public interface page has gone two minor releases with no breaking
  change.
- Nothing planned would break it. Dataset writes, which the service does not
  support yet, will add methods; an addition does not count.
- A project that builds on the package has run against the candidate release.

Then set `major_on_zero = true` in `pyproject.toml` and merge a commit marked
as breaking, whose footer says that 1.0.0 declares the interface stable.

## Before the first release

This project does not publish to PyPI. Releases produce a git tag, a GitHub
Release and attached distributions only. To start publishing, re-run
`copier update` with `publish_to_pypi=true`, or add the `publish-pypi` job by
hand.

## Troubleshooting

**"No release will be made"** — usually benign: there are no `feat:`/`fix:`/`perf:`
commits since the last tag. But confirm that is actually the reason before
dismissing it, because a genuine defect reports itself identically. Run
`git describe --tags --abbrev=0 --match 'v[0-9]*'` on `main`: if it fails with
*"No tags can describe"* while `git tag -l 'v[0-9]*'` lists tags, a release
commit has been orphaned — see below. The release job stays **green** in that
state and cuts nothing, so nothing else will alert you.

**A tag exists but `main` cannot see it** — a release commit was orphaned, almost
always by a branch reset, a force-push, or deleting and re-creating `main`. The
tag survives while the commit it points at becomes an ancestor of no branch.
Two things then break at once: `copier update` and `copier copy` resolve to the
newest **tag**, so consumers keep getting that stale template; and
semantic-release computes its baseline only from tags *reachable* from the branch
— so it falls back to `0.0.0`, recomputes a version that already exists, and
returns silently. Fix it by **merging** the orphaned commit back:

```bash
git checkout -b restore/release-commit main
git merge --no-ff <orphaned-sha>
```

A cherry-pick will not do — only an ancestor relationship makes the tag visible
to `git describe`. The release workflow now fails fast on this rather than
staying green.

**Push to `main` rejected** — branch protection is blocking the version commit.
Add the GitHub Actions app to the ruleset bypass list, or use the
`GH_RELEASE_TOKEN` PAT route described in `release.yml`. Nothing was tagged, so
just re-run afterwards.

**The version in `pyproject.toml` looks wrong** — do not fix it by hand. It is
generated. Check whether a commit was mislabelled (e.g. a feature landed as
`chore:`), and correct course with the next commit.

**`CHANGELOG.md` lost its history** — the `<!-- version list -->` marker was
removed or moved. Restore it; new sections are inserted immediately below it and
anything beneath is left untouched.
