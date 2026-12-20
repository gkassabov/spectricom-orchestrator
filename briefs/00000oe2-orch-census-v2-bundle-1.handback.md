## STATUS: DONE

# ORCH-CENSUS-V2-BUNDLE-1 handback (Kanban 2109, 2110, 2111, 2112)

Commit: `304a995` — the saved patch applied verbatim (4 edited, 4 new). No G-2 fix was needed.

## Predecessor
`git merge-base --is-ancestor eab65cd4 HEAD` → rc=0 (HEAD `eab65cd49657412a9f024e3b449de4af49e962fe` before the edit).

## A0 · as built (pasted at HEAD before any edit)
1. `git ls-files tests/test_bug_census_stale_1.py tests/test_bug_census_skip_1.py tests/test_bug_census_next_source_1.py tests/test_lane_card_paths_1.py` → no output.
2. `git grep -n -F 'def triage(' -- scripts/bug_census.py` → no output.
3. `git grep -n -F 'def card_missing(' -- scripts/lane_bootstrap.py` → no output.
4. `git grep -n -F '(heavy_leg.py under heavy.lock' -- scripts/lane_card.md` → one line:
   `scripts/lane_card.md:17:5. **Legs only through `leg.sh`** (heavy_leg.py under heavy.lock, STOP marker, nightly window). Lean E1: py_compile or`

## G-1
- sha256: `c04486bf66777a82fb0e1209d4794c5b64db414cd9a0d27728a71e1f6ff17980  ~/_eos/s7core91/patches/census-v2.patch` (matches).
- RED (`git apply --include='tests/*'`, the four new test files on main's code): **17 failed in 0.44s**.
- `git apply -R --include='tests/*'` → OK; `git apply <patch>` → OK (4 edited, 4 new); `git apply -R --check <patch>` → exit 0.

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_bug_census_stale_1.py tests/test_bug_census_skip_1.py tests/test_bug_census_next_source_1.py tests/test_lane_card_paths_1.py` → **17 passed in 0.23s**, 0 failed.
- **P-2:** none (the patch changes no test file outside P-1).
- **P-3:** `python3 -m py_compile scripts/bug_census.py scripts/lane_bootstrap.py` → rc=0.
- **P-4:** `git diff --stat main` → only ALLOWED files:
  `config/bug_areas.yaml` (+4), `scripts/bug_census.py` (+235/−1), `scripts/lane_bootstrap.py` (+25/−1), `scripts/lane_card.md` (+6/−6), `tests/test_bug_census_next_source_1.py` (+77), `tests/test_bug_census_skip_1.py` (+112), `tests/test_bug_census_stale_1.py` (+102), `tests/test_lane_card_paths_1.py` (+56) — 8 files, 609 insertions, 8 deletions.

## Notes
- GATE RUNS (pinset, DRY RUN): not run by the executor, per the brief and test-scope rules; the route gate runs them.
- `scripts/lane_card.md` is 2605 B after the patch (≤ 3500 B lock).
- No existing test edited; no file outside ALLOWED FILES touched.

## G-2 fixes
None.
