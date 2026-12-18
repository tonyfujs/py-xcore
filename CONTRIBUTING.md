# Contributing to Py xcore

Thanks for helping out. This document covers the workflow; `RELEASING.md` covers
how versions get cut.

## Getting set up

You need [uv](https://docs.astral.sh/uv/getting-started/installation/) and
Python 3.11 to 3.14. The docs tools (`make docs`, the `docs` dependency group)
need 3.11.5 or newer; `pyproject.toml` says why.

```bash
git clone https://github.com/tonyfujs/py-xcore.git
cd py-xcore
make install     # sync all dependency groups + install the git hooks
make check       # confirm a clean baseline before you change anything
```

`make install` installs three hook types — `pre-commit` (lint, format, types),
`commit-msg` (Conventional Commits), and `pre-push` (unit tests). If you skip it,
CI will catch the same problems later and more slowly.

### `uv` has to be on your PATH

There is no path override anywhere in this project, by design: pre-commit runs a
hook entry without a shell, so a git hook has nothing to substitute a path into.
`git commit` and `git push` need `uv` on `PATH`. Putting it there needs no admin
rights, and two details trip people up:

- **`PATH` entries are directories.** Add the *folder that contains* `uv.exe`
  (`C:\WBG`), not `uv.exe` itself. With a file path there, `uv` does not resolve
  at all and `Get-Command uv` returns nothing. Edit it under
  *Settings → Edit environment variables for your account*; `setx` writes a
  `REG_SZ`, which silently breaks any existing entry that needs expansion.
- **Relaunch your editor completely.** A process inherits its environment when it
  starts and never re-reads it, and your editor spawns `git`, which spawns the
  hook — so all three keep the old `PATH`. Reloading the window is not enough.
  Confirm with `uv --version` in a fresh terminal.

### Why every hook looks unusual

`.pre-commit-config.yaml` has no remote `repo:` entries: every hook is local and
every entry runs `uv run --no-sync python -m ...`. Please do not "simplify" it
back.

pip generates an `.exe` launcher for each hook entry point with the local
interpreter path baked in, so its hash is unique to one machine. Managed Windows
fleets running Microsoft Defender Attack Surface Reduction block exactly that
kind of executable — and the block denies *read*, so pre-commit dies with a
`PermissionError` traceback while resolving the hook rather than reporting a
failing hook. `python -m` launches only the interpreter, which is signed.

It costs nothing elsewhere: same packages, same versions, same entry points, and
running them out of the project environment means a hook and `make lint` can
never disagree about a tool's version.

## Everyday commands

Run `make help` for the full list. The ones you will use:

| Command | What it does |
|---|---|
| `make lint` | ruff lint + format check, no changes |
| `make fmt` | auto-fix lint violations and format |
| `make typecheck` | mypy in strict mode |
| `make test` | unit tests, no coverage gate (so `-k` behaves) |
| `make cov` | unit tests with coverage, enforcing the gate |
| `make docs` | build the documentation site |
| `make audit` | check locked dependencies for known vulnerabilities |
| `make check` | lint + typecheck + OpenAPI validation + cov, i.e. what CI runs |

Without `make` (Windows), call the underlying commands directly — they are all
one line, e.g. `uv run python -m pytest -m "not integration"`,
`uv run python -m ruff check .`, `uv run python -m mypy`. Read the `Makefile`
for the exact recipe.

To run a single test:

```bash
uv run python -m pytest -k test_greet_rejects_blank_name -v
```

> **On the repository URLs.** The official home is `tonyfujs/py-xcore`, and
> every URL in this tree points there. If the repository is ever transferred,
> change them all in one commit together with `github_owner` in
> `.copier-answers.yml`, or the next `copier update` will reintroduce the old
> ones. `RELEASING.md` says what a move must not break.

## Commit messages

Commit messages are **not** cosmetic here: `python-semantic-release` parses them
to compute the next version and to write `CHANGELOG.md`. The `commit-msg` hook
rejects anything that does not follow
[Conventional Commits](https://www.conventionalcommits.org/).

```
feat(mapping): add value map builder
fix: handle empty input in summarise_lengths
docs: clarify the installation steps
feat!: rename greet() to salute()
```

| Prefix | Release effect |
|---|---|
| `fix:` / `perf:` | patch |
| `feat:` | minor |
| `!` suffix or `BREAKING CHANGE:` footer | minor while on 0.x, major after 1.0 |
| `docs:` `test:` `chore:` `ci:` `build:` `refactor:` `style:` | none |

What counts as breaking is written down: `user_guide/04-public-interface.qmd`
lists the names, arguments and result fields users may rely on. A change that
can break code using that page takes the `!` or the footer, and the footer says
what to do instead. `tests/test_public_interface.py` holds a copy of the
interface and fails until you update both.

Only `feat`, `fix` and `perf` appear in the changelog — the rest are filtered out
so it stays useful to users.

## Code conventions

- **Type everything.** mypy runs in `--strict` mode over `src/` and `tests/`
  (test bodies are exempt from the annotation requirements). The package ships
  `py.typed`, so its annotations are part of its public contract. Static
  checking verifies the annotations are *consistent* — it says nothing about
  the values that arrive at runtime.
- **Google-style docstrings** on every public function, with accurate `Args:`,
  `Returns:` and `Raises:` sections. Ruff's `D` rules enforce the style; only you
  can enforce the accuracy.
- **Raise specific exceptions** (`ValueError`, `TypeError`), never bare
  `Exception`, and validate inputs at public API boundaries. Where an input is
  genuinely untrusted (a parsed payload, a config value), annotate it `object`
  and narrow with `isinstance` — `keep_structure_arrays` and
  `repair_availability` in `py_xcore/_decode.py` show the pattern.
- **Return new objects** rather than mutating arguments in place.
- Private helpers are prefixed with `_` and are not exported in `__all__`.

## Tests

- Test files mirror source modules: `src/py_xcore/foo.py` →
  `tests/test_foo.py`.
- Name tests `test_<function>_<scenario>`, and keep one logical assertion each.
- Cover the happy path, edge cases (empty input, `None`, boundaries) **and** the
  errors — use `pytest.raises(..., match=...)` so you assert the message too.
- Mark anything needing network or an external service
  `@pytest.mark.integration`; CI's default lane runs `-m "not integration"`.
- Every new public function needs at least one test. The coverage gate is a
  floor, not a target.

## Pull requests

1. Branch from `main`.
2. Make the change, with tests and docs updated alongside it.
3. Run `make check` — CI runs exactly these targets, plus a build and a multi-version test
   matrix.
4. Open the PR and fill in the template. Title it as a Conventional Commit: if
   the repo squash-merges, the PR title becomes the commit that drives the
   release. CI validates the title with the same checker as the commit-msg
   hook, so a malformed title fails the `All checks` gate instead of silently
   producing no release later.

Every PR runs lint, strict typing, tests on every supported Python version, a
packaging check, a dependency audit and a workflow security lint. A green board
is the bar for merging.
