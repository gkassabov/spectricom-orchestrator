# ORCH-KANBAN-CENSUS-CACHE-BUNDLE-1 — handback

## STATUS: DONE

Commit: `7ead48b` (scripts/kanban_census.py + new tests/test_kanban_census_cache_1.py, patch applied verbatim).

## Predecessor
- `git merge-base --is-ancestor 44ce3df HEAD` → rc=0

## A0 (at HEAD, before any edit)
1. `git ls-files tests/test_kanban_census_cache_1.py` → no output
2. `scripts/kanban_census.py:201:def main(argv: Optional[list] = None) -> int:`
3. `scripts/kanban_census.py:211:    ap.add_argument("--config", default=str(kanban_write.REPOS_CONFIG))`
4. `scripts/kanban_census.py:46:QUEUE_DIR_DEFAULT = ROOT / "queue"`

## G-1
- sha256: `299471f2baed33e56671b95c4af3bf8f1c85a1732890bbdba554150c71e51084` (matches)
- RED (tests only, script at main): `7 failed, 1 passed in 0.81s` (CC-6, the no-`--cache` path, passes at main by design)
- `git apply -R --include='tests/*'` → 0; `git apply` (2 files) → 0; `git apply -R --check` → 0

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_kanban_census_cache_1.py` → `8 passed in 0.64s`
- **P-2:** `python3 -m pytest -q tests/test_kanban_census_1.py tests/test_kanban_census_closable_1.py tests/test_kanban_census_hold_words_1.py tests/test_ask_lint_1.py tests/test_ask_lint_pool_blocked_1.py` → `39 passed in 1.44s` (unedited)
- **P-3:** `python3 -m py_compile scripts/kanban_census.py` → rc=0
- **P-4:** `git diff --stat main` → `scripts/kanban_census.py | 102`, `tests/test_kanban_census_cache_1.py | 143` — 2 files, the ALLOWED files only

## G-2 fixes
- none

## Notes
- No `state/census-cache.json` was created in this checkout. The tests use only tmp_path. `queue_daemon.py` was never run.
- No typecheck was run because this is a Python repo with no tsc config. P-3 py_compile is the compile check.
- Boot-card / template line telling lanes to pass `--cache` is Gemma's AFTER MERGE step and was not done here.
