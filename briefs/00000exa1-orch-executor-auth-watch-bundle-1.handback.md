# ORCH-EXECUTOR-AUTH-WATCH-BUNDLE-1 — handback

## STATUS: DONE

Commit: `e10746e` (the saved patch applied verbatim; 3 files: `queue_daemon.py`, `tests/test_executor_auth_watch_1.py`, new `tests/test_executor_auth_watch_confirm_1.py`).

## Predecessor
`git merge-base --is-ancestor c2dc015 HEAD` → exit 0 (ancestor).

## A0 · as built (at HEAD before any edit)
1. `git grep -n -E 'def (auth_watch_confirm|auth_transient_note|auth_transient_file|_auth_watch_read)' -- queue_daemon.py` → no output.
2. `git grep -n -F 'return (f":rotating_light: Spectricom executor login FAILED at {a.get(' -- queue_daemon.py` → `queue_daemon.py:436:    return (f":rotating_light: Spectricom executor login FAILED at {a.get('first_at')} — {a.get('detail')}. "` (one line).
3. `git grep -n -F 'def auth_watch_tick(probe: Optional[Callable] = None, now: Optional[datetime] = None) -> tuple[str, Optional[dict]]:' -- queue_daemon.py` → `queue_daemon.py:440:def auth_watch_tick(...)` (one line).

## G-1
- `sha256sum ~/_eos/s7core83/patches/orch-executor-auth-watch-1.patch` → `87f009132cb9527c5cada57383b2762e564da8ded7cd9481177a4c2ba118aec8` (matches).
- RED (`git apply --include='tests/*'`, then both test files): `29 failed, 23 passed in 0.63s` (brief: 29 failed, 23 passed).
- `git apply -R --include='tests/*'` → `git apply` (3 files) → `git apply -R --check` → exit 0.

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_executor_auth_watch_confirm_1.py tests/test_executor_auth_watch_1.py` → `52 passed in 0.52s`.
- **P-2:** `python3 -m pytest -q tests/test_executor_auth.py tests/test_owner_stop_alert_1.py` → `69 passed in 0.85s` (unedited).
- **P-3:** `python3 -m py_compile queue_daemon.py` → exit 0.
- **P-4:** `git diff --stat main` → `queue_daemon.py | 95`, `tests/test_executor_auth_watch_1.py | 1` (2 files, 88 insertions, 8 deletions), plus the new `tests/test_executor_auth_watch_confirm_1.py` (untracked before the commit, so `--stat` did not list it). Only ALLOWED FILES. The one line in `test_executor_auth_watch_1.py` is the `orch` fixture's `monkeypatch.setenv("EXECUTOR_AUTH_WATCH_CONFIRM_S", "0")`; no assertion changed.

## G-2 fixes
None. No F- lines.

## Not run
No full suite and no other test files; the pre-merge gate runs those (per the brief's test scope).
