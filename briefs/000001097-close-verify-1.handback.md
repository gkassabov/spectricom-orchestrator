## STATUS: DONE

# CLOSE-VERIFY-1 (Kanban 1097) — handback

- Branch `orch-orch-000001097-close-verify-1`, base `5bd2bdd` (`git merge-base --is-ancestor 5bd2bdd HEAD` → exit 0; STOP (e) clear).
- Feature commit: **`2d39eac`** (`2d39eacce2ec306532b2b64d353c2a34675f4c54`) — `scripts/close_verify.py` (new, 182 lines), `tests/test_close_verify_1.py` (new, 155 lines). This handback is committed separately, after it.

## A0 at HEAD, before any edit (all as built; STOP (d) clear)
1. `orchestrator.py:4695:def verify_route(stem: str, commit: Optional[str] = None) -> int:`
2. `orchestrator.py:4768:        print(f"FORMAT MISS (rule #15 (k), L-557): {miss}")`
3. `orchestrator.py:601:    STOPPED="stopped"`
4. `git grep -n "close_verify" | wc -l` → `0`

## G-1
- `sha256sum ~/_eos/s7core66/dry/nx/orch/pclose.patch` → `be157dbe64272d9f782b185bd7118e1aa80fa11fc73a4cbf28dc624d93cc46e0` (matches).
- `git apply --check` → clean; `--numstat` → `182 0 scripts/close_verify.py`, `155 0 tests/test_close_verify_1.py`.
- Applied in two steps so RED could run at base: `git apply --include=tests/test_close_verify_1.py`, RED, then the test file removed and the whole patch applied with `git apply pclose.patch`. No edits beyond the patch.

## RED (base + new test only)
- `python3 -m pytest -q tests/test_close_verify_1.py` → `ERROR tests/test_close_verify_1.py - FileNotFoundError` (scripts/close_verify.py absent), 1 error in 0.11s, exit 2. Matches the brief.

## GREEN
- `python3 -m py_compile scripts/close_verify.py` → ok (no tsc in this repo).
- P-1: `python3 -m pytest -q tests/test_close_verify_1.py` → **12 passed in 0.20s**, exit 0.

## P-2 — not run here
- `tests/test_gate_cost.py tests/test_handback_stop_status.py tests/test_pattern_kill_format_miss_1.py` was **not run**. The fire instructions say to run only the test files added or changed, by path, and never a related set, because the gate runs those. None of the three files is touched (P-3), and no existing file changed. The dry run recorded 146 passed with the patch, and the pre-merge gate re-runs them.

## P-3
- `git diff --name-only 5bd2bdd` → `scripts/close_verify.py`, `tests/test_close_verify_1.py` only.

## Rule #8
- No existing test edited; no grant used. Reds outside a grant: none.

## Not done (per brief "Does NOT deliver")
- No caller wired (kanban_bump.py / close-out worker: Gemma, session tooling). `orchestrator.py` untouched (the false miss from `verify --commit` stays, OPX-3). No daemon restart.
