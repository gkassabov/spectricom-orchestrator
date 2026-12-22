# ORCH-FIRE-BOARD-READ-BUNDLE-1 — handback

## STATUS: DONE

**Commit:** `ce540d0` (patch applied verbatim; 5 edited, 3 new). Kanban 2225, 2226, 2227, 2228.

## Predecessor
`git merge-base --is-ancestor 2b165066 HEAD` → rc=0

## A0 (at HEAD, before any edit)
1. `git ls-files tests/test_board_read_retry_1.py tests/test_kanban_quiet_wait_1.py tests/test_lane_stopped_mark_1.py` → no output
2. `git grep -n -F 'DEFAULT_EXECUTOR_MODEL = ' -- canon_assert.py` → `canon_assert.py:1421:DEFAULT_EXECUTOR_MODEL = "claude-opus-5-5"`
3. `git grep -n -F 'read_board' -- prefire.py` → no output
4. `git grep -n -F 'wait_quiet' -- scripts` → no output
5. `git grep -n -F 'stopped_mark' -- scripts` → no output

## G-1
- `sha256sum ~/_eos/s7core92/patches/00000oe6-orch-fire-board-read-bundle-1.patch` → `19aa97ce232723ec2795c19d9b3d19f4a05cdd79bdbf86b1e54601c5975052f3` (matches)
- RED (`git apply --include='tests/*'`, the four P-1 files on main's code): **36 failed, 15 passed in 4.20s** (brief: 36 failed, 15 passed)
- `git apply -R --include='tests/*'` → rc=0; `git apply <patch>` → rc=0; `git apply -R --check <patch>` → rc=0

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_board_read_retry_1.py tests/test_kanban_quiet_wait_1.py tests/test_lane_stopped_mark_1.py tests/test_executor_default.py` → **51 passed in 3.93s**
- **P-2:** none (no test file changed outside P-1)
- **P-3:** `python3 -m py_compile canon_assert.py prefire.py scripts/kanban_write.py scripts/lane_heartbeat.py` → rc=0
- **P-4:** `git diff --stat main` → only ALLOWED files (before this handback was added):
  - canon_assert.py, prefire.py, scripts/kanban_write.py, scripts/lane_heartbeat.py, tests/test_executor_default.py
  - tests/test_board_read_retry_1.py, tests/test_kanban_quiet_wait_1.py, tests/test_lane_stopped_mark_1.py
  - 8 files changed, 480 insertions(+), 18 deletions(-)

## RULE #8
GRANT OE6-G1 used: `tests/test_executor_default.py`, the `OPUS_55` line only (value and its comment). No other existing test edited.

## G-2 fixes
None. No F- lines.

## Not run by the executor
The pinset and the full unit suite (left to the route gate per the test-scope rule); no gate, daemon, finisher or write on the real board. The only `~/_eos` file read was the G-1 patch the brief names. (a) reaches the daemon only at its next restart (AFTER MERGE).
