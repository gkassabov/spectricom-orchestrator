## STATUS: DONE

# ORCH-BUG-CENSUS-STATUS-BUNDLE-1 handback (Kanban 1723, 1724)

**Commit:** `ceda034` — ORCH-BUG-CENSUS-STATUS-BUNDLE-1 (the saved patch, applied verbatim: 1 modified, 1 new).

## Predecessor
- `git merge-base --is-ancestor 41ed480 HEAD` → rc=0.

## A0 · as built (at HEAD before any edit)
1. `git ls-files tests/test_bug_census_status_1.py` → no output.
2. `git grep -n -F 'def _occurrences(line: str) -> list:' -- scripts/bug_census.py` → `scripts/bug_census.py:85:def _occurrences(line: str) -> list:`
3. `git grep -n -F '_SEP_ONLY = re.compile(' -- scripts/bug_census.py` → `scripts/bug_census.py:69:_SEP_ONLY = re.compile(r"^[\s*·+,;&]*(?:NEW|and|existing candidate)?[\s*·+,;&]*$")`
4. `git grep -n -F 'def split_cells(row: str) -> list:' -- scripts/kanban_row.py` → `scripts/kanban_row.py:44:def split_cells(row: str) -> list:`

## G-1
- `sha256sum ~/_eos/s7core84/patches/orch-bug-census-status-1.patch` → `74b9fc96dfc75b3d76aab68367692041fff648ca2ba3dd47d5b48afe539d6eef` (matches).
- RED: `git apply --include='tests/*' <patch>` → `python3 -m pytest -q tests/test_bug_census_status_1.py` → **10 failed in 0.31s**.
- `git apply -R --include='tests/*' <patch>` → OK; `git apply <patch>` → OK (`M scripts/bug_census.py`, new `tests/test_bug_census_status_1.py`); `git apply -R --check <patch>` → exit 0.

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_bug_census_status_1.py tests/test_bug_census_1.py` → `18 passed in 0.84s`.
- **P-2:** `python3 -m pytest -q tests/test_kanban_census_1.py tests/test_kanban_census_cache_1.py tests/test_kanban_census_closable_1.py tests/test_kanban_census_hold_words_1.py tests/test_ask_lint_1.py tests/test_bug_auto_close_1.py tests/test_canon_assert.py tests/test_flake_census_1.py` → `91 passed in 27.08s` (all unedited).
- **P-3:** `python3 -m py_compile scripts/bug_census.py` → rc=0.
- **P-4:** `git diff --stat main` (after commit `ceda034`) → `scripts/bug_census.py | 224 +++…--`, `tests/test_bug_census_status_1.py | 203 +++…` — 2 files, 387 insertions(+), 40 deletions(-); only the ALLOWED files.

## G-2 fixes
- None (every P-line green on the verbatim patch).

## Notes
- No existing test edited; no registry, Kanban, cache file or daemon touched; `queue_daemon.py` not run; `state/bug-census-cache.json` not written.
- No other dead code noticed in the touched area.
