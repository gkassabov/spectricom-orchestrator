# ORCH-RESTART-CLAIM-TIER-BUNDLE-1 — handback (Kanban 1430 + 1431 + 1432)

## STATUS: DONE

Commit: `a4e3fa2` — 7 files, +783 −4 (the patch applied verbatim; no other edit).

## Predecessor
`git merge-base --is-ancestor 0e28cb3 HEAD` → exit 0 (HEAD at fire: `23ad9c2`).

## A0 · as built (at HEAD, before any edit)
1. `git grep -n -F 'return sorted(f for f in QUEUE_DIR.glob("*.md") if f.is_file())' -- queue_daemon.py` → `queue_daemon.py:1753:        return sorted(f for f in QUEUE_DIR.glob("*.md") if f.is_file())` (1 line)
2. `git grep -n -E 'STEM-TIER-ORDER-1|queue_order_key|LANE-CLAIM-VERIFY-1|metric_paths|claim_problems' -- queue_daemon.py prefire.py config/repos.yaml` → no output (exit 1)
3. `git grep -n -F 'QHDR ❌ the `#!queue` header on line 1 names no `repo=`' -- prefire.py` → `prefire.py:2148:        return ["QHDR ❌ the \`#!queue\` header on line 1 names no \`repo=\`"]` (1 line)
4. `ls scripts/lane_state.py tests/test_lane_state_1.py tests/test_lane_claim_verify_1.py tests/test_stem_tier_order_1.py` → none exist (4× "No such file or directory")

## G-1
- `sha256sum ~/_eos/s7core80/laneX/orch-rx1-bundle-1.patch` → `bdedae032a91563cfad8b5a71562a1959d1f5fe4dd6d73a81e56b2753a77e655` (matches)
- tests-only `git apply --include=…` → 0; `git apply -R` (same includes) → 0; full `git apply` → 0; `git apply -R --check` → 0; `git diff --shortstat` → `7 files changed, 783 insertions(+), 4 deletions(-)`

## RED (tests only applied, each file alone)
- `tests/test_lane_state_1.py` → `1 error in 0.32s`
- `tests/test_lane_claim_verify_1.py` → `6 failed, 16 errors in 1.21s`
- `tests/test_stem_tier_order_1.py` → `7 failed, 4 passed in 19.97s`

All three match the brief's RED counts.

## PREDICATES
- **P-1:** `python -m pytest -q tests/test_lane_state_1.py tests/test_lane_claim_verify_1.py tests/test_stem_tier_order_1.py` → `46 passed in 7.87s`
- **P-2:** `python -m py_compile queue_daemon.py prefire.py scripts/lane_state.py` → exit 0; `yaml.safe_load(open('config/repos.yaml'))` → exit 0

Note: the fire worktree has no `venv/`; P-1 / P-2 and the RED runs used the main checkout's interpreter `~/spectricom-orchestrator/venv/bin/python`.

## Items
- **1430 RESTART-RESUME-1** — RED: `1 error` (no `scripts/lane_state.py` to import). GREEN: its tests pass within P-1's 46. Files: `scripts/lane_state.py` (new), `tests/test_lane_state_1.py` (new).
- **1431 LANE-CLAIM-VERIFY-1** — RED: `6 failed, 16 errors` (no PREFIRE_CLAIM / claim_problems / numbers_on; no metric_paths in the real config). GREEN: its tests pass within P-1's 46. Files: `prefire.py`, `config/repos.yaml` (`metric_paths: ["scripts/opx5.py"]`), `tests/test_lane_claim_verify_1.py` (new).
- **1432 STEM-TIER-ORDER-1** — RED: `7 failed, 4 passed` (no tier= ordering and no QHDR tier refusal; the 4 controls pass before and after). GREEN: its tests pass within P-1's 46. Files: `prefire.py`, `queue_daemon.py` (`_scan_queue` sorts with `key=prefire.queue_order_key`), `tests/test_stem_tier_order_1.py` (new).

## RULE #8
None — no existing test or assertion edited.

## After merge (Gemma)
- A daemon restart in a quiet window is owed for 1432's fire order to take effect in the running daemon (rule #12); no queued brief declares `tier=`, so the order is the same either way until one does.
- The daemon was not restarted, paused, resumed or signalled by this route.
