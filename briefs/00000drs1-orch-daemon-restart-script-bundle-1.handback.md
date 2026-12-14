# ORCH-DAEMON-RESTART-SCRIPT-BUNDLE-1 — handback

## STATUS: DONE

Commit: `7f5daef` (scripts/restart_daemon.py + tests/test_restart_daemon_1.py, the saved patch applied verbatim).

## Predecessor
`git merge-base --is-ancestor e0453b2 HEAD` → rc 0.

## A0 (at HEAD, before any edit)
1. `git ls-files scripts/restart_daemon.py tests/test_restart_daemon_1.py` → no output.
2. `git grep -n -F 'def cap_reset_command() -> str:' -- queue_daemon.py` → `queue_daemon.py:366:def cap_reset_command() -> str:`
3. `git grep -n -F 'def owner_stop(reason) -> Optional[str]:' -- queue_daemon.py` → `queue_daemon.py:261:def owner_stop(reason) -> Optional[str]:`
4. `git grep -n -F 'def resume_command(reason: str) -> str:' -- queue_daemon.py` → `queue_daemon.py:289:def resume_command(reason: str) -> str:`

## G-1
- `sha256sum ~/_eos/s7core83/patches/orch-daemon-restart-script-1.patch` → `8e9888de3a486be15f6e464544cf29374f0a6795299f63588fc99a9e2822ec9b` (matches).
- Before running any test, checked the patch's test file: an autouse fixture makes `subprocess.run` and `os.kill` raise for the whole file; RD-9 swaps `subprocess.run` for a recorder before it builds a real `Io`. The script was never run, against the live daemon or otherwise.
- RED: `git apply --include='tests/*'` → `python3 -m pytest -q tests/test_restart_daemon_1.py` → `1 error in 0.10s`.
- `git apply -R --include='tests/*'` → ok; `git apply <patch>` → ok (2 new files); `git apply -R --check <patch>` → exit 0.

## Predicates
- **P-1:** `python3 -m pytest -q tests/test_restart_daemon_1.py` → `9 passed in 0.12s` (the brief says 0.07s; same count, only the time differs).
- **P-2:** `python3 -m pytest -q tests/test_cap_stall_alert_1.py tests/test_owner_stop_alert_1.py tests/test_heavy_leg_u1_refuse_related_1.py` → `46 passed in 1.77s` (unedited).
- **P-3:** `python3 -m py_compile scripts/restart_daemon.py` → rc 0.
- **P-4:** `git diff --stat main` → `scripts/restart_daemon.py | 278 +`, `tests/test_restart_daemon_1.py | 210 +`, `2 files changed, 488 insertions(+)` — only the ALLOWED files.

## G-2 fixes
None. No F- lines.

## Notes
- No existing test edited; queue_daemon.py, owner_alert.py, the start script and the systemd unit are unchanged.
- No typecheck: the repo is Python and has no tsc step. No suite or baseline was run.
