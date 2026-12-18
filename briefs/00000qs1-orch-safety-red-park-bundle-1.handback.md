# ORCH-SAFETY-RED-PARK-BUNDLE-1 — handback

## STATUS: DONE

Commit: `999bbf3` (`999bbf318e7c4f8c6c68a86f8f5dc990968f1436`) on branch `orch-orch-00000qs1-orch-safety-red-park-bundle-1` — 3 modified: `queue_daemon.py`, `owner_alert.py`, `qstat.sh`; 1 new: `tests/test_safety_red_park_1.py`. No other existing file changed; no existing test edited.

## Predecessor
- `git merge-base --is-ancestor 6d06a9a HEAD` → rc=0 (HEAD = main = `6d06a9a` before the edit)

## A0 · as built (pasted at HEAD before any edit)
1. `git ls-files tests/test_safety_red_park_1.py` → no output (0)
2. `git grep -n -F 'FAIL(product) on a SAFETY-tier brief — not parked; the queue stops' -- queue_daemon.py` → `queue_daemon.py:3001:                print(f"[QUEUE] ⛔ {name}: FAIL(product) on a SAFETY-tier brief — not parked; the queue stops")` (1)
3. `git grep -n -F 'def _park(self, brief: Path, record: Optional[dict]) -> bool:' -- queue_daemon.py` → `queue_daemon.py:2929:    def _park(self, brief: Path, record: Optional[dict]) -> bool:` (1)
4. `git grep -n -F 'RECORD_ONLY_KINDS = frozenset({"gemma-step", "gate-new-kind", "nightly-missed", "clock-step"})' -- owner_alert.py` → `owner_alert.py:58:RECORD_ONLY_KINDS = frozenset({"gemma-step", "gate-new-kind", "nightly-missed", "clock-step"})` (1)
5. `git grep -n -F '(QUEUE_DIR / "held" / "parked", "parked")' -- prefire.py` → `prefire.py:2980:    for tray, kind in ((QUEUE_DIR / "held" / "parked", "parked"), (QUEUE_DIR / "failed", "failed")):` (1)

A0 counts 0 1 1 1 1 (want 0 1 1 1 1).

## G-1
- `sha256sum` patch → `cf6648ef357901c119d807835b959bbdd71a9b24e4279161fd2a2755a828a443` (matches)
- RED: `git apply --include='tests/*' <patch>` rc=0 → `python3 -m pytest -q tests/test_safety_red_park_1.py` → `20 failed, 19 errors in 2.38s` (brief: 20 failed, 19 errors)
- `git apply -R --include='tests/*' <patch>` rc=0; `git apply <patch>` rc=0 (3 modified, 1 new); `git apply -R --check <patch>` rc=0

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_safety_red_park_1.py` → `39 passed in 2.02s`
- **P-2:** none (the patch changes no test file outside P-1)
- **GATE RUNS:** the pinset files were not run by the executor (the route gate runs them).
- **P-3:** `python3 -m py_compile queue_daemon.py owner_alert.py && bash -n qstat.sh` → rc=0
- **P-4:** `git diff --stat main` →
  ```
   owner_alert.py                  |   5 +-
   qstat.sh                        |   6 +-
   queue_daemon.py                 | 169 +++++++++++++++-
   tests/test_safety_red_park_1.py | 438 ++++++++++++++++++++++++++++++++++++++++
   4 files changed, 607 insertions(+), 11 deletions(-)
  ```
  only the ALLOWED files.

## G-2 fixes
None. Every P-line passed on the patch as written.

## Notes
- I read the production diff before running P-1. Every helper it calls already exists on main (`prefire.path_matches`, `_repo_config`, `KILLED_LEG`, `ALREADY_RED_SIGNAL`, `OUTCOME_PRODUCT`, `owner_push`, `SAFETY_TIER`, `parked` in the status block).
- For George / Gemma (no change made): `safety_red_judgement` checks only the files the verdict lists as newly failing (`newly-failing file(s):`, `still failing alone:`) against the safety-scan globs. Files the gate lists as "flaky in isolation, not blocking" are not checked. If a safety-named test shows up only on that flaky list, a SAFETY route can still park. This matches the DECISIONS LOCKED reading, because the gate already treats those files as non-blocking.
- Nothing else was run or touched: no gate, daemon, pilot, `orchestrator.py full-gate` or clinical-mp checkout. The tests used tmp_path queues, scratch git repos, a stubbed route runner, and qstat.sh with `HOME` set to tmp. The only `~/_eos` file read was the patch named in G-LINES.
