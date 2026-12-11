# ORCH-PARALLEL-WORKERS-BUNDLE-1 — handback (Kanban 1479 + 1480)

## STATUS: DONE

**Commit:** `4bdc0d6` — one commit for both items (patch applied verbatim, 6 files, +752 −114).

## Predecessor
`git merge-base --is-ancestor 96f3e77 HEAD` → exit 0 (HEAD was `96f3e77`).

## A0 · as built (at HEAD `96f3e77`, before any edit)
1. `git grep -c -F 'next_batch = self._next_brief(self._scan_queue())' -- queue_daemon.py` → `queue_daemon.py:1`.
2. `git grep -c -F 'stdout=lf, stderr=subprocess.STDOUT)' -- queue_daemon.py` → `queue_daemon.py:2`.
3. `git grep -n -E 'parallel_routes|PARALLEL-ORCH-ROUTE-1|gate_workers_high|GATE-WORKERS-MEM-AWARE-1|_side_lane|_finish_route|route_command|SIDE_CLAIM_TAG' -- …` → no output (rc 1).
4. `git grep -c -F 'assert SHIPPED["admission"] == {…}' -- tests/test_capacity.py` → `tests/test_capacity.py:1`.
5. `ls tests/test_gate_workers_mem_aware_1.py tests/test_parallel_orch_route_1.py` → neither exists.
6. `git grep -c -F 'if len(routes) >= most:' -- admission.py` → `admission.py:1`.

## G-1
- `sha256sum ~/_eos/s7core81/patches/orch-pw1-bundle-1.patch` → `5efeb26e16fcb68040d1b47aaa2030e48131686ede2d3798e5cb3c9547137acd` (matches).
- Tests-only `git apply --include=…` → 0; RED runs below; `git apply -R` (same includes) → 0; `git apply <patch>` → 0 (6 files, +752 −114); `git apply -R --check <patch>` → 0. No other edit.

## RED (each file alone, tests only applied)
- `tests/test_gate_workers_mem_aware_1.py` → `3 failed, 14 passed in 0.53s` (`test_gw1_three_tiers_by_memavailable[24-8]` / `[10-8]` get 4 not 8; `test_gw8_shipped_config` KeyError `gate_workers_high`) — matches the brief.
- `tests/test_parallel_orch_route_1.py` → `12 failed, 14 errors in 33.52s` (no `admission.PARALLEL_ENV` / side-lane names — AttributeError) — matches the brief.

## PREDICATES
- **P-1:** `pytest -q tests/test_gate_workers_mem_aware_1.py tests/test_parallel_orch_route_1.py` → `43 passed in 38.00s`.
- **P-2:** `py_compile admission.py queue_daemon.py scripts/heavy_leg.py` → 0; `yaml.safe_load(config/repos.yaml)` → `parallel_routes {'repos': ['clinical-mp', 'orchestrator'], 'side_repo': 'orchestrator'}`, `heavy_leg` 4 / 8 / 10, `admission {'max_concurrent_routes': 1, 'min_mem_available_gib': 6}` (unchanged).
- Interpreter note: this fire's worktree has no `venv/`, so the P-lines ran with the main checkout's interpreter by absolute path (`~/spectricom-orchestrator/venv/bin/python`), importing this worktree's code (CWD).

## G-2
Not needed — P-1 green on the verbatim patch. No `F-` lines.

## Items
- **1479 GATE-WORKERS-MEM-TIERS-1** — RED: ≥ 10 GiB cases got 4 not 8; no `gate_workers_high` in shipped config (3 failed). GREEN: 17/17 of the file's tests pass. Files: `scripts/heavy_leg.py` (`resolve_gate_workers` third tier + module doc bullet), `config/repos.yaml` (`heavy_leg.gate_workers_high: 8`, `gate_workers_high_gib: 10`), `tests/test_gate_workers_mem_aware_1.py` (new).
- **1480 PARALLEL-ORCH-SIDE-LANE-1** — RED: no `admission.PARALLEL_ENV` / side-lane code (12 failed, 14 errors). GREEN: 26/26 of the file's tests pass. Files: `admission.py` (`PARALLEL_KEY`, `PARALLEL_ENV`, `parallel_repos()`, `side_lane_repo()`, per-repo `_verdict` for the set, tagged claims), `queue_daemon.py` (`route_command`, `_finish_route`, `_run_route(…, wall=, side=)`, side lane methods, `side_batch` in state and `DAEMON_OWNED_KEYS`), `config/repos.yaml` (top-level `parallel_routes:`), `tests/test_parallel_orch_route_1.py` (new).

## Not done by the executor (per brief)
No push, no daemon restart/signal, no write to `state/`, `queue/`, `logs/` or `queue-state.json`; no existing test edited. The daemon restart (rule #12) that loads 1480's side lane, the card rule #14 text and the backlog-row closes are Gemma's, per AFTER MERGE.
