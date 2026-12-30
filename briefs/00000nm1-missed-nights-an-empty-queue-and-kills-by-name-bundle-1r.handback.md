# MISSED-NIGHTS-EMPTY-QUEUE-NO-KILL-BY-NAME-BUNDLE-1 — handback

## STATUS: DONE

**Commit:** `ed8375a` (patch applied verbatim; 9 files, 3 of them new; same `git patch-id` as the patch file). Kanban 2849, 2850, 2853.

## Predecessor
`git merge-base --is-ancestor bf19061 HEAD` → rc=0; HEAD was `bf19061`.

## A0 (at HEAD, before any edit)
1. `git grep -n -F -e 'NIGHTLY-MISSED-SAID-1' -e 'QUEUE-EMPTY-AFTER-RED-1' -e 'NO-KILL-BY-NAME-1' -- '*.py' scripts tests` → no output (rc=1)
2. `git grep -c -F 'def pattern_kill_refusal(cmd: list[str], cwd=None) -> str:' -- scripts/heavy_leg.py` → `scripts/heavy_leg.py:1`

## G-1
- `sha256sum ~/_eos/s7core98/patches/00000nm1-missed-nights-an-empty-queue-and-kills-by-name-bundle-1r.patch` → `e40510d645d9915b64639d4848f4b3f31d38f8317e95d928943b46af1900aa48` (matches)
- `git apply --include='tests/*' <patch>` → rc=0
- RED, the P-1 files on the code without the patch → **97 failed, 26 passed in 6.88s** (the brief's counts)
- `git apply --exclude='tests/*' <patch>` → rc=0; `git apply -R --check <patch>` → rc=0

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_nightly_missed_said_1.py tests/test_no_kill_by_name_1.py tests/test_queue_empty_after_red_1.py` → **123 passed in 4.67s**
- **P-2:** `python3 -m py_compile orchestrator.py owner_alert.py queue_daemon.py scripts/heavy_leg.py scripts/lane_proc.py` → rc=0
- **P-3:** `git diff --name-only main` with untracked (before the commit and this handback) → the 9 ALLOWED files, plus this route's own brief, which was untracked before the route began and is not in the commit

## G-2 fixes
None. No F- lines. No existing test was edited.

## What shipped
- **2849:** a gap of more than 30 minutes between two heartbeats counts as a sleep, and the missed window is looked at after it as after a start. The alert leads with the number of nights missed and the last PASS with its age. A late test waits ten minutes at most, and only for a clock step or a wake or boot of the machine in the last ten minutes; no build of its repo goes first meanwhile. The result file gains `due_at` and `began_late_min`; status line 1 gains "last full test: … ago".
- **2850:** a red build is one line in `state/main-session-alerts.log` at once, and one record-only `build-red` alert unless another alert tells of the same red. "QUEUE EMPTY n min after <route> red" follows every ten minutes while nothing is queued or built and a lane holds something cleared or a `READY-*.md` newer than the red; `queue-empty` is one alert at a time.
- **2853:** the slot runner and `lane_proc.py spawn` also refuse `fuser -k` and a kill fed by a search for a name, behind wrappers and in started shell scripts three deep. The script that holds it is renamed `<name>.refused` when it lies under `~/_eos`; `lane_proc.py refuse <script>` does it by hand. Nothing in `executor/` changed. The lane card is 3,359 bytes.
- **Switches:** `ORCH_NIGHTLY_MISSED=off`, `ORCH_EMPTY_AFTER_RED=off`, `LANE_PATTERN_KILL=off`.

## Not run by the executor
- The older tests the brief names, `tests/test_gate_cost.py` among them (the red of the first cut), and the full `tests/`: left to the route gate per the test-scope rule.
- No typecheck: this repo has no TypeScript project; P-2 is the compile check.
- No gate, daemon, finisher or real leg was run. In `~/_eos` only the patch file was read.

## After the merge (Gemma)
As the brief's AFTER MERGE lists it: the daemon runs its old code until `python3 scripts/restart_daemon.py` in a natural gap; the slot runner and `lane_proc.py` are new at the merge. A line "REFUSED — PATTERN KILL" at the first lane's legs should be checked for a false one.
