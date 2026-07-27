# Phase 8 · Module 3 — Continuous Integration

**Branch to open**: `phase8/ci`
**Files added** (7 new, 4 modified to satisfy the new ruff rules):

```
NEW:
  .github/workflows/ci-python.yml         ← Ruff + pytest + byte-compile
  .github/workflows/ci-web.yml            ← Node 22 typecheck + Vite build
  .github/workflows/ci-integration.yml    ← Manual + weekly E2E smoke
  .github/CODEOWNERS
  .pre-commit-config.yaml
  ruff.toml
  docs/CI.md

MODIFIED (removed unused imports so the new ruff config passes):
  eval/api_latency.py
  eval/ledger_reconciliation.py
  eval/metrics_m1.py
  eval/nudge_evaluation.py
```

## Design notes worth defending to judges

1. **Narrow ruff rule set** (`F, E9, W605, B`) — real bugs only, not style.
   Nobody's PR gets held up over line-length disagreements.
2. **Advisory-first tightening**: `ruff format --check` runs with
   `continue-on-error` today. Flip to strict in a follow-up once the tree
   has been formatted end-to-end.
3. **Package-manager auto-detection in ci-web.yml** — works with npm,
   pnpm, or yarn depending on which lockfile is present.
4. **Integration workflow is manual + weekly** — never wastes CI minutes
   on pushes, but the weekly canary catches drift.
5. **Missing scripts are advisory in ci-web.yml** — if `npm run check`
   isn't defined yet, the workflow logs and continues. `npm run build`
   remains mandatory.
6. **`ci-integration.yml` posts the eval report into the workflow summary**
   so judges (or you) can read the run result without downloading
   anything. Click Actions → any run → Summary.

## To push

```bash
cd ~/Desktop/aurum
git checkout main
git pull origin main
git checkout -b phase8/ci

bash ~/Downloads/install-ci-module.sh

git status
git add .github .pre-commit-config.yaml ruff.toml docs/CI.md eval/ PHASE8_MODULE3_DROP.md
git commit -m "Phase 8 · Module 3 — CI (ruff + pytest + web build + E2E smoke)"
git push -u origin phase8/ci
```

Open PR: `https://github.com/sneharc16/aurum/pull/new/phase8/ci`

## Suggested PR title + description

**Title:** `Phase 8 · Module 3 — Continuous Integration`

**Description:**
```
Adds five GitHub Actions workflows (three new, two from earlier modules)
plus pre-commit config and ruff rules to gate every change.

Workflows:
  - ci-python.yml         — ruff lint (narrow rule set: F, E9, W605, B)
                            + pytest + byte-compile of every Python module
  - ci-web.yml            — Node 22 typecheck + Vite build with npm/pnpm/yarn
                            auto-detection, uploads dist/ artifact
  - ci-integration.yml    — end-to-end pipeline smoke (simulator → warehouse
                            → training → eval), manual dispatch + weekly
                            canary, posts eval report into workflow summary

Local tooling:
  - .pre-commit-config.yaml — ruff + prettier hooks (optional, one-line
                            install)
  - ruff.toml             — narrow rule set that flags real bugs without
                            wailing about style; tightens in a follow-up
                            PR after `ruff format` is run tree-wide

Refs: spec §12 build sequence, §11 evaluation harness (integration proves
end-to-end).
```

## Verifying locally before pushing

```bash
python -m pip install ruff pytest pyyaml pandas numpy scikit-learn
ruff check .            # should pass on eval/, demo/, tests/
python -m pytest tests/ -v
python -m compileall -q eval demo tests
```

## What this unblocks

* Module 4 (Deploy) — the Cloud Run workflow will piggyback on the same
  Actions setup, using OIDC to auth to GCP without long-lived keys.
* Any future contributor — first push runs full CI automatically; failing
  checks show up in the PR conversation, not as a surprise.
