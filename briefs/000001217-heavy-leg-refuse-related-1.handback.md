# HEAVY-LEG-REFUSE-RELATED-1 (Kanban 1217) — handback

## STATUS: DONE

**Commit:** `c3ee04f` — HEAVY-LEG-REFUSE-RELATED-1 (1217; U-1 D-S7CORE70-04, SD-6; RA-3 …; G-1217-1 E1 standing go)
Files: `scripts/heavy_leg.py` (+41 −1 incl. context), `tests/test_heavy_leg_u1_refuse_related_1.py` (new, 150), `tests/test_lane_heavy_leg_guard_1.py` (3 harness lines, RULE #8 G-1217-1). 3 files changed, 193 insertions(+), 4 deletions(-).

## Predecessor
- `git merge-base --is-ancestor 70afc2c HEAD` → exit 0 (HEAD was `70afc2c`).

## A0 (at HEAD `70afc2c`, before any edit) — each present once, matches the dry run
1. `scripts/heavy_leg.py:57:EXIT_USAGE, EXIT_REFUSED, EXIT_LOCK, EXIT_NIGHTLY = 2, 3, 4, 5`
2. `scripts/heavy_leg.py:501:    r.add_argument("--whole-suite", action="store_true")`
3. `scripts/heavy_leg.py:368:                         "--files-from), or --whole-suite when the whole suite is meant; nothing run" % sub)`
4. `scripts/heavy_leg.py:162:    return out, "--maxWorkers=%d added" % n`

Searches: `git grep -n "gate-call\|EXIT_U1\|U1_ON_E1" -- scripts/heavy_leg.py` → 0. `git grep -ln heavy_leg -- '*.py' '*.sh'` → `scripts/heavy_leg.py`, `tests/test_heavy_lock_priority_hold_1.py`, `tests/test_lane_heavy_leg_guard_1.py`.

## G-1
- `sha256sum ~/_eos/s7core73/dry/oU1/pU1.patch` → `fe9119661e273cb9e281ecccc5e87afd47b3c42302811a4de5beafd8feb3e191` (matches).
- `git apply --check` → exit 0; stat 3 files changed, 193 insertions(+), 4 deletions(-).
- The harness hunks in the patch are exactly the three granted edits (E3 `--gate-call nightly`, E4 `--gate-call route-gate`, G1 last related run `--gate-call route-gate`); no assertion changed.
- Step 1 `--include` new test → RED. Step 2 `--exclude` new test → applied. `git apply -R --check` → exit 0.

## RED (base heavy_leg.py, new test in place)
`python3 -m pytest -q tests/test_heavy_leg_u1_refuse_related_1.py` → exit 1, **9 failed, 3 passed** in 2.91s (R1–R4, G1×4, O2 failed; G2, L1, O1 held, by design).

## GREEN (G-1 whole) — P-1
`python3 -m pytest -q -s tests/test_heavy_leg_u1_refuse_related_1.py` → exit 0, **12 passed** in 2.23s.
```
[R1] heavy_leg: REFUSED — D-S7CORE70-04 U-1: a pre-READY `vitest related` leg on E1 duplicates the route gate's related run; the E1 dry run is tsc + the change's own new tests (RED at base, GREEN after) +
```

## P-2
`python3 -m pytest -q tests/test_lane_heavy_leg_guard_1.py tests/test_heavy_lock_priority_hold_1.py` → exit 0, **27 passed** in 10.85s.

## P-3
`git diff --name-only 70afc2c | grep -v '^tests/'` → `scripts/heavy_leg.py` only.

## Compile
`python3 -m py_compile scripts/heavy_leg.py tests/test_heavy_leg_u1_refuse_related_1.py tests/test_lane_heavy_leg_guard_1.py` → exit 0. No lint configured in the orchestrator.

## Not run (U-1 / test scope: the gate runs them)
The rest of the orchestrator suite; no full suite or baseline.

## STOP checks
(a) RED was red as specified · (b) no change outside the allowed files · (c) no existing assertion changed · (d) A0 1–4 matched at HEAD · (e) `70afc2c` is an ancestor and `git apply --check` passed. None triggered.

## OPEN ITEMS (unchanged from the brief — George / Gemma)
- At merge (rule #15): Kanban 1217 → MERGED at the SHA; add U-1 to "Enforced by code" at the next EOS.
- Lane harnesses in `~/_eos`: drop the `vitest related (patch)` leg and the related=0 requirement, and route vitest legs through `heavy_leg.py`, or the refusal never sees them.
