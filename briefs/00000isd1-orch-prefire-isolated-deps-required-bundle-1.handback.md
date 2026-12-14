# ORCH-PREFIRE-ISOLATED-DEPS-REQUIRED-BUNDLE-1 — handback

## STATUS: DONE

Commit: `e71f54b` (prefire.py + new tests/test_prefire_isolated_deps_required_1.py), on top of `0ca2deb`.

## Predecessor
`git merge-base --is-ancestor 41ed480 HEAD` → rc=0 ✔

## A0 (at HEAD, before any edit)
1. `git ls-files tests/test_prefire_isolated_deps_required_1.py` → no output ✔
2. `git grep -n -F 'failures += dependency_changes(filepath)[1]' -- prefire.py` → `prefire.py:4556:    failures += dependency_changes(filepath)[1]                         # DEPCHANGE [ORCH-NPM-FROZEN-1]` (one line) ✔
3. `git grep -n -F 'def parse_isolated_deps(filepath: Path) -> bool:' -- orchestrator.py` → `orchestrator.py:3914:def parse_isolated_deps(filepath: Path) -> bool:` (one line) ✔
4. `git grep -n "ISODEPS" -- prefire.py` → no output ✔

## G-1
- sha256 `~/_eos/s7core84/patches/orch-prefire-isolated-deps-required-1.patch` → `1ffd359edfee47dcc73ae5259dcb31ae24794f3b3e88ecbcbc65e3cf54026370` (matches) ✔
- RED (`git apply --include='tests/*'`, prefire.py at HEAD): `23 failed in 1.38s`
- `git apply -R --include='tests/*'` → ok; `git apply <patch>` → ok; `git apply -R --check <patch>` → exit 0 ✔

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_prefire_isolated_deps_required_1.py` → `23 passed in 0.40s` ✔
- **P-2:** `python3 -m pytest -q tests/test_opex_prefire.py tests/test_dependency_change.py tests/test_isolated_deps.py tests/test_prefire.py tests/test_npm_frozen_hook.py tests/test_prefire_npm_notes.py` → `459 passed in 49.35s` (unedited) ✔
- **P-3:** `python3 -m py_compile prefire.py` → rc=0 ✔
- **P-4:** `git diff --stat main` → `prefire.py | 53 +`, `tests/test_prefire_isolated_deps_required_1.py | 95 +` — 2 files changed, 148 insertions; only the ALLOWED files ✔

## G-2 fixes
None. Patch applied verbatim.

## Notes
- No existing test edited; `orchestrator.py` and `queue_daemon.py` not touched or run.
- BUG-S7CORE22-Y02 closure is Gemma's (AFTER MERGE).
