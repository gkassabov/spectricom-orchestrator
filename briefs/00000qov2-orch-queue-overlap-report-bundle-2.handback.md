# ORCH-QUEUE-OVERLAP-REPORT-BUNDLE-2 — handback (Kanban 1668, 1669, 1670)

## STATUS: DONE

Commit: `bfa2fe4` on branch `orch-orch-00000qov2-orch-queue-overlap-report-bundle-2` (3 files: `prefire.py`, `tests/test_queue_overlap_1.py`, `tests/test_queue_overlap_2.py`).

## Predecessor
`git merge-base --is-ancestor 27dc1a7 HEAD` → exit 0.

## A0 (pasted at HEAD before any edit)
1. `git grep -n -E 'def (qovl_names|queue_overlap_rows|queue_overlap_lines|queue_overlap_summary|queue_overlap_main)' -- prefire.py` → no output.
2. `git grep -n -F 'ov = "; ".join(...) or "no overlap"' -- prefire.py` → one line:
   `prefire.py:4136:        ov = "; ".join("%s %s (%s)" % (when, n, ", ".join(s[:QOVL_SHOWN])) for n, s, when in overlaps) or "no overlap"`
3. `git grep -n -F 'assert lines[0] == "00aa-first.md [clinical-mp] — after 00mm-second.md (src/a.ts); stack: applies on main + 0 queued before it"' -- tests/test_queue_overlap_1.py` → one line:
   `tests/test_queue_overlap_1.py:172:    assert lines[0] == "00aa-first.md [clinical-mp] — after 00mm-second.md (src/a.ts); stack: applies on main + 0 queued before it"`

## G-1
- sha256: `7339b9c17d27343531a32f6c7fb0c4ca850088abe12823bd7c911700716d9929  ~/_eos/s7core83/patches/orch-queue-overlap-report-2.patch` (matches).
- Checked before applying: the patch's `tests/test_queue_overlap_1.py` hunk changes exactly the two QR-1 assertion strings named in GRANT QOV2-G1, nothing else.
- RED (`git apply --include='tests/*'`, then `python3 -m pytest -q tests/test_queue_overlap_2.py tests/test_queue_overlap_1.py`): `6 failed, 10 passed in 1.12s` (QW-1, QN-1, QN-2, QS-1, QS-2, QR-1).
  - Note: the brief's RED says `5 failed, 11 passed`. That count was taken with the **base** `test_queue_overlap_1.py`. G-1's test-only apply also brings in the granted QR-1 wording, so QR-1 is red on base `prefire.py` too. That is the extra failure, and it is the expected one.
- `git apply -R --include='tests/*'` → clean; `git apply <patch>` → 3 files; `git apply -R --check <patch>` → exit 0.

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_queue_overlap_2.py tests/test_queue_overlap_1.py` → `16 passed in 1.40s` ✔
- **P-2:** `python3 -m pytest -q tests/test_prefire_pin_grep_1.py tests/test_depends_on.py tests/test_selection_replay_lite_1.py` → `59 passed in 8.15s` (unedited) ✔
- **P-3:** `python3 -m py_compile prefire.py` → exit 0 ✔
- **P-4:** `git diff --stat main` (after commit) → `prefire.py | 75`, `tests/test_queue_overlap_1.py | 4`, `tests/test_queue_overlap_2.py | 70` (3 files, 134 insertions, 15 deletions). Only the allowed files ✔

## G-2 fixes
None. The patch was applied verbatim.

## Not run
- No suite or other test files: per the brief's targeted test scope and the lean-gate rule, the gate runs the full suite at merge.
- No live `--queue-overlap` replay from this worktree. The brief's DRY RUN already holds the author's replay.
