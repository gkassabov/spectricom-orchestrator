# Handback — 000001123r ORCH-VERIFY-COMMIT-HANDBACK-1 + ORCH-UNIT-CACHE-DAILY-EXPIRY-1 re-cut (Kanban 1123 + 1125)

## STATUS: DONE

**Commit:** `b5de6637a06a4a3c1efcf1eb8b6a312980258b40` (b5de663) — on `orch-orch-000001123r-orch-verify-commit-and-unit-cache-expiry`, parent `b32cfee`.

## Predecessor
`git merge-base --is-ancestor b32cfee HEAD` → true (HEAD was `b32cfee7c3d23ecec56a59f215ceabb99755e7e9`).

## A0 at HEAD (before any edit) — each present exactly once
1. `orchestrator.py:4779`: `def handback_format_misses(stem: str, sha: str, handback: str, text: Optional[str]) -> list[str]:` (count 1)
2. `orchestrator.py:4761`: `    hcode, hout = _verify_git(repo_dir, "show", f"{sha}:{handback}")` (count 1)
3. `orchestrator.py:4300`: `def _unit_cache_judged(e: dict) -> bool:` (count 1)
4. `orchestrator.py:4900`: `        log.info(f"♻️  Unit baseline: cached entry at {base_sha[:7]} predates GATE-CLOCK-1 (clock never "` (count 1)

## G-1
- `sha256sum ~/_eos/s7core67/laneNSM/rorch/patch_r.patch` → `26f80b56dd0775a19384693eef4c36bf590d80f1a6ddd3bdea1b2623d95bea5a` (matches).
- `git apply --check` → clean; `git apply` exactly → 4 files changed, 270 insertions(+), 4 deletions(-).
- `python3 -m py_compile orchestrator.py` → ok.

## RED (base orchestrator.py, the two new test files in place)
`python3 -m pytest -q tests/test_orch_verify_commit_handback_1.py tests/test_unit_cache_daily_expiry_1.py` → exit 1, **5 failed, 5 passed**.
FAILED: VC1, VC5, DE2, DE3, DE4 (DE4: `AttributeError: module 'orchestrator' has no attribute '_unit_cache_stale_day'`). Controls VC2, VC3, VC4, VC6, DE1 passed.

## GREEN (after G-1)
- P-1: same command → exit 0, **10 passed**.
- P-3: `python3 -m pytest -q tests/test_orch_lane.py` → exit 0, **61 passed** (the park's `TestP3Verify::test_an_explicit_commit_is_shown` green, file unedited).
- Changed test file (G-1125-1): `python3 -m pytest -q tests/test_gate_cost.py` → exit 0, **63 passed**.
- Per the test-scope rule, no full suite or other related files were run here; the gate runs them.

## P-2
`git diff --name-only b32cfee HEAD` →
```
orchestrator.py
tests/test_gate_cost.py
tests/test_orch_verify_commit_handback_1.py
tests/test_unit_cache_daily_expiry_1.py
```
(4 files, 270 insertions(+), 4 deletions(-); plus this handback in the handback commit.)

## Notes
- RULE #8: only G-1125-1 (`tests/test_gate_cost.py` fixture date), as in the patch. No other existing assertion changed.
- No STOP condition met.
