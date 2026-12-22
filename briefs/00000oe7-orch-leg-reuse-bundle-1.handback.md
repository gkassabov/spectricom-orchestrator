# ORCH-LEG-REUSE-BUNDLE-1 — handback

## STATUS: DONE

**Commit:** `2f0b67a` (patch applied verbatim; 2 edited, 3 new). Kanban 2229, 2230, 2231.

## Predecessor
`git merge-base --is-ancestor 708480b HEAD` → rc=0 (HEAD was `708480b`)

## A0 (at HEAD, before any edit)
1. `git ls-files scripts/leg_reuse.py tests/test_leg_reuse_1.py tests/test_finish_reuse_lines_1.py` → no output
2. `git grep -n -F 'leg_reuse' -- scripts` → no output
3. `git grep -n -F 'def reuse_lines' -- scripts/finish_route.py` → no output

## G-1
- `sha256sum ~/_eos/s7core92/patches/00000oe7-orch-leg-reuse-bundle-1.patch` → `1e2e5eac43f64e6bebe31e12c8b576a56e90fadf64510a0f65991391e483ee22` (matches)
- RED (`git apply --include='tests/*'`, the two P-1 files on main's code): **2 errors in 0.28s** — both `ModuleNotFoundError: No module named 'leg_reuse'` (brief: 2 errors)
- `git apply -R --include='tests/*'` → rc=0; `git apply <patch>` → rc=0; `git apply -R --check <patch>` → rc=0

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_leg_reuse_1.py tests/test_finish_reuse_lines_1.py` → **23 passed in 16.17s**
- **P-2:** none (no test file changed outside P-1)
- **P-3:** `python3 -m py_compile scripts/leg_reuse.py scripts/finish_route.py` → rc=0
- **P-4:** `git diff --stat main` → only ALLOWED files (before this handback was added):
  - scripts/finish_route.py, scripts/lane_templates/legrun.sh.tmpl, scripts/leg_reuse.py
  - tests/test_finish_reuse_lines_1.py, tests/test_leg_reuse_1.py
  - 5 files changed, 684 insertions(+)

## RULE #8
No grant needed or used; no existing test file edited.

## G-2 fixes
None. No F- lines.

## Not run by the executor
The pinset and the full unit suite (left to the route gate per the test-scope rule); no gate, daemon, finisher or real leg. The only `~/_eos` file read was the G-1 patch the brief names. The new legrun.sh reaches only lanes made after the merge (AFTER MERGE).
