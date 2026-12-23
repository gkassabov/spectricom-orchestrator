# ORCH-OVERLAP-SHORT-PATH-FIXES-BUNDLE-1 — handback

## STATUS: DONE

**Commit:** `e05a3c2` (patch applied verbatim; 3 edited, 1 new; same `git patch-id` as the patch file). Kanban 2324, 2325, 2326.

**One case of row 2324 is left, for George / Gemma:** `heavy_leg.py stop` on a leg that is already dead makes that lane hold others again for up to 90 minutes. See Observation.

## Predecessor
`git merge-base --is-ancestor 718d6a2 HEAD` → rc=0; HEAD was `718d6a2`.

## A0 (at HEAD, before any edit)
1. `git ls-files tests/test_overlap_dead_leg_1.py` → no output
2. `git grep -n -F 'guards.said' -- scripts/finish_route.py` → no output
3. `git grep -n -F '_ended' -- scripts/patch_overlap.py` → no output

## G-1
- `sha256sum ~/_eos/s7core94/patches/00000ol2-overlap-short-path-fixes-bundle-1.patch` → `6f701d95fee1959058cfdf8fe30d7b9de48a91e81b9cc18344b75da3c883b45b` (matches)
- RED (`git apply --include='tests/*'`, the P-1 file on main's code): **7 failed, 1 passed in 5.90s** (brief: 7 failed, 1 passed). The one that passes is `test_dl1_a_live_leg_counts_to_now`, which main already did.
- `git apply -R --include='tests/*' <patch>` → rc=0; `git apply <patch>` → rc=0; `git apply -R --check <patch>` → rc=0

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_overlap_dead_leg_1.py` → **8 passed in 5.70s**
- **P-2:** `python3 -m py_compile scripts/patch_overlap.py scripts/finish_route.py scripts/heavy_leg.py` → rc=0
- **P-3:** `git diff --name-only main` with untracked (before the commit and this handback) → the 4 ALLOWED files, plus this route's own brief, which was untracked before the route began and is not in the commit

## RULE #8
No existing test file was changed.

## G-2 fixes
None. No F- lines.

## Observation (not changed: the patch is locked and G-2 allows a fix only for a P-line that is not green)
**`heavy_leg.py stop` on a leg that is already dead writes `gone` and no end time.** That branch of `cmd_stop` rewrites the state file, so the file's last write becomes the moment of the stop, and `patch_overlap._ended` reads that moment as the leg's end.
- **Probe** (a temporary fake tree, removed after): a leg started 3000 minutes ago, file last written 2990 minutes ago, state `running`, pid dead → `verdict` waits for nobody. After `heavy_leg.py stop` on that file (exit 0, state `gone`, `finished` null) → `verdict` waits: `00am1.md (3000 min of tests) changes src/components/layout/Box.tsx too; this route has 2 min`.
- **Effect:** a wait before the mint that ends by itself 90 minutes after the stop, and the lane's test minutes are too high. Nothing wrong is merged. The way past it is `"overlap_ok": "<reason>"` in the spec, or `OVERLAP_FIRST=off`.
- **Recommendation:** in a next route, let that branch write `finished` as the file's last write before the stop, with one test.

## Not run by the executor
- The pinset and the full unit suite: left to the route gate per the test-scope rule.
- No typecheck: this repo has no TypeScript project; P-2 stands in.
- The finisher, the daemon, the gate and real legs were not run, per STOP (e). `heavy_leg.py stop` ran only on temporary state files (the P-1 test and the probe).
- The two real state files the brief names were not read. The only `~/_eos` file read was the G-1 patch.
