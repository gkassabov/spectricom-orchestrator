## STATUS: DONE

# ORCH-FINISHER-AUTOLEGS-STUBS-BUNDLE-1 — handback (Kanban 1858, 1859, 1860)

**Commit:** `324cbcc` on branch `orch-orch-00000far1-orch-finisher-autolegs-stubs-bundle-1` (parent `db59498`). It contains the saved patch applied verbatim: 4 files modified, 2 new.

## Predecessor
- `git merge-base --is-ancestor db59498 HEAD` → rc=0 (HEAD was `db59498`)

## A0 · as built (at HEAD before any edit)
1. `git ls-files tests/test_autofill_drywhen_stubs_1.py tests/test_ask_owner_ready_quote_1.py` → no output
2. `git grep -n -F 'sh = scan_hits(prefire.check(judged, enqueue=True))' -- scripts/brief_autofill.py` → `scripts/brief_autofill.py:169:            sh = scan_hits(prefire.check(judged, enqueue=True))` (one line)
3. `git grep -n -F 'def dry_required_when_due(filepath: Path)' -- prefire.py` → `prefire.py:3860:def dry_required_when_due(filepath: Path) -> tuple[list[dict], list[str], list[str]]:` (one line)
4. `git grep -n -F '<the stub word>' -- prefire.py ask_lint.py scripts/brief_autofill.py scripts/finish_route.py` → no output
5. `git grep -n -F 'def missing_rec(item: str)' -- ask_lint.py` → `ask_lint.py:142:def missing_rec(item: str) -> Optional[str]:` (one line)

All five match the brief's expected counts (0 1 1 0 1).

## G-1
- Patch sha256: `d2de279832020a57ae7f0781af863086d0c5f5dcd08994e163c37d6ec2cd0e2b`. This matches the brief.
- `git apply --include='tests/*' <patch>` → rc=0
- **RED** (the two new test files on main's code): `3 failed, 19 errors in 0.66s`. The brief expects 3 failed, 19 errors.
- `git apply -R --include='tests/*' <patch>` → rc=0
- `git apply <patch>` → rc=0 (modified: `ask_lint.py`, `prefire.py`, `scripts/brief_autofill.py`, `scripts/finish_route.py`; new: `tests/test_ask_owner_ready_quote_1.py`, `tests/test_autofill_drywhen_stubs_1.py`)
- `git apply -R --check <patch>` → rc=0

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_autofill_drywhen_stubs_1.py tests/test_ask_owner_ready_quote_1.py` → `22 passed in 0.65s`, 0 failed
- **P-2:** none. The patch changes no test file outside P-1.
- **GATE RUNS:** the executor did not run the pinset files; the route gate runs them.
- **P-3:** `python3 -m py_compile prefire.py ask_lint.py scripts/brief_autofill.py scripts/finish_route.py` → rc=0
- **P-4:** `git diff --stat main` → only the ALLOWED files:
  ```
  ask_lint.py                            |  53 ++++-
  prefire.py                             |  26 +++
  scripts/brief_autofill.py              | 254 +++++++++++++++++++++++-
  scripts/finish_route.py                |   7 +-
  tests/test_ask_owner_ready_quote_1.py  | 112 +++++++++++
  tests/test_autofill_drywhen_stubs_1.py | 344 +++++++++++++++++++++++++++++++++
  6 files changed, 791 insertions(+), 5 deletions(-)
  ```

## G-2 fixes
- None. Every P-line passed on the patch as saved.

## Notes
- Reading `~/_eos`: the only path read there was the saved patch named in G-LINES. It was used only for `sha256sum` and `git apply`. Nothing else under `~/_eos` was read, and the gate, daemon and pilot were not run.
- No existing test was edited. No full suite or baseline was run.
