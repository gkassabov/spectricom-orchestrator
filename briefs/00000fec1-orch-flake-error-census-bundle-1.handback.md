# ORCH-FLAKE-ERROR-CENSUS-BUNDLE-1 — handback

## STATUS: DONE

Commit: `8ef04e4` (`8ef04e4242d5fe41621cdb74ff87426589eda088`) on `orch-orch-00000fec1-orch-flake-error-census-bundle-1`.

## Predecessor
`git merge-base --is-ancestor 302d1bb HEAD` → exit 0.

## A0 (at HEAD, before any edit)
1. `git ls-files tests/test_gate_error_archive_1.py tests/test_flake_census_same_error_1.py tests/test_flake_census_since_fix_1.py tests/test_clock_step_watch_1.py` → no output.
2. `orchestrator.py:4031:                        "file_errors": _unit_file_errors(raw, _gate_env_file(Path(cwd))[0])}`
3. `orchestrator.py:6345:    _gate_fingerprint_note("unit", entries, archive)     # [GATE-FAILURE-FINGERPRINT-1] HX-2`
4. `scripts/flake_census.py:147:def census(sightings: list, repo: str = "", file_sub: str = "", since: str = "") -> dict:`
5. `owner_alert.py:56:RECORD_ONLY_KINDS = frozenset({"gemma-step", "gate-new-kind", "nightly-missed"})`
6. `queue_daemon.py:3989:        start_auth_watch(d)            # [EXECUTOR-AUTH-WATCH-1] beside the loop, routes running or not`

## G-1
- `sha256sum ~/_eos/s7core85/patches/orch-fec1-flake-error-census-1.patch` → `bec68e51b0146505e202f336cc3871f2babaad05af05c749676669d2edc49029` (matches).
- RED (`git apply --include='tests/*'`, the four new test files on main's code): **14 failed, 2 passed, 12 errors in 1.44s** (same counts as the brief's RED).
- `git apply -R --include='tests/*'` → ok; `git apply <patch>` → 4 modified, 4 new; `git apply -R --check <patch>` → exit 0.

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_gate_error_archive_1.py tests/test_flake_census_same_error_1.py tests/test_flake_census_since_fix_1.py tests/test_clock_step_watch_1.py tests/test_flake_census_1.py tests/test_gate_fingerprint_1.py tests/test_unit_confirm_errors.py tests/test_executor_auth_watch_1.py tests/test_nightly_missed_1.py` → **99 passed in 3.44s**.
- **P-2:** `python3 -m pytest -q tests/test_cap_stall_alert_1.py tests/test_gate_cost.py` → **74 passed in 7.46s** (unedited).
- **P-3:** `python3 -m py_compile orchestrator.py scripts/flake_census.py queue_daemon.py owner_alert.py tests/test_gate_error_archive_1.py tests/test_flake_census_same_error_1.py tests/test_flake_census_since_fix_1.py tests/test_clock_step_watch_1.py` → rc=0.
- **P-4:** `git diff --stat main` → only the ALLOWED files:
  ```
   orchestrator.py                         |  86 +++++++++-
   owner_alert.py                          |   4 +-
   queue_daemon.py                         | 130 ++++++++++++++-
   scripts/flake_census.py                 | 282 +++++++++++++++++++++++++++++++-
   tests/test_clock_step_watch_1.py        | 142 ++++++++++++++++
   tests/test_flake_census_same_error_1.py | 138 ++++++++++++++++
   tests/test_flake_census_since_fix_1.py  | 136 +++++++++++++++
   tests/test_gate_error_archive_1.py      | 150 +++++++++++++++++
   8 files changed, 1057 insertions(+), 11 deletions(-)
  ```

## G-2 fixes
None. Every P-line was green on the patch as applied, so no `F-` lines.

## Notes
- No existing test was edited. Nothing ran against the live `sit-archive/` or `state/`, and `queue_daemon.py` was not run.
- Typecheck: not applicable (Python repo, no tsc). `py_compile` (P-3) stands in for it.
- Tests run: only the P-1 / P-2 files named above, by path. No full suite was run.
