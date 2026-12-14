# ORCH-QUEUE-WAIT-BUNDLE-1 — handback

## STATUS: DONE

Commit: `68c5210` — the saved patch applied verbatim (3 files: `prefire.py`, `queue_daemon.py`, new `tests/test_queue_wait_1.py`). Kanban 1680, 1681, 1682.

## Predecessor
`git grep -n "CAP-STALL-STATUS-1" -- queue_daemon.py` → `queue_daemon.py:360`, `:386`, `:3999`, `:4016` (CRA1 merged; HEAD `78abb5b`).

## A0 (at HEAD, before any edit)
1. `git grep -n -E "QUEUE-WAIT|queue_waits|queue-enqueued" -- '*.py'` → no output.
2. `git grep -n -F '        shutil.copy2(str(src), str(dst))' -- queue_daemon.py` → `queue_daemon.py:2201:        shutil.copy2(str(src), str(dst))`
3. `git grep -n -F 'cap_seg = cap_stall_line(st)               # [CAP-STALL-STATUS-1]' -- queue_daemon.py` → `queue_daemon.py:3999:        cap_seg = cap_stall_line(st)               # [CAP-STALL-STATUS-1]`

These match the dry run's A0 (2201, 3999).

## G-1
- `sha256sum ~/_eos/s7core83/patches/orch-queue-wait-1.patch` → `c23939ddb18c227b4c54a60a8141be6f9c6e180260f770f05df60197823a3a8b` (matches).
- RED: `git apply --include='tests/*'` then `python3 -m pytest -q tests/test_queue_wait_1.py` → `8 failed in 0.43s`.
- `git apply -R --include='tests/*'`, `git apply` (3 files), `git apply -R --check` → exit 0.

## Predicates
- **P-1:** `python3 -m pytest -q tests/test_queue_wait_1.py` → `8 passed in 0.17s`.
- **P-2:** `python3 -m pytest -q tests/test_cap_stall_alert_1.py tests/test_queue_overlap_1.py tests/test_stem_tier_order_1.py` → `33 passed in 1.07s` (all three files unedited).
- **P-3:** `python3 -m py_compile queue_daemon.py prefire.py` → exit 0.
- **P-4:** `git diff --stat main` → `prefire.py | 80`, `queue_daemon.py | 38`, `tests/test_queue_wait_1.py | 144`: 3 files, 261 insertions, 1 deletion. Only ALLOWED FILES are touched.

## G-2 fixes
None. Every P-line passed on the patch as applied.

## Notes
- No existing test was edited. No typecheck applies here (Python repo; P-3's py_compile is the compile step). No full suite or baseline was run; the gate runs those.
- The live daemon was not touched: no start, stop, pause, resume or enqueue, and no write to the live `state/queue-enqueued.json`.
