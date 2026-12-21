## STATUS: DONE

# ORCH-LANE-GUARDS-BUNDLE-1 — handback (Kanban 2182, 2183, 2184)

Commit: `f05e9d1` on branch `orch-orch-00000oe4-orch-lane-guards-bundle-1` (parent `7ae5c14b`).
Files: `orchestrator.py`, `config/repos.yaml`, `scripts/opx5.py`, `scripts/dc_slip_census.py`, `scripts/heavy_leg.py` (edited); `tests/test_gate_readcount_pins_1.py`, `tests/test_lane_dc_dollar_guard_1.py`, `tests/test_lane_wide_find_guard_1.py` (new). No existing test edited.

## Predecessor
`git merge-base --is-ancestor 7ae5c14b HEAD` → rc=0 (HEAD was `7ae5c14b07b315b9dd25d07c1cdfc90a21457429`).

## A0 (at HEAD, before any edit)
1. `git ls-files tests/test_gate_readcount_pins_1.py tests/test_lane_dc_dollar_guard_1.py tests/test_lane_wide_find_guard_1.py` → no output.
2. `git grep -n -F 'def _read_count_links(' -- orchestrator.py` → no output.
3. `git grep -n -F 'def dc_part(' -- scripts/opx5.py` → no output.
4. `git grep -n -F 'def _find_paths(' -- scripts/heavy_leg.py` → no output.
5. `git grep -n -F 'unit_related_hops: 2' -- config/repos.yaml` → `config/repos.yaml:401:    unit_related_hops: 2` (one line).

## G-1
- sha256: `8cb3d0e46de017b06d2a3ce4ce9e421c60aacc34dadc0412969ca4f39b8f38bd` (matches).
- RED (`git apply --include='tests/*'`, the three new test files on main's code): `25 failed, 11 passed in 1.34s`.
- `git apply -R --include='tests/*'` → rc=0; `git apply <patch>` → rc=0 (5 edited, 3 new); `git apply -R --check <patch>` → rc=0.

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_gate_readcount_pins_1.py tests/test_lane_dc_dollar_guard_1.py tests/test_lane_wide_find_guard_1.py` → `36 passed in 1.11s`.
- **P-2:** none (the patch changes no test file outside P-1).
- **P-3:** `python3 -m py_compile orchestrator.py scripts/opx5.py scripts/dc_slip_census.py scripts/heavy_leg.py` → rc=0; `python3 -c "import yaml; yaml.safe_load(open('config/repos.yaml'))"` → rc=0.
- **P-4:** `git diff --stat main` (before commit) → `config/repos.yaml | 10`, `orchestrator.py | 89`, `scripts/dc_slip_census.py | 75`, `scripts/heavy_leg.py | 46`, `scripts/opx5.py | 42` (5 files, 244 insertions, 18 deletions), plus the three new untracked test files; only ALLOWED files.

## Test scope
Only the three new test files were run, by path. The executor ran no suite, pinset or gate; the route gate runs those.

## G-2 fixes
None. The patch was applied verbatim.
