# ORCH-GATE-HEADROOM-1 (Kanban 1614, 1615) — handback

## STATUS: DONE

Commit: `1e9da4c` (`1e9da4c7bf5d3c95d1bf55237f96b515328ee4c0`) on `orch-orch-00000gh1-orch-gate-headroom-bundle-1`. Not pushed.

## Predecessor
`git merge-base --is-ancestor 3c72ed7 HEAD` → exit 0 (ancestor).

## A0 (at HEAD, before any edit)
1. `git grep -n -E 'HEAVY_LEG_SIDE_LANE|_batch_phase' -- scripts/heavy_leg.py` → no output ✔
2. `git grep -n -F 'b = st.get("current_batch") or {}' -- scripts/heavy_leg.py` → `scripts/heavy_leg.py:155:    b = st.get("current_batch") or {}` (one line) ✔
3. `git grep -n -E 'test_timeout_s' -- config/repos.yaml` → `config/repos.yaml:115:    test_timeout_s: 1800` (one line, clinical-mp's) ✔

## Patch
`sha256sum ~/_eos/s7core83/laneB/patches/orch-gate-headroom-1.patch` → `44a282884cd5a1a0d2437c4ac043fb6c04b8361098009b81598f95b15985dab8` ✔ (matches).
Applied verbatim with `git apply`: first the two new test files (`--include`), then the rest (`--exclude` on those two).

## RED (the two new test files alone)
`python3 -m pytest -q tests/test_orch_unit_gate_budget_1.py tests/test_heavy_leg_side_gate_1.py` → `2 failed, 6 errors in 0.77s` (same count as the brief's expected RED; the brief's dry run took 0.47s).

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_orch_unit_gate_budget_1.py tests/test_heavy_leg_side_gate_1.py` → `8 passed in 0.18s` ✔
- **P-2:** `python3 -m pytest -q tests/test_gate_phase_machine_clear_1.py tests/test_lane_heavy_leg_guard_1.py tests/test_parallel_orch_route_1.py tests/test_unit_baseline_gate.py` → `253 passed in 24.13s`. All passed; none of these files was edited ✔
- **P-3:** `python3 -m py_compile scripts/heavy_leg.py` → exit 0; `python3 -c "import yaml; yaml.safe_load(open('config/repos.yaml'))"` → exit 0 ✔
- **P-4:** `git diff --stat main` → only the ALLOWED files ✔
  ```
   config/repos.yaml                     |  5 +++
   scripts/heavy_leg.py                  | 28 +++++++++---
   tests/test_admission_parser.py        |  4 +-
   tests/test_capacity.py                |  2 +-
   tests/test_heavy_leg_side_gate_1.py   | 83 +++++++++++++++++++++++++++++++++++
   tests/test_orch_unit_gate_budget_1.py | 34 ++++++++++++++
   6 files changed, 149 insertions(+), 7 deletions(-)
  ```

## RULE #8 grants (GH1-G1 / GH1-G2)
Both granted files (the two whole files) run on the patched tree: `python3 -m pytest -q tests/test_capacity.py tests/test_admission_parser.py` → `101 passed in 5.66s`. No other existing test or assertion was edited.

## G-2 fixes
None. Every P-line passed with the patch as delivered.

## Notes
- The `heavy_leg.py` diff stat is +23 −5 in the patch (28 changed lines), which matches the ALLOWED FILES budget. `os` was already imported at `scripts/heavy_leg.py:80`.
- No full suite or baseline was run; the pre-merge gate runs those.
