# ORCH-LANE-DEPS-BUNDLE-1 — handback

## STATUS: DONE

Commit: `b703884` (`b703884c91ba80df2b59f7019f3267a373157593`) on branch `orch-orch-00000ldp1-orch-lane-deps-bundle-1` — 3 new files: `scripts/lane_deps.py`, `tests/test_lane_deps_1.py`, `tests/test_finish_route_deps_1.py`; 1 modified: `scripts/finish_route.py`. No other existing file changed.

## Predecessor
- `git merge-base --is-ancestor 6fed4d3 HEAD` → rc=0

## A0 · as built (pasted at HEAD before any edit)
1. `git ls-files scripts/lane_deps.py tests/test_lane_deps_1.py tests/test_finish_route_deps_1.py` → no output (0)
2. `git grep -n -F 'def dependency_changes(filepath: Path) -> tuple[list[dict], list[str]]:' -- prefire.py` → `prefire.py:1813:def dependency_changes(filepath: Path) -> tuple[list[dict], list[str]]:` (1)
3. `git grep -n -F '    def step_legs(self) -> None:' -- scripts/finish_route.py` → `scripts/finish_route.py:392:    def step_legs(self) -> None:` (1)

A0 counts 0 1 1 (want 0 1 1).

## G-1
- `sha256sum` patch → `883b118bab24e24563fa2c6aff3cc3a7bc94778ffcd3b726cf36d19245fee6bf` (matches)
- RED: `git apply --include='tests/*' <patch>` rc=0 → `python3 -m pytest -q tests/test_lane_deps_1.py tests/test_finish_route_deps_1.py` → `1 error in 0.31s` (ModuleNotFoundError: No module named 'lane_deps')
- `git apply -R --include='tests/*' <patch>` rc=0; `git apply <patch>` rc=0 (3 new, 1 modified); `git apply -R --check <patch>` rc=0

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_lane_deps_1.py tests/test_finish_route_deps_1.py` → `31 passed in 1.33s`
- **P-2:** none (the patch changes no test file outside P-1)
- **P-3:** `python3 -m py_compile scripts/lane_deps.py scripts/finish_route.py` rc=0
- **P-4:** `git diff --stat main` →
  ```
   scripts/finish_route.py           |  65 ++++++-
   scripts/lane_deps.py              | 377 ++++++++++++++++++++++++++++++++++++++
   tests/test_finish_route_deps_1.py | 137 ++++++++++++++
   tests/test_lane_deps_1.py         | 369 +++++++++++++++++++++++++++++++++++++
   4 files changed, 946 insertions(+), 2 deletions(-)
  ```
  only the ALLOWED files.
- **GATE RUNS:** pinset files not run by the executor (the route gate runs them).

## G-2 fixes
None — every P-line green on the verbatim patch.

## Notes
- No real `npm`, `lane_deps.py build`, gate, daemon, pilot or clinical-mp checkout run or touched; the tests used a fake `npm` on PATH and tmp_path trees only. The only `~/_eos` file read was the patch named in G-LINES.
