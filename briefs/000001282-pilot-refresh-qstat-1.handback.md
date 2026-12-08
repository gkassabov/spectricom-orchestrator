# PILOT-REFRESH-QSTAT-1 (Kanban 1282) — handback

## STATUS: DONE

Commit: `e54a0bb` — qstat.sh (+86) · tests/test_pilot_refresh_qstat_1.py (+131 new). Branch `orch-orch-000001282-pilot-refresh-qstat-1`, base `1f37651`.

## A0 (at HEAD, before any edit)
1. `git grep -n -F '# Route — the fire lock: …' -- qstat.sh` → `qstat.sh:108:# Route — the fire lock: state/running.json mirrors the newest per-repo lock of an orchestrator fire` (1 line)
2. `git grep -n -F 'print(f"🌙 FULL-GATE {running' -- qstat.sh` → `qstat.sh:105:    print(f"🌙 FULL-GATE {running['repo']} | running now | since …")` (1 line)
3. `git grep -n -F 'PILOT' -- qstat.sh` → 0 lines (exit 1)

All three match the dry run (108 / 105 / 0).

## G-1
- `sha256sum ~/_eos/s7core76/orch/pr/patches/pQSTAT.patch` → `07639cac38e8bad2d536039d7d8fa0fc14aa8c8a958d078ce947e5cf663b3a43` (matches)
- `git apply --check` → 0; `git apply --include='tests/test_pilot_refresh_qstat_1.py'` → 0
- `git apply --exclude='tests/test_pilot_refresh_qstat_1.py'` → 0; numstat `86 0 qstat.sh`
- `git apply -R --check` → 0

## RED (base qstat.sh, new test in place)
`python3 -m pytest -q -p no:cacheprovider tests/test_pilot_refresh_qstat_1.py` → exit 1, **7 failed, 1 passed** (Q-1 silence holds at base; Q-2…Q-8 fail).

## GREEN / P-1
Same command → exit 0, **8 passed**.

## P-2
`python3 -m pytest -q -p no:cacheprovider tests/test_qstat_partial.py tests/test_qstat_full_gate_truth.py` → exit 0, **14 passed**.

## P-3
- `bash -n qstat.sh` → 0
- `git diff --name-only HEAD~1 | grep -v '^tests/'` → `qstat.sh`

## P-4 (`./qstat.sh | grep -A6 '🧪 PILOT'`, in the fire worktree, read-only)
```
🧪 PILOT :3006 | runs build ddc133ce — 45 commit(s) behind main 91d16b45
   never refreshed by pilot-refresh (the build was set by hand)
   next scheduled: after the 02:30 nightly on Wed Dec 9, if it PASSES · on demand: python3 queue_daemon.py pilot-refresh
✅ ROUTE alive | PID=2739079 | elapsed=01:01 | batch=000001282-pilot-refresh-qstat-1
```
(The live pilot runs a hand-set build 45 commits behind clinical-mp main; no `state/pilot-refresh.json` `last` yet — expected before Gemma's first on-demand refresh, AFTER MERGE.)

## Not run
- Typecheck: none (Python repo; no tsc).
- No full or related suites (U-1 / D-S7CORE30-05; the gate runs them). No existing test edited (RULE #8: no grant needed).

## STOP conditions
None hit.
