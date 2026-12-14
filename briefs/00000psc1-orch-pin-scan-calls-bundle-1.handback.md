## STATUS: DONE

# ORCH-PIN-SCAN-CALLS-BUNDLE-1 handback (Kanban 1689, 1690, 1691)

Commit: `bfb31e5` — the saved patch applied verbatim (`prefire.py`, `config/repos.yaml`, new `tests/test_prefire_pin_scan_calls_1.py`).

## Predecessor
- `git merge-base --is-ancestor e0453b2 HEAD` → exit 0 (HEAD was `e0453b2`).

## A0 · as built (at HEAD before any edit)
1. `git grep -n -E "GUARD-TEST-1|guard_test_judge|call_count_judge" -- prefire.py` → no output.
2. `git grep -n -F '    if not any(k in entry for k in (SITSTR_KEY, SCANLIT_KEY, MOUNT_KEY)):' -- prefire.py` → `prefire.py:3851:    if not any(k in entry for k in (SITSTR_KEY, SCANLIT_KEY, MOUNT_KEY)):`
3. `git grep -n -F '                        ("MOUNT", lambda: mount_read_judge(filepath, changes, q, entry, dry))):' -- prefire.py` → `prefire.py:3873:                        ("MOUNT", lambda: mount_read_judge(filepath, changes, q, entry, dry))):`
4. `git grep -n -F '    scan_literal_roots: ["tests"]' -- config/repos.yaml` → `config/repos.yaml:460:    scan_literal_roots: ["tests"]`

## G-1
- sha256 `~/_eos/s7core83/patches/orch-pin-scan-calls-1.patch` → `3462fb316db83abcc8454a6d35f4b247acf8bf9ef1956e27f6e5dd12bb689d3a` (matches).
- RED: `git apply --include='tests/*' <patch>` → `python3 -m pytest -q tests/test_prefire_pin_scan_calls_1.py` → `9 failed in 0.54s`.
- `git apply -R --include='tests/*' <patch>`, `git apply <patch>` (3 files), `git apply -R --check <patch>` → exit 0.

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_prefire_pin_scan_calls_1.py` → `9 passed in 0.80s`.
- **P-2:** `python3 -m pytest -q tests/test_prefire_scan_literal_grep_1.py tests/test_prefire_mount_read_pin_1.py tests/test_prefire_sit_string_grep_1.py tests/test_prefire_symbol_pin_grep_1.py` → `31 passed in 1.80s` (unedited).
- **P-3:** `python3 -m py_compile prefire.py` → exit 0.
- **P-4:** `git diff --stat main` → `config/repos.yaml | 13`, `prefire.py | 335`, `tests/test_prefire_pin_scan_calls_1.py | 218` — 3 files, only the ALLOWED files.

## G-2 fixes
- none (no P-line was red).

## Test scope
Ran only the new test file and the four P-2 files by path; no full suite, no baseline (the gate runs those). No existing test edited.
