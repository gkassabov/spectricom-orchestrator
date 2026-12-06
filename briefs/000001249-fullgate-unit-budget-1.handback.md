# FULLGATE-UNIT-BUDGET-1 (Kanban 1249) — handback

## STATUS: DONE

**Commit:** `d48afbc` (d48afbc1e747694d1e896b51b2b0517660612e32) on `orch-orch-000001249-fullgate-unit-budget-1`, parent `e92f433` (orchestrator main with 1246 merged).

## Predecessor
`git merge-base --is-ancestor 47536b0 HEAD` → exit 0 (HEAD `e92f433`, includes 1246 HEAVY-LEG-GATE-WORKERS-1).

## A0 at HEAD (`e92f433`, before any edit)
1. `orchestrator.py:343:UNIT_BASELINE_TIMEOUT = 1800  # 30 min. Per-repo override: \`baseline_timeout_s\` in repos.yaml.` → 1 line
2. `orchestrator.py:7055:                              timeout=_unit_repo_timeout(UNIT_BASELINE_TIMEOUT_KEY, UNIT_BASELINE_TIMEOUT))` → 1 line
3. `orchestrator.py:7423:                  f"{_unit_repo_timeout(UNIT_BASELINE_TIMEOUT_KEY, UNIT_BASELINE_TIMEOUT)}s; baseline: {base}")` → 1 line
4. `orchestrator.py:3008:            r, why = None, (f"timeout — exceeded its {SIT_TIMEOUT}s budget"` → 1 line
5. `config/repos.yaml:116:    build_timeout_s: 1200` → 1 line (was :107 in the dry run; moved +9 by 1246's top-level `heavy_leg` block — text and count unchanged)
6. → 0 lines (exit 1)

## G-1
- `sha256sum ~/_eos/s7core75/orch/fg/pFG.patch` → `cf99ed8701d1fe1c5d43c517feeaadef49eed529636be9d00a9b246a128352bd` (matches)
- `git apply --check` → exit 0
- `git apply --include='tests/test_fullgate_unit_budget_1.py'` → exit 0 → RED
- `git apply --exclude='tests/test_fullgate_unit_budget_1.py'` → exit 0
- `git apply -R --check pFG.patch` → exit 0 (the whole patch is in)
- Diff: config/repos.yaml +13 −0, orchestrator.py +18 −5 (git stat shows 23 lines changed in orchestrator.py), new test +129 — as in the dry run.

## RED / GREEN
- **RED** (base orchestrator.py + repos.yaml, new test in place): `python3 -m pytest -q -p no:cacheprovider tests/test_fullgate_unit_budget_1.py` → exit 1, **10 failed** in 0.39s
- **GREEN** (G-1 whole): same → exit 0, **10 passed** in 0.10s
- Compile: `python3 -m py_compile orchestrator.py tests/test_fullgate_unit_budget_1.py` → exit 0

## Predicates
- **P-1:** 10 passed (base 10 failed).
- **P-2:** NOT RUN here — the fire's instructions say to run only the test files this row adds or changes, never a related set; the 13 keep-green files run in the pre-merge gate's full orchestrator suite. (Dry run: 601 passed, 3 skipped.)
- **P-3:** `git diff --name-only 47536b0 | grep -v '^tests/'` →
  ```
  briefs/000001246-heavy-leg-gate-workers-1.handback.md
  config/repos.yaml
  orchestrator.py
  scripts/heavy_leg.py
  ```
  The two extra lines come from 1246, which was already merged on main before this fire (c26e9db / e92f433); they are not part of this change. This row's own non-test files (`git diff --name-only e92f433 d48afbc | grep -v '^tests/'`) → `config/repos.yaml`, `orchestrator.py`.
- **P-4:** `3600 1200 None`.
- Patch scan: no added or removed `config/repos.yaml` line names `test_cmd`, `maxWorkers` or `testTimeout` (grep exit 1).

## STOP checks
(a) RED was red at base (10/10) · (b) no change outside the allowed files · (c) no existing test file touched · (d) A0 1–6 text and counts match · (e) n/a, `47536b0` is an ancestor and `--check` passes.
