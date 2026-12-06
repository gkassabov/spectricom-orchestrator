# HEAVY-LEG-GATE-WORKERS-1 (Kanban 1246) — handback

## STATUS: DONE

**Commit:** `c26e9db` — HEAVY-LEG-GATE-WORKERS-1 (1246; W-1 D-S7CORE73-17, George 2026-12-05 18:34 ET "yes."; L-686; G-1246-1 E1 standing go)
4 files changed, 243 insertions(+), 8 deletions(-): `config/repos.yaml` +9 · `scripts/heavy_leg.py` +79 −7 · `tests/test_heavy_leg_gate_workers_w1.py` +154 (new) · `tests/test_lane_heavy_leg_guard_1.py` +1 −1.

## Predecessor
`git merge-base --is-ancestor 47536b0 HEAD` → exit 0; HEAD at fire = `47536b083dbc050a59e432897d38930aff21eda3`.

## A0 (at HEAD, before any edit) — all match the dry run
1. `scripts/heavy_leg.py:64:GATE_WORKERS = 2` → 1 line
2. `scripts/heavy_leg.py:541:    r.add_argument("--gate-workers", type=int, default=GATE_WORKERS)` → 1 line
3. `scripts/heavy_leg.py:444:            cmd, how = cap_workers(cmd, a.gate_workers)` → 1 line
4. `config/repos.yaml:35:  min_mem_available_gib: 6` → 1 line
5. `^heavy_leg:` in `config/repos.yaml` → 0 lines
6. `tests/test_lane_heavy_leg_guard_1.py:51:            "--queue-state", str(q), "--watch-every", "0.2", *extra)` → 1 line

## G-1
- `sha256sum ~/_eos/s7core75/orch/w1/pW1.patch` → `fec09a029f0727ed188b7d5f24ac72dedfd280eae8aa725636f35a95eab83bb1` (matches)
- `git apply --include='tests/test_heavy_leg_gate_workers_w1.py'` → RED (below) → `git apply --exclude='tests/test_heavy_leg_gate_workers_w1.py'` → ok
- `git apply -R --check ~/_eos/s7core75/orch/w1/pW1.patch` → exit 0 (the whole patch is in, nothing else)

## RED / GREEN
- **RED** (base heavy_leg.py + base config, new test in place): `python3 -m pytest -q -p no:cacheprovider tests/test_heavy_leg_gate_workers_w1.py` → exit 1, **17 failed** in 0.42s
- **GREEN** (whole patch) — P-1: same command → exit 0, **17 passed** in 0.44s

## Predicates
- **P-2:** `python3 -m pytest -q -p no:cacheprovider tests/test_lane_heavy_leg_guard_1.py tests/test_heavy_lock_priority_hold_1.py tests/test_heavy_leg_u1_refuse_related_1.py tests/test_heavy_leg_gate_workers_w1.py` → exit 0, **56 passed** in 10.79s
- **P-3:** `git diff --name-only 47536b0 | grep -v '^tests/'` →
  ```
  config/repos.yaml
  scripts/heavy_leg.py
  ```
- **P-4:** `python3 -c "import yaml; c=yaml.safe_load(open('config/repos.yaml')); print(c['heavy_leg']['gate_workers'], c['admission']['min_mem_available_gib'])"` → `4 6`
- Compile: `python3 -m py_compile scripts/heavy_leg.py tests/test_heavy_leg_gate_workers_w1.py tests/test_lane_heavy_leg_guard_1.py` → exit 0

## RULE #8
- G-1246-1 used as granted: the one harness line in `tests/test_lane_heavy_leg_guard_1.py` `base()` (adds `"--config", str(tmp / "no-repos.yaml")`); no assertion changed.

## Not run (lean scope, D-S7CORE30-05 / U-1)
- The rest of the orchestrator suite and the dry run's config-reader set — the pre-merge gate runs them.

## STOP conditions
- None hit: (a) RED was red (17 failed) · (b) no change outside the allowed files · (c) no existing assertion changed · (d) A0 1–6 as the dry run · (e) `47536b0` is an ancestor; apply clean.

## AFTER MERGE (Gemma)
- Daemon restart in a quiet window (rule #12) so the running daemon's config matches main; the cap itself needs no restart.
- Watch the next 3 route gates + next nightly for load flakes; on recurrence set `heavy_leg.gate_workers: 2`.
- Kanban 1246 → MERGED at the SHA.
