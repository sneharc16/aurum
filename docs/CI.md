# AURUM · Continuous Integration

Five GitHub Actions workflows gate every change:

| Workflow | Trigger | What it does |
| --- | --- | --- |
| `eval.yml` (Module 1) | `eval/**` or `tests/test_eval*` | Unit tests + no-data smoke of the eval harness. |
| `demo.yml` (Module 2) | `demo/**` or `tests/test_demo*` | Unit tests + storyboard dry-run. Live recording via manual dispatch. |
| `ci-python.yml` | Any `*.py` change | Ruff lint + pytest + byte-compile check across the whole tree. |
| `ci-web.yml` | Any `web/**` change | Node 22 typecheck + Vite build + upload `web/dist` artifact. |
| `ci-integration.yml` | Manual dispatch + weekly Monday | Full pipeline smoke: simulator → warehouse → training → eval. Uploads `reports/`. |

## Running the CI locally

Every workflow mirrors a `make` target so you can run the exact same gates
before pushing. From the repo root:

```bash
# Python — ruff + pytest + compile
python -m pip install ruff pytest
ruff check .
ruff format --check .          # advisory
python -m pytest tests/ -v
python -m compileall -q simulator warehouse actuarial ml nudge api eval demo tests

# Web — same commands the workflow runs
cd web && npm ci && npm run build

# Eval harness end-to-end (skips whatever inputs are absent)
python -m eval.run_all
```

## Pre-commit (recommended)

Catches most CI failures before you push. One-time setup:

```bash
python -m pip install pre-commit
pre-commit install
pre-commit run --all-files      # first sweep — may take a minute
```

From that point every `git commit` runs the hooks on staged files.

## Ruff rule policy

`ruff.toml` picks the narrow set `F, E9, W605, B` — real bugs and syntax
errors, not stylistic preferences. Stylistic rules (line length, import
ordering, naming) are advisory today so this workflow doesn't wailfail on
existing code the moment it lands. Tighten in a follow-up PR when the tree
has been passed through `ruff format` end-to-end.

## Extending the matrix

`ci-python.yml` currently pins Python 3.11 (spec §1.4). To add 3.12 as a
canary, edit the matrix:

```yaml
strategy:
  matrix:
    python: ['3.11', '3.12']
```

`ci-web.yml` pins Node 22. Same pattern to add 20 as backward-compat.

## What the integration workflow proves

`ci-integration.yml` is the only workflow that runs the full pipeline. It
uses the `demo` simulator profile (small, ~1 minute), then trains, then
runs the eval harness in strict mode. The eval report from every run is
uploaded as an artifact and posted into the workflow summary — click any
run under [Actions](https://github.com/sneharc16/aurum/actions) → "Summary"
tab to read the last run's report without downloading anything.

Trigger it manually before a release, or wait for the weekly canary.
