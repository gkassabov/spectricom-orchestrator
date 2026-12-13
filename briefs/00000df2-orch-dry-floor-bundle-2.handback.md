# Handback — DRY-FLOOR-2 (Kanban 1593, 1594, 1595, 1596)

## STATUS: DONE

**Commit:** `f7ce4d8` on `orch-orch-00000df2-orch-dry-floor-bundle-2` (not pushed)

## Predecessor
- `git merge-base --is-ancestor c657ccc HEAD` → exit 0 (ancestor ✔)

## A0 · as built (at HEAD, before any edit)
1. `git grep -n -E 'dry_required_runs_when|sit_string_roots|scan_literal_roots|mount_read_pins|PREFIRE_DRY_FLOOR' -- prefire.py config/repos.yaml` → no output ✔
2. `git grep -n -F 'failures += dry_required_problems(filepath)' -- prefire.py` → one line ✔
   `prefire.py:3308:        failures += dry_required_problems(filepath)                     # DRYREQ [PREFIRE-DRY-TSC-SERVER-1] at enqueue only`
3. `git grep -n -F "# ── SELECT: an ORCH patch that changes the gate's test selection is replayed" -- prefire.py` → one line ✔
   `prefire.py:3145:# ── SELECT: an ORCH patch that changes the gate's test selection is replayed, selection only ─────────────────────────`
   None of the four new test files existed (`ls` → No such file or directory ×4) ✔

## G-1
- `sha256sum ~/_eos/s7core83/laneB/patches/orch-dry-floor-2.patch` → `910b0ccac7a5cc6bf8f95f4db73239bc9a806deceddebdba767c80007b3a2f40` (matches) ✔
- `git apply --check` → OK; stat 6 files, 1128 insertions(+)
- RED (four new test files applied alone, run on their own): `10 failed, 21 errors in 2.58s` (brief: `10 failed, 21 errors in 1.98s`) ✔
- GREEN: rest of the patch applied with the four `--exclude`s → applied cleanly

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_prefire_sit_string_grep_1.py tests/test_prefire_scan_literal_grep_1.py tests/test_prefire_mount_read_pin_1.py tests/test_prefire_agent_gate_run_1.py` → `31 passed in 2.37s` ✔
- **P-2:** `python3 -m pytest -q tests/test_prefire_pin_grep_1.py tests/test_prefire_dry_tsc_server_1.py tests/test_prefire_dryrun_gate.py tests/test_heavy_leg_u1_refuse_related_1.py` → `90 passed in 4.76s`, none edited ✔
- **P-3:** `python3 -m py_compile prefire.py` → exit 0; `python3 -c "import yaml; yaml.safe_load(open('config/repos.yaml'))"` → exit 0 ✔
- **P-4:** `git diff --stat main` → only the ALLOWED files ✔
  ```
   config/repos.yaml                         |  19 ++
   prefire.py                                | 489 ++++++++++++++++++++++++++++++
   tests/test_prefire_agent_gate_run_1.py    | 117 +++++++
   tests/test_prefire_mount_read_pin_1.py    | 184 +++++++++++
   tests/test_prefire_scan_literal_grep_1.py | 146 +++++++++
   tests/test_prefire_sit_string_grep_1.py   | 173 +++++++++++
   6 files changed, 1128 insertions(+)
  ```

## G-2 fixes
- None. Every P-line was green on the verbatim patch, so there are no `F-` lines.

## Notes
- No existing test or assertion was edited; no RULE #8 grant used.
- Nothing outside ALLOWED FILES was touched; the daemon, queue and state were not touched; nothing was pushed.
- Test scope: only P-1 and P-2 were run, by path, as the brief names them. No full suite was run; the gate runs it at merge.
