# ORCH-QUEUE-FEED-WAKE-BUNDLE-1 — handback

## STATUS: DONE

Commit: `a05e709` (the code commit: 2 edited, 5 new files; this handback is committed after it).

## Predecessor
- `git merge-base --is-ancestor f7b5b86 HEAD` → rc=0

## A0 (at HEAD before any edit)
1. `git ls-files scripts/eos_reserve.py tests/test_queue_dry_author_alert_1.py tests/test_dry_spell_restart_1.py tests/test_eos_reserve_1.py tests/test_finish_red_wake_1.py` → no output (rc=0)
2. `git grep -n -F 'self.idle_since = None           # [QUEUE-DRY-LINE-1] set by the daemon' -- queue_daemon.py` → one line: `queue_daemon.py:2617:        self.idle_since = None           # [QUEUE-DRY-LINE-1] set by the daemon's own loop, never loaded`
3. `git grep -n -F 'if age_h < STRANDED_AFTER_H or age_h > STRANDED_MAX_AGE_H or _brief_in_queue(brief):' -- queue_daemon.py` → one line: `queue_daemon.py:1151:            if age_h < STRANDED_AFTER_H or age_h > STRANDED_MAX_AGE_H or _brief_in_queue(brief):`
4. `git grep -n -F 'RECORD_ONLY_KINDS = frozenset({"gemma-step", "gate-new-kind", "nightly-missed", "clock-step", "safety-parked"})' -- owner_alert.py` → one line: `owner_alert.py:61:RECORD_ONLY_KINDS = frozenset({"gemma-step", "gate-new-kind", "nightly-missed", "clock-step", "safety-parked"})`

## G-1
- sha256: `3dad875786e4805a35f48f4eca51527e5322ab0209c113e84aaddfb33e002c73` (matches)
- RED (`git apply --include='tests/*'`, the four new test files on main's code): 2 errors in 0.27s (`tests/test_eos_reserve_1.py`, `tests/test_finish_red_wake_1.py` collection errors — `AttributeError: module 'queue_daemon'…`)
- `git apply -R --include='tests/*'` → `git apply` (2 edited, 5 new) → `git apply -R --check` → rc=0

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_queue_dry_author_alert_1.py tests/test_dry_spell_restart_1.py tests/test_eos_reserve_1.py tests/test_finish_red_wake_1.py` → 32 passed in 0.81s, 0 failed
- **P-2:** none (the patch changes no test file outside P-1)
- **P-3:** `python3 -m py_compile queue_daemon.py owner_alert.py scripts/eos_reserve.py` → rc=0
- **P-4:** `git diff --stat main` → only the ALLOWED files: `owner_alert.py` (+51/-), `queue_daemon.py` (+118/-), `scripts/eos_reserve.py` (+130), `tests/test_dry_spell_restart_1.py` (+135), `tests/test_eos_reserve_1.py` (+119), `tests/test_finish_red_wake_1.py` (+140), `tests/test_queue_dry_author_alert_1.py` (+160) — 7 files, 845 insertions, 8 deletions

## G-2 fixes
- none (every P-line green on the patch as applied)

## Not run by the executor
- The pinset / full unit suite (the route gate runs them). No existing test edited.
- The daemon, a gate, vitest and the pilot were not run; the live `state/` was not read.
- The only `~/_eos` read was the patch file itself, for G-1's sha256 and apply.
