# ORCH-FINISH-SINGLE-OPX5-CAUSE-BUNDLE-1 — handback

## STATUS: DONE

Commit: `0be6ea4` (on branch `orch-orch-00000fs1-orch-finish-single-opx5-cause-bundle-1`, parent `90b5c34`).

## Predecessor
- `git merge-base --is-ancestor 90b5c34 HEAD` → rc=0 (HEAD was `90b5c34e6c6d46124ccc1cfd9d7a01d1b26638fb`).

## A0 · as built (at HEAD, before any edit)
1. `git ls-files tests/test_finish_route_single_run_1.py tests/test_opx5_fix_cause_since_1.py` → no output.
2. `git grep -n -F 'FINISH_SINGLE_RUN' -- scripts/finish_route.py` → no output.
3. `git grep -n -F 'def declared_culprit(orch_dir: Path, pdir: str, fix: str, mine: dict, reach: dict):' -- scripts/opx5.py` → `scripts/opx5.py:431:def declared_culprit(orch_dir: Path, pdir: str, fix: str, mine: dict, reach: dict):` (one line).
4. `git grep -n -F 'since = utc(a.since)' -- scripts/opx5.py` → `scripts/opx5.py:604:    since = utc(a.since)` (one line).

A0 counts 0 0 1 1 (want 0 0 1 1).

## G-1
- `sha256sum ~/_eos/s7core89/patches/orch-fs1-finish-single-opx5-cause-bundle-1.patch` → `a744b0514a66c7dc75f45a825937a1e65419a8f9d31182e7d304a5efe0f22b6c` (matches).
- RED: `git apply --include='tests/*' <patch>` → `python3 -m pytest -q tests/test_finish_route_single_run_1.py tests/test_opx5_fix_cause_since_1.py` → **11 failed, 1 passed, 3 errors in 0.91s** (brief: 11 failed, 1 passed, 3 errors).
- `git apply -R --include='tests/*' <patch>` → ok; `git apply <patch>` → ok (2 edited, 2 new); `git apply -R --check <patch>` → rc=0.

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_finish_route_single_run_1.py tests/test_opx5_fix_cause_since_1.py` → **15 passed in 0.78s**, 0 failed.
- **P-2:** none — the patch changes no test file outside P-1.
- **P-3:** `python3 -m py_compile scripts/finish_route.py scripts/opx5.py` → rc=0.
- **P-4:** `git diff --stat main` → only the ALLOWED files:
  ```
   scripts/finish_route.py                 |  94 +++++++++++++++++-
   scripts/opx5.py                         |  83 +++++++++++++---
   tests/test_finish_route_single_run_1.py | 162 ++++++++++++++++++++++++++++++++
   tests/test_opx5_fix_cause_since_1.py    | 155 ++++++++++++++++++++++++++++++
   4 files changed, 479 insertions(+), 15 deletions(-)
  ```
  (plus this handback file in the follow-up commit).
- **GATE RUNS:** the pinset is left to the route gate; the executor did not run it.

## G-2 fixes
- None. The patch was applied verbatim; no `F-` lines.

## Notes
- No existing test edited. No gate, daemon, vitest or pilot run.
- Reading `~/_eos`: the only file read under it was the saved patch the G-lines name (sha256 + `git apply`), which G-1 requires.
