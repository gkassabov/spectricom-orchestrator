# ORCH-DRAFT-CHECK-BUNDLE-1 — handback

## STATUS: DONE

Commit: `1241639` — the saved patch applied verbatim (3 files: `prefire.py`, `scripts/brief_autofill.py`, new `tests/test_draft_check_1.py`). Kanban 1683, 1684, 1685.

## Predecessor
`git merge-base --is-ancestor d200a5c HEAD` → exit 0 (HEAD `860865d`).

## A0 (at HEAD, before any edit)
1. `git grep -n -E "DRAFT-CHECK|draft_split|dry_family_problems" -- '*.py'` → no output.
2. `git grep -n -F 'def check(filepath: Path, enqueue: bool = False) -> list[str]:' -- prefire.py` → `prefire.py:3872:def check(filepath: Path, enqueue: bool = False) -> list[str]:`
3. `git grep -n -F '    failures = prefire.check(brief, enqueue=True)' -- scripts/brief_autofill.py` → `scripts/brief_autofill.py:114:    failures = prefire.check(brief, enqueue=True)`

## G-1
- `sha256sum ~/_eos/s7core83/patches/orch-draft-check-1.patch` → `a1b2f226b80aa3ad28a25c28e079f97002e3abf18e2ed44d179769e9a3a8a422` (matches).
- RED: `git apply --include='tests/*'` then `python3 -m pytest -q tests/test_draft_check_1.py` → `6 failed in 0.34s`.
- `git apply -R --include='tests/*'`, `git apply` (3 files), `git apply -R --check` → exit 0.

## Predicates
- **P-1:** `python3 -m pytest -q tests/test_draft_check_1.py` → `6 passed in 0.47s`.
- **P-2:** `python3 -m pytest -q tests/test_brief_autofill_1.py tests/test_prefire_dryrun_gate.py` → `63 passed in 1.18s` (both files unedited).
- **P-3:** `python3 -m py_compile prefire.py scripts/brief_autofill.py` → exit 0.
- **P-4:** `git diff --stat main` → `prefire.py | 73`, `scripts/brief_autofill.py | 7`, `tests/test_draft_check_1.py | 97` — 3 files, 171 insertions, 6 deletions; only ALLOWED FILES.

## G-2 fixes
None — every P-line was green on the verbatim patch.

## Notes
- No existing test edited. No typecheck applies (Python repo; P-3's py_compile is the compile step). No full suite was run; that's left to the gate.
