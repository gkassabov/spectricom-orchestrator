# ORCH-T2-PROMPT-LOGIN-EMAIL-BUNDLE-1 — handback

## STATUS: DONE

Commit: `c7c63e5` (the patch applied verbatim: `scripts/t2_prompt_check.py` + new `tests/test_t2_prompt_login_email_1.py`).

## Predecessor
- `git merge-base --is-ancestor a45bdf2 HEAD` → rc=0.

## A0 (at HEAD before any edit)
1. `git ls-files tests/test_t2_prompt_login_email_1.py` → no output ✔
2. `git grep -n -F 'def judge_store(e: dict, store) -> tuple[bool, str]:' -- scripts/t2_prompt_check.py` → `scripts/t2_prompt_check.py:276:def judge_store(e: dict, store) -> tuple[bool, str]:` (one line) ✔
3. `git grep -n -F '    code, lines = check(text, source, store, driver, stamp)' -- scripts/t2_prompt_check.py` → `scripts/t2_prompt_check.py:631:    code, lines = check(text, source, store, driver, stamp)` (one line) ✔
4. `git grep -n "T2-PROMPT-LOGIN-EMAIL-1" -- scripts/t2_prompt_check.py` → no output ✔

## G-1
- `sha256sum ~/_eos/s7core84/patches/orch-t2-prompt-login-email-1.patch` → `adf7e9071eb908af97991a6e671904d517f60f061b0f09f5ad2ab1da47053e69` (matches).
- RED: `git apply --include='tests/*' <patch>` rc=0 → `python3 -m pytest -q tests/test_t2_prompt_login_email_1.py` → `15 errors in 0.34s`.
- `git apply -R --include='tests/*' <patch>` rc=0 → `git apply <patch>` rc=0 → `git apply -R --check <patch>` rc=0.
- `git diff --cached --binary main | sha256sum` (before commit) → `adf7e9071eb908af97991a6e671904d517f60f061b0f09f5ad2ab1da47053e69`, the same as the patch.

## G-2
- None. No fixes were needed and no `F-` lines.

## Predicates
- **P-1:** `python3 -m pytest -q tests/test_t2_prompt_login_email_1.py` → `15 passed in 2.32s`. **Flag:** P-1 and CRITICAL CONTEXT say 14 tests, but the brief's own RED/GREEN and DRY RUN sections say 15, and the saved patch has 15. The patch was applied verbatim and all 15 pass. The "14" looks like a typo in the brief. Nothing was re-derived.
- **P-2:** `python3 -m pytest -q tests/test_t2_prompt_build_check_1.py tests/test_t2_prompt_build_stamp_1.py tests/test_t2_prompt_choices_1.py` → `42 passed in 4.40s` (unedited).
- **P-3:** `python3 -m py_compile scripts/t2_prompt_check.py` → rc=0.
- **P-4:** `git diff --stat main` → `scripts/t2_prompt_check.py | 78 ++++++++++++++--`, `tests/test_t2_prompt_login_email_1.py | 162 +++++…`, `2 files changed, 234 insertions(+), 6 deletions(-)`. Only ALLOWED FILES changed (plus this handback in its own commit).

## Notes
- No typecheck was run. This is a Python repo with no `tsconfig.json`; `py_compile` (P-3) is the compile check.
- The fire prompt says to run only new or changed test files. P-2 ran three existing, unedited test files because the brief names them as a predicate. No suite, pinset or baseline was run; the gate runs those.
- Nothing wrote to the dev store, `queue_daemon.py` was not run, `.env` was not read, and no existing test was edited.
