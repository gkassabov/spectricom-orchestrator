# DREAM-1213-2 (Kanban 1581, 1582) — handback

## STATUS: DONE

Commit: `8327cfd` (branch `orch-orch-0000dr2-orch-dream-1213-bundle-2`, not pushed).

## Predecessor
`git merge-base --is-ancestor 12b8015 HEAD` → exit 0 (HEAD was `a9550c0`).

## A0 · as built (at HEAD `a9550c0`, before any edit)
1. `git grep -n -E 'T2_PROMPT_STAMP|judge_stamp|STAMP_RULE' -- scripts/t2_prompt_check.py` → no output (exit 1). ✔
2. `git grep -n -F 'code, lines = check(text, source, store, driver)' -- scripts/t2_prompt_check.py` → `scripts/t2_prompt_check.py:573:    code, lines = check(text, source, store, driver)` (one line). ✔
3. `scripts/brief_autofill.py`, `tests/test_brief_autofill_1.py`, `tests/test_t2_prompt_build_stamp_1.py` → `No such file or directory` for each. ✔

## G-1
- `sha256sum ~/_eos/s7core82/patches/orch-dream-1213-bundle-2.patch` → `2792a4440462ea04bdf3484c1f3a2a8c3ce7a9e7d3fecd7ff5c6fd810759880a` (matches).
- RED: applied the two test files alone, ran them on their own → `1 error in 0.24s` (`ModuleNotFoundError: No module named 'brief_autofill'`).
- GREEN: applied the rest of the patch (excluding the two test files) → applied cleanly.

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_brief_autofill_1.py tests/test_t2_prompt_build_stamp_1.py` → `11 passed in 1.08s`. ✔
- **P-2:** `python3 -m pytest -q tests/test_t2_prompt_build_check_1.py tests/test_t2_prompt_choices_1.py` → `35 passed in 7.13s`. Neither file was edited. ✔
- **P-3:** `python3 -m py_compile scripts/t2_prompt_check.py scripts/brief_autofill.py` → exit 0. ✔
- **P-4:** `git diff --stat main` (after commit) → only the ALLOWED files: ✔
  ```
  scripts/brief_autofill.py             | 123 ++++++++++
  scripts/t2_prompt_check.py            |  70 +++++++++++++++++--
  tests/test_brief_autofill_1.py        | 100 ++++++++++
  tests/test_t2_prompt_build_stamp_1.py | 103 ++++++++++
  4 files changed, 390 insertions(+), 6 deletions(-)
  ```

## G-2 fixes
None. Every P-line passed on the first run.

## Notes
- The patch was applied verbatim. No other file was touched, and no other test or suite was run (targeted scope; the gate runs the full suite).
- Typecheck: this is a Python repo with no tsc, so P-3's `py_compile` stands in for it.
