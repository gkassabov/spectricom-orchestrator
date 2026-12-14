# ORCH-PIN-SPECIFIER-RESOLVE-BUNDLE-1 — handback

## STATUS: DONE

Commit: `50c8a0d` (prefire.py + tests/test_pin_specifier_resolve_1.py, the saved patch applied verbatim). Kanban rows 1652, 1653, 1654.

## Predecessor
- `git merge-base --is-ancestor 1bfd1fd HEAD` → exit 0.

## A0 · as built (at HEAD before any edit)
1. `git grep -n -E 'pin_specifier_targets|pin_specifier_reaches|PREFIRE_PIN_RESOLVE|_PIN_ALL' -- prefire.py` → no output.
2. `git grep -n -F 'problems = problems[:PIN_SHOWN] + ["PIN ❌ %s — (+%d more test file(s) the same way)"' -- prefire.py` → one line:
   `prefire.py:3178:        problems = problems[:PIN_SHOWN] + ["PIN ❌ %s — (+%d more test file(s) the same way)"`
3. `git grep -n -F 'problems = problems[:PIN_SHOWN] + ["SITSTR ❌ %s — (+%d more file(s) the same way)"' -- prefire.py` → one line:
   `prefire.py:3523:        problems = problems[:PIN_SHOWN] + ["SITSTR ❌ %s — (+%d more file(s) the same way)"`

## G-1
- `sha256sum ~/_eos/s7core83/patches/orch-pin-specifier-resolve-1.patch` → `b3bd126896f606bb9b712dfadef8c6cdddb910e9675227aeebaa1da187668d12` (matches).
- RED (`git apply --include='tests/test_pin_specifier_resolve_1.py'`, the new file run alone on base prefire.py): `1 failed, 6 errors in 1.59s` (brief: `1 failed, 6 errors in 2.57s` — same counts, only the timing differs).
- `git apply -R --include=…` then `git apply <patch>` (2 files) then `git apply -R --check <patch>` → exit 0.

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_pin_specifier_resolve_1.py` → `7 passed in 2.72s` (brief: `7 passed in 2.17s` — same count, only the timing differs).
- **P-2:** `python3 -m pytest -q tests/test_prefire_pin_grep_1.py tests/test_prefire_symbol_pin_grep_1.py tests/test_prefire_sit_string_grep_1.py` → `27 passed in 5.80s` (unedited).
- **P-3:** `python3 -m py_compile prefire.py` → exit 0.
- **P-4:** `git diff --stat main` → only the ALLOWED files:
  ```
   prefire.py                            | 103 ++++++++++++++++++--
   tests/test_pin_specifier_resolve_1.py | 175 ++++++++++++++++++++++++++++++++++
   2 files changed, 270 insertions(+), 8 deletions(-)
  ```

## G-2 fixes
- none (every P-line green on the verbatim patch).

## RULE #8
- No existing test file edited; no existing assertion changed.

## Test scope
- Ran only the new test file (RED and GREEN) and the three P-2 files the brief names. No full suite was run; the route gate runs that.
