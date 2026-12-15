# ORCH-RESTART-DEAD-PID-NIGHTLY-MISSED-BUNDLE-1 — handback

## STATUS: DONE

Commit: `eff3b16` (orchestrator, branch `orch-orch-00000rdn1-orch-restart-dead-pid-nightly-missed-bundle-1`, on top of `c3ad79f`). Kanban 1752, 1753, 1754.

## Predecessor
`git merge-base --is-ancestor c3ad79f HEAD` → exit 0.

## A0 · as built (HEAD before any edit)
1. `git ls-files tests/test_restart_daemon_dead_pid_1.py tests/test_nightly_missed_1.py` → no output.
2. `scripts/restart_daemon.py:199:            return self._undo_pause(f"no live daemon pid in the status ({old!r})")`
3. `scripts/restart_daemon.py:239:        mine = reason.startswith("start:") or (self.paused_by_me and reason == "operator")`
4. `owner_alert.py:54:RECORD_ONLY_KINDS = frozenset({"gemma-step", "gate-new-kind"})`
5. `queue_daemon.py:3353:    def _full_gate_step(self) -> bool:`

## G-1
- sha256: `766b1def1c83e8eb5c2ea39c35ae06a7668d08937596117eef9bb37495e26b96` — matches the brief.
- RED (`git apply --include='tests/*'`, the two new test files on main's code): `23 failed, 1 passed, 4 errors in 0.45s` (the brief's count).
- `git apply -R --include='tests/*'` → 0; `git apply <patch>` → 0 (3 modified, 2 new); `git apply -R --check <patch>` → exit 0.

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_restart_daemon_dead_pid_1.py tests/test_nightly_missed_1.py tests/test_restart_daemon_1.py` → `37 passed in 0.28s`.
- **P-2:** `python3 -m pytest -q tests/test_gate_cost.py tests/test_executor_auth_watch_1.py tests/test_owner_stop_alert_1.py tests/test_cap_stall_alert_1.py tests/test_gate_fingerprint_1.py tests/test_pilot_refresh_schedule_1.py` → `151 passed in 6.05s` (unedited).
- **P-3:** `python3 -m py_compile scripts/restart_daemon.py queue_daemon.py owner_alert.py tests/test_restart_daemon_dead_pid_1.py tests/test_nightly_missed_1.py` → rc=0.
- **P-4:** `git diff --stat main` → `owner_alert.py | 4 +-`, `queue_daemon.py | 58 +++++++++-`, `scripts/restart_daemon.py | 37 ++++++-`, `tests/test_nightly_missed_1.py | 127 +`, `tests/test_restart_daemon_dead_pid_1.py | 180 +` — 5 files, 401 insertions(+), 5 deletions(-); only ALLOWED FILES.

## Shipped
- RESTART-DEAD-PID-START-1: `scripts/restart_daemon.py` starts a daemon when the recorded pid is not live (no pause, no quiet wait, no SIGTERM), also when the daemon dies during the quiet wait; `--plan` names it.
- RESTART-START-HOLD-KEEP-1: `_resume` lifts only `start:queue-non-empty` (`START_QUEUED`) and its own `operator` pause; any other `start:` hold is logged and left for the restart-stall alert.
- NIGHTLY-MISSED-FLAG-1: `queue_daemon.py` prints one `MISSED` line per repo at the first scheduler step after a start and pushes one record-only `nightly-missed` owner alert keyed repo + day; `ORCH_NIGHTLY_MISSED=off` skips it.

## G-2 fixes
None — every P-line was green on the verbatim patch.

## Notes
- No existing test edited. Nothing ran `queue_daemon.py`, `scripts/restart_daemon.py` or the start script for real; the new tests redirect state, logs and alerts to `tmp_path`.
- Only the brief's P-lines ran; no full suite (the gate runs it).
