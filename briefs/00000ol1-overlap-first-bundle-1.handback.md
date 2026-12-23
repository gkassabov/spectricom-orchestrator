# ORCH-OVERLAP-FIRST-BUNDLE-1 — handback

## STATUS: DONE

**Commit:** `3fc855b` (patch applied verbatim; 3 edited, 2 new; same `git patch-id` as the patch file). Kanban 2317, 2318, 2319.

**One defect in the locked patch, for George / Gemma:** a lane whose test leg died without an end time holds other lanes past the 90 minutes. See Observation.

## Predecessor
`git merge-base --is-ancestor 9372dfd HEAD` → rc=0; HEAD was `9372dfd`.

## A0 (at HEAD, before any edit)
1. `git ls-files scripts/patch_overlap.py tests/test_overlap_first_1.py` → no output
2. `git grep -c -F 'overlap_check' -- scripts/finish_route.py` → no output
3. `git grep -n -F 'waited for another lane' -- scripts/lane_templates/finish.sh.tmpl` → no output

## G-1
- `sha256sum ~/_eos/s7core94/patches/00000ol1-overlap-first-bundle-1.patch` → `0c05fbb52ce243fb8a5e962ecdaa5b53fcd34b29792aa908e57771669dbf47af` (matches)
- RED (`git apply --include='tests/*'`, the P-1 file on main's code): **1 error in 0.35s** — `ModuleNotFoundError: No module named 'patch_overlap'` (brief: 1 error). It is a collection error, so none of the 14 tests ran on main's code.
- `git apply -R --include='tests/*' <patch>` → rc=0; `git apply <patch>` → rc=0; `git apply -R --check <patch>` → rc=0

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_overlap_first_1.py` → **14 passed in 1.41s**
- **P-2:** `python3 -m py_compile scripts/patch_overlap.py scripts/finish_route.py scripts/lane_bootstrap.py` → rc=0
- **P-3:** `git diff --name-only main` with untracked (before the commit and this handback) → the 5 ALLOWED files, plus this route's own brief, which was untracked before the route began and is not in the commit

## RULE #8
No existing test file was changed.

## G-2 fixes
None. No F- lines.

## Observation (not changed: the patch is locked and G-2 allows a fix only for a P-line that is not green)
**A leg with no end time counts as testing now, with no limit.** `patch_overlap.tested` uses the current time when a `.state` file has `started` but no `finished`. Its minutes then grow and the 90-minute rule never releases it. The brief says such a lane "no longer holds anyone".
- **Probe** (a temporary fake tree, removed after): a leg started 3000 minutes ago with `finished` null, state `stopped` or `gone` → `verdict` waits: `dead.md (3000 min of tests) changes src/a.ts too; this route has 2 min`.
- **How a file gets that shape** (read in `scripts/heavy_leg.py`): only the runner writes `finished`, when its command ends. A runner killed with its leg (a machine restart, for example) leaves `running` with no end; `heavy_leg.py stop` writes `stopped` or `gone` and no end time. I did not look at real `.state` files, so how often this happens is not known.
- **Effect:** a wait before the mint that does not clear by itself; nothing wrong is merged. The way past it is `"overlap_ok": "<reason>"` in the spec, or `OVERLAP_FIRST=off`.
- **Recommendation:** in a next route, count a leg without `finished` as testing only when its state is `running` and its pid is alive, with a test for each of the three states.

**Smaller:** `queued` looks in `queue/`, `queue/done/` and `queue/held/`, as the brief locks it, and not in `queue/failed/`. A lane whose route failed can hold others until 90 minutes after its last leg (same probe).

## Not run by the executor
- The pinset and the full unit suite: left to the route gate per the test-scope rule.
- No typecheck: this repo has no TypeScript project; P-2 stands in.
- The finisher, the daemon, the gate and real legs were not run, per STOP (e).
- The only `~/_eos` file read was the G-1 patch the brief names.
