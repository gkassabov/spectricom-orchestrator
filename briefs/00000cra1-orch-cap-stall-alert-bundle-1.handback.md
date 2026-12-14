# ORCH-CAP-STALL-ALERT-BUNDLE-1 — handback

## STATUS: DONE

Kanban 1677 CAP-STALL-REFUSED-1, 1678 CAP-STALL-START-1, 1679 CAP-STALL-STATUS-1. Commit **9c5af05** (`queue_daemon.py`, `owner_alert.py`, `tests/test_cap_stall_alert_1.py`).

## Predecessor
- `git merge-base --is-ancestor d200a5c HEAD` → exit 0

## A0 (at HEAD, before any edit)
1. `git grep -n -E "CAP-STALL|cap_stall|gemma-step" -- '*.py'` → no output
2. `git grep -n -F 'result = f"resume refused — max-consecutive:{cap} still reached; use `resume --reset-consecutive`"' -- queue_daemon.py` → `queue_daemon.py:2629:            result = f"resume refused — max-consecutive:{cap} still reached; use `resume --reset-consecutive`"`
3. `git grep -n -F '"refire-cap": "Spectricom: a third fire needs your go",' -- owner_alert.py` → `owner_alert.py:45:         "refire-cap": "Spectricom: a third fire needs your go",`

## G-1
- `sha256sum ~/_eos/s7core83/patches/orch-cap-stall-alert-1.patch` → `3d8a4d29666ed2881103df13766660b9ada522f3de76eb0dfd580256cf07be1b` (matches)
- RED: `git apply --include='tests/*' <patch>` → `python3 -m pytest -q tests/test_cap_stall_alert_1.py` → `7 failed, 4 passed in 0.64s` (brief: 7 failed, 4 passed)
- `git apply -R --include='tests/*' <patch>`, `git apply <patch>` (3 files) → OK; `git apply -R --check <patch>` → exit 0

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_cap_stall_alert_1.py` → `11 passed in 0.44s`
- **P-2:** `python3 -m pytest -q tests/test_owner_stop_alert_1.py tests/test_orch_lane.py tests/test_control_scope.py` → `148 passed in 17.69s` (unedited)
- **P-3:** `python3 -m py_compile queue_daemon.py owner_alert.py` → exit 0
- **P-4:** `git diff --stat main` → `owner_alert.py | 12`, `queue_daemon.py | 79`, `tests/test_cap_stall_alert_1.py | 161` — 3 files, 249 insertions, 3 deletions; only the ALLOWED files

## G-2 fixes
- none (no F- lines)

## Notes
- Patch applied verbatim; no existing test edited; live daemon and `state/owner-alerts/` not touched.
- Takes effect on the queue daemon's next start (Gemma's quiet-window restart, rule #12).
