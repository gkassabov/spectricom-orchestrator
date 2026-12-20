## STATUS: DONE

# ORCH-LANE-EFFICIENCY-BUNDLE-1 — handback (Kanban 2102, 2103, 2104, 2105)

Commit: `cbe5c3a` on branch `orch-orch-00000oe1-orch-lane-efficiency-bundle-1` (parent `3d0405b`).

## Predecessor
- `git merge-base --is-ancestor 3d0405b HEAD` → rc=0 (HEAD = `3d0405ba155a4edee51a3a13c420e74ea53f75b0` before the edit).

## A0 · as built (pasted at HEAD before any edit)
1. `git ls-files scripts/lane_bootstrap.py scripts/lane_card.md scripts/lane_templates config/bug_areas.yaml config/bug_probes.yaml tests/test_bug_census_bundle_1.py tests/test_bug_census_probe_queue_1.py tests/test_lane_bootstrap_1.py tests/test_lane_card_1.py` → no output.
2. `git grep -n -F 'def bundle(' -- scripts/bug_census.py` → no output.
3. `git grep -n -F 'GROUPS = ("buildable", "named", "board", "verify", "waiting")' -- scripts/bug_census.py` → `scripts/bug_census.py:160:GROUPS = ("buildable", "named", "board", "verify", "waiting")` (one line).
4. `git grep -n -F 'def census(registries: list, config: Optional[Path] = None, board: Optional[dict] = None) -> dict:' -- scripts/bug_census.py` → `scripts/bug_census.py:422:def census(registries: list, config: Optional[Path] = None, board: Optional[dict] = None) -> dict:` (one line).

## G-1
- sha256: `b1064f4c792db470d24fc4f75895023a1906387b292e63f2f582734add51ad4b` — matches the brief.
- `git apply --include='tests/*' <patch>` → rc=0.
- RED (the four new test files on main's code): `2 errors in 0.25s` (collection: `ModuleNotFoundError: No module named 'lane_bootstrap'` in `tests/test_lane_bootstrap_1.py`, `tests/test_lane_card_1.py`).
- `git apply -R --include='tests/*' <patch>` → rc=0; `git apply <patch>` → rc=0 (1 edited, 17 new); `git apply -R --check <patch>` → rc=0.

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_bug_census_bundle_1.py tests/test_bug_census_probe_queue_1.py tests/test_lane_bootstrap_1.py tests/test_lane_card_1.py` → `29 passed in 1.03s`.
- **P-2:** none (the patch changes no test file outside P-1).
- **P-3:** `python3 -m py_compile scripts/bug_census.py scripts/lane_bootstrap.py` → rc=0; `bash -n` on each of the 9 `scripts/lane_templates/*.tmpl` (finish, launch, leg-node, leg-python, legrun, log, patch, rebase, setup) → rc=0 each. `scripts/lane_card.md` is 2513 bytes.
- **P-4:** `git diff --cached --stat main` (staged before the commit) → 18 files, 1300 insertions(+), 10 deletions(-): only `scripts/bug_census.py` (edited) and the 17 new ALLOWED files (`config/bug_areas.yaml`, `config/bug_probes.yaml`, `scripts/lane_bootstrap.py`, `scripts/lane_card.md`, the 9 `scripts/lane_templates/*.sh.tmpl`, the 4 new test files).
- **GATE RUNS:** the pinset is left to the route gate; the executor did not run it.

## G-2 fixes
- None. The patch was applied verbatim.

## Notes
- No existing test edited. The executor ran no gate, daemon, vitest, pilot or suite. The only `~/_eos` file read was the brief's named patch, which G-1 requires (hashed and applied).
