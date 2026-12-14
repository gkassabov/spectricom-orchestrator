# ORCH-BUG-CENSUS-BUNDLE-1 — handback (Kanban 1717, 1718)

## STATUS: DONE

Commit: `1b6819b` on `orch-orch-00000bc1-orch-bug-census-bundle-1` — `scripts/bug_census.py` (new, 293 lines) + `tests/test_bug_census_1.py` (new, 200 lines), applied verbatim from the saved patch.

## Predecessor
- `git merge-base --is-ancestor 2fcd0aa HEAD` → rc=0 ✔

## A0 · as built (at HEAD, before any edit)
1. `git ls-files scripts/bug_census.py tests/test_bug_census_1.py` → no output ✔
2. `git grep -n -F 'def cache_key(board: str, heads: dict, queue: str, args: list) -> str:' -- scripts/kanban_census.py` → `scripts/kanban_census.py:274:def cache_key(board: str, heads: dict, queue: str, args: list) -> str:` ✔
3. `git grep -n -F 'def repo_heads(config: Path) -> dict:' -- scripts/kanban_census.py` → `scripts/kanban_census.py:246:def repo_heads(config: Path) -> dict:` ✔
4. `git grep -n -F 'KANBAN_DIR_DEFAULT = Path(' -- scripts/kanban_write.py` → `scripts/kanban_write.py:57:KANBAN_DIR_DEFAULT = Path("/mnt/c/Users/gkass/OneDrive/Documents/Spectricom")` ✔

## G-1
- `sha256sum ~/_eos/s7core84/patches/orch-bug-census-1.patch` → `c7e6dd6a5e547719d760feb76a14b01bc88ecd0f74a7c447b47532307a9e087f` (matches) ✔
- RED: `git apply --include='tests/*' <patch>` → `python3 -m pytest -q tests/test_bug_census_1.py` → `ModuleNotFoundError: No module named 'bug_census'` — **1 error in 0.16s** (matches the brief's RED).
- `git apply -R --include='tests/*' <patch>` → ok; `git apply <patch>` → 2 new files; `git apply -R --check <patch>` → exit 0 ✔

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_bug_census_1.py` → `8 passed in 0.44s` ✔
- **P-2:** `python3 -m pytest -q tests/test_kanban_census_1.py tests/test_kanban_census_cache_1.py tests/test_kanban_census_closable_1.py tests/test_kanban_census_hold_words_1.py tests/test_ask_lint_1.py tests/test_bug_auto_close_1.py` → `38 passed in 2.97s` (unedited) ✔
- **P-3:** `python3 -m py_compile scripts/bug_census.py` → rc=0 ✔
- **P-4:** `git diff --stat main` → `scripts/bug_census.py | 293 +`, `tests/test_bug_census_1.py | 200 +`; 2 files changed, 493 insertions(+) — only the ALLOWED files ✔ (this handback is added in a follow-up commit).

## G-2 fixes
None — no F- lines; every P-line was green on the verbatim patch.

## Safety
- No existing test edited; no registry, `kanban_census.py`, `bug_registry_write.py`, queue or daemon touched; `queue_daemon.py` not run; `.env` not read.
- `state/bug-census-cache.json` does not exist in this checkout after the run (the script was not run against the live checkout; the tests use tmp_path only).
