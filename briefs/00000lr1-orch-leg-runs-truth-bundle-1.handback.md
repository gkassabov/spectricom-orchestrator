# ORCH-LEG-RUNS-TRUTH-BUNDLE-1 — handback

## STATUS: DONE

Commit: `03362b4` (`03362b493c726edd8297e8105a704aa83ee51d34`) on branch `orch-orch-00000lr1-orch-leg-runs-truth-bundle-1`. It adds 2 new files: `scripts/leg_runs.py` and `tests/test_leg_runs_1.py`. No existing file changed and no existing test edited.

## Predecessor
- `git merge-base --is-ancestor 4f0be22 HEAD` → rc=0 (HEAD was main `4f0be22` before the edit)

## A0 · as built (pasted at HEAD before any edit)
1. `git ls-files scripts/leg_runs.py tests/test_leg_runs_1.py` → no output (0)
2. `git grep -n -F 'U1_FILE_CAP = 25' -- scripts/heavy_leg.py` → `scripts/heavy_leg.py:117:U1_FILE_CAP = 25            # U-1 FILE CAP: most files a pre-READY vitest `run` leg may name (granted re-pins not counted);` (1)
3. `git grep -n -F 'def leg_summary(log: Path) -> str:' -- scripts/finish_route.py` → `scripts/finish_route.py:342:def leg_summary(log: Path) -> str:` (1)

A0 counts 0 1 1 (want 0 1 1).

## G-1
- `sha256sum` patch → `7b000edd7ddfe710555f8340737c8774b10a4b5fbf0cad46177a02045243d496` (matches)
- RED: `git apply --include='tests/*' <patch>` rc=0 → `python3 -m pytest -q tests/test_leg_runs_1.py` → `1 error in 0.17s` (`ModuleNotFoundError: No module named 'leg_runs'`; brief: 1 error)
- `git apply -R --include='tests/*' <patch>` rc=0; `git apply <patch>` rc=0 (2 new); `git apply -R --check <patch>` rc=0

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_leg_runs_1.py` → `8 passed in 0.23s`
- **P-2:** none (the patch changes no test file outside P-1)
- **GATE RUNS:** I did not run the pinset files. The route gate runs them.
- **P-3:** `python3 -m py_compile scripts/leg_runs.py` → rc=0
- **P-4:** `git diff --stat main` →
  ```
   scripts/leg_runs.py      | 256 +++++++++++++++++++++++++++++++++++++++++++++++
   tests/test_leg_runs_1.py | 176 ++++++++++++++++++++++++++++++++
   2 files changed, 432 insertions(+)
  ```
  Only the ALLOWED files changed.

## G-2 fixes
None. Every P-line passed on the patch as written.

## Notes
- I read `scripts/leg_runs.py` before committing. It defines `read_list`, `chunks`, `part_name`, `judge_log`, `judge`, `write_record`, `cmd_run`, `cmd_sum` and `main`. It splits the list by Python slicing with no glob. It does not import or name the heavy-leg runner module (`grep -i heavy_leg scripts/leg_runs.py` → no match), so the O-1 name rule holds.
- For the reading lane (no change made): in `sum`, a part whose `.rc` file is missing but whose log exists is read as rc 0. The verdict then rests on that log's count line.
- This repo has no typecheck (Python; no tsc). `py_compile` (P-3) stands in for it.
- I ran or touched nothing else: no gate, daemon, pilot, vitest, `orchestrator.py full-gate` or clinical-mp checkout. The only `~/_eos` file I read was the patch named in G-LINES.
