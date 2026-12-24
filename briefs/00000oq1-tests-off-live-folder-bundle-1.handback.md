# ORCH-TESTS-OFF-LIVE-FOLDER-BUNDLE-1 — handback

## STATUS: DONE

**Commit:** `28eec90` (patch applied verbatim; 5 edited, 3 new; same `git patch-id` as the patch file). Kanban 2472, 2473, 2474, 2475.

## Predecessor
`git merge-base --is-ancestor ee298c9 HEAD` → rc=0; HEAD was `ee298c9`.

## A0 (at HEAD, before any edit)
1. `git ls-files tests/live_guard.py tests/guard_site tests/test_off_live_folder_1.py` → no output
2. `git grep -n -F -e '_own_state_step' -e '_cancel_early' -- queue_daemon.py` → no output
3. `git grep -n -F -e 'state_not_owned' -e 'living_daemon' -- scripts` → no output

## G-1
- `sha256sum ~/_eos/s7core96/patches/00000oq1-tests-off-live-folder-bundle-1.patch` → `1dd470e11cc0dac23b0b0e37d7626d01e82b36a9939efad4fadea8db87f9c8d7` (matches)
- RED, as the brief orders it (no test run at the base): `python3 -c "import ast;ast.parse(open('tests/conftest.py').read())"` → rc=0, and A0 1–3 above
- `git apply <patch>` → rc=0; `git apply -R --check <patch>` → rc=0

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_off_live_folder_1.py` → **41 passed in 26.04s** (the brief's time was 9.57s; the count is the same)
- **P-2:** `python3 -m py_compile queue_daemon.py scripts/heavy_leg.py scripts/restart_daemon.py tests/conftest.py tests/live_guard.py tests/guard_site/sitecustomize.py` → rc=0
- **P-3:** `git diff --name-only main` with untracked (before the commit and this handback) → the 8 ALLOWED files, plus this route's own brief, which was untracked before the route began and is not in the commit
- **Also run, because the route changed it:** `tests/test_queue_gate_log.py` → **23 passed**, in two halves at the same time: `-k TestEveryRecordingPath` 4 passed in 2.56s, `-k "not TestEveryRecordingPath"` 19 passed in 1.95s

## Harness edits (D-S7CORE36-01)
No assertion of an existing test changed.
- **`tests/conftest.py`**
  - OLD: `sys.path.insert(0, str(Path(__file__).resolve().parent.parent))`, then `import admission` and `import executor_auth` with the real home folder
  - NEW: `ROOT` and `ROOT / "tests"` on `sys.path`; `live_guard.install()`; then `import admission`, `executor_auth`, `queue_daemon`, `rate_limiter`, `slack_notify` with `HOME` at an empty folder of the run (`SPARE`), and `HOME` put back after. Added: `ORCH_TEST_RUN`, `ORCH_TEST_GUARD_FILE` and `tests/guard_site` on `PYTHONPATH`; the helpers `end_left_loops` and `_failed`; two hooks, the autouse fixture `_off_the_live_folder` and `pytest_pyfunc_call`
- **`tests/test_queue_gate_log.py`** (wait loop of `test_cancel_current`)
  - OLD: `if log_file and "CANCEL-MARKER" in Path(log_file).read_text(errors="replace"):`
  - NEW: `if log_file and Path(log_file).exists() and "CANCEL-MARKER" in Path(log_file).read_text(errors="replace"):` with a one-line comment above it

## G-2 fixes
None. No F- lines.

## Observation (read from the code, not reproduced; not changed)
`scripts/gate_hold.py` `cmd_wait` ends its wait on any phase other than "gate". If a foreign state replaces the file while a unit waits for a gate, the phase becomes "unknown", the unit starts, and the line says "gate over", which may not be true. The brief locks "holds nothing on unknown, as before", so this is not a regression: a foreign state that named no gate ended the wait before too. Only the wording is new to this case. The lane legs of `heavy_leg.py` do wait there.

## Not run by the executor
- The pinset and the full unit suite: left to the route gate per the test-scope rule.
- No typecheck: this repo has no TypeScript project; P-2 stands in.
- No gate, daemon, finisher or real leg was run, per STOP (e). `queue_daemon.py` and `heavy_leg.py` ran only inside the tests above, on temporary folders. The only `~/_eos` file read was the G-1 patch.

## After the merge (Gemma)
Rows 2473 and 2474 take effect at the next daemon restart by `scripts/restart_daemon.py`; rows 2472 and 2475 at the merge.
