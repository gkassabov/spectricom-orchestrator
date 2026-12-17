# ORCH-LIVE-GIT-GUARD-BUNDLE-1 — handback

## STATUS: DONE

Commit: `cdc4320` (`cdc4320e81aa5e5652d011fe4bafedcf809793ec`) on branch `orch-orch-00000lgg1-orch-live-git-guard-bundle-1` — 3 new files: `bin/git` (100755), `scripts/live_git_guard.py`, `tests/test_live_git_guard_1.py`. No existing file changed.

## Predecessor
- `git merge-base --is-ancestor a731c06 HEAD` → rc=0

## A0 · as built (pasted at HEAD before any edit)
1. `git ls-files scripts/live_git_guard.py bin/git tests/test_live_git_guard_1.py` → no output (0)
2. `git grep -n -F 'daemon_path: /home/gkassa/.nvm/versions/node/v22.22.1/bin:/home/gkassa/.local/bin:/home/gkassa/bin:' -- config/repos.yaml` → `config/repos.yaml:24:daemon_path: /home/gkassa/.nvm/versions/node/v22.22.1/bin:/home/gkassa/.local/bin:/home/gkassa/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin` (1)
3. `git grep -n -F 'RUNNING_FILE = ORCH_DIR / "running.json"' -- orchestrator.py` → `orchestrator.py:107:RUNNING_FILE = ORCH_DIR / "running.json"` (1)

A0 counts 0 1 1 (want 0 1 1).

## G-1
- `sha256sum` patch → `e3dfec5b8bd1b5a0bd3086370036c6ad57146e5c65c36b5ec6aacee461372406` (matches)
- RED: `git apply --include='tests/*' <patch>` rc=0 → `python3 -m pytest -q tests/test_live_git_guard_1.py` → `1 error in 0.33s` (ModuleNotFoundError: No module named 'live_git_guard')
- `git apply -R --include='tests/*' <patch>` rc=0; `git apply <patch>` rc=0 (3 new; `bin/git` mode 100755); `git apply -R --check <patch>` rc=0

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_live_git_guard_1.py` → `47 passed in 1.60s`
- **P-2:** none (the patch changes no test file outside P-1)
- **P-3:** `python3 -m py_compile scripts/live_git_guard.py` rc=0; `bash -n bin/git` rc=0; `test -x bin/git` rc=0
- **P-4:** `git diff --stat main` →
  ```
   bin/git                        |  26 +++
   scripts/live_git_guard.py      | 395 +++++++++++++++++++++++++++++++++++++++++
   tests/test_live_git_guard_1.py | 243 +++++++++++++++++++++++++
   3 files changed, 664 insertions(+)
  ```
  only the ALLOWED files.
- **GATE RUNS:** pinset files not run by the executor (the route gate runs them).

## G-2 fixes
None — every P-line green on the verbatim patch.

## Notes
- `install` was not run (AFTER MERGE, Gemma). No gate, daemon, pilot or clinical-mp checkout touched; the only `~/_eos` file read was the patch named in G-LINES.
