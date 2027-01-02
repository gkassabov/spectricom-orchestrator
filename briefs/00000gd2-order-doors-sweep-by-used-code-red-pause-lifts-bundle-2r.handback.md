# ORDER-DOORS-SWEEP-BY-USED-CODE-RED-PAUSE-LIFTS-BUNDLE-1 — handback

## STATUS: DONE

**Commit:** `a9ca5b0` (patch applied verbatim; 16 files, 10 of them new; same `git patch-id` as the patch file). Kanban 2966, 2967, 2968.

## Predecessor
`git merge-base --is-ancestor 28fd127 HEAD` → rc=0; HEAD and `main` were both `28fd127`.

## A0 (at HEAD, before any edit)
1. `git grep -n -F 'order-doors-listed-1' -- config tests orchestrator.py` → no output
2. `git grep -c -F 'assert len(listed) == 98' -- tests/test_lean_gate.py` → `tests/test_lean_gate.py:1`
3. `git grep -c -F 'assert len(listed - nightly) == 95' -- tests/test_lean_gate.py` → `tests/test_lean_gate.py:1`
4. `git grep -n -F 'from_used_only' -- config orchestrator.py` → no output
5. `git grep -n -F '_red_main_lift_step' -- queue_daemon.py` → no output
6. `git grep -c -F '"red-on-main:x.md", "safety-red:' -- tests/test_executor_auth_watch_1.py` → `tests/test_executor_auth_watch_1.py:1`

## G-1
- `sha256sum ~/_eos/s7core98/patches/00000gd2-order-doors-sweep-by-used-code-red-pause-lifts-bundle-2r.patch` → `abef52f6f5588d76ee3849309b964b0bfb4fb055954d530fbf22eee2d9ef9fba` (matches)
- `git apply --include='tests/*' <patch>` → rc=0 (git warned of 14 lines with trailing whitespace; left as they are in the patch)
- RED, the P-1 files on the code without the patch, with `--continue-on-collection-errors` → **13 failed, 88 passed, 43 errors in 50.20s** (the brief's counts)
- `git apply --exclude='tests/*' <patch>` → rc=0 (4 edited, 1 new); `git apply -R --check <patch>` → rc=0

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_lean_gate.py tests/test_executor_auth_watch_1.py tests/test_member_sweep_used_code_1.py tests/test_red_on_main_lifts_1.py` → **193 passed in 43.48s**
- **P-2:** `python3 -c "import yaml; yaml.safe_load(open('config/repos.yaml'))"` → rc=0
- **P-3:** `python3 -m py_compile orchestrator.py queue_daemon.py owner_alert.py ts_used_code.py` → rc=0
- **P-4:** `git diff --name-only main` with untracked (before the commit and this handback) → the 16 ALLOWED files, plus this route's own brief, which was untracked before the route began and is not in the commit

## G-2
Not needed: every P-line was green.

## What shipped
- **2966:** `src/lib/cds/__tests__/order-doors-listed-1.test.tsx` stands in `unit_always_files` of clinical-mp.
- **2967:** `sit_member_read_links.from_used_only: true`. A file that is on the patients' read path only because the proxy imports it runs the whole sweep when the change reaches code the proxy uses, or when that cannot be told; otherwise the live files that directly import a changed file run. A `when` path sweeps as before. New file `ts_used_code.py`. Switch: `ORCH_MEMBER_READ_USED=off`.
- **2968:** while paused `red-on-main:<brief>`, the daemon asks each new main once, by the new subcommand `orchestrator.py named-tests`, and lifts the pause when the named test is green there and no other new red of the last full test stands in the way; one log line, one push of the kind `red-main-lifted`. The nightly runs through that pause. The live leg of a build's gate records the files it ran green, with the commit. Switch: `ORCH_RED_MAIN_LIFTS=off`.
- **Existing tests edited, only as the RULE #8 lines say:** `tests/test_lean_gate.py` (98 → 99, 95 → 96, with their two comments) and `tests/test_executor_auth_watch_1.py` (`red-on-main:x.md` → `two-product-reds:x.md,y.md`).

## Not run by the executor
- The older tests the brief names, `tests/test_gate_cost.py` (the red of the first try) and the full `tests/`: left to the route gate per the test-scope rule.
- No typecheck: this repo has no TypeScript project; P-3 is the compile check.
- No gate, daemon, finisher, `named-tests` or real leg was run for real. In `~/_eos` only the patch file was read.

## After the merge (Gemma)
As the brief's AFTER MERGE lists it: parts 1 and 2 apply from the next clinical gate; part 3 needs the queue daemon started anew between two builds (`restart_daemon.py`). Look once whether the next clinical gate's log names `order-doors-listed-1` among the always-run ones.
