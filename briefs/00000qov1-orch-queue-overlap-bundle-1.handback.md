# ORCH-QUEUE-OVERLAP-BUNDLE-1 — handback

## STATUS: DONE

Commit: `a7010c4` (prefire.py, scripts/queue_stack.py, tests/test_queue_overlap_1.py). Kanban 1661, 1662, 1663.

## Predecessor
- `git merge-base --is-ancestor b35a0aa HEAD` → exit 0.

## A0 · as built (at HEAD before any edit)
1. `git grep -n -E 'queue_overlap_judge|queue_stack_apply|PREFIRE_QUEUE_OVERLAP|--queue-overlap' -- prefire.py` → no output.
2. `git grep -n -F 'failures += regate_enqueue_problems(filepath)                   # REGATE [REGATE-AT-ENQUEUE-1] at enqueue only' -- prefire.py` →
   `prefire.py:3978:        failures += regate_enqueue_problems(filepath)                   # REGATE [REGATE-AT-ENQUEUE-1] at enqueue only`
3. `git grep -n -F '# [PREFIRE-NPM-HOOK-NOTE-1] (Kanban 886)' -- prefire.py` →
   `prefire.py:3983:# [PREFIRE-NPM-HOOK-NOTE-1] (Kanban 886) — the executor's npm hook (executor/hooks/npm_frozen.py, ORCH-NPM-FROZEN-1)`

## G-1
- `sha256sum ~/_eos/s7core83/patches/orch-queue-overlap-1.patch` → `b53c18b8036d090de5380c779246bcd0e158a465a94afd96cb741b087d1995a5` (matches).
- RED: `git apply --include='tests/test_queue_overlap_1.py' <patch>` then `python3 -m pytest -q tests/test_queue_overlap_1.py` → `11 failed in 1.84s`.
- `git apply -R --include='tests/test_queue_overlap_1.py' <patch>` → exit 0; `git apply <patch>` → exit 0 (3 files); `git apply -R --check <patch>` → exit 0.

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_queue_overlap_1.py` → `11 passed in 2.21s` (brief: 0.89s; timing only).
- **P-2:** `python3 -m pytest -q tests/test_prefire_pin_grep_1.py tests/test_pin_specifier_resolve_1.py tests/test_depends_on.py tests/test_selection_replay_lite_1.py` → `66 passed in 23.78s` (unedited).
- **P-3:** `python3 -m py_compile prefire.py scripts/queue_stack.py` → exit 0.
- **P-4:** `git diff --stat main` →
  ```
   prefire.py                    | 170 +++++++++++++++++++++++++++++++++++++++
   scripts/queue_stack.py        |  35 ++++++++
   tests/test_queue_overlap_1.py | 183 ++++++++++++++++++++++++++++++++++++++++++
   3 files changed, 388 insertions(+)
  ```
  Only the ALLOWED files (plus this handback).

## G-2 fixes
- None (patch applied verbatim; no F- lines).

## Notes
- No typecheck: the orchestrator is Python with no tsc project; py_compile (P-3) covers it.
- No full suite run (the gate runs it).
