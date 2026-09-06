# Next steps — then delete this file

`Py xcore` was generated from
[WB-DECIS/pypackage-template](https://github.com/WB-DECIS/pypackage-template).
Everything below is one-time setup. Work through it, then `git rm TEMPLATE-NEXT-STEPS.md`.

## If generation printed a WARNING

Generation does not abort when `uv` cannot be run, so this project is complete
and committed — but its environment was not built. Almost always the cause is
that `uv` is not on your `PATH`; `CONTRIBUTING.md` covers the two things that
usually go wrong there. Fix that first, open a new terminal, then:

```bash
uv sync --all-groups
uv run python -m pre_commit install --install-hooks
git add uv.lock && git commit -m "chore: add the lockfile"
```

That last step matters: `uv.lock` is created by `uv sync`, so it is missing from
the initial commit, and this project's CI runs `uv sync --locked`, which fails
without it.

`uv` has to stay on `PATH` afterwards: pre-commit runs a hook entry without a
shell, so `git commit` and `git push` have no way to be told where it lives.

## 1. Settings that cannot be automated

These live in GitHub's UI, so generation cannot do them for you.

- [ ] **GitHub Pages**: Settings → Pages → Source = **GitHub Actions**.
      Until this is set, the `docs` workflow builds but the deploy step fails.
- [ ] **Push access for the release workflow**: if `main` is protected,
      add the **GitHub Actions** app to the ruleset's bypass list. Failing that,
      create a fine-grained PAT (Contents: read/write) as `GH_RELEASE_TOKEN` and
      uncomment the two `token:` lines in `.github/workflows/release.yml`. Trying
      the default `GITHUB_TOKEN` first is safe: a rejected push fails before
      anything is tagged or published.
- [ ] **Branch protection** (recommended): protect `main`, and require
      the **`All checks`** job from `ci.yml` rather than the individual jobs —
      it exists so the required-check name survives `python_min` changes (the
      per-version matrix job names do not).
- [ ] **`ANTHROPIC_API_KEY`**: Settings → Secrets and variables → Actions.
      Without it the PR review job fails on every pull request — delete
      `.github/workflows/pr-review.yml` if you do not want it.
- [ ] **Enable Dependabot**: Settings → Advanced Security → Dependabot alerts.
      `.github/dependabot.yml` already configures the `uv` and `github-actions`
      ecosystems.
- [ ] **Discussions** (optional): `.github/ISSUE_TEMPLATE/config.yml` links to
      them. Enable it in Settings, or remove that link.

## 2. Replace the example module

The generated project ships a working example so that lint, typing, tests, the
build and the docs are all green from the first commit. These files reference
`greet`, `summarise_lengths` and `parse_names` **by name** — if you delete the
module without updating them, `great-docs build` fails:

- [x] `src/py_xcore/example.py` — delete or replace
- [x] `src/py_xcore/__init__.py` — update the imports and `__all__`
- [x] `tests/test_example.py` — delete or replace
- [x] `tests/fixtures/fxtr_example.py` and the fixture in `tests/conftest.py`
- [x] **`great-docs.yml`** → `reference.sections.contents` — **this one breaks the
      docs build if you forget it**
- [x] `index.qmd` — the usage snippet
- [x] `user_guide/02-quick-start.qmd` — written entirely against the example
- [x] `SKILL.md` — the API summary published for AI agents
- [x] `README.md` — the Usage section

Then confirm nothing is stale:

```bash
make check && make docs
```

## 3. Set the real metadata

- [x] `pyproject.toml`: fill in `keywords`, and add real `dependencies`
- [x] `pyproject.toml`: `classifiers` — `Development Status` starts at
      `3 - Alpha`; also add `Intended Audience` and `Topic` entries
- [x] `[tool.coverage.report] fail_under` is **80**. Once you have real code,
      raise it to just under your actual coverage — a gate far below reality
      cannot catch a regression.

## 4. How releasing works

Commit messages drive versioning, so this matters from your first real commit:

| Commit prefix | Effect |
|---|---|
| `fix:` / `perf:` | patch release |
| `feat:` | minor release |
| `feat!:` or a `BREAKING CHANGE:` footer | minor while on 0.x (`major_on_zero = false`) |
| `docs:` `test:` `chore:` `ci:` `build:` `refactor:` `style:` | no release |

A `commit-msg` hook enforces the format locally. See `RELEASING.md` for the full
process, including how to do a dry run before your first real release.

## 5. Staying up to date with the template

`.copier-answers.yml` records how this project was generated. To pull in later
template improvements:

```bash
uvx copier update --trust
```

Review the diff — conflicts are left as `.rej` files. Keep `.copier-answers.yml`
committed, or updates will not work.
