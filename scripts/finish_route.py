#!/usr/bin/env python3
# filename: scripts/finish_route.py
"""[ROUTE-FINISHER-IN-REPO-1] dream DR-2026-12-14-2 (George 2026-12-14 08:18 ET "4 approve"): the one route finisher.

Why: brief_autofill.py and `prefire --draft` exist, but every session wrote its own finisher (gen/finish.py,
finish_pin.py, te*/finish.py, gw/finish.py, laneB/*/finish.py + enq.sh) and none called both, so the same paperwork
reds came back on the first prefire try: TZ1 the A2 floor, SS1R a stacked base named by its patch path, HRD1R PIN
files new on main + DRYWHEN, APD1 SCANLIT — each met only after the rows were minted READY.

  python3 scripts/finish_route.py <route.json> [--dry] [--no-legs] [--rows N,N,…]

Steps, in this order; the first red stops the run with one '✗ step <n> <name>: …' line and exit 1:
  1 legs      each spec leg runs (`bash -c`, cwd, its own log under <work>/legs/); a leg with "expect": "fail" (the RED
              leg) needs a non-zero exit, every other leg exit 0. --no-legs skips them (said).
  2 autofill  scripts/brief_autofill.py --write on the work copy (the draft with dummy row numbers), --ran / --leg /
              --result from the spec. Red: a TO REVIEW line, a ✗ line that is not prefire's, or exit 2. Its prefire
              lines are judged in step 4.
  3 pin       a PIN refresh against LIVE main at mint time: the target repo's merge target is read; the patch (on the
              spec's `base_patches`) must `git apply --check` on a git archive of it; autofill runs again, so the PIN
              judge greps live main; a hit new since step 2 is run by the spec's `pin_leg` ({FILES}) and written, else red.
  4 draft     the brief may name no `~/_eos/….patch` but its own: a stacked base is written `## Depends-on: <stem>`,
              never as a path (the spec's `depends_on` stems are written on that line; checked before step 2's
              autofill too — prefire reads every named patch as the route's); then `prefire.py --draft`
              (DRAFT-CHECK-1) on the work copy must exit 0.
  5 mint      scripts/kanban_write.py mint (lock-held) with the spec's row files. First a quiet window: no enqueue
              (state/queue-enqueued.json) and no fire (queue_daemon.py status) within 60 s; when one lands while
              steps 3–4 run, they run again. A lock not taken (exit 2) is retried, never forced.
  6 wait      the enqueue waits until >= 60 s after the newest Kanban bump — this mint or anyone's (the newest
              SCP_Kanban_v0-N.md mtime), rule #10; the finisher enforces the gap itself.
  7 enqueue   the filled brief is written to `briefs_dir`; `prefire.py --enqueue`; exit 0 => `queue_daemon.py enqueue`.
--dry: steps 1–4 on the work copy; 5–7 are printed as "would …"; nothing is minted, written to briefs_dir or enqueued.
[FINISH-STOP-MARKER-1] S7-CORE-85 (rule #32: a STOP marker is read before every enqueue; L-713): the spec's
`stop_markers` (default `<briefs_dir>/../STOP`, the session's marker) are read before step 1, before the mint and
before the enqueue; one present ⇒ a red, nothing (more) minted or enqueued. Lanes had read it only before starting.
[FINISH-NO-LEGS-SAME-PATCH-1] S7-CORE-85: step 1 writes the patch's sha256 to <work>/legs/patch.sha256 after the legs
pass; --no-legs reads it and is a red when it is missing or names another patch (the legs' logs were read as this
patch's results — a patch re-cut after its legs could ride them).
[NO-LEGS-RAN-RECORD-1] S7-CORE-99 Lane OR101 (Kanban 2537; D-S7CORE98-09): that mark outlived a later dry run that went red or was
killed, so --no-legs minted on it. The mark is now taken away before step 1 does anything, and <work>/legs/legs.ran.json beside it
holds each leg that ran: its command, what was expected, its exit, the counts of its log, written as each one ends, and "ended" only
after the last. --no-legs goes on only when it says ended, every leg ended as expected, and the spec's legs, the patch and the base
patches are the ones it names; anything else is a red, but a mark with no record at all (a dry run older than this): BLOCKED, exit 3,
no try used, "run finish.sh dry". {LEG:<name>} and what the brief says ran are read from it, never from the spec.
[LANE-STRANDED-LINE-1] S7-CORE-85 Lane ORCH4 (dream DR-2026-12-16-1): FL4 stopped at `--dry` 12-15 18:3x and nothing
said so. Each stage — `dry started`, `dry PASS`, `started`, `minted`, `enqueued`, `red at step <n>` (`dry red …`) — is
appended as one JSON line to the spec's `stage_log` (default `<briefs_dir>/../finish-stages.jsonl`) and as one line to
`session_log` (default `<briefs_dir>/../session-log.md`), lane = the spec's `lane` or the `lane*` folder its work dir
sits in. The nightly full gate lists a (lane, brief) whose last stage is short of `enqueued` after 2 h (queue_daemon.py
stranded). Best effort: a write that fails is one line, never a red. FINISH_STAGES=off writes neither.
--rows N,…: the rows are already minted (a re-run after a step-7 red); step 5 is skipped, said.
[FINISH-PREVIEW-1] S7-CORE-87 (dream DR-2026-12-17-1 (a)/(c); RA-3: only adds a check): on 12-16 11 of 12 routes went
red at step 4 after their legs (26 finisher reds) on lines no leg can fix — OPX-1 / ASK-LINT reasons, a SMOKE P-4 line.
Step 0 `preview` (spec `"preview": true`, or `--preview` alone = step 0 only, exit 0 / 1): the work copy is prepared
and `prefire.py --draft` runs on it BEFORE the legs; its problem lines are split by class — a class in PREVIEW_TEXT
(the brief's own words: header, sizing, operability, asks, A0 / counts, P-2 / P-4 lines, T1 driver line …) is a red
listing every such line; every other class (DRY, PIN, DRYWHEN, SCANLIT …) is listed as what the legs and autofill must
cover, never a red. FINISH_PREVIEW=off skips step 0, said.
[FINISH-DRYWHEN-AUTOLEG-1] S7-CORE-87 (DR-2026-12-17-1 (a); L-668 to a check): with a spec `run_leg` {cmd with
{FILES}, cwd = the patched dry tree}, step 2 asks prefire's own DRYWHEN predicate (`prefire.py --drywhen-due`) which
configured runs the patch calls for; each one the DRY RUN block does not yet show passing is run by run_leg on the test
files under cwd matching its pattern (`git ls-files --cached --others`), and one "- DRYWHEN `<name>` … exit 0" result
line is written into the work copy's DRY RUN block — so step 4 can never refuse a run step 2 could have made. A due run
with no matching test file, or a run_leg that fails, is a step-2 red. No run_leg: as before (step 4 judges).
[FINISH-DRAFT-ALL-1] S7-CORE-87 (DR-2026-12-17-1 (c)): a step-4 (prefire --draft) or step-7 (prefire --enqueue) red
says EVERY problem line, one per line, and names the full output file — the ✗ line keeps the first six as before.

[FINISH-DEPS-1] S7-CORE-87 Lane AXE (RA-3: only adds a check; Kanban 1889 parked 12-17 for want of it): a lane's dry
tree links the live node_modules, so the legs of a route that adds an npm package ran without it. Step 1 now begins
with a dependency check: a draft carrying a `## Dependency change:` line (outside a code fence) needs the spec's
`deps_tree` — the dry tree scripts/lane_deps.py built — and `lane_deps.py verify <deps_tree> --brief <draft>` exit 0
(its own node_modules, the approved packages installed, the lock diff approved), log <work>/legs/deps.log; a patch
that changes a lockfile (package-lock.json, npm-shrinkwrap.json, pnpm-lock.yaml, yarn.lock) with no such line is a
red. It runs with --no-legs too (it installs nothing). A draft with neither runs nothing new. FINISH_DEPS=off skips
it, said.
[FINISH-FRESH-TREE-1] S7-CORE-87 Lane FR1 (FR-1, George 2026-12-18 12:15 ET "yes on both"; L-861): step 3's pin_leg ran
the PIN hits new on live main in the route's dry tree as it was cut — PSV3M 12-17 23:46 (tree b7cad27c, main d878a5b9)
and PSV4T attempt 3 12-18 09:15 (tree 8370cc15, main 1493956b): the hit file did not exist there ("No test files
found"), a false red that cost each an attempt. Before pin_leg runs, its tree's base is read — pin_leg's cwd: an
archive copy's `main <sha>` commit subject, else its HEAD when that commit is in the target repo (a detached
worktree), else the spec's `base` — and must equal live main; else step 3 stops BLOCKED(environment) "stale tree: base
<sha> ≠ main <sha> — re-cut …": exit 3, stage `blocked at step 3 (environment)` (never `red at step`: not a product
attempt; nothing minted). A base that cannot be told is the same BLOCKED; a pin_leg with no cwd and no spec `base` runs
as before, said. A pin_leg that fails because a PIN-named file is absent from its tree ("No test files found" (vitest),
"file or directory not found" (pytest), or the file missing under cwd) is BLOCKED(environment) too, not a red.
FINISH_FRESH_TREE=off skips the base check, said.
[FINISH-PREVIEW-INPUTS-1] S7-CORE-88 Lane OR (RA-3: only adds a check): PSV4D 12-18 — step 0 at 13:50 and 14:09 listed
"INPUTS ❌ '~/_eos/s7core87/dry/psv4df' does not exist" as a line "for the legs and autofill to cover", the legs ran
~70 min, and step 4 went red on it at 15:20 (no leg or autofill writes an INPUTS path in another session's folder; the
re-cut lived in s7core88). Step 0 now judges each INPUTS "does not exist" line whose path is under `~/_eos/<session>/`
for a session other than the route's own (the folder holding `briefs_dir`) as a text red, unless a spec leg / pin_leg
/ run_leg names that session's folder (a leg could write there); when the same tail exists under the route's own
session it says so. A missing path in the route's own session stays a leg line, as before. FINISH_PREVIEW_INPUTS=off
keeps every INPUTS line a leg line, said.
[FINISH-RECUT-1] S7-CORE-89 Lane OF (RA-3: no check skipped — pin_leg still never runs on a stale tree): FLK1 stopped
three times at step 3 "stale tree" on 12-19 (02:00, 05:31 dry, 05:58) because another route merged while its legs
waited; each time a lane re-cut the archive copy by hand (lane-FX/recut-flk1.sh) and re-ran. Now, when pin_leg's tree
is stale and it is an archive copy (`main <sha>` commit subject) on disk under a `~/_eos/` folder, with no own
node_modules (a lane_deps.py tree is never re-cut), the finisher re-cuts it itself: the files live main changed since
the tree's base (`git log --format= --name-only <base>..<main>`) must share none with the patch (or a base patch) — else
BLOCKED as before, "the legs ran on other code"; RECUT then archives live main into `<tree>.recut-<sha8>`, commits it
`main <sha>`, carries the old tree's links (node_modules, .env — never their contents), applies the base patches and the
patch verbatim (`git apply`; a failure is BLOCKED), keeps the old tree at `<tree>.stale-<base8>` and moves the new one
into place; its base is read again and must be live main. pin_leg then runs the new PIN hits AND every `ran` test file
main changed since the base (the legs' inputs that moved); every spec leg not re-run is named on one line with the base
its log ran at — never silently. A patch that no longer applies at live main stays the step-3 red it was.
FINISH_RECUT=off keeps the BLOCKED stop, said.
[FINISH-SINGLE-RUN-1] S7-CORE-89 Lane E4 (L-874; George 2026-12-19 11:11 ET "agree with all recs", D-S7CORE89-05;
RA-3: only adds a check): PSV4D 12-18 15:25 — a full finish started beside a live `--no-legs` run of the same brief,
13 s of overlap before the mint, killed by hand (PID 107043); since then each lane's launch script guarded it by hand
(`pgrep -f "^python3 scripts/finish_route.py <route.json>"`), which matches one spelling of one spec only. Every run
(--preview, --dry, --no-legs, --rows, full) now first takes an exclusive non-blocking flock on
`<session>/finish-live/<brief>.lock` (spec `run_lock` overrides; the session = the folder holding briefs_dir), keyed by
the enqueue name, so two specs or two spellings of one brief share it. Held by a live run ⇒ one "⊘ run lock: another
finish_route run of <brief> is alive — pid <n> since <time> (<argv>)" line and exit 4: nothing run, written, minted or
staged (the live run's stage lines stay its own; not an attempt). The kernel drops the lock when its holder dies, so a
lock file left by a dead pid never blocks; the legs do not inherit it. A lock that cannot be made (folder not
writable) is said and the run goes on, as before. FINISH_SINGLE_RUN=off takes no lock, said.
[FINISH-LEG-SET-EARLY-1] S7-CORE-91 Lane OE3b (Q-91-3, George 2026-12-20 21:02 ET; RA-3: only moves a refusal
earlier): SIM6 12-20 14:40 — rows 2150-2153 minted READY, then step 7 "the brief keeps {LEG:agentgate} after the
mint" (route.json had no agentgate leg); a re-run with --rows cost an attempt. Every `{LEG:<name>}` the draft holds
must name a spec leg: checked at step 0 (after prefire's text reds, before any leg) and again at the start of step 1
(so a run with preview off, --no-legs or --rows meets it too) — a red naming each missing leg; nothing run or minted.
A row file's `{LEG:<name>}` stays step 5's red, before the mint, as before. FINISH_LEG_SET=off skips it, said.
[FINISH-KANBAN-LINE-PRECHECK-1] S7-CORE-91 Lane OE3b (RA-3: only moves a refusal earlier): KB 12-20 22:05 — rows
2113-2115 minted READY, then step 7's KROWS refused "row 644 is PROPOSED" (the Kanban line named the parent row).
At step 0 and step 2 (both before the mint) the work copy's '## Kanban:' line is read with prefire's own reader
(`kanban_rows`); every row it names must be one this run mints ({ROW1}…{ROWn}) or names via --rows — a row written
`backlog row N` stays prefire's to judge (KROWS leaves it out too). Any other row is a red naming it; nothing minted.
FINISH_KANBAN_PRECHECK=off skips it, said.
[FINISH-RERENDER-SAME-ROWS-1] S7-CORE-91 Lane OE3b (RA-3: no gate skipped — prefire --enqueue still judges the new
text): KB 12-20 22:09 — attempt 2 (--rows 2113,2114,2115, Kanban line fixed) met "briefs/<brief> exists with other
text" (attempt 1's own render) and stopped. Step 7 now records each render it writes ({brief, rows, sha256} in
<work>/rendered.json). A --rows re-run may replace the file only when that record names the same brief and the same
rows, the file's sha256 is still the recorded one (finisher-rendered, unedited since) and the brief is not in
state/queue-enqueued.json — said on one line; anything else stays the red it was. FINISH_RERENDER=off keeps it a red.
[FINISH-REUSE-LINES-1] S7-CORE-92 Lane OE7: a lane's legrun.sh does not run again what already passed on the same tree
(scripts/leg_reuse.py, LEG-REUSE-1) and prints one "· leg reuse: …" line naming the run each green came from. Steps 2
and 3 copy those lines from the logs of the spec legs, and of a pin_leg / run_leg of this run, into the work copy's DRY
RUN block, so the brief says which results were reused; a brief with no such block is a red. A leg that ran in full
adds nothing. FINISH_REUSE_LINES=off writes none, said.
[RED-BY-ASSERTION-1] S7-CORE-99 Lane OR101 (Kanban 2636; George 2026-12-25 20:31 ET D-5, D-S7CORE98-44; RA-3: only adds a
check): a RED leg passed on any exit but 0, so a test file that cannot even be loaded without the patch counted as "it failed
first". After a RED leg its output, and the lane's own `legs/red*.log` written by it, are read by scripts/red_reason.py: only a
test that ran and failed on an assertion counts. None ⇒ a step-1 red that names what ended each file; some ⇒ the counts are
said, and each file that counts 0. Logs that hold no failure in words that can be read are said and judged as before. The spec's
`red_ok` (a reason) goes on without one, said: a file for a module that is new as a whole. FINISH_RED_REASON=off: not asked, said.
[FINISH-GUARDS-FIRST-1] S7-CORE-93 Lane OE8 (dream DR-2026-12-22-1; Kanban 2246; RA-3: only adds a leg): on 12-21 seven
dry runs in six lanes went red on an existing source-guard test after minutes of other legs (about 2 h). With step 0 on
and a `pin_leg` (or a `guard_leg` of the same shape), step 1 first runs the guard tests that read source text and cover
what the patch changes: the SCANLIT and GUARD files `prefire.py --pins` lists for the patch, whatever the draft already
says of them, less SIT / browser files, on the patched tree. A red names the failing files and no other leg runs.
FINISH_GUARDS_FIRST=off skips it, said.
[FINISH-PREVIEW-CALLS-SIT-1] S7-CORE-93 Lane OE8 (dream DR-2026-12-22-4; Kanban 2249; extends FINISH-PREVIEW-AUTHOR-
LINES-1): step 0 of a spec with a `pin_leg` also (a) adds each CALLS-named file that is neither in `ran` nor in the
lane's `callset` (spec key; default <lane>/callset.txt) to that file and is red until the callset runs and the draft
names each; (b) lists every SIT file pin_leg would be handed when the lane's leg.sh refuses SIT, as a red, with the
RULE #8 line to write. SW1 12-21 15:16 (CALLS 11 after 10 min of legs), SIM14 14:20 (4 sit/ files).
FINISH_PREVIEW_AUTHOR_LINES=off skips both, said.
[LEG-ENV-SIGNAL-1] a leg result scripts/leg_env.py marked FLAKY is copied into the DRY RUN block; no switch.
[FINISH-SHORT-PATH-1] S7-CORE-94 Lane ORC (George 2026-12-22 18:09 ET "all recs", D-S7CORE93-02): a spec with
`"pre_queue": "short"` asks for the short path. scripts/pre_queue.py reads the patch, the brief's header lines and the row
files, and says full for what it cannot read; then, and without that key, every step is as before. [NO-OLD-TEST-BEFORE-QUEUE-1]
(George 2026-12-25 09:57 ET, D-S7CORE98-09) On the short path the type check and the route's own new tests (`red`, `green`) run, and
no older test: the source guards and the other legs are left to the route gate (their {LEG:<name>} says so). As before a
DRYWHEN run prefire demands of this patch still runs, by run_leg, and the brief says which older check that was;
every test file prefire names (PIN, SCANLIT, GUARD, CALLS, MOUNT, SIT), the spec's `ran` file
and the callset are written into the brief as tests for the gate: one RULE #8 line each, one DRY RUN line and a
`## GATE TESTS` section, which the route gate adds to what it runs (orchestrator.py GATE-NAMED-TESTS-1). Nothing says
"ran" for a test that did not. A `prefire --pins` that gives no list is a red. --no-legs after a
short dry needs the short path again: the full set was never run. FINISH_SHORT_PATH=off: the full set, said.

[FINISH-OVERLAP-FIRST-1] S7-CORE-94 Lane ORC (L-926): before the mint, scripts/patch_overlap.py names each other lane that is
testing a file this patch changes. One with more test minutes goes first: BLOCKED(environment), exit 3, nothing minted; a dry
run says it. A safety or privacy route does not wait for a normal one. The spec's `overlap_ok` (a reason) goes on, said.
OVERLAP_FIRST=off: not asked. A lane that cannot be read is said and holds nothing.
[NO-VERDICT-NO-ATTEMPT-1] S7-CORE-99 Lane OR101 (Kanban 2637; George 2026-12-25 20:31 ET Q98-45, D-S7CORE98-46; L-964): a
run that ended without a result is no red. A leg, the source guards, a pin_leg or a run_leg that never got the test slot
(the slot's runner said REFUSED: the lock, a gate, the nightly, an orphan), ran into its time limit or was ended by a
signal is BLOCKED(environment), exit 3, `blocked at step <n>`, and so is a quiet window or a Kanban lock that never came:
the lane's finish.sh counts no try for it. It is a red as before when anything of a red was seen before the end (_A_RED: a
failing test, a type or lint error, a traceback), in the output, which a time limit no longer throws away, or in the lane's
own log of that leg; and in doubt: an output that cannot be told from one. A
RED leg that ended so no longer counts as "failed as expected". FINISH_NO_RESULT=off: as before, said nowhere else.
[PREVIEW-NO-SPIN-1] S7-CORE-99 Lane OR101 (Kanban 2634; George 2026-12-25 20:31 ET D-1, D-S7CORE98-40): 113 reds at step 0 on
12-24 and 192 on 12-25. (a) Step 0 says everything it can find in one go: the brief's own words, the author's lines, the
CALLS / SIT lines, a leg the spec lacks and the Kanban line; it stopped at the first kind. (b) After a red it keeps what it
looked at (<work>/preview.red.json); the same brief on the same tree is not looked at again: the reason and every line of
that red are said once more, exit 1. Same: draft, patch, base patches, row files, spec, callset, pinset, live main, the queue,
the newest board and registry, the checks' config and code, every file of ours the brief names, and the FINISH_* / PREFIRE_*
switches. A red with a line about something
missing or unread is not kept, nor one whose live main cannot be read. FINISH_PREVIEW_SPIN=off: it looks again, said.
[PREVIEW-TEN-MINUTES-1] S7-CORE-100 Lane AU100 (Kanban 2702; George 2026-12-26 10:05 ET, question 21): 65 repeats of a red step 0
in one night. Beside the rule above: for TEN_MINUTES after a red the check is not run again either when only the queue or the
board has moved, which others move all the time; the last red is said once more, with the time from which it looks again. A red with a
line about the queue or the board (_OF_THE_BOARD) is looked at again at once, as before. The same switch.
[MERGED-SINCE-CUT-1] S7-CORE-100 Lane AU100 (Kanban 2703; the same go): before the mint, and in a dry run, the finisher lists what was
merged since the patch was cut: each merge with its time and its first line. A list to be read: it holds nothing, picks nothing out
and runs nothing. What it cannot read it says.
[SAME-TREE-1] S7-CORE-102 Lane WV108 (Kanban 2786; George 2026-12-30 10:47 ET, D-S7CORE101-10 "Keep test results when the code is
identical"): --no-legs refused the record of a leg run whenever the LIST of patches was another one, also when a patch in front had
only gone from that list into main, so that the code was the same to the byte (BK1 12-26 21:52, BL1 12-27 11:05: about 14 minutes of
legs again each). The record now also holds the tree the legs ran on: the commit their copy was cut at + the base patches + the
patch, without briefs/. When the list differs, the finisher works out the tree the build meets now, live main + the base patches +
the patch, the same way, and takes the record when the two are the same; it says so. Refused as before: another own patch, one line of
a front patch changed on its way into main, any other commit on main, packages or settings among them, a patch that does not apply, a
brief in the queue in front that the spec does not name, a record without a tree, whatever cannot be told, and every record the checks
before this one refuse. An unchanged list is judged as before. Nothing is written into the repo. FINISH_SAME_TREE=off: the list alone.
[LIST-GUARDS-ONCE-1] the same lane (Kanban 2852; JT-2, George 2026-12-27 09:38 ET "Yes"): after the legs the tests that only read the
program's text (scripts/text_only_tests.py makes the list from the patched tree itself) run once for each build, by `text_leg`, else
run_leg, else pin_leg. A red names the file to add and the list it is missing from. The same patch on the same tree is not run
again. A spec whose own leg `textonly` runs them keeps that leg. FINISH_TEXT_ONLY=off: not run, said.
[MERGED-TESTS-ONCE-1] the same lane (Kanban 2854; JT-1, George 2026-12-30 10:47 ET E-3, D-S7CORE101-07): the tests that came with builds
merged since the patch was cut and import a file the patch changes run once before the queue, at live main with the patch (BQ1 went red
at its gate on one of them, 12-27). Live-store tests are named and left to the gate. FINISH_MERGED_TESTS=off: not run, said.
[PREDECESSOR-RETIRED-1] the same lane (Kanban 2851; DR-2026-12-27-3): after a second cut is enqueued, the parked brief of the first cut
(the same repo, no Kanban row the second does not name; or a stem in the spec's `supersedes`) goes with its reason to
queue/held/_superseded, said. It still counts as an attempt (prefire REFIRE-CAP-2). A file of this brief's name in briefs_dir is looked
at before the rows are minted: one that was never queued is set aside, said; one that was queued is the red it was, now with nothing
minted. This finisher's own render of an earlier press is left to step 7, as before. FINISH_RETIRE=off: as before.
Spec (JSON): brief (enqueue name, tier zeros), draft, rows [row files], patch, briefs_dir, by; optional work,
base_patches, depends_on, legs [{name, cmd, expect, cwd, timeout_s}], ran, ran_leg (default pinset), ran_result,
pin_leg {cmd, cwd}, run_leg {cmd, cwd, timeout_s} (FINISH-DRYWHEN-AUTOLEG-1), deps_tree (FINISH-DEPS-1), preview
(FINISH-PREVIEW-1), repo_dir + merge_target (default: the brief's #!queue repo in config/repos.yaml), orch_dir,
kanban_dir, min_gap_s (never below 60), max_wait_s, run_lock (FINISH-SINGLE-RUN-1). Placeholders in the draft and
the row files: {ROW1}…, {SHA}, {SHA8}, {BASE7}, {LEG:<name>} (that leg's last summary line). Exit 0 done (or --dry
clean), 1 a red, 2 usage,
3 BLOCKED(environment) (FINISH-FRESH-TREE-1: not a product attempt), 4 another run of this brief is alive
(FINISH-SINGLE-RUN-1: nothing run).
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Optional

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
GAP_MIN_S = 60                      # rule #10: never bump within ±60 s of an enqueue or fire
DUMMY_BASE = 99990                  # draft rows {ROWn} -> 99990+n until the mint
_PLACE = re.compile(r"\{(ROW\d+|SHA8?|BASE7|LEG:[\w.-]+)\}")
_PATCH_PATH = re.compile(r"(?:~|/home/[^/\s`'\"]+)/_eos/[^\s`'\"()|]+?\.patch\b")
_DEPENDS = re.compile(r"^##[ \t]*Depends-on:[ \t]*(.*?)[ \t]*$", re.MULTILINE)
_REPO_LINE = re.compile(r"^##[ \t]*Repo:.*$", re.MULTILINE)
_MINTED = re.compile(r"row\(s\) ([\d, ]+) minted")
_SUMMARY = re.compile(r"\d+ (passed|failed)|\berror|Tests? +\d+|rc[ =]\d")
_ANSI = re.compile(r"\x1b\[[0-9;]*m")
HEADER_CHARS = 6000                 # prefire reads header lines in the first 6000 characters


STAGES_NAME = "finish-stages.jsonl"          # == queue_daemon.FINISH_STAGES_NAME (test-asserted)
STAGES_VAR = "FINISH_STAGES"
PREVIEW_VAR = "FINISH_PREVIEW"               # [FINISH-PREVIEW-1] =off skips step 0, said
# [FINISH-PREVIEW-1] prefire classes judged on the brief's own words — no leg or autofill can change them
PREVIEW_TEXT = ("A2", "A8", "A9", "A10", "A11", "HDR", "OPX-1", "OPX-2", "OPX-3", "ASK", "MED", "SMOKE", "P2SCOPE",
                "SELFCOUNT", "A0CHECK", "T1WATCH", "STEMCLASS", "TESTGUARD", "STUB", "OWNER",
                "BUGROWS")                   # [BUG-ROWS-PREFIRE-1] the brief's own `## Bug rows:` line
# [FINISH-PREVIEW-AUTHOR-LINES-1] S7-CORE-92 Lane OE5 (dream DR-2026-12-21-1; George 2026-12-21 12:58 ET E-3; adds a
# stop): lines no leg or autofill writes — a SITSTR "not affected" line under '## RULE #8', a MOUNT test named in the DRY
# RUN. They were counted "the legs must cover" at step 0 and went red at step 4, after the whole leg run (SIM10: 5 SITSTR,
# 11 min of legs; SIM8b: 4 + 5, the same 9 at step 4). Now step 0 is red on them, each named, before any leg. CALLS stays
# a leg line (autofill clears some) but is printed as "name these now".
PREVIEW_AUTHOR = ("SITSTR", "MOUNT")
PREVIEW_NAME_NOW = ("CALLS",)
PREVIEW_AUTHOR_VAR = "FINISH_PREVIEW_AUTHOR_LINES"    # =off: they stay leg lines, as before, said
# [FINISH-STUB-HINT-1] S7-CORE-87 (DR-2026-12-17-1 (b)): a step-0 red on these classes names the stub writer
STUB_CLASSES = ("OPX-1", "ASK", "SMOKE")
_CLASS = re.compile(r"^\W*([A-Z][A-Z0-9#-]*)")
# [FINISH-DRYWHEN-AUTOLEG-1] a test file, as prefire's PIN judge reads one (_PIN_TEST_FILE)
_TEST_FILE = re.compile(r"(?:^|/)(?:test_[^/]*\.py|[^/]*_test\.py|[^/]*\.(?:test|spec)\.[cm]?[jt]sx?)$")
_DRY_HEAD = re.compile(r"^##[ \t]+DRY RUN \(pasted\)[ \t]*$")
_DRY_END = re.compile(r"^#{1,2}[ \t]")
_FENCE = re.compile(r"^\s*(?:```|~~~)")
# [FINISH-DEPS-1] the dependency check at the start of step 1
DEPS_VAR = "FINISH_DEPS"
LOCKFILES = ("package-lock.json", "npm-shrinkwrap.json", "pnpm-lock.yaml", "yarn.lock")
_DEP_LINE = re.compile(r"^##[ \t]*Dependency change[ \t]*:", re.IGNORECASE)
_DIFF_PATHS = re.compile(r"^diff --git a/(\S+) b/(\S+)", re.MULTILINE)
# [FINISH-FRESH-TREE-1] the pin_leg tree's base must be live main; a PIN-named file absent from it is BLOCKED
FRESH_VAR = "FINISH_FRESH_TREE"
_QUEUE_REPO = re.compile(r"^#!queue\b.*?\brepo=(\S+)", re.MULTILINE)       # [SAME-TREE-1]
_ARCHIVE_SUBJECT = re.compile(r"^main ([0-9a-f]{7,40})$")
_SHA40 = re.compile(r"^[0-9a-f]{40}$")
_NO_TEST_FILES = re.compile(r"No test files found|file or directory not found|ERROR: not found:")
# [FINISH-PREVIEW-INPUTS-1] an INPUTS path in another session's ~/_eos folder is a step-0 text red
PREVIEW_INPUTS_VAR = "FINISH_PREVIEW_INPUTS"
_INPUTS_MISSING = re.compile(r"^INPUTS ❌ — '([^']+)' \(line \d+\) does not exist")
_EOS_PATH = re.compile(r"^(?:~|/home/[^/\s]+)/_eos/([^/\s]+)/(.*)$")
# [FINISH-RECUT-1] a stale archive-copy tree is re-cut at live main by the finisher itself
RECUT_VAR = "FINISH_RECUT"
RECUT = r'''set -e
D=$1; R=$2; S=$3; OLD=$4; shift 4
N="$D.recut-${S:0:8}"
rm -rf "$N"; mkdir -p "$N"
git -C "$R" archive "$S" | tar -x -C "$N"
cd "$N"; git init -q; git add -A
git -c user.email=finish@local -c user.name=finish_route commit -q -m "main $S"
git branch -M main
(cd "$D" && find . -maxdepth 2 -type l -print) | while IFS= read -r l; do
  [ -e "$N/$l" ] || [ -L "$N/$l" ] || { mkdir -p "$N/$(dirname "$l")"; ln -s "$(readlink "$D/$l")" "$N/$l"; }
done
echo "$S" > .sha
for p in "$@"; do git apply "$p"; done
cd /
T="$OLD"; [ -e "$T" ] && T="$T.$$"
mv "$D" "$T"; mv "$N" "$D"
echo "re-cut $D at $S; old tree kept at $T"
'''
# [FINISH-SINGLE-RUN-1] one live run per brief: an flock on <session>/finish-live/<brief>.lock
SINGLE_VAR = "FINISH_SINGLE_RUN"
LIVE_DIR = "finish-live"
EXIT_LIVE = 4
# [FINISH-LEG-SET-EARLY-1] every {LEG:<name>} names a spec leg, before any leg runs
LEG_SET_VAR = "FINISH_LEG_SET"
_LEG_PLACE = re.compile(r"\{LEG:([\w.-]+)\}")
# [FINISH-KANBAN-LINE-PRECHECK-1] the Kanban line names only rows this run mints (or --rows names), before the mint
KLINE_VAR = "FINISH_KANBAN_PRECHECK"
# [FINISH-RERENDER-SAME-ROWS-1] a --rows re-run may replace its own unedited render of the same rows
RERENDER_VAR = "FINISH_RERENDER"
RENDERED_NAME = "rendered.json"
# [FINISH-REUSE-LINES-1] scripts/leg_reuse.py's lines, copied into the DRY RUN block
REUSE_VAR = "FINISH_REUSE_LINES"
REUSE_SAID = "· leg reuse: "                 # == leg_reuse.SAID (test-asserted)
FLAKY_SAID = "· leg FLAKY: "                 # == leg_env.FLAKY_SAID (test-asserted)
GUARDS_VAR = "FINISH_GUARDS_FIRST"           # [FINISH-GUARDS-FIRST-1]
RED_REASON_VAR = "FINISH_RED_REASON"         # [RED-BY-ASSERTION-1]
_PIN_NAMED = re.compile(r"^(PIN|SCANLIT|GUARD|CALLS) ❌ .*? — ([^\s(]+\.\w+)(?=\s|:|$)")
_LIVE_TEST = re.compile(r"(?:^|/)sit/|playwright", re.IGNORECASE)
_SIT_REFUSED = re.compile(r"sit/\*\)(?:(?!;;).)*?\bexit\s+[1-9]", re.DOTALL)
_SECTION = re.compile(r"^#{1,2}[ \t]")
# [FINISH-SHORT-PATH-1]
SHORT_LEG = "compile"                         # a spec without it takes the full set
SHORT_LEGS = (SHORT_LEG, "red", "green")      # [NO-OLD-TEST-BEFORE-QUEUE-1] what runs on the short path
LEGS_RAN = "legs.ran.json"                    # [NO-LEGS-RAN-RECORD-1]
SHORT_NOT_RUN = "not run before the queue (short path, D-S7CORE98-09): the route gate runs it"
GATE_TESTS_HEAD = "## GATE TESTS (named by the author for the route gate; short path, D-S7CORE93-02)"
_SHORT_NAMED = re.compile(r"^(PIN|SCANLIT|GUARD|CALLS|MOUNT) ❌ .*? — ([^\s(]+\.\w+)(?=\s|:|$)")
_JUDGED = re.compile(r"^##[ \t]+(?:DRY RUN \(pasted\)|RULE #8)[ \t]*$")


# [NO-VERDICT-NO-ATTEMPT-1]
NO_RESULT_VAR = "FINISH_NO_RESULT"
NO_TRY = "it ended without a result, so it uses no try (NO-VERDICT-NO-ATTEMPT-1)"
# the lanes' slot runner signs its lines "<its name>: "; it is neither named, imported nor started here (the pin O1 of
# HEAVY-LEG-REFUSE-RELATED-1). Its words and exits below are held equal to it by tests/test_slot_and_tries_1.py NV5.
_SLOT_REFUSED = re.compile(r"^\w+_leg: (REFUSED — (?:\S+ not taken within \d+s|GATE PHASE: |PARKED LEG HELD: |"
                           r"HEAVY-LEG-ORPHAN-WAIT-1: )[^\n]*)", re.MULTILINE)
_SLOT_RCS = (4, 5, 7, 10)                    # the lock, the nightly, a gate phase, an orphan (NV5)
_TIME_RC = 124                               # Env.run's and `timeout`'s
_SIGNAL_RCS = (129, 130, 137, 143)           # a shell's word for HUP, INT, KILL, TERM
# anything of a red, in the words of vitest, pytest, tsc, eslint, node and python; wide on purpose: in doubt it is a red
_A_RED = re.compile(r"\b[1-9]\d* (?:failed|failures?|errors?)\b|^[ \t]*(?:FAIL(?:ED)?|ERROR)\b|^[ \t]*[×✗✖❌]|\berror TS\d+|[✖×] ?[1-9]\d* problem"
                    r"|^[.sxXpPRFE]*[FE][.sxXpPRFE]*(?:[ \t]+\[ *\d+%\])?[ \t]*$|^[^\n]*\.py [.sxXpPR]*[FE][.sxXFEpPR]*(?:[ \t]|$)"
                    r"|\bTraceback \(most recent|^E[ \t]{2,}\S|^[ \t]*[A-Z]\w*(?:Error|Exception)\b|\bUnhandled\b|^not ok\b", re.MULTILINE)
# [PREVIEW-NO-SPIN-1]
SPIN_VAR = "FINISH_PREVIEW_SPIN"
SPIN_NAME = "preview.red.json"
TEN_MINUTES = 600                            # [PREVIEW-TEN-MINUTES-1] seconds
# in doubt a line is about them, and it is looked at again
_OF_THE_BOARD = re.compile(r"\bA11\b|QUEUE|kanban|registry|\bboard\b|\bREADY\b|merged|BUGROWS|reserved", re.I)
# [SAME-TREE-1], [LIST-GUARDS-ONCE-1], [MERGED-TESTS-ONCE-1], [PREDECESSOR-RETIRED-1]
SAME_TREE_VAR, TEXT_ONLY_VAR, MERGED_TESTS_VAR, RETIRE_VAR = "FINISH_SAME_TREE", "FINISH_TEXT_ONLY", "FINISH_MERGED_TESTS", "FINISH_RETIRE"
TEXT_ONLY_LEG, TEXT_ONLY_NAME, MERGED_NAME = "textonly", "textonly.json", "merged-tests.json"
SUPERSEDED_MARK = "SUPERSEDED by "            # == prefire.SUPERSEDED_MARK (test-asserted)
_IMPORTS = re.compile(r"(?:\bfrom|\bimport|\brequire\(|\bimport\(|\bvi\.(?:mock|importActual)\()\s*['\"]([^'\"\n]+)['\"]")
_PY_IMPORTS = re.compile(r"^\s*(?:from\s+([\w.]+)\s+import\s+([\w, ]+)|import\s+([\w., ]+))", re.MULTILINE)
_MODULE_END = re.compile(r"(?:/index)?\.(?:d\.ts|[cm]?[jt]sx?|json|py)$")
_FAIL_LINE = re.compile(r"^\s*(?:FAIL|FAILED|[×✗❯])\s+(?:\|?[\w-]+\|?\s+)?(\S+?\.(?:test|spec)\.[cm]?[jt]sx?|\S*test_\w+\.py)")
TREE_OF = r'''set -e
R=$1; B=$2; shift 2
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT; mkdir "$T/o"
G=$(git -C "$R" rev-parse --absolute-git-dir)
O=$(cd "$R" && cd "$(git rev-parse --git-path objects)" && pwd)
B=$(git -C "$R" rev-parse --verify -q "$B^{commit}")
cd "$T"
export GIT_DIR=$G GIT_INDEX_FILE=$T/ix GIT_OBJECT_DIRECTORY=$T/o GIT_ALTERNATE_OBJECT_DIRECTORIES=$O
git read-tree "$B"
for p in "$@"; do git apply --cached "$p"; done
echo "base $B"
git ls-tree "$(git write-tree)"
'''
_MAY_CHANGE = re.compile(r"does not exist|not found|cannot be read|could not|unread|timed out|no answer|not available", re.I)


def no_result(rc: int, out: str, more: str = "") -> str:
    """[NO-VERDICT-NO-ATTEMPT-1] why a run ended without a result; '' when it was judged, or when that is not certain:
    anything of a red (_A_RED) before the end is a verdict, whatever ended the run after it."""
    if os.environ.get(NO_RESULT_VAR, "").strip().lower() == "off":
        return ""
    if rc in _SLOT_RCS:                       # pytest has exits 4 and 5 of its own: only with the runner's own words
        said = _SLOT_REFUSED.findall(out or "")
        why = said[-1][:200] if said else ""
    elif rc == _TIME_RC:
        why = "its time limit was over"
    elif rc < 0 or rc in _SIGNAL_RCS:
        why = "signal %d ended it" % (-rc if rc < 0 else rc - 128)
    else:
        return ""
    if not why:
        return ""
    if str(HERE) not in sys.path:
        sys.path.insert(0, str(HERE))
    import leg_env  # noqa: E402 — the one reader of a vitest / pytest red
    text = _ANSI.sub("", "%s\n%s" % (out or "", more or ""))
    return "" if leg_env.failing_files(text) or _A_RED.search(text) else why


def legs_missing(texts: list, legs: list) -> list:
    """[FINISH-LEG-SET-EARLY-1] the {LEG:<name>} names in `texts` no spec leg carries, sorted, once each."""
    have = {l.get("name") for l in legs or []}
    return sorted({m.group(1) for t in texts for m in _LEG_PLACE.finditer(t)} - have)


def _sha256_text(text: str) -> str:
    import hashlib
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def run_lock_path(spec: dict) -> Path:
    """[FINISH-SINGLE-RUN-1] the brief's run lock: the spec's `run_lock`, else <session>/finish-live/<brief>.lock (the
    session = the folder holding briefs_dir) — keyed by the enqueue name, so two specs of one brief share it."""
    if spec.get("run_lock"):
        return Path(os.path.expanduser(spec["run_lock"]))
    return Path(os.path.dirname(spec["briefs_dir"].rstrip("/"))) / LIVE_DIR / ("%s.lock" % spec["brief"])


class RunLock:
    """[FINISH-SINGLE-RUN-1] an exclusive, non-blocking flock held for the whole run. The kernel drops it when the
    holder's process dies, so a lock file a dead pid left never blocks; the fd is not inherited by the legs (Python
    opens it close-on-exec), so a leg that outlives its finisher holds nothing. The file carries the holder's pid,
    start time and argv for the refusal line; it is never deleted (an unlink would let two runs lock two inodes)."""

    def __init__(self, path: Path):
        self.path, self.fd = Path(path), None

    def acquire(self) -> Optional[str]:
        """None when taken (or when it cannot be made — said by the caller); else the live holder, in words."""
        import fcntl
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(str(self.path), os.O_RDWR | os.O_CREAT, 0o644)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            try:
                held = json.loads(os.pread(fd, 4096, 0).decode("utf-8", "replace") or "{}")
            except ValueError:
                held = {}
            os.close(fd)
            return "pid %s since %s (%s)" % (held.get("pid", "?"), held.get("at", "?"),
                                             " ".join(held.get("argv") or [])[:200] or "argv not recorded")
        except OSError:
            os.close(fd)
            raise
        os.ftruncate(fd, 0)
        os.pwrite(fd, json.dumps({"pid": os.getpid(), "at": datetime.now().isoformat(timespec="seconds"),
                                  "argv": sys.argv}).encode("utf-8"), 0)
        self.fd = fd
        return None

    def release(self) -> None:
        if self.fd is not None:
            try:
                os.ftruncate(self.fd, 0)
            finally:
                os.close(self.fd)                 # closing drops the flock
                self.fd = None


def own_node_modules(tree) -> list:
    """[FINISH-RECUT-1] node_modules folders in `tree` (top or server/) that are real folders, not links — a
    lane_deps.py tree with its own installed packages, which a re-cut cannot carry."""
    out = []
    for rel in ("node_modules", os.path.join("server", "node_modules")):
        p = os.path.join(str(tree), rel)
        if os.path.isdir(p) and not os.path.islink(p):
            out.append(rel)
    return out


def foreign_input(line: str, session_dir: str, leg_text: str = "", exists=os.path.exists) -> Optional[str]:
    """[FINISH-PREVIEW-INPUTS-1] the step-0 red text for an INPUTS 'does not exist' line whose path lies in another
    session's ~/_eos folder than `session_dir` (the folder holding briefs_dir); None when the line is not such a line,
    names the route's own session, or a leg's text names that session's folder (a leg could write there)."""
    m = _INPUTS_MISSING.match(line)
    if not m:
        return None
    e = _EOS_PATH.match(m.group(1))
    if not e:
        return None
    sess, tail = e.group(1), e.group(2)
    own = os.path.basename(str(session_dir).rstrip("/"))
    if sess == own or ("/_eos/%s/" % sess) in leg_text or ("~/_eos/%s/" % sess) in leg_text:
        return None
    hint = ""
    if tail and exists(os.path.join(str(session_dir), tail)):
        hint = "; cite ~/_eos/%s/%s (it exists)" % (own, tail)
    return ("%s — session %s's folder, not this route's %s: no leg writes there%s"
            % (line.replace(" (retro fix 6, L-404)", ""), sess, own, hint))


def same_sha(a: str, b: str) -> bool:
    """[FINISH-FRESH-TREE-1] two shas name one commit: both >= 7 hex, one a prefix of the other."""
    a, b = str(a or "").strip().lower(), str(b or "").strip().lower()
    return len(a) >= 7 and len(b) >= 7 and (a.startswith(b) or b.startswith(a))


def problem_lines(out: str) -> list:
    """The '• ' problem lines of a prefire report (--draft or --enqueue), bullet stripped."""
    return [l.strip()[2:] for l in out.splitlines() if l.strip().startswith("• ")]


def problem_class(line: str) -> str:
    m = _CLASS.match(line)
    return m.group(1) if m else "OTHER"


def preview_split(out: str) -> tuple:
    """[FINISH-PREVIEW-1] (text problems, leg problems) of a `prefire.py --draft` report, by class."""
    text, legs = [], []
    for line in problem_lines(out):
        (text if problem_class(line) in PREVIEW_TEXT else legs).append(line)
    return text, legs


def class_counts(lines: list) -> str:
    seen: dict = {}
    for line in lines:
        seen[problem_class(line)] = seen.get(problem_class(line), 0) + 1
    return ", ".join("%s %d" % kv for kv in seen.items())


def with_dry_lines(text: str, lines: list) -> Optional[str]:
    """[FINISH-DRYWHEN-AUTOLEG-1] the text with `lines` added at the end of its first '## DRY RUN (pasted)' block
    outside a fence (the block runs to the next # / ## heading, as prefire reads it); None when there is no block."""
    rows = text.split("\n")
    fenced, start, end = False, None, None
    for i, raw in enumerate(rows):
        if _FENCE.match(raw):
            fenced = not fenced
            continue
        if fenced:
            continue
        if start is None and _DRY_HEAD.match(raw):
            start = i
            continue
        if start is not None and _DRY_END.match(raw):
            end = i
            break
    if start is None:
        return None
    end = len(rows) if end is None else end
    while end > start + 1 and not rows[end - 1].strip():
        end -= 1
    return "\n".join(rows[:end] + lines + rows[end:])


def declares_dependency(text: str) -> bool:
    """[FINISH-DEPS-1] a '## Dependency change:' line outside a code fence (prefire reads the same lines)."""
    fenced = False
    for line in text.splitlines():
        if _FENCE.match(line):
            fenced = not fenced
        elif not fenced and _DEP_LINE.match(line):
            return True
    return False


def patch_paths(path: str) -> list:
    """[FINISH-DEPS-1] the paths a readable patch changes (both sides of each 'diff --git' line); [] if unreadable."""
    try:
        text = Path(os.path.expanduser(str(path))).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    return sorted({p for m in _DIFF_PATHS.finditer(text) for p in m.groups()})


def lane_of(spec: dict) -> str:
    """[LANE-STRANDED-LINE-1] the spec's lane, else the `lane*` folder its work dir sits in, else its `by`."""
    if spec.get("lane"):
        return str(spec["lane"])
    for part in Path(str(spec.get("work") or "")).parts:
        if part.lower().startswith("lane"):
            return part
    return str(spec.get("by") or "-").split(" (")[0]


class Red(Exception):
    """A step failed: the run stops here."""

    def __init__(self, step: str, words: str):
        super().__init__("✗ step %s: %s" % (step, words))


class Blocked(Red):
    """[FINISH-FRESH-TREE-1] BLOCKED(environment): the run stops (exit 3), but it is not a product red — the tree, not
    the patch, is wrong. Staged `blocked at step <n> (environment)`, never `red at step`."""

    def __init__(self, step: str, words: str):
        Exception.__init__(self, "⊘ step %s: BLOCKED(environment) — %s" % (step, words))


class Env:
    """The outside world. Tests replace it with a fake; nothing here is called at import."""

    def run(self, kind: str, argv: list, cwd=None, timeout=None, log: Optional[Path] = None) -> tuple:
        try:
            p = subprocess.run(argv, cwd=cwd, capture_output=True, text=True, timeout=timeout)
            out, rc = (p.stdout or "") + (p.stderr or ""), p.returncode
        except subprocess.TimeoutExpired as e:
            kept = [t.decode("utf-8", "replace") if isinstance(t, bytes) else t or "" for t in (e.stdout, e.stderr)]
            out, rc = "%s\ntimed out after %ss: %s" % ("".join(kept), timeout, argv[0]), 124      # what it had said is kept
        if log:
            log.parent.mkdir(parents=True, exist_ok=True)
            log.write_text(out, encoding="utf-8")
        return rc, out

    def now(self) -> float:
        return time.time()

    def sleep(self, s: float) -> None:
        time.sleep(s)

    def status(self, orch: Path) -> dict:
        rc, out = self.run("status", [sys.executable, str(orch / "queue_daemon.py"), "status"], cwd=str(orch))
        try:
            return json.loads(out[out.index("{"):])
        except ValueError:
            return {}

    def enqueued(self, orch: Path) -> dict:
        try:
            return json.loads((orch / "state" / "queue-enqueued.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def is_file(self, path: str) -> bool:
        return os.path.isfile(path)

    def exists(self, path: str) -> bool:
        return os.path.exists(path)

    def newest_bump(self, kdir: Path) -> float:
        times = [p.stat().st_mtime for p in kdir.glob("SCP_Kanban_v0-*.md")]
        return max(times) if times else 0.0


def _epoch(iso) -> float:
    try:
        return datetime.fromisoformat(str(iso)).timestamp()
    except (TypeError, ValueError):
        return 0.0


def last_activity(env: Env, orch: Path) -> tuple:
    """(newest enqueue epoch, newest fire epoch): state/queue-enqueued.json (QUEUE-WAIT-RECORD-1) and the status
    file's current / side batch started_at. A queue file's mtime is never used (copy2 keeps the author's time)."""
    enq = max([_epoch(v) for v in env.enqueued(orch).values()] or [0.0])
    st = env.status(orch)
    fire = max([_epoch((st.get(k) or {}).get("started_at")) for k in ("current_batch", "side_batch")] or [0.0])
    return enq, fire


def quiet_left(env: Env, orch: Path, gap: float) -> float:
    """Seconds until no enqueue and no fire lies within `gap` s; 0 when quiet now."""
    enq, fire = last_activity(env, orch)
    return max(0.0, enq + gap - env.now(), fire + gap - env.now())


def wait_for(env: Env, step: str, left, max_wait: float, what: str) -> None:
    """Sleep until left() is 0, re-read each time; Red after max_wait."""
    start = env.now()
    while True:
        s = left()
        if s <= 0:
            return
        if env.now() - start + s > max_wait:
            words = "%s not reached within %d s — nothing minted or enqueued" % (what, max_wait)
            if step[0] != "5" or os.environ.get(NO_RESULT_VAR, "").strip().lower() == "off":     # step 6: the rows are minted
                raise Red(step, words if step[0] == "5" else words.replace("nothing minted or", "not"))
            raise Blocked(step, "%s; %s" % (words, NO_TRY))              # [NO-VERDICT-NO-ATTEMPT-1]
        env.sleep(min(s, 15.0) if s > 1 else s)


def load_spec(path: Path) -> dict:
    spec = json.loads(path.read_text(encoding="utf-8"))
    need = [k for k in ("brief", "draft", "rows", "patch", "briefs_dir", "by") if not spec.get(k)]
    if need:
        raise ValueError("spec %s lacks %s" % (path, ", ".join(need)))
    for k in ("draft", "patch", "briefs_dir", "work", "ran", "repo_dir", "orch_dir", "kanban_dir", "deps_tree"):
        if spec.get(k):
            spec[k] = os.path.expanduser(spec[k])
    spec["rows"] = [os.path.expanduser(r) for r in spec["rows"]]
    spec["base_patches"] = [os.path.expanduser(p) for p in spec.get("base_patches") or []]
    spec["depends_on"] = list(spec.get("depends_on") or [])
    spec.setdefault("work", str(Path(spec["draft"]).parent / "finish"))
    spec.setdefault("ran_leg", "pinset")
    spec.setdefault("merge_target", "main")
    spec["stop_markers"] = [os.path.expanduser(p) for p in spec.get("stop_markers")
                            or [os.path.join(os.path.dirname(spec["briefs_dir"].rstrip("/")), "STOP")]]
    spec["min_gap_s"] = max(GAP_MIN_S, int(spec.get("min_gap_s") or GAP_MIN_S))
    session = os.path.dirname(spec["briefs_dir"].rstrip("/"))                # [LANE-STRANDED-LINE-1]
    spec["stage_log"] = os.path.expanduser(spec.get("stage_log") or os.path.join(session, STAGES_NAME))
    spec["session_log"] = os.path.expanduser(spec.get("session_log") or os.path.join(session, "session-log.md"))
    spec.setdefault("max_wait_s", 1800)
    spec["spec_path"] = str(path)                                             # [FINISH-OVERLAP-FIRST-1]
    return spec


def leg_summary(log: Path) -> str:
    """The last line of a leg log that reads like a result (pytest / vitest counts, rc), ANSI stripped."""
    try:
        lines = _ANSI.sub("", log.read_text(encoding="utf-8", errors="replace")).splitlines()
    except OSError:
        return ""
    hits = [l.strip().strip("=").strip() for l in lines if _SUMMARY.search(l)]
    return hits[-1] if hits else ""


def reuse_said(log: Path) -> list:
    """[FINISH-REUSE-LINES-1] the leg_reuse.py lines of one leg log that name a source run, each once."""
    try:
        lines = _ANSI.sub("", log.read_text(encoding="utf-8", errors="replace")).splitlines()
    except OSError:
        return []
    return list(dict.fromkeys(l.strip()[len(REUSE_SAID):] for l in lines
                              if l.strip().startswith(REUSE_SAID) and " — from " in l))


def flaky_said(log: Path) -> list:
    """[LEG-ENV-SIGNAL-1] the '· leg FLAKY: …' lines of a leg's output, once each, prefix cut."""
    try:
        text = _ANSI.sub("", log.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return []
    return list(dict.fromkeys(l[len(FLAKY_SAID):].strip() for l in text.splitlines() if l.startswith(FLAKY_SAID)))


def named_files(lines: list) -> dict:
    """{class: [test files]} of prefire's PIN / SCANLIT / GUARD / CALLS problem lines."""
    out: dict = {}
    for line in lines:
        m = _PIN_NAMED.match(line)
        if m and m.group(2) not in out.setdefault(m.group(1), []):
            out[m.group(1)].append(m.group(2))
    return out


def without_judged(text: str) -> str:
    """The brief with its DRY RUN and RULE #8 bodies emptied, so `--pins` lists every guard the patch reaches."""
    out, fenced, drop = [], False, False
    for raw in text.split("\n"):
        if _FENCE.match(raw):
            fenced = not fenced
        elif not fenced and _SECTION.match(raw):
            drop = bool(_JUDGED.match(raw))
            out.append(raw)
            continue
        if not drop:
            out.append(raw)
    return "\n".join(out)


def fill(text: str, values: dict) -> str:
    return _PLACE.sub(lambda m: values.get(m.group(1), m.group(0)), text)


def placeholders_left(text: str) -> list:
    return sorted(set(m.group(0) for m in _PLACE.finditer(text)))


def with_depends(text: str, stems: list) -> str:
    """The brief with every stem on its one '## Depends-on:' line (added after '## Repo:' when it has none)."""
    if not stems:
        return text
    m = _DEPENDS.search(text)
    if m:
        have = [s.strip() for s in m.group(1).split(",") if s.strip()]
        add = [s for s in stems if s not in have and s.split("@")[0] not in [h.split("@")[0] for h in have]]
        if not add:
            return text
        line = "## Depends-on: " + ", ".join(have + add)
        return text[:m.start()] + line + text[m.end():]
    line = "## Depends-on: " + ", ".join(stems)
    r = _REPO_LINE.search(text)
    at = r.end() if r else (text.find("\n") if "\n" in text else len(text))
    return text[:at] + "\n" + line + text[at:]


def other_patch_paths(text: str, own: str, is_file=os.path.isfile) -> list:
    """Every `~/_eos/….patch` (or /home/<u>/_eos/….patch) the brief names that is not its own patch and is a file —
    prefire reads only the readable ones (`_pin_patch_texts`), so a path in prose that names no file is left."""
    own_n = os.path.realpath(os.path.expanduser(own))
    seen = []
    for m in _PATCH_PATH.finditer(text):
        p = m.group(0)
        if os.path.realpath(os.path.expanduser(p)) != own_n and p not in seen and is_file(os.path.expanduser(p)):
            seen.append(p)
    return seen


def stems_naming(path: str, dirs: list, skip: str) -> list:
    """Stems of briefs in `dirs` (not handbacks, not `skip`) whose text names `path` — the stacked base's stem."""
    want = {path, os.path.expanduser(path), path.replace(os.path.expanduser("~"), "~")}
    out = []
    for d in dirs:
        for f in sorted(Path(d).glob("*.md")) if Path(d).is_dir() else []:
            if f.name == skip or f.name.endswith(".handback.md"):
                continue
            try:
                t = f.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if any(w in t for w in want) and f.stem not in out:
                out.append(f.stem)
    return out


def tree_top(out: str) -> Optional[dict]:
    """[SAME-TREE-1] {base, top: {name: id}} of TREE_OF's answer, briefs/ left out; None when it is none."""
    lines = out.splitlines()
    base = next((l.split()[1] for l in lines if re.match(r"base [0-9a-f]{40}$", l)), None)
    top = {m.group(2): m.group(1) for m in (re.match(r"(\d{6} \w+ [0-9a-f]{40,64})\t(.+)$", l) for l in lines) if m}
    top.pop("briefs", None)
    return {"base": base, "top": top} if base and top else None


def imported(text: str, at: str) -> set:
    """[MERGED-TESTS-ONCE-1] what the test file `at` imports or stands in for, as repo paths without their ending."""
    out = set()
    for spec in _IMPORTS.findall(text):
        if spec.startswith("."):
            p = os.path.normpath(os.path.join(os.path.dirname(at), spec))
        elif spec.startswith("@/"):
            p = "src/" + spec[2:]
        elif spec.startswith(("src/", "server/", "scripts/", "sit/")):
            p = spec
        else:
            continue
        out.add(_MODULE_END.sub("", p))
    if at.endswith(".py"):
        for a, names, b in _PY_IMPORTS.findall(text):
            out |= {m.strip().split(" as ")[0].replace(".", "/") for m in ([a] + ["%s.%s" % (a, n.strip()) for n in names.split(",")] if a
                                                                             else b.split(",")) if m.strip()}
    return out


def touches(mods: set, paths: list) -> list:
    """The changed files among `mods`; a python module is known by its last names, wherever sys.path put it."""
    out = []
    for p in paths:
        stem = _MODULE_END.sub("", p)
        if stem in mods or (p.endswith(".py") and any(m == stem or stem.endswith("/" + m) for m in mods)):
            out.append(p)
    return out


def list_gaps(texts: list, paths: list) -> list:
    """[LIST-GUARDS-ONCE-1] [(file of the patch, the test whose red names it)]: what is missing from which list."""
    out = []
    for text in texts:
        test = None
        for line in _ANSI.sub("", text or "").splitlines():
            m = _FAIL_LINE.match(line)
            if m:
                test = m.group(1)
                continue
            for p in paths if test else []:
                if p != test and re.search(r"(?<![\w./-])%s(?![\w-])" % re.escape(p), line) and (p, test) not in out:
                    out.append((p, test))
    return out


APPLY_CHECK = r'''set -e
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
git -C "$1" archive "$2" | tar -x -C "$T"
cd "$T"; git init -q; shift 2
last=$1; shift
for p in "$@"; do git apply "$p"; done
git apply --check "$last"
'''


class Finisher:
    def __init__(self, spec: dict, env: Env, dry: bool = False, no_legs: bool = False, rows: Optional[list] = None,
                 say=print, preview_only: bool = False):
        self.s, self.env, self.dry, self.no_legs, self.given_rows, self.say = spec, env, dry, no_legs, rows, say
        self.preview_only = preview_only                       # [FINISH-PREVIEW-1] --preview: step 0 only
        self.orch = Path(spec.get("orch_dir") or ROOT)
        self.work = Path(spec["work"])
        self.copy = self.work / "pf" / spec["brief"]           # the work copy, under the enqueue name
        self.ran = self.work / "ran.txt"
        self.values: dict = {}
        self.main_sha = ""
        self.still = ""                                        # [PREVIEW-TEN-MINUTES-1] brief and tree at step 0
        self.previewed = False                                 # [FINISH-GUARDS-FIRST-1] step 0 made the work copy
        self.born = time.time()                                # [NO-VERDICT-NO-ATTEMPT-1]
        self.drywhen_ran: list = []                            # [FINISH-REUSE-LINES-1] run_leg logs of this run
        self.short = False                                     # [FINISH-SHORT-PATH-1] set by path_check
        self.short_why = ""
        self.gate_tests: list = []
        self.legs_ran: list = []                               # [NO-LEGS-RAN-RECORD-1] the legs that really ran
        self.older_ran: list = []                              # [NO-OLD-TEST-BEFORE-QUEUE-1] the DRYWHEN runs of this run
        self.once: dict = {}                                   # [LIST-GUARDS-ONCE-1], [MERGED-TESTS-ONCE-1] {kind: the line for the brief}

    # -- helpers ---------------------------------------------------------------------------------------------------
    def py(self, kind: str, script: str, *args, log: Optional[str] = None) -> tuple:
        return self.env.run(kind, [sys.executable, str(self.orch / script), *args], cwd=str(self.orch),
                            log=(self.work / log) if log else None)

    def target(self) -> tuple:
        """(repo dir, merge target) of the brief's target repo."""
        if self.s.get("repo_dir"):
            return Path(self.s["repo_dir"]), self.s["merge_target"]
        sys.path.insert(0, str(self.orch))
        import prefire  # noqa: E402 — the repo's own reading of '#!queue repo=' and config/repos.yaml
        q = prefire.queue_repo(prefire.queue_header(self.copy).get("repo"))
        if q is None:
            raise Red("3 pin", "the brief's #!queue repo is not in config/repos.yaml; give repo_dir in the spec")
        return Path(q.path), q.merge_target

    def kdir(self) -> Path:
        if self.s.get("kanban_dir"):
            return Path(self.s["kanban_dir"])
        sys.path.insert(0, str(self.orch / "scripts"))
        import kanban_write  # noqa: E402
        return kanban_write.kanban_dir(self.orch / "config" / "repos.yaml")

    def dummies(self) -> dict:
        return {"ROW%d" % i: str(DUMMY_BASE + i) for i in range(1, len(self.s["rows"]) + 1)}

    def prefire_mod(self):
        """prefire as a library: the orch_dir's own, else this checkout's (the one KROWS reader)."""
        for d in (self.orch, ROOT):
            if (d / "prefire.py").is_file():
                if str(d) not in sys.path:
                    sys.path.insert(0, str(d))
                break
        import prefire  # noqa: E402
        return prefire

    def leg_set_check(self, step: str) -> None:
        """[FINISH-LEG-SET-EARLY-1] every {LEG:<name>} in the draft names a spec leg (a row file's is step 5's, before
        the mint, as before)."""
        if os.environ.get(LEG_SET_VAR, "").strip().lower() == "off":
            self.say("· step %s: %s=off — the {LEG:<name>} set is not checked, said" % (step, LEG_SET_VAR))
            return
        missing = legs_missing([Path(self.s["draft"]).read_text(encoding="utf-8")], self.s.get("legs"))
        if missing:
            raise Red(step, "the draft names %s, but the spec has no leg %s — step 7 would refuse the brief "
                      "after the mint (\"keeps {LEG:…}\"); add the leg to the spec's legs or drop the placeholder; "
                      "nothing run or minted (FINISH-LEG-SET-EARLY-1)"
                      % (", ".join("{LEG:%s}" % n for n in missing), ", ".join(missing)))

    def kanban_precheck(self, step: str) -> None:
        """[FINISH-KANBAN-LINE-PRECHECK-1] the work copy's '## Kanban:' line names only rows this run mints ({ROWn})
        or --rows names; `backlog row N` stays prefire's (KROWS leaves it out too)."""
        if os.environ.get(KLINE_VAR, "").strip().lower() == "off":
            self.say("· step %s: %s=off — the Kanban line's rows are not checked before the mint, said"
                     % (step, KLINE_VAR))
            return
        pf = self.prefire_mod()
        m = pf._KANBAN_ROWS_LINE.search(self.copy.read_text(encoding="utf-8")[:pf._HEADER_CHARS])
        if not m:
            return                                              # no line: prefire's A1 says so
        backlog = set(pf._KROWS_BACKLOG.findall(m.group("text")))
        mine = set(self.dummies().values()) | set(self.given_rows or [])
        foreign = [r for r in pf.kanban_rows(self.copy) if r not in mine and r not in backlog]
        if foreign:
            n = len(self.s["rows"])
            raise Red(step, "the '## Kanban:' line names row(s) %s, which this run does not mint (it mints "
                      "{ROW1}…{ROW%d}%s) — step 7's KROWS refuses a row that is not READY, after the mint; name only "
                      "the rows this run mints on that line (a parent row by its ID, without its number); "
                      "nothing minted (FINISH-KANBAN-LINE-PRECHECK-1)"
                      % (", ".join(foreign), n, "; --rows %s" % ",".join(self.given_rows) if self.given_rows else ""))

    def rerender_check(self, dest: Path, nums: list) -> tuple:
        """[FINISH-RERENDER-SAME-ROWS-1] (ok, why): a --rows re-run may replace `dest` only when it is this finisher's
        own unedited render of the same brief and rows, not enqueued."""
        if os.environ.get(RERENDER_VAR, "").strip().lower() == "off":
            return False, " (%s=off)" % RERENDER_VAR
        if not self.given_rows:
            return False, ""
        try:
            rec = json.loads((self.work / RENDERED_NAME).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return False, " (no render of this finisher recorded in %s)" % (self.work / RENDERED_NAME)
        if rec.get("brief") != self.s["brief"] or rec.get("path") != str(dest) or rec.get("rows") != list(nums):
            return False, " (the recorded render is %s rows %s, not rows %s)" % (rec.get("path"), ", ".join(
                rec.get("rows") or []), ", ".join(nums))
        if _sha256_text(dest.read_text(encoding="utf-8")) != rec.get("sha256"):
            return False, " (the file changed since this finisher wrote it)"
        if self.s["brief"] in self.env.enqueued(self.orch):
            return False, " (%s is already enqueued)" % self.s["brief"]
        return True, ""

    def record_render(self, dest: Path, nums: list, text: str) -> None:
        """[FINISH-RERENDER-SAME-ROWS-1] what step 7 wrote; best effort, said when it cannot be written."""
        try:
            (self.work / RENDERED_NAME).write_text(json.dumps(
                {"brief": self.s["brief"], "path": str(dest), "rows": list(nums), "sha256": _sha256_text(text),
                 "at": datetime.now().isoformat(timespec="seconds")}) + "\n", encoding="utf-8")
        except OSError as e:
            self.say("· step 7 enqueue: render record not written (%s)" % e)

    # -- steps -----------------------------------------------------------------------------------------------------
    def step_deps(self) -> None:
        """[FINISH-DEPS-1] a dependency route's legs run on the dry tree's own, verified node_modules."""
        if os.environ.get(DEPS_VAR, "").strip().lower() == "off":
            self.say("· step 1 deps: %s=off — the dependency check skipped, said" % DEPS_VAR)
            return
        draft = self.s["draft"]
        declared = declares_dependency(Path(draft).read_text(encoding="utf-8"))
        locks = [p for p in patch_paths(self.s["patch"]) if p.rsplit("/", 1)[-1] in LOCKFILES]
        if not declared:
            if locks:
                raise Red("1 legs", "the patch changes %s but the draft carries no '## Dependency change:' line — a "
                          "dependency enters only by a George-approved exact line (OC-3, D-S7CORE51-18)"
                          % ", ".join(locks))
            return
        tree = self.s.get("deps_tree")
        if not tree:
            raise Red("1 legs", "the draft carries a '## Dependency change:' line but the spec names no deps_tree — the "
                      "legs would run on a linked node_modules without the package; build the dry tree's own with "
                      "`python3 scripts/lane_deps.py build <tree> --brief <draft>` and name it as deps_tree")
        log = self.work / "legs" / "deps.log"
        rc, out = self.py("deps", "scripts/lane_deps.py", "verify", str(tree), "--brief", draft, log="legs/deps.log")
        last = (out.strip().splitlines() or [""])[-1][:300]
        if rc != 0:
            raise Red("1 legs", "deps_tree %s not verified (lane_deps.py verify exit %d) — %s (log %s)"
                      % (tree, rc, last, log))
        self.say("· step 1 deps: %s" % last)

    def pins(self, brief: Path, log: str) -> Optional[dict]:
        """{class: [files]} of `prefire.py --pins <brief>` (uncapped); None, said, when it gives no list."""
        rc, out = self.py("pins", "prefire.py", "--pins", str(brief), log=log)
        if "=== " not in out:
            self.say("· prefire --pins gave no list (exit %d) — %s" % (rc, out.strip()[-160:]))
            return None
        return named_files(problem_lines(out))

    def step_guards(self) -> None:
        """[FINISH-GUARDS-FIRST-1] the repo's source-guard tests over this patch, before every other leg."""
        leg = self.s.get("guard_leg") or self.s.get("pin_leg")
        if self.no_legs or not (leg or self.short) or not self.previewed:
            return
        log = self.work / "legs" / "guards.log"
        ran = self.work / "legs" / "guards.files"                   # [FINISH-SHORT-PATH-1] what --no-legs reads
        ran.unlink(missing_ok=True)
        ran.with_name("guards.said").unlink(missing_ok=True)        # [SHORT-PATH-RESULT-1]
        log.unlink(missing_ok=True)                                 # a line of an earlier run is not this run's
        if self.short:                                              # [NO-OLD-TEST-BEFORE-QUEUE-1]
            self.say("· step 1 guards: short path — the source-guard tests are named for the route gate, none runs here")
            return
        if os.environ.get(GUARDS_VAR, "").strip().lower() == "off":
            self.say("· step 1 guards: %s=off — the source-guard tests run with the other legs only, said" % GUARDS_VAR)
            return
        brief = self.work / "guards" / self.s["brief"]
        brief.parent.mkdir(parents=True, exist_ok=True)
        brief.write_text(without_judged(self.copy.read_text(encoding="utf-8")), encoding="utf-8")
        got = self.pins(brief, "guards.out")
        if got is None:
            self.say("· step 1 guards: not listed, so not run first — the other legs run as before, said")
            return
        cwd = leg.get("cwd")
        files = sorted(f for f in set(got.get("GUARD", []) + got.get("SCANLIT", [])) if not _LIVE_TEST.search(f)
                       and (not cwd or self.env.is_file(os.path.join(str(cwd), f))))
        ran.parent.mkdir(parents=True, exist_ok=True)
        if not files:
            ran.write_text("", encoding="utf-8")
            ran.with_name("guards.said").write_text("0 files: no source-guard test covers what the patch changes", encoding="utf-8")
            self.say("· step 1 guards: no source-guard test covers what the patch changes")
            return
        began = time.time()
        rc, out = self.env.run("guards", ["bash", "-c", leg["cmd"].replace("{FILES}", " ".join(files))], cwd=cwd,
                               timeout=leg.get("timeout_s", 7200), log=log)
        if rc != 0:
            bad = self.failed_files(out, began, files)
            self.no_result_check("1 legs", "source guards", rc, out, log, bool(bad))
            raise Red("1 legs", "source guards first: exit %d on %d file(s) — %s; no other leg ran (log %s; "
                      "FINISH-GUARDS-FIRST-1)" % (rc, len(files), "red: " + ", ".join(bad) if bad else
                                                  "no failing file named in the log: " + (leg_summary(log) or "?"), log))
        ran.write_text("\n".join(files) + "\n", encoding="utf-8")
        ran.with_name("guards.said").write_text("%d files, exit 0 — %s" % (len(files), leg_summary(log)), encoding="utf-8")
        self.say("· step 1 guards: %d source-guard file(s) pass on the patched tree — %s" % (len(files), leg_summary(log)))

    def failed_files(self, out: str, since: float, asked: list) -> list:
        """The asked files a red names: in the leg's output, else in the lane's own leg logs written since."""
        if str(HERE) not in sys.path:
            sys.path.insert(0, str(HERE))
        import leg_env  # noqa: E402 — the one reader of a vitest / pytest red
        texts = [out]
        for p in sorted((self.work.parent / "legs").glob("*.log")):
            try:
                if p.stat().st_mtime >= since - 1:
                    texts.append(p.read_text(encoding="utf-8", errors="replace"))
            except OSError:
                continue
        named = [f for t in texts for f in leg_env.failing_files(t)]
        named += [f for l in out.splitlines() if l.startswith(leg_env.RED_SAID) for f in asked if f in l]
        return sorted({f for f in named if f in asked})

    def no_result_check(self, step: str, what: str, rc: int, out: str, log: Path, judged: bool = False) -> None:
        """[NO-VERDICT-NO-ATTEMPT-1] Blocked when this run ended without a result; its log is read too, and the lane's own logs of this
        leg (<lane>/legs/<name>*.log written since this finisher began), where the red stands that a leg.sh ended early never printed."""
        more, own = "", self.work.parent / "legs"
        name = what[4:] if what.startswith("leg ") else "pin" if what.startswith(("pin", "source", "run_leg")) else ""
        for p in [log] + sorted(own.glob(name + "*.log") if name else []):
            try:
                if p == log or p.stat().st_mtime >= self.born - 1:
                    more += p.read_text(encoding="utf-8", errors="replace") + "\n"
            except OSError:
                more += "Unhandled: %s cannot be read\n" % p if p != log else ""      # in doubt it is a red
        why = "" if judged else no_result(rc, out, more)
        if why:
            raise Blocked(step, "%s exit %d: %s — %s; run it again (log %s)" % (what, rc, why, NO_TRY, log))

    # -- [PREVIEW-NO-SPIN-1] ---------------------------------------------------------------------------------------
    def looked_at(self, moving: bool = True) -> str:
        """What a brief check looks at, as one sha256; '' when live main cannot be read (then nothing is kept).
        `moving=False`: without the queue and the board, which others move."""
        import hashlib
        try:
            repo, ref = self.target()
            tip = subprocess.run(["git", "-C", str(repo), "rev-parse", "--verify", "-q", ref], capture_output=True, text=True,
                                 timeout=30)
        except (Red, OSError, subprocess.SubprocessError, ImportError):
            return ""
        if tip.returncode != 0 or not _SHA40.match(tip.stdout.strip()):
            return ""
        h = hashlib.sha256()

        def put(name: str, data: bytes) -> None:
            h.update(("%s %d\n" % (name, len(data))).encode("utf-8") + data)
        put("main", tip.stdout.strip().encode())
        put("spec", json.dumps({k: v for k, v in self.s.items() if k != "spec_path"}, sort_keys=True, default=str).encode("utf-8"))
        put("patch", str(self.values.get("SHA")).encode())
        cwd = (self.s.get("pin_leg") or {}).get("cwd")
        files = [self.s["draft"], *self.s["rows"], self.s.get("ran") or "", str(self.orch / "prefire.py"), str(Path(__file__)),
                 os.path.expanduser(self.s.get("callset") or str(self.work.parent / "callset.txt")),
                 str(self.work.parent / "leg.sh"), os.path.join(str(cwd), ".sha") if cwd else ""]
        files += self.s["base_patches"]
        for f in files:
            try:
                put(f, Path(f).read_bytes() if f else b"")
            except OSError:
                put(f, b"(none)")
        def stamps(paths) -> bytes:
            out = []
            for p in sorted(paths):
                try:
                    s = p.stat()
                    out.append("%s %d %d" % (p, s.st_size, s.st_mtime_ns))
                except OSError:
                    out.append("%s gone" % p)
            return "\n".join(out).encode("utf-8", "replace")
        o = self.orch
        if moving:
            put("queue", stamps((o / "queue").glob("*.md")))
        put("checks", stamps([*o.glob("*.py"), *o.glob("*.json"), *(o / "config").glob("*"), *(o / "scripts").glob("*"),
                              *(o / "executor" / "hooks").glob("*.py")]))
        try:
            text = Path(self.s["draft"]).read_text(encoding="utf-8", errors="replace")
        except OSError:
            text = ""
        put("named", stamps({Path(os.path.expanduser(m)) for m in re.findall(r"(?:~|/home/[\w.-]+)/[\w./@+-]+[\w]", text)}))
        try:
            board = [p for g in ("SCP_Kanban_v0-*.md", "SCA_Bug_Registry_v1-*.md") for p in self.kdir().glob(g)]
        except Exception:                      # noqa: BLE001 — no board: the check itself says so
            board = []
        if moving:
            put("board", stamps(board))
        put("switches", " ".join("%s=%s" % kv for kv in sorted(os.environ.items()) if kv[0].startswith(("FINISH_", "PREFIRE_"))).encode())
        return h.hexdigest()

    def spin_check(self, key: str) -> None:
        """Red, with the lines of the last red, when that one looked at exactly this."""
        try:
            last = json.loads((self.work / SPIN_NAME).read_text(encoding="utf-8"))
            same, at, words, lines = last["key"] == key, last["at"], last["words"], list(last["lines"])
        except (OSError, ValueError, KeyError, TypeError):
            return
        if not key:
            return
        left = 0 if same else self.ten_minutes_left(last, [words, *lines])        # [PREVIEW-TEN-MINUTES-1]
        if not same and left <= 0:
            return
        if os.environ.get(SPIN_VAR, "").strip().lower() == "off":
            self.say("· step 0 preview: %s=off — the same brief on the same tree is looked at again, said" % SPIN_VAR)
            return
        for line in lines:
            self.say("    • %s" % line)
        if not same:
            raise Red("0 preview", "not looked at again: this brief on this tree was red at %s, not ten minutes ago, and only the "
                      "queue or the board has moved since (PREVIEW-TEN-MINUTES-1); it looks again from %s. %sIts reason: %s · To "
                      "have it looked at now: FINISH_PREVIEW_SPIN=off"
                      % (at, time.strftime("%H:%M:%S", time.localtime(self.env.now() + left)),
                         "Fix every line above, then run it. " if lines else "", words))
        raise Red("0 preview", "not looked at again: this brief on this tree was red at %s and nothing of it has changed "
                  "(PREVIEW-NO-SPIN-1). %sIts reason: %s · To have it looked at again as it is: FINISH_PREVIEW_SPIN=off"
                  % (at, "Fix every line above, then run it. " if lines else "", words))

    def ten_minutes_left(self, last: dict, said: list) -> float:
        """[PREVIEW-TEN-MINUTES-1] seconds in which the last red still answers for a brief and a tree that have not changed; 0 when
        they have, when the ten minutes are over, or when a line of that red is about the queue or the board."""
        try:
            left = TEN_MINUTES - (self.env.now() - float(last["t"]))
        except (KeyError, TypeError, ValueError):
            return 0
        if not 0 < left <= TEN_MINUTES or any(_OF_THE_BOARD.search(re.sub(r"\((?:full (?:report|list)|FINISH-)[^)]*\)", "", str(x))) for x in said):
            return 0
        return left if last.get("still") and last["still"] == self.still else 0

    def preview_red(self, key: str, reds: list, lines: list) -> None:
        """One red for all kinds found, the first kind's words first; kept for spin_check unless a line may change by itself."""
        words = str(reds[0]).split(": ", 1)[1]
        if len(reds) > 1:
            words += " · AND, to be fixed in the same go: " + " · ".join(str(r).split(": ", 1)[1] for r in reds[1:])
        lines = lines + [str(r).split(": ", 1)[1] for r in reds if getattr(r, "own_line", False)]
        try:
            if key and not any(_MAY_CHANGE.search(x) for x in [words, *lines]):
                (self.work / SPIN_NAME).write_text(json.dumps({"key": key, "still": self.still, "t": self.env.now(),
                                                               "at": datetime.now().isoformat(timespec="seconds"),
                                                               "words": words, "lines": lines}, ensure_ascii=False), encoding="utf-8")
        except OSError as e:
            self.say("· step 0 preview: this red is not kept (%s)" % e)
        raise Red("0 preview", words)

    # -- [NO-LEGS-RAN-RECORD-1] ------------------------------------------------------------------------------------
    def leg_set(self) -> list:
        return [[str(l.get("name")), str(l.get("cmd")), str(l.get("cwd") or ""), str(l.get("expect", "pass"))]
                for l in self.s.get("legs") or []]

    def patch_digests(self) -> list:
        out = []
        for p in [self.s["patch"], *self.s["base_patches"]]:
            try:
                out.append(hashlib.sha256(Path(os.path.expanduser(str(p))).read_bytes()).hexdigest())
            except OSError:
                out.append("unread")
        return out

    def forget_legs(self) -> None:
        """No earlier run's legs count from here on, however this run ends."""
        try:
            for name in ("patch.sha256", LEGS_RAN):
                (self.work / "legs" / name).unlink(missing_ok=True)
        except OSError as e:
            raise Red("1 legs", "the mark of the last leg run cannot be taken away (%s); nothing ran" % e)

    def write_legs(self, rec: dict) -> None:
        f = self.work / "legs" / LEGS_RAN
        try:
            f.parent.mkdir(parents=True, exist_ok=True)
            tmp = f.with_name(f.name + ".tmp")
            tmp.write_text(json.dumps(rec, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
            os.replace(tmp, f)
        except OSError as e:
            raise Red("1 legs", "what ran cannot be written down (%s)" % e)

    def read_legs(self) -> dict:
        """The record of the dry run whose legs --no-legs takes over; a Red when it does not carry this route as it is now."""
        f, again = self.work / "legs" / LEGS_RAN, " — run the legs again (NO-LEGS-RAN-RECORD-1)"
        try:
            rec = json.loads(f.read_text(encoding="utf-8"))
            well = rec["ended"] is True and all(type(r["exit"]) is int and (r["exit"] == 0) == (r["expect"] != "fail") for r in rec["ran"])
            ran, was = [[r["name"], r["cmd"], r["cwd"], r["expect"], str(r["said"])] for r in rec["ran"]], rec["legs"]
            patches, short = rec["patches"], rec["short"]
        except (OSError, ValueError, KeyError, TypeError) as e:
            raise Red("1 legs", "--no-legs, but %s does not say which legs ran (%s)%s" % (f, type(e).__name__, again))
        if not well:
            raise Red("1 legs", "--no-legs, but %s records a leg run that was cut off or did not end as expected%s" % (f, again))
        if was != self.leg_set():
            raise Red("1 legs", "--no-legs, but the legs that ran (%s) are not the spec's legs, commands and expectations now (%s)%s"
                      % (", ".join(str(l[0]) for l in was) or "none", ", ".join(l[0] for l in self.leg_set()), again))
        if short is not self.short:
            raise Red("1 legs", "--no-legs, but the dry run took the %s path and this run takes the %s one%s"
                      % (*(("short", "full") if short else ("full", "short")), again))
        if [r[:4] for r in ran] != [l for l in was if not short or l[0] in SHORT_LEGS]:
            raise Red("1 legs", "--no-legs, but %s does not hold every leg of the spec%s" % (f, again))
        now = self.patch_digests()
        if patches != now:
            why = self.other_tree(rec, patches, now)            # [SAME-TREE-1]
            if why:
                raise Red("1 legs", "--no-legs, but the patch or a base patch is not the one the legs ran on (%s)%s" % (why, again))
            self.say("· step 1 legs: the list of patches is another one, the tree is the same: the legs ran at %s, the build meets the "
                     "same files at live main; the record counts (SAME-TREE-1)" % rec["tree"]["base"][:8])
        return rec

    # -- [SAME-TREE-1] ---------------------------------------------------------------------------------------------
    def tree_at(self, base: str) -> Optional[dict]:
        """{base, top} of `base` + the base patches + the patch, or None: it cannot be told. Nothing is written into the repo."""
        try:
            repo, _ = self.target()
            rc, out = self.env.run("tree", ["bash", "-c", TREE_OF, "tree", str(repo), base, *self.s["base_patches"], self.s["patch"]],
                                   timeout=600)
            return tree_top(out) if rc == 0 else None
        except Exception:  # noqa: BLE001 — cannot be told
            return None

    def cut_at(self) -> Optional[str]:
        """The commit the legs' copy was cut at: its own `main <sha>`, else the spec's `base`; None when neither says it."""
        for leg in (self.s.get("run_leg"), self.s.get("pin_leg"), *(self.s.get("legs") or [])):
            cwd = (leg or {}).get("cwd")
            if not cwd:
                continue
            try:
                rc, out = self.env.run("cut-at", ["git", "-C", str(cwd), "log", "-1", "--format=%s"])
            except Exception:  # noqa: BLE001
                continue
            m = _ARCHIVE_SUBJECT.match(out.strip()) if rc == 0 else None
            if m:
                return m.group(1)
        return str(self.s.get("base") or "").strip() or None

    def leg_tree(self) -> Optional[dict]:
        base = self.cut_at()
        return self.tree_at(base) if base else None

    def aliens(self) -> list:
        """Briefs of this repo in the queue that land before this one and that the spec does not name; a brief or a daemon that cannot be
        read is one of them."""
        d = self.env.status(self.orch)
        if not isinstance(d, dict) or not d:
            return ["the queue's status cannot be read"]
        first = {str((d.get(k) or {}).get("file") or "") for k in ("current_batch", "side_batch")}
        own, known = self.s["brief"], {s.split("@")[0] for s in self.s["depends_on"]} | {Path(p).stem for p in self.s["base_patches"]}
        head = Path(self.s["draft"]).read_text(encoding="utf-8")
        mine, out = _QUEUE_REPO.search(head), []
        for p in sorted((self.orch / "queue").glob("*.md")):
            if p.name == own or p.stem in known or not (p.name < own or p.name in first):
                continue
            try:
                m = _QUEUE_REPO.search(p.read_text(encoding="utf-8", errors="replace"))
            except OSError:
                m = None
            if not (m and mine and m.group(1) != mine.group(1)):
                out.append(p.stem)
        return out

    def other_tree(self, rec: dict, was: list, now: list) -> str:
        """Why the record of another list of patches does not count; "" when the legs ran on the very tree the build meets."""
        if os.environ.get(SAME_TREE_VAR, "").strip().lower() == "off":
            return "%s=off, so the tree is not looked at" % SAME_TREE_VAR
        if not isinstance(was, list) or was[:1] != now[:1] or "unread" in now:
            return "the route's own patch is another one or cannot be read"
        tree = rec.get("tree")
        if not (isinstance(tree, dict) and isinstance(tree.get("top"), dict) and tree["top"] and tree.get("base")):
            return "the record does not say which tree they ran on"
        alien = self.aliens()
        if alien:
            return "in the queue before it and not named in the spec: %s" % ", ".join(alien[:4])
        meets = self.tree_at(self.target()[1])
        if meets is None:
            return "the tree it would meet now cannot be told: a patch does not apply, or main cannot be read"
        a, b = tree["top"], meets["top"]
        other = sorted(n for n in set(a) | set(b) if a.get(n) != b.get(n))
        return "the tree is another one: %s differ%s" % (", ".join(other[:6]), "s" if len(other) == 1 else "") if other else ""

    # -- [LIST-GUARDS-ONCE-1] --------------------------------------------------------------------------------------
    def one_leg(self) -> dict:
        return self.s.get("text_leg") or self.s.get("run_leg") or self.s.get("pin_leg") or {}

    def once_file(self, name: str) -> dict:
        try:
            d = json.loads((self.work / name).read_text(encoding="utf-8"))
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def keep_once(self, name: str, d: dict) -> None:
        try:
            self.work.mkdir(parents=True, exist_ok=True)
            (self.work / name).write_text(json.dumps(d, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        except OSError as e:
            self.say("· %s not kept (%s): a next run looks again" % (name, e))

    def lane_texts(self, out: str, since: float) -> list:
        """A leg's output and what the lane's own logs took of it since `since`."""
        texts = [out]
        for p in sorted((self.work.parent / "legs").glob("*.log")):
            try:
                if p.stat().st_mtime >= since - 1:
                    texts.append(p.read_text(encoding="utf-8", errors="replace"))
            except OSError:
                continue
        return texts

    def step_text_only(self, rec: dict) -> None:
        """The tests that only read the program's text, once for each build, on the patched tree."""
        if os.environ.get(TEXT_ONLY_VAR, "").strip().lower() == "off":
            self.say("· step 1 text-only: %s=off — the tests that only read the program's text do not run here, said" % TEXT_ONLY_VAR)
            return
        if any(r["name"] == TEXT_ONLY_LEG for r in rec["ran"]):
            self.say("· step 1 text-only: the spec's own leg `%s` ran them" % TEXT_ONLY_LEG)
            return
        leg = self.one_leg()
        cwd = leg.get("cwd")
        if not cwd or not self.env.exists(str(cwd)):
            self.say("· step 1 text-only: not listed: the spec names no patched tree that is there (%s), said" % (cwd or "no run_leg"))
            return
        if str(HERE) not in sys.path:
            sys.path.insert(0, str(HERE))
        import text_only_tests  # noqa: E402
        mine = patch_paths(self.s["patch"])
        try:
            files, _ = text_only_tests.listing(cwd, mine)
        except OSError as e:
            raise Blocked("1 text-only", "the patched tree cannot be read (%s); %s" % (e, NO_TRY))
        if not files:
            self.say("· step 1 text-only: this tree has no test that only reads the program's text")
            return
        key = _sha256_text(json.dumps([rec["patches"], (rec.get("tree") or {}).get("top"), files], sort_keys=True))
        kept = self.once_file(TEXT_ONLY_NAME)
        if kept.get("key") == key and rec.get("tree") and kept.get("said"):
            self.once["text"] = kept["said"]
            self.say("· step 1 text-only: ran once already for this patch on this tree (%s): %s" % (kept.get("at"), kept["said"]))
            return
        log, began = self.work / "legs" / "text-only.log", time.time()
        rc, out = self.env.run("text-leg", ["bash", "-c", leg["cmd"].replace("{FILES}", " ".join(files))], cwd=cwd,
                               timeout=leg.get("timeout_s", 3600), log=log)
        if rc != 0:
            texts = self.lane_texts(out, began)
            gaps, bad = list_gaps(texts, mine), self.failed_files(out, began, files)
            self.no_result_check("1 text-only", "the tests that only read the program's text", rc, out, log, bool(bad or gaps))
            for p, test in gaps:
                self.say("    • add %s to the list in %s, or mend what that test names in it" % (p, test))
            raise Red("1 text-only", "exit %d — %s (log %s; LIST-GUARDS-ONCE-1)" % (rc, "; ".join(
                "%s is missing from the list in %s" % g for g in gaps[:6]) or ("red: " + ", ".join(bad) if bad else
                                                                                 "no failing file named: " + (leg_summary(log) or "?")), log))
        said = "%d test files that only read the program's text, exit 0 — %s" % (len(files), leg_summary(log) or "passed")
        self.once["text"] = said
        self.keep_once(TEXT_ONLY_NAME, {"key": key, "said": said, "files": files, "at": datetime.now().isoformat(timespec="seconds")})
        self.say("· step 1 text-only: %s" % said)

    # -- [MERGED-TESTS-ONCE-1] -------------------------------------------------------------------------------------
    def merged_tests(self, repo: Path, ref: str) -> None:
        """Once for each: a test that came with a build merged since the cut and imports a file the patch changes."""
        if os.environ.get(MERGED_TESTS_VAR, "").strip().lower() == "off":
            self.say("· step 3 pin: %s=off — the tests of builds merged since the cut do not run here, said" % MERGED_TESTS_VAR)
            return
        base, mine, hits, live = self.cut_at(), patch_paths(self.s["patch"]), {}, []
        try:
            if not base:
                raise ValueError("neither the legs' tree nor the spec says at which commit the patch was cut")
            def git(*a):
                rc, out = self.env.run("merged", ["git", "-C", str(repo), *a])
                if rc != 0:
                    raise ValueError("git %s exit %d" % (a[0], rc))
                return out
            for f in sorted({l.strip() for l in git("log", "--format=", "--name-only", "%s..%s" % (base, self.main_sha)).splitlines()}):
                if not f or f in mine or not _TEST_FILE.search(f):
                    continue
                blob = git("ls-tree", self.main_sha, "--", f).split()
                if len(blob) < 3:
                    continue                                    # gone again
                if touches(imported(git("show", "%s:%s" % (self.main_sha, f)), f), mine):
                    (live.append(f) if _LIVE_TEST.search(f) else hits.update({f: blob[2]}))
        except Exception as e:  # noqa: BLE001
            self.say("· step 3 pin: the tests of builds merged since the cut: NOT READ (%s) — look yourself (MERGED-TESTS-ONCE-1)" % str(e)[:200])
            return
        if live:
            self.say("· step 3 pin: %d live-store test(s) that came with a build merged since the cut are left to the gate: %s" % (len(live), ", ".join(live[:6])))
        own, kept = self.patch_digests()[0], self.once_file(MERGED_NAME)
        seen = kept.get("ran") or {} if kept.get("patch") == own else {}
        todo = [f for f in hits if seen.get(f) != hits[f]]
        if hits and not todo:
            self.once["merged"] = kept.get("said") or ""
            self.say("· step 3 pin: the %d test(s) that came with builds merged since the cut ran already with this patch" % len(hits))
        if not todo:
            return
        leg = self.s.get("run_leg") or self.s.get("pin_leg")
        if not leg:
            raise Red("3 pin", "%d test file(s) came with builds merged since the patch was cut at %s and import what it changes: %s — "
                      "give the spec a run_leg, they run once before the queue (MERGED-TESTS-ONCE-1)" % (len(todo), base[:8], ", ".join(todo[:6])))
        self.fresh_tree_check(leg, repo, ref, todo)              # at live main, or re-cut there; else BLOCKED
        log = self.work / "legs" / "merged-tests.log"
        began = time.time()
        rc, out = self.env.run("merged-leg", ["bash", "-c", leg["cmd"].replace("{FILES}", " ".join(todo))], cwd=leg.get("cwd"),
                               timeout=leg.get("timeout_s", 3600), log=log)
        if rc != 0:
            self.absent_pin_files(leg, ref, todo, rc, out, log)
            bad = self.failed_files(out, began, todo)
            self.no_result_check("3 pin", "the tests of merged builds", rc, out, log, bool(bad))
            raise Red("3 pin", "a test that came with a build merged since the cut at %s is red with this patch: %s — exit %d, %s (log %s; "
                      "MERGED-TESTS-ONCE-1)" % (base[:8], ", ".join(bad or todo[:6]), rc, leg_summary(log) or "?", log))
        said = "%d test file(s) that came with builds merged since the cut and import what this patch changes, exit 0 — %s: %s" % (
            len(todo), leg_summary(log) or "passed", ", ".join(todo))
        self.once["merged"] = said
        self.keep_once(MERGED_NAME, {"patch": own, "ran": {**seen, **{f: hits[f] for f in todo if f in hits}}, "said": said})
        with self.ran.open("a", encoding="utf-8") as f:
            f.write("\n".join(todo) + "\n")
        self.say("· step 3 pin: %s (MERGED-TESTS-ONCE-1)" % said)

    def once_lines(self, step: str) -> None:
        """What ran beside the legs, written into the work copy's DRY RUN block (once each)."""
        words = {"text": "- Once before the queue (George 2026-12-27 09:38 ET, JT-2): ", "merged": "- Once before the queue (George 2026-12-30 "
                 "10:47 ET, D-S7CORE101-07): "}
        text = self.copy.read_text(encoding="utf-8")
        add = [words[k] + v for k, v in self.once.items() if v and words[k] + v not in text]
        if not add:
            return
        new = with_dry_lines(text, add)
        if new is None:
            self.say("· step %s: the brief has no '## DRY RUN (pasted)' block to say in: %s" % (step, " | ".join(add)[:300]))
            return
        self.copy.write_text(new, encoding="utf-8")

    # -- [PREDECESSOR-RETIRED-1] -----------------------------------------------------------------------------------
    def was_queued(self) -> str:
        """Where the queue has seen this brief's name, or ""."""
        name = self.s["brief"]
        for p in [self.orch / "queue" / name, *sorted((self.orch / "queue").glob("**/" + name))]:
            if p.exists():
                return str(p)
        if name in self.env.enqueued(self.orch):
            return "state/queue-enqueued.json"
        log = next(iter(sorted((self.orch / "logs").glob("*/orch-%s-[0-9]*.log" % Path(name).stem))), None)
        return str(log) if log else ""

    def draft_before_mint(self) -> None:
        """A file of this name in briefs_dir, looked at before the rows are minted (step 7 met it after)."""
        dest = Path(self.s["briefs_dir"]) / self.s["brief"]
        if self.given_rows or os.environ.get(RETIRE_VAR, "").strip().lower() == "off" or not dest.exists():
            return
        if self.once_file(RENDERED_NAME).get("path") == str(dest):
            return                                              # this finisher's own render: step 7 judges it, as before
        seen = self.was_queued()
        if seen:
            raise Red("7 enqueue", "%s exists with other text — a re-cut gets its own name; looked at before the mint, nothing minted (%s)"
                      % (dest, seen))
        to = dest.with_name("%s.never-queued-%s" % (dest.name, datetime.now().strftime("%Y%m%d%H%M%S")))
        if self.dry:
            self.say("· step 5 mint: %s lies there and was never queued; a full run sets it aside (PREDECESSOR-RETIRED-1)" % dest)
            return
        os.rename(dest, to)
        self.say("· step 5 mint: %s lay there and was never queued: set aside as %s (PREDECESSOR-RETIRED-1)" % (dest, to.name))

    def retire_first_cut(self, nums: list) -> None:
        """The parked brief of the cut before this one goes to _superseded with its reason. Never a red: the brief is in the queue."""
        if os.environ.get(RETIRE_VAR, "").strip().lower() == "off":
            return
        try:
            pf, own = self.prefire_mod(), Path(self.s["briefs_dir"]) / self.s["brief"]
            tray, to = self.orch / "queue" / "held" / "parked", self.orch / "queue" / "held" / "_superseded"
            rows, named = set(pf.kanban_rows(own)) | set(nums), {str(s).split("@")[0] for s in self.s.get("supersedes") or []}
            for p in sorted(tray.glob("*.md")) if tray.is_dir() else []:
                its = set(pf.kanban_rows(p))
                if p.name == own.name or pf.queue_header(p).get("repo") != pf.queue_header(own).get("repo") or not (
                        p.stem in named or (its and its <= rows)):
                    continue
                to.mkdir(parents=True, exist_ok=True)
                if (to / p.name).exists():
                    self.say("· step 7 enqueue: %s lies in %s already: the parked one stays where it is, move it by hand" % (p.name, to))
                    continue
                reason = p.with_suffix(".reason")
                old = reason.read_text(encoding="utf-8", errors="replace").rstrip("\n") if reason.exists() else "%s: no reason was kept" % p.name
                (to / reason.name).write_text("%s\n%s %s: %s%s, its next cut, which lies in the queue; moved by the finisher "
                                              "(PREDECESSOR-RETIRED-1). It still counts as an attempt.\n"
                                              % (old, datetime.now().isoformat(timespec="seconds"), p.name, SUPERSEDED_MARK, own.stem), encoding="utf-8")
                os.rename(p, to / p.name)
                reason.unlink(missing_ok=True)
                self.say("· step 7 enqueue: the first cut %s went from queue/held/parked to queue/held/_superseded with its reason "
                         "(rows %s; PREDECESSOR-RETIRED-1)" % (p.name, ", ".join(sorted(its)) or "named in `supersedes`"))
        except Exception as e:  # noqa: BLE001 — the second cut is in the queue
            self.say("· step 7 enqueue: the first cut was not moved (%s: %s): move it by hand, else the queue may wait for it" % (type(e).__name__, e))

    def step_legs(self) -> None:
        if not self.no_legs:
            self.forget_legs()
        self.leg_set_check("1 legs")                                # [FINISH-LEG-SET-EARLY-1]
        self.step_deps()                                            # [FINISH-DEPS-1]
        self.step_guards()                                          # [FINISH-GUARDS-FIRST-1]
        legs = self.s.get("legs") or []
        began = time.time()                                         # [RED-BY-ASSERTION-1]
        if self.no_legs or not legs:
            self.say("· step 1 legs: skipped (%s), said" % ("--no-legs" if self.no_legs else "the spec names no leg"))
        later = [l["name"] for l in legs if self.short and l["name"] not in SHORT_LEGS]      # [FINISH-SHORT-PATH-1]
        if later and not self.no_legs:
            self.say("· step 1 legs: short path — left to the route gate: %s" % ", ".join(later))
        rec = {"legs": self.leg_set(), "patches": self.patch_digests(), "short": self.short, "ran": [], "ended": False}
        tree = self.leg_tree() if legs and not self.no_legs else None                         # [SAME-TREE-1]
        for leg, (name, cmd, cwd, expect) in [] if self.no_legs else zip(legs, rec["legs"]):
            if leg["name"] in later:
                continue
            log = self.work / "legs" / ("%s.log" % leg["name"])
            rc, out = self.env.run("leg", ["bash", "-c", leg["cmd"]], cwd=leg.get("cwd"),
                                   timeout=leg.get("timeout_s", 3600), log=log)
            rec["ran"].append({"name": name, "cmd": cmd, "cwd": cwd, "expect": expect, "exit": rc, "said": leg_summary(log)})
            self.write_legs(rec)                                    # [NO-LEGS-RAN-RECORD-1] before it is judged
            self.no_result_check("1 legs", "leg %s" % leg["name"], rc, out, log)
            want_fail = leg.get("expect", "pass") == "fail"
            summary = leg_summary(log) or (out.strip().splitlines() or [""])[-1][:200]
            if (rc == 0) == want_fail:
                raise Red("1 legs", "leg %s exit %d, expected %s — %s (log %s)"
                          % (leg["name"], rc, "non-zero (the RED leg)" if want_fail else "0", summary, log))
            if want_fail:
                self.red_reason_check(leg["name"], out, began)          # [RED-BY-ASSERTION-1]
            self.say("· step 1 legs: %s exit %d ok — %s" % (leg["name"], rc, summary))
        mark = self.work / "legs" / "patch.sha256"                  # [FINISH-NO-LEGS-SAME-PATCH-1]
        if legs and not self.no_legs:
            if rec["patches"] != self.patch_digests():
                raise Red("1 legs", "the patch or a base patch changed while the legs ran — run the legs again")
            rec["tree"] = tree if tree and tree == self.leg_tree() else None                  # a copy cut anew in between: not told
            self.step_text_only(rec)                                                          # [LIST-GUARDS-ONCE-1]
            rec["once"] = dict(self.once)
            rec["ended"] = True
            self.write_legs(rec)
            mark.parent.mkdir(parents=True, exist_ok=True)
            mark.write_text(self.patch_sha() + (" short" if self.short else "") + "\n", encoding="utf-8")
        elif legs:
            try:
                ran_on = mark.read_text(encoding="utf-8").strip()
            except OSError:
                raise Red("1 legs", "--no-legs, but %s records no leg run — run the legs" % mark)
            if not mark.with_name(LEGS_RAN).exists():               # [NO-LEGS-RAN-RECORD-1] a dry run made before the record was
                raise Blocked("1 legs", "this dry run is older than the finisher and holds no %s, so which legs ran cannot be told: "
                              "run finish.sh dry; no try used" % LEGS_RAN)
            if ran_on.endswith(" short"):                           # [FINISH-SHORT-PATH-1]
                if not self.short:
                    raise Red("1 legs", "--no-legs, but the dry run took the short path and this route needs the full set (%s)"
                              " — run the legs" % self.short_why)
                ran_on = ran_on[:-len(" short")]
            now = self.patch_sha()
            if ran_on != now:
                raise Red("1 legs", "--no-legs, but the legs ran on patch %s and the patch is now %s — run the legs "
                          "again on this patch" % (ran_on[:8], now[:8]))
            rec = self.read_legs()
            self.once.update({k: v for k, v in (rec.get("once") or {}).items() if isinstance(v, str)})
        self.legs_ran = rec["ran"]
        said = {r["name"]: r["said"] for r in self.legs_ran}
        for leg in legs:
            self.values["LEG:%s" % leg["name"]] = SHORT_NOT_RUN if leg["name"] in later else said.get(leg["name"], "")

    def red_reason_check(self, name: str, out: str, began: float) -> None:
        """[RED-BY-ASSERTION-1] a RED leg counts by the tests that ran and failed on an assertion."""
        if os.environ.get(RED_REASON_VAR, "").strip().lower() == "off":
            self.say("· step 1 legs: %s=off — why the RED leg failed is not asked, said" % RED_REASON_VAR)
            return
        if str(HERE) not in sys.path:
            sys.path.insert(0, str(HERE))
        import red_reason  # noqa: E402
        texts = [out]
        for p in sorted((self.work.parent / "legs").glob("red*.log")):
            try:
                if p.stat().st_mtime >= began - 1:
                    texts.append(p.read_text(encoding="utf-8", errors="replace"))
            except OSError:
                continue
        got = red_reason.read(texts)
        if not got["read"]:
            self.say("· step 1 legs: %s — why it failed cannot be read from its logs, said (RED-BY-ASSERTION-1)" % name)
            return
        words = red_reason.words(got)
        if got["asserted"] or self.s.get("red_ok"):
            self.say("· step 1 legs: %s failed for the right reason: %s%s" % (name, words, "" if got["asserted"] else
                                                                             " — goes on, the spec's red_ok: %s" % self.s["red_ok"]))
            return
        raise Red("1 legs", "leg %s failed, but no test of it ran and failed on an assertion: %s — it does not show the fault; "
                  "write a case that loads without the patch and fails on what it asserts, or say in the spec's `red_ok` why "
                  "there can be none (RED-BY-ASSERTION-1, D-S7CORE98-44)" % (name, words))

    def patch_sha(self) -> str:
        sha = self.env.run("sha", ["sha256sum", self.s["patch"]])[1].split()[:1]
        if not sha or len(sha[0]) != 64:
            raise Red("1 legs", "patch %s unreadable (sha256sum)" % self.s["patch"])
        return sha[0]

    def stage(self, words: str) -> None:
        """[LANE-STRANDED-LINE-1] one JSON line in stage_log + one session-log line; never raises."""
        if os.environ.get(STAGES_VAR, "").strip().lower() == "off" or not self.s.get("stage_log"):
            return
        now = datetime.now()
        lane, brief = lane_of(self.s), self.s["brief"]
        try:
            with open(self.s["stage_log"], "a", encoding="utf-8") as f:
                f.write(json.dumps({"at": now.isoformat(timespec="seconds"), "lane": lane, "brief": brief,
                                    "stage": words, "work": str(self.work)}) + "\n")
            if self.s.get("session_log"):
                with open(self.s["session_log"], "a", encoding="utf-8") as f:
                    f.write("- %s ET finish_route %s %s: %s\n" % (now.strftime("%H:%M"), lane,
                                                                  re.sub(r"\.md$", "", brief), words))
        except OSError as e:
            self.say("· stage %s not recorded (%s)" % (words, e))

    def stop_check(self, step: str) -> None:
        """[FINISH-STOP-MARKER-1] a STOP marker present ⇒ Red; nothing (more) minted or enqueued."""
        for m in self.s["stop_markers"]:
            if self.env.exists(m):
                raise Red(step, "STOP marker %s is present — stand down; nothing (more) minted or enqueued (rule #32)"
                          % m)

    def row_claim_check(self) -> None:
        """[ROW-CLAIM-LOCK-1] (Kanban 2647) rows given by --rows that another lane's ROWS file claims: BLOCKED before any leg, exit 3,
        nothing judged and no try used. The seat's claim for this bundle folder, an older cut's and a stopped lane's are no other lane's
        (row_claim.same_work). A lane that handed over, or a brief of another lane that names one, is said; so are claims that cannot be read."""
        if not self.given_rows or os.environ.get("FINISH_ROW_CLAIM", "").strip().lower() == "off":
            return
        lane = self.work.parent
        try:
            if str(HERE) not in sys.path:
                sys.path.insert(0, str(HERE))
            import row_claim  # noqa: E402
            taken = row_claim.other(lane, self.given_rows) if lane.name.startswith("lane-") else {}
        except Exception as e:  # noqa: BLE001
            self.say("· step 0 rows: whose rows these are was not read (%s: %s)" % (type(e).__name__, e))
            return
        hard = {r: w for r, w in taken.items() if row_claim.refuses(w)}
        for r, w in taken.items():
            if r not in hard:
                self.say("· step 0 rows: row %s is named by %s too, said" % (r, w))
        if hard:                          # these words are the ones finish.sh already reads as "no attempt" (FINISH-WAIT-NOT-ATTEMPT-1)
            raise Blocked("0 rows", "another lane goes first, nothing minted: %s — one row, one lane: settle it with that lane; its seat writes "
                          "`row_claim.py claim <its folder> <row> --for %s` when this is its bundle folder, or `free` (ROW-CLAIM-LOCK-1)"
                          % (" · ".join("row %s is with %s" % kv for kv in hard.items()), lane.name))

    def prepare(self) -> None:
        """The work copy: the draft (Depends-on written) with dummy rows and the patch sha filled in."""
        text = Path(self.s["draft"]).read_text(encoding="utf-8")
        for v in self.dummies().values():
            if re.search(r"(?<!\d)%s(?!\d)" % v, text):
                raise Red("2 autofill", "the draft already holds %s (a dummy row number); rename it" % v)
        sha = self.env.run("sha", ["sha256sum", self.s["patch"]])[1].split()[:1]
        if not sha or len(sha[0]) != 64:
            raise Red("2 autofill", "patch %s unreadable (sha256sum)" % self.s["patch"])
        self.values.update({"SHA": sha[0], "SHA8": sha[0][:8]})
        if self.s.get("base"):                                  # the sha the legs ran at; else live main (step 3)
            self.values["BASE7"] = str(self.s["base"])[:7]
        self.values.update(self.dummies())
        text = with_depends(fill(text, self.values), self.s["depends_on"])
        self.copy.parent.mkdir(parents=True, exist_ok=True)
        self.copy.write_text(text, encoding="utf-8")
        if self.short:                                          # [FINISH-SHORT-PATH-1] no older test ran
            self.s["ran_leg"], self.s["ran_result"], ran = "source-guard", "passed", []
        else:
            ran = Path(self.s["ran"]).read_text(encoding="utf-8").split() if self.s.get("ran") else []
        self.ran.write_text("\n".join(ran) + "\n", encoding="utf-8")

    def autofill(self, step: str) -> list:
        """brief_autofill --write on the work copy; Red on rc 2 or a non-prefire ✗; returns its TO REVIEW files."""
        result = self.s.get("ran_result") or self.values.get("LEG:%s" % self.s["ran_leg"]) or "passed"
        rc, out = self.py("autofill", "scripts/brief_autofill.py", str(self.copy), "--write", "--ran", str(self.ran),
                          "--leg", self.s["ran_leg"], "--result", result, log="autofill.out")
        if rc == 2:
            raise Red(step, "brief_autofill exit 2 — %s" % out.strip()[-200:])
        other = [l for l in out.splitlines() if l.startswith("✗ ") and not l.startswith("✗ prefire:")]
        if other:
            raise Red(step, "brief_autofill: %s" % " | ".join(other)[:400])
        for l in out.splitlines():
            if l.startswith("· ") and not l.startswith("· DRAFT") and "prefire" not in l:
                self.say("  %s" % l)
        return [l.split(" — ")[0][len("TO REVIEW: "):] for l in out.splitlines() if l.startswith("TO REVIEW: ")]

    def step_preview(self) -> None:
        """[FINISH-PREVIEW-1] step 0: `prefire.py --draft` on the prepared work copy before any leg runs."""
        if os.environ.get(PREVIEW_VAR, "").strip().lower() == "off":
            self.say("· step 0 preview: skipped (%s=off), said" % PREVIEW_VAR)
            return
        self.prepare()
        key, self.still = self.looked_at(), self.looked_at(moving=False)    # [PREVIEW-NO-SPIN-1], [PREVIEW-TEN-MINUTES-1]
        self.spin_check(key)
        reds: list = []
        self.stacked_check("0 preview")
        rc, out = self.py("preview", "prefire.py", "--draft", str(self.copy), log="preview.out")
        if "=== " not in out:
            raise Red("0 preview", "prefire --draft gave no report (exit %d) — %s" % (rc, out.strip()[-200:]))
        text, legs = preview_split(out)
        text, legs = self.preview_inputs(text, legs)                  # [FINISH-PREVIEW-INPUTS-1]
        legs = self.preview_gate_tests(legs)                          # [FINISH-SHORT-PATH-1]
        author, legs = self.preview_author(legs)                      # [FINISH-PREVIEW-AUTHOR-LINES-1]
        if legs:
            self.say("· step 0 preview: the legs and autofill must cover %d line(s) — %s"
                     % (len(legs), class_counts(legs)))
            for line in legs:
                self.say("    · %s" % line[:240])
        if author:
            self.say("· step 0 preview: %d line(s) only the author can write — %s; write each in the draft now (SITSTR: a "
                     "'not affected' or grant line naming the test under '## RULE #8'; MOUNT: run the test on the patched "
                     "tree and name it in '## DRY RUN (pasted)'; `python3 prefire.py --pins <brief>` lists every one)"
                     % (len(author), class_counts(author)))
            for line in author:
                self.say("    • %s" % line[:400])
        late = [] if self.short else self.preview_calls_sit(legs)     # [FINISH-PREVIEW-CALLS-SIT-1]
        for line in late:
            self.say("    • %s" % line)
        if text:
            for line in text:
                self.say("    • %s" % line[:240])
            if {problem_class(l) for l in text} & set(STUB_CLASSES):           # [FINISH-STUB-HINT-1]
                self.say("    → `python3 scripts/brief_autofill.py %s --stubs --write` writes a TODO-REASON stub where "
                         "each OPX-1 / ASK / SMOKE line is owed; fill each, then re-run" % self.s["draft"])
            reds.append(Red("0 preview", "%d problem(s) in the brief's own words no leg can fix — %s; fix the draft before the "
                            "legs run (full report %s)" % (len(text) + len(author), class_counts(text + author),
                                                           self.work / "preview.out")))
        elif author:
            reds.append(Red("0 preview", "%d author-only line(s) no leg or autofill writes — %s; write them before the legs run "
                            "(FINISH-PREVIEW-AUTHOR-LINES-1; full report %s)"
                            % (len(author), class_counts(author), self.work / "preview.out")))
        if late:
            reds.append(Red("0 preview", "%d CALLS / SIT line(s) that would go red after the legs — %s; fix the draft before the "
                            "legs run (FINISH-PREVIEW-CALLS-SIT-1; full list %s)"
                            % (len(late), class_counts(late), self.work / "preview.out")))
        for check in (self.leg_set_check, self.kanban_precheck):      # [FINISH-LEG-SET-EARLY-1], [FINISH-KANBAN-LINE-PRECHECK-1]
            try:
                check("0 preview")
            except Red as e:                                          # [PREVIEW-NO-SPIN-1] said with the others, not after them
                e.own_line = True
                reds.append(e)
        if reds:
            self.preview_red(key, reds, text + author + late)
        self.say("· step 0 preview: ok — no problem in the brief's own words; %d line(s) for the legs" % len(legs))
        self.previewed = True

    def merged_since(self) -> None:
        """[MERGED-SINCE-CUT-1] what was merged since the patch was cut, one line each, to be read. It never holds anything."""
        def git(where, *a) -> str:
            r = subprocess.run(["git", "-C", str(where), *a], capture_output=True, text=True, errors="replace", timeout=60)
            if r.returncode != 0:
                raise ValueError((r.stderr.strip().splitlines() or ["git exit %d" % r.returncode])[-1])
            return r.stdout.strip()
        try:
            repo, ref = self.target()
            base = str(self.s.get("base") or "").strip()
            if not base:
                cwd = (self.s.get("pin_leg") or {}).get("cwd")
                m = _ARCHIVE_SUBJECT.match(git(cwd, "log", "-1", "--format=%s")) if cwd else None
                if not m:
                    raise ValueError("the spec names no `base`, and pin_leg's tree does not say its own")
                base = m.group(1)
            out = git(repo, "log", "--first-parent", "--date=format:%Y-%m-%d %H:%M", "--format=%h %cd  %s", "%s..%s" % (base, ref))
        except (Red, OSError, subprocess.SubprocessError, ImportError, ValueError) as e:
            self.say("· merged since the patch was cut: NOT READ (%s) — look yourself (MERGED-SINCE-CUT-1)" % str(e)[:200])
            return
        lines = [l for l in out.splitlines() if l.strip()]
        self.say("· merged since the patch was cut at %s: %s (MERGED-SINCE-CUT-1)"
                 % (base[:8], "%d, read them" % len(lines) if lines else "nothing"))
        for l in lines:
            self.say("    · %s" % l[:240])

    def overlap_check(self) -> None:                     # [FINISH-OVERLAP-FIRST-1] L-926
        """A lane with more test minutes behind it that changes one of this patch's files goes first: BLOCKED, nothing
        minted (scripts/patch_overlap.py). A dry run says it and goes on."""
        try:
            if str(HERE) not in sys.path:
                sys.path.insert(0, str(HERE))
            import patch_overlap  # noqa: E402
            say, wait = patch_overlap.verdict(self.s["spec_path"], self.s["orch_dir"])
        except Exception as e:  # noqa: BLE001 — said, holds nothing
            self.say("· shared files with other lanes not looked at (%s: %s)" % (type(e).__name__, e))
            return
        for line in say:
            self.say("· shared files: %s (FINISH-OVERLAP-FIRST-1)" % line)
        if not wait:
            return
        if self.dry:
            self.say("· shared files: a full run would wait — %s (FINISH-OVERLAP-FIRST-1)" % wait)
            return
        raise Blocked("5 mint", "another lane goes first, nothing minted: %s — run again when it is merged, or say why not "
                      "in the spec's `overlap_ok` (FINISH-OVERLAP-FIRST-1)" % wait)

    # -- [FINISH-SHORT-PATH-1] -------------------------------------------------------------------------------------
    @staticmethod
    def words(path: Path) -> list:
        try:
            return path.read_text(encoding="utf-8").split()
        except OSError:
            return []

    def path_check(self) -> None:
        """Which path this route takes before the queue. Only a spec that asks for the short one is judged; every doubt is
        the full set."""
        asked = self.s.get("pre_queue")
        if asked is None:
            return
        why = ""
        if asked != "short":
            why = "pre_queue is %r, not \"short\"" % (asked,)
        elif SHORT_LEG not in [l.get("name") for l in self.s.get("legs") or []]:
            why = "the spec has no `%s` leg" % SHORT_LEG
        elif not self.s.get("preview"):
            why = "the spec has no preview, so the older tests cannot be named for the gate"
        elif os.environ.get(PREVIEW_VAR, "").strip().lower() == "off":
            why = "%s is off" % PREVIEW_VAR
        if not why:
            if str(HERE) not in sys.path:
                sys.path.insert(0, str(HERE))
            import pre_queue  # noqa: E402
            try:
                draft = Path(self.s["draft"]).read_text(encoding="utf-8")
                texts = [draft] + [Path(r).read_text(encoding="utf-8") for r in self.s["rows"]]
            except OSError as e:
                why = "the brief or a row file cannot be read (%s)" % e
            else:
                m = re.search(r"^#!queue\b.*?\brepo=(\S+)", draft, re.MULTILINE)
                self.short, why = pre_queue.verdict(m.group(1) if m else None, [self.s["patch"], *self.s["base_patches"]],
                                                    texts, self.s.get("full_set"))
        self.short_why = why
        self.say("· pre-queue path: %s — %s (FINISH-SHORT-PATH-1)" % ("SHORT, type check and the route's own tests" if self.short
                                                                     else "FULL", why))

    def preview_gate_tests(self, legs: list) -> list:
        """The short path's gate tests, collected at step 0: each file a PIN / CALLS / MOUNT line names, the spec's `ran`
        file and the callset. Returns the lines still to be shown."""
        if not self.short:
            return legs
        rc, out = self.py("pins", "prefire.py", "--pins", str(self.copy), log="pins.out")
        if "=== " not in out:
            raise Red("0 preview", "the short path names its other tests from `prefire --pins`, which gave no list (exit %d)"
                      " (FINISH-SHORT-PATH-1)" % rc)
        named = [m.group(2) for m in map(_SHORT_NAMED.match, problem_lines(out)) if m]
        callset = Path(os.path.expanduser(self.s.get("callset") or str(self.work.parent / "callset.txt")))
        pinset = self.words(Path(self.s["ran"])) if self.s.get("ran") else []
        files = list(dict.fromkeys(named + pinset + self.words(callset)))
        cwd = (self.s.get("pin_leg") or {}).get("cwd")
        gone = [f for f in files if cwd and not self.env.is_file(os.path.join(str(cwd), f))]
        if gone:
            raise Red("0 preview", "%d test file(s) named for the gate are not in %s: %s (FINISH-SHORT-PATH-1)"
                      % (len(gone), cwd, ", ".join(gone[:6])))
        (self.work / "gate-tests.txt").write_text("\n".join(files) + "\n", encoding="utf-8")
        self.say("· step 0 preview: short path — %d test file(s) named for the route gate" % len(files))
        return [l for l in legs if problem_class(l) not in ("PIN", "SCANLIT", "GUARD", "CALLS", "MOUNT")]

    def name_gate_tests(self, step: str, files: list) -> None:
        """Writes each file the lane did not run into the work copy: RULE #8, the DRY RUN block and `## GATE TESTS`."""
        ran = set(self.ran.read_text(encoding="utf-8").split())
        self.gate_tests = [f for f in dict.fromkeys(self.gate_tests + files) if f not in ran]
        text = self.copy.read_text(encoding="utf-8")
        i = text.find("\n" + GATE_TESTS_HEAD)
        text = (text[:i] if i >= 0 else text).rstrip("\n") + "\n"
        said = "- Pre-queue path: short"
        text = "\n".join(l for l in text.split("\n") if not l.startswith(said) and "— for the route gate: " not in l)
        # [SHORT-PATH-RESULT-1] prefire wants a result: each leg that really ran, its exit and what its log counted
        got = "; ".join("%s exit %d%s%s" % (r["name"], r["exit"], ", as it must" if r["expect"] == "fail" else "",
                                            " — " + r["said"] if r["said"] else "") for r in self.legs_ran)
        n = len(self.older_ran)
        older = ("no older test but those a line below names" if self.once else "no older test") if not n else "no other older test; %s older safety check%s ran: %s" % (
            "one" if n == 1 else n, "" if n == 1 else "s", ", ".join(self.older_ran))
        dry = [said + " (George 2026-12-25 09:57 ET \"q98-15 yes\", D-S7CORE98-09): the type check and the route's own new tests "
               "ran, %s (%s); scripts/pre_queue.py read the patch: %s." % (older, got, self.short_why)]
        if self.gate_tests:
            dry.append(said + ", for the route gate and not run here: %s." % ", ".join("`%s`" % f for f in self.gate_tests))
        text = with_dry_lines(text, dry)
        if text is None:
            raise Red(step, "the short path must say what did not run, and the brief has no '## DRY RUN (pasted)' block")
        if self.gate_tests:
            rows = text.split("\n")
            at = next((k for k, l in enumerate(rows) if re.match(r"^##[ \t]+RULE #8\b", l)), None)
            if at is None:
                raise Red(step, "the brief has no '## RULE #8' section to name the gate's tests under")
            rows[at + 1:at + 1] = ["- `%s` — for the route gate: it runs there on the patched tree, not before the queue" % f
                                   for f in self.gate_tests]
            text = "\n".join(rows).rstrip("\n") + "\n\n" + GATE_TESTS_HEAD + "\n" + \
                "".join("- `%s`\n" % f for f in self.gate_tests)
        self.copy.write_text(text, encoding="utf-8")
        self.say("· step %s: short path — %d test file(s) named for the route gate" % (step, len(self.gate_tests)))

    def preview_author(self, legs: list) -> tuple:
        """[FINISH-PREVIEW-AUTHOR-LINES-1] (author-only lines, the other leg lines); prints the CALLS lines to name."""
        if os.environ.get(PREVIEW_AUTHOR_VAR, "").strip().lower() == "off":
            if any(problem_class(l) in PREVIEW_AUTHOR + PREVIEW_NAME_NOW for l in legs):
                self.say("· step 0 preview: %s=off — SITSTR / MOUNT lines stay leg lines, said" % PREVIEW_AUTHOR_VAR)
            return [], legs
        name_now = [l for l in legs if problem_class(l) in PREVIEW_NAME_NOW]
        if name_now:
            self.say("· step 0 preview: name these now — %s (autofill clears only some)" % class_counts(name_now))
        return ([l for l in legs if problem_class(l) in PREVIEW_AUTHOR],
                [l for l in legs if problem_class(l) not in PREVIEW_AUTHOR])

    def preview_calls_sit(self, legs: list) -> list:
        """[FINISH-PREVIEW-CALLS-SIT-1] the CALLS and SIT lines that would go red after the legs, one per file; writes
        the CALLS files no leg runs into the lane's callset."""
        leg = self.s.get("pin_leg")
        if not leg or not {problem_class(l) for l in legs} & {"PIN", "SCANLIT", "GUARD", "CALLS"}:
            return []
        if os.environ.get(PREVIEW_AUTHOR_VAR, "").strip().lower() == "off":
            self.say("· step 0 preview: %s=off — the callset and the SIT files are not checked, said" % PREVIEW_AUTHOR_VAR)
            return []
        got = self.pins(self.copy, "pins.out") if any(" — (+" in l for l in legs) else named_files(legs)
        if got is None:
            return []
        ran = set(self.ran.read_text(encoding="utf-8").split())
        hits = {f for k in ("PIN", "SCANLIT", "GUARD") for f in got.get(k, [])}
        out = []
        calls = got.get("CALLS", [])
        callset = Path(os.path.expanduser(self.s.get("callset") or str(self.work.parent / "callset.txt")))
        have = callset.read_text(encoding="utf-8").split() if callset.is_file() else []
        lacking = [f for f in calls if f not in ran and f not in have]
        if lacking:
            callset.write_text("\n".join(have + lacking) + "\n", encoding="utf-8")
            self.say("· step 0 preview: %d CALLS file(s) written into %s" % (len(lacking), callset))
        run_by = any("callset" in str(l.get("cmd")) for l in self.s.get("legs") or [])
        for f in calls:
            why = []
            if f in lacking:
                why.append("the callset lacked it (now written there)")
            if f not in ran and not run_by:
                why.append("no spec leg runs the callset: add one (`leg.sh callset`)")
            if f not in hits:                                          # autofill writes RULE #8 lines for hits only
                why.append("name it in '## DRY RUN (pasted)'")
            if why:
                out.append("CALLS ❌ %s — %s" % (f, "; ".join(why)))
        sit = sorted(f for f in hits if _LIVE_TEST.search(f) and f not in ran)
        if sit and self.sit_refused(leg):
            out += ["SIT ❌ %s — pin_leg would be handed it and this lane's leg.sh refuses SIT: write \"`%s` — not affected: "
                    "read, not run: <why>\" under '## RULE #8'" % (f, f) for f in sit]
        elif sit:
            self.say("· step 0 preview: pin_leg will be handed %d SIT file(s) — %s" % (len(sit), ", ".join(sit)))
        return out

    def sit_refused(self, leg: dict) -> bool:
        """Whether a script pin_leg's command names refuses sit/ files (a `sit/*)` arm that exits non-zero)."""
        for tok in re.findall(r"[^\s'\"]+\.sh\b", str(leg.get("cmd") or "")):
            try:
                if _SIT_REFUSED.search(Path(os.path.expanduser(tok)).read_text(encoding="utf-8", errors="replace")):
                    return True
            except OSError:
                continue
        return False

    def preview_inputs(self, text: list, legs: list) -> tuple:
        """[FINISH-PREVIEW-INPUTS-1] (text, legs) with each INPUTS line naming another session's missing path moved
        from the leg lines to the text reds, annotated."""
        if os.environ.get(PREVIEW_INPUTS_VAR, "").strip().lower() == "off":
            if any(problem_class(l) == "INPUTS" for l in legs):
                self.say("· step 0 preview: %s=off — INPUTS lines stay leg lines, said" % PREVIEW_INPUTS_VAR)
            return text, legs
        session = os.path.dirname(self.s["briefs_dir"].rstrip("/"))
        leg_text = json.dumps([self.s.get("legs") or [], self.s.get("pin_leg") or {}, self.s.get("run_leg") or {}])
        leg_text = leg_text + " " + leg_text.replace(os.path.expanduser("~"), "~")
        keep, moved = [], []
        for line in legs:
            red = foreign_input(line, session, leg_text)
            (moved if red else keep).append(red or line)
        return text + moved, keep

    def drywhen_legs(self, step: str) -> None:
        """[FINISH-DRYWHEN-AUTOLEG-1] each due DRYWHEN run the DRY RUN block does not show yet, run by run_leg and
        written into the work copy's DRY RUN block. Only with a spec `run_leg`."""
        leg = self.s.get("run_leg")
        if not leg:
            return
        rc, out = self.py("drywhen-due", "prefire.py", "--drywhen-due", str(self.copy), log="drywhen-due.out")
        try:
            got = json.loads(out[out.index("{"):])
        except ValueError:
            raise Red(step, "prefire --drywhen-due gave no answer (exit %d) — %s" % (rc, out.strip()[-200:]))
        if rc != 0 or got.get("errors"):
            raise Red(step, "DRYWHEN config — %s" % " | ".join(got.get("errors") or ["exit %d" % rc])[:400])
        todo = [r for r in got.get("due") or [] if not r.get("shown")]
        if not todo:
            return
        cwd = leg.get("cwd")
        rc, listing = self.env.run("ls-files", ["git", "-C", str(cwd), "ls-files", "--cached", "--others",
                                                "--exclude-standard"])
        if rc != 0:
            raise Red(step, "git ls-files in run_leg cwd %s exit %d — %s" % (cwd, rc, listing.strip()[-160:]))
        add = []
        for i, r in enumerate(todo, 1):
            pat = re.compile(r["pattern"], re.IGNORECASE)
            files = sorted(f for f in listing.split() if _TEST_FILE.search(f) and pat.search(f))
            if not files:
                raise Red(step, "DRYWHEN run `%s` is due (the patch changes %s) and no test file under %s matches /%s/ "
                          "— give the spec a leg that shows it" % (r["name"], ", ".join(r.get("why") or [])[:160], cwd,
                                                                   r["pattern"]))
            log = self.work / "legs" / ("drywhen-%d.log" % i)
            self.drywhen_ran.append("drywhen-%d" % i)
            rc, o = self.env.run("drywhen-leg", ["bash", "-c", leg["cmd"].replace("{FILES}", " ".join(files))],
                                 cwd=cwd, timeout=leg.get("timeout_s", 3600), log=log)
            summary = (leg_summary(log) or (o.strip().splitlines() or [""])[-1][:160]).replace(";", ",")
            summary = summary.replace(" · ", ", ")
            if rc != 0:
                self.no_result_check(step, "run_leg for DRYWHEN `%s`" % r["name"], rc, o, log)
                raise Red(step, "run_leg for DRYWHEN `%s` exit %d on %s — %s (log %s)"
                          % (r["name"], rc, ", ".join(files), summary, log))
            add.append("- DRYWHEN `%s` (finish_route run_leg on %s): %s — exit 0" % (r["name"], ", ".join(files),
                                                                                     summary))
            with self.ran.open("a", encoding="utf-8") as f:
                f.write("\n".join(files) + "\n")
            m = re.search(r"\(([^()]+)\)\s*$", r["name"])
            self.older_ran.append(m.group(1) if m else r["name"])
            self.say("· %s: DRYWHEN `%s` due — run_leg ran %s: %s" % (step, r["name"], ", ".join(files), summary))
        text = with_dry_lines(self.copy.read_text(encoding="utf-8"), add)
        if text is None:
            raise Red(step, "DRYWHEN runs ran, but the brief has no '## DRY RUN (pasted)' block to write them into")
        self.copy.write_text(text, encoding="utf-8")

    def reuse_lines(self, step: str, logs: list) -> None:
        """[FINISH-REUSE-LINES-1] what the legs reused, written into the work copy's DRY RUN block (once each)."""
        found = [(name, l) for name in logs for l in reuse_said(self.work / "legs" / ("%s.log" % name))]
        if not found:
            return
        if os.environ.get(REUSE_VAR, "").strip().lower() == "off":
            self.say("· step %s: %s=off — %d reused leg result(s) not written into the brief, said"
                     % (step, REUSE_VAR, len(found)))
            return
        text = self.copy.read_text(encoding="utf-8")
        add = [l for l in ("- Reused, not run again (leg %s): %s" % f for f in found) if l not in text]
        if not add:
            return
        text = with_dry_lines(text, add)
        if text is None:
            raise Red(step, "%d leg result(s) were reused, but the brief has no '## DRY RUN (pasted)' block to say so in"
                      % len(add))
        self.copy.write_text(text, encoding="utf-8")
        self.say("· step %s: %d reused leg result(s) written into the DRY RUN block" % (step, len(add)))

    def flaky_lines(self, step: str, logs: list) -> None:
        """[LEG-ENV-SIGNAL-1] each FLAKY leg result, written into the work copy's DRY RUN block (once each); a brief that
        cannot say it is red. No switch: a second run is always shown."""
        found = [(name, l) for name in logs for l in flaky_said(self.work / "legs" / ("%s.log" % name))]
        if not found:
            return
        text = self.copy.read_text(encoding="utf-8")
        add = [l for l in ("- FLAKY, run a second time (leg %s): %s" % f for f in found) if l not in text]
        if not add:
            return
        text = with_dry_lines(text, add)
        if text is None:
            raise Red(step, "%d leg result(s) are FLAKY, but the brief has no '## DRY RUN (pasted)' block to say so in"
                      % len(add))
        self.copy.write_text(text, encoding="utf-8")
        self.say("· step %s: %d FLAKY leg result(s) written into the DRY RUN block" % (step, len(add)))

    def step_autofill(self) -> None:
        self.prepare()
        self.stacked_check("2 autofill")
        self.kanban_precheck("2 autofill")                      # [FINISH-KANBAN-LINE-PRECHECK-1]
        self.drywhen_legs("2 autofill")                         # [FINISH-DRYWHEN-AUTOLEG-1]
        ran = [r["name"] for r in self.legs_ran]                # [NO-LEGS-RAN-RECORD-1] no log of a leg that did not run
        self.reuse_lines("2 autofill", ran + self.drywhen_ran)
        self.flaky_lines("2 autofill", ["guards"] + ran + self.drywhen_ran)
        self.once_lines("2 autofill")                           # [LIST-GUARDS-ONCE-1]
        if self.short:                                          # [FINISH-SHORT-PATH-1]
            self.name_gate_tests("2 autofill", self.words(self.work / "gate-tests.txt"))
        review = self.autofill("2 autofill")
        if review and self.short:
            self.name_gate_tests("2 autofill", review)
            review = self.autofill("2 autofill")
        if review and not self.s.get("pin_leg"):
            raise Red("2 autofill", "%d PIN hit(s) no leg ran: %s — run them unedited on the patched tree and add them "
                      "to `ran`, grant them, or give the spec a pin_leg; never written for you"
                      % (len(review), ", ".join(review[:6])))
        self.say("· step 2 autofill: ok%s" % (" — %d hit(s) left for step 3's pin_leg" % len(review) if review else ""))

    def step_pin(self) -> None:
        repo, ref = self.target()
        rc, sha = self.env.run("git", ["git", "-C", str(repo), "rev-parse", ref])
        if rc != 0:
            raise Red("3 pin", "cannot read %s of %s (%s)" % (ref, repo, sha.strip()[:120]))
        self.main_sha = sha.strip()
        if "BASE7" not in self.values:
            self.values["BASE7"] = self.main_sha[:7]
            self.copy.write_text(fill(self.copy.read_text(encoding="utf-8"), self.values), encoding="utf-8")
        rc, out = self.env.run("apply-check", ["bash", "-c", APPLY_CHECK, "apply-check", str(repo), ref,
                                               self.s["patch"], *self.s["base_patches"]])
        if rc != 0:
            raise Red("3 pin", "the patch does not apply at live %s %s%s — %s (re-cut on live main)"
                      % (ref, self.main_sha[:8], " + %d base patch(es)" % len(self.s["base_patches"])
                         if self.s["base_patches"] else "", out.strip()[-200:]))
        self.merged_tests(repo, ref)                                         # [MERGED-TESTS-ONCE-1]
        self.once_lines("3 pin")
        review = self.autofill("3 pin")
        if review and self.short:                                            # [FINISH-SHORT-PATH-1]
            self.name_gate_tests("3 pin", review)
            review = self.autofill("3 pin")
            if review:
                raise Red("3 pin", "test file(s) prefire still asks for after they were named for the gate: %s"
                          % ", ".join(review[:6]))
        if review:
            leg = self.s.get("pin_leg")
            if not leg:
                raise Red("3 pin", "%d PIN hit(s) at live %s %s no leg ran: %s — run them unedited on live main + the "
                          "patch and add them to `ran`, or give the spec a pin_leg" % (len(review), ref,
                                                                                       self.main_sha[:8],
                                                                                       ", ".join(review[:6])))
            self.fresh_tree_check(leg, repo, ref, review)                    # [FINISH-FRESH-TREE-1]
            log = self.work / "legs" / "pin_leg.log"
            rc, out = self.env.run("pin-leg", ["bash", "-c", leg["cmd"].replace("{FILES}", " ".join(review))],
                                   cwd=leg.get("cwd"), timeout=leg.get("timeout_s", 3600), log=log)
            if rc != 0:
                self.absent_pin_files(leg, ref, review, rc, out, log)       # [FINISH-FRESH-TREE-1]
                self.no_result_check("3 pin", "pin_leg", rc, out, log)
                raise Red("3 pin", "pin_leg exit %d on %s — %s (log %s)" % (rc, ", ".join(review[:6]),
                                                                            leg_summary(log), log))
            with self.ran.open("a", encoding="utf-8") as f:
                f.write("\n".join(review) + "\n")
            self.s["ran_result"] = leg_summary(log) or "passed"
            self.reuse_lines("3 pin", ["pin_leg"])                         # [FINISH-REUSE-LINES-1]
            self.flaky_lines("3 pin", ["pin_leg"])                         # [LEG-ENV-SIGNAL-1]
            left = self.autofill("3 pin")
            if left:
                raise Red("3 pin", "PIN hit(s) still unnamed after the pin_leg: %s" % ", ".join(left[:6]))
            self.say("· step 3 pin: pin_leg ran %d new hit(s) — %s" % (len(review), leg_summary(log)))
        self.say("· step 3 pin: ok at live %s (patch applies; PIN refreshed)"
                 % (ref if self.main_sha.startswith(ref) else "%s %s" % (ref, self.main_sha[:8])))

    def tree_base(self, cwd, repo: Path) -> tuple:
        """[FINISH-FRESH-TREE-1] (base sha, how it was read) of pin_leg's tree; ("", why) when it cannot be told.
        An archive copy's `main <sha>` commit subject; else HEAD when the commit is in the target repo (a detached
        worktree); else the spec's `base`."""
        why = "pin_leg names no cwd"
        if cwd:
            rc, head = self.env.run("git", ["git", "-C", str(cwd), "rev-parse", "HEAD"])
            head = head.strip().lower()
            why = "%s is not a git tree (rev-parse HEAD exit %d)" % (cwd, rc)
            if rc == 0 and _SHA40.match(head):
                if same_sha(head, self.main_sha):
                    return head, "tree HEAD"
                rc, subj = self.env.run("git", ["git", "-C", str(cwd), "log", "-1", "--format=%s"])
                m = _ARCHIVE_SUBJECT.match(subj.strip()) if rc == 0 else None
                if m:
                    return m.group(1), "tree commit 'main <sha>'"
                rc, _ = self.env.run("git", ["git", "-C", str(repo), "cat-file", "-e", head + "^{commit}"])
                if rc == 0:
                    return head, "tree HEAD"
                why = "%s HEAD %s is not a commit of %s and has no 'main <sha>' subject" % (cwd, head[:8], repo)
        if self.s.get("base"):
            return str(self.s["base"]).strip(), "spec base"
        return "", why

    def fresh_tree_check(self, leg: dict, repo: Path, ref: str, review: list) -> None:
        """[FINISH-FRESH-TREE-1] pin_leg runs only on a tree at live main; else BLOCKED(environment), nothing run."""
        if os.environ.get(FRESH_VAR, "").strip().lower() == "off":
            self.say("· step 3 pin: %s=off — pin_leg's tree base not checked, said" % FRESH_VAR)
            return
        cwd = leg.get("cwd")
        base, how = self.tree_base(cwd, repo)
        hits = ", ".join(review[:6])
        if not base:
            if not cwd:
                self.say("· step 3 pin: pin_leg names no cwd and the spec no base — its tree's base not checked, said")
                return
            raise Blocked("3 pin", "cannot tell the base of pin_leg's tree: %s — cut the tree at live %s %s (or give "
                          "the spec `base`) and re-run; the PIN hit(s) %s were not run; not a product attempt, nothing "
                          "minted" % (how, ref, self.main_sha[:8], hits))
        if not same_sha(base, self.main_sha):
            if self.recut(leg, repo, ref, base, how, review):                  # [FINISH-RECUT-1]
                return
            raise Blocked("3 pin", "stale tree: base %s ≠ %s %s — re-cut %s at live %s (patch unchanged) and re-run; "
                          "the PIN hit(s) %s were not run there (%s); not a product attempt, nothing minted"
                          % (base[:8], ref, self.main_sha[:8], cwd or "the tree", ref, hits, how))
        self.say("· step 3 pin: pin_leg's tree %s is at live %s %s (%s)" % (cwd or "-", ref, self.main_sha[:8], how))

    def recut_refusal(self, cwd, how: str) -> Optional[str]:
        """[FINISH-RECUT-1] why pin_leg's stale tree is not re-cut by the finisher; None when it may be."""
        if not cwd:
            return "pin_leg names no cwd"
        if how != "tree commit 'main <sha>'":
            return "%s is not an archive copy (its base was read from the %s) — only a tree whose commit reads " \
                   "'main <sha>' is re-cut" % (cwd, how)
        if not self.env.exists(str(cwd)):
            return "%s is not on disk" % cwd
        real = os.path.realpath(os.path.expanduser(str(cwd)))
        if "/_eos/" not in real + "/":
            return "%s is not under a ~/_eos/ folder — only a lane's own tree is re-cut" % cwd
        deps = self.s.get("deps_tree")
        own = own_node_modules(real)
        if own or (deps and os.path.realpath(deps) == real):
            return "%s has its own %s (a lane_deps.py tree, FINISH-DEPS-1) — re-build it with lane_deps.py" \
                   % (cwd, ", ".join(own) or "node_modules")
        return None

    def recut(self, leg: dict, repo: Path, ref: str, base: str, how: str, review: list) -> bool:
        """[FINISH-RECUT-1] re-cut pin_leg's stale archive-copy tree at live main with the patch applied verbatim, and
        add to `review` every `ran` test file main changed since the tree's base; False (said) when it may not."""
        cwd = str(leg.get("cwd") or "").rstrip("/")
        if os.environ.get(RECUT_VAR, "").strip().lower() == "off":
            self.say("· step 3 pin: %s=off — the stale tree is not re-cut, said" % RECUT_VAR)
            return False
        why = self.recut_refusal(cwd, how)
        if why:
            self.say("· step 3 pin: not re-cut — %s" % why)
            return False
        rc, out = self.env.run("git", ["git", "-C", str(repo), "log", "--format=", "--name-only",
                                       "%s..%s" % (base, self.main_sha)])
        if rc != 0:
            self.say("· step 3 pin: not re-cut — cannot read what %s changed since %s (git log exit %d)"
                     % (ref, base[:8], rc))
            return False
        moved = sorted({l.strip() for l in out.splitlines() if l.strip()})
        mine = set(patch_paths(self.s["patch"]))
        for p in self.s["base_patches"]:
            mine |= set(patch_paths(p))
        both = sorted(mine & set(moved))
        if both:
            self.say("· step 3 pin: not re-cut — %s changed %d file(s) since %s that the patch changes too (%s): the "
                     "legs ran on other code; re-cut and run the legs" % (ref, len(both), base[:8], ", ".join(both[:6])))
            return False
        stale = "%s.stale-%s" % (cwd, base[:8])
        rc, out = self.env.run("recut", ["bash", "-c", RECUT, "recut", cwd, str(repo), self.main_sha, stale,
                                         *self.s["base_patches"], self.s["patch"]],
                               timeout=1800, log=self.work / "legs" / "recut.log")
        hits = ", ".join(review[:6])
        if rc != 0:
            raise Blocked("3 pin", "stale tree: base %s ≠ %s %s — the finisher's re-cut of %s at live %s failed (exit "
                          "%d: %s; log %s) — re-cut it by hand and re-run; the PIN hit(s) %s were not run; not a "
                          "product attempt, nothing minted" % (base[:8], ref, self.main_sha[:8], cwd, ref, rc,
                                                               (out.strip().splitlines() or [""])[-1][:160],
                                                               self.work / "legs" / "recut.log", hits))
        now, how2 = self.tree_base(cwd, repo)
        if not same_sha(now, self.main_sha):
            raise Blocked("3 pin", "stale tree: the re-cut %s reads base %s (%s), not live %s %s; the PIN hit(s) %s "
                          "were not run; not a product attempt, nothing minted"
                          % (cwd, now[:8] or "?", how2, ref, self.main_sha[:8], hits))
        try:
            ran = set(self.ran.read_text(encoding="utf-8").split())
        except OSError:
            ran = set()
        again = [f for f in moved if f in ran and _TEST_FILE.search(f) and f not in review]
        review.extend(again)
        last = (out.strip().splitlines() or [""])[-1]
        kept = last.split("old tree kept at ", 1)[1] if "old tree kept at " in last else stale
        self.say("· step 3 pin: re-cut %s at live %s %s (was %s; patch%s applied verbatim; old tree kept at %s; %s "
                 "changed %d file(s) since, none the patch changes)"
                 % (cwd, ref, self.main_sha[:8], base[:8], " + %d base patch(es)" % len(self.s["base_patches"])
                    if self.s["base_patches"] else "", kept, ref, len(moved)))
        fresh = review[:len(review) - len(again)]
        self.say("· step 3 pin: pin_leg runs %d new PIN hit(s) (%s) + %d `ran` test file(s) %s changed since %s%s"
                 % (len(fresh), ", ".join(fresh[:6]), len(again), ref, base[:8],
                    (": " + ", ".join(again[:6])) if again else ""))
        names = [l["name"] for l in self.s.get("legs") or []]
        if names:
            self.say("· step 3 pin: legs not re-run — their logs stand from base %s (main changed none of the "
                     "patch's files; a leg's own tree other than %s is not re-cut): %s"
                     % (base[:8], cwd, ", ".join(names)))
        return True

    def absent_pin_files(self, leg: dict, ref: str, review: list, rc: int, out: str, log: Path) -> None:
        """[FINISH-FRESH-TREE-1] a pin_leg red because a PIN-named file is absent from its tree is BLOCKED, not FAIL."""
        cwd = leg.get("cwd")
        gone = [f for f in review if cwd and not self.env.is_file(os.path.join(str(cwd), f))]
        said = _NO_TEST_FILES.search(_ANSI.sub("", out or ""))
        if not gone and not said:
            return
        raise Blocked("3 pin", "pin_leg exit %d found no test file for %s in %s (%s) — the PIN-named file is not in the "
                      "tree: re-cut at live %s %s and re-run; not a product attempt, nothing minted (log %s)"
                      % (rc, ", ".join((gone or review)[:6]), cwd or "its tree",
                         said.group(0) if said else "absent under cwd", ref, self.main_sha[:8], log))

    def stacked_check(self, step: str) -> None:
        """A stacked base is `## Depends-on: <stem>`, never its patch path: prefire reads every named patch as this
        route's, so the check runs before autofill's PIN judge too (SS1R 12-13 22:30: PIN ×4 + QOVL)."""
        others = other_patch_paths(self.copy.read_text(encoding="utf-8"), self.s["patch"], self.env.is_file)
        if others:
            dirs = [self.orch / "queue", self.orch / "queue" / "done", Path(self.s["briefs_dir"])]
            named = ["%s (%s)" % (p, ", ".join(stems_naming(p, dirs, self.s["brief"])) or "no queued brief names it")
                     for p in others]
            raise Red(step, "the brief names another route's patch by path: %s — a stacked base is written "
                      "`## Depends-on: <stem>` (spec depends_on; spec base_patches for the apply check), never as a "
                      "path; prefire reads every named patch as this route's" % "; ".join(named))

    def step_draft(self) -> None:
        self.stacked_check("4 draft")
        text = self.copy.read_text(encoding="utf-8")
        m = _DEPENDS.search(text)
        if m and m.start() > HEADER_CHARS:
            raise Red("4 draft", "the '## Depends-on:' line starts at char %d, past prefire's %d header characters"
                      % (m.start(), HEADER_CHARS))
        rc, out = self.py("draft", "prefire.py", "--draft", str(self.copy), log="draft.out")
        head = (out.strip().splitlines() or [""])[0]
        if rc != 0:
            probs = [l.strip()[2:] for l in out.splitlines() if l.strip().startswith("• ")]
            self.say_all("4 draft", probs, self.work / "draft.out")              # [FINISH-DRAFT-ALL-1]
            raise Red("4 draft", "%s — %s" % (head[:200], " | ".join(p[:160] for p in probs[:6])))
        self.say("· step 4 draft: %s" % head[:200])

    def say_all(self, step: str, probs: list, full: Path) -> None:
        """[FINISH-DRAFT-ALL-1] every problem line, one per line, and where the full report is."""
        if not probs:
            return
        self.say("· step %s: %d problem(s) — %s (full report %s)" % (step, len(probs), class_counts(probs), full))
        for p in probs:
            self.say("    • %s" % p)

    def quiet_mint_ready(self) -> None:
        """Quiet window, then steps 3-4 at mint time; again when an enqueue / fire landed while they ran."""
        gap, mx = self.s["min_gap_s"], self.s["max_wait_s"]
        for _ in range(3):
            wait_for(self.env, "5 mint", lambda: quiet_left(self.env, self.orch, gap), mx,
                     "a quiet window (no enqueue / fire within %d s)" % gap)
            self.step_pin()
            self.step_draft()
            if quiet_left(self.env, self.orch, gap) <= 0:
                return
            self.say("· step 5 mint: an enqueue / fire landed while steps 3–4 ran — again")
        raise Red("5 mint", "no quiet window held through steps 3–4 three times — nothing minted")

    def row_files(self) -> list:
        """The spec's row files with the placeholders filled, under <work>/rows/; none left."""
        out = []
        for i, r in enumerate(self.s["rows"], 1):
            t = fill(Path(r).read_text(encoding="utf-8"), {k: v for k, v in self.values.items()
                                                           if not k.startswith("ROW")})
            left = placeholders_left(t)
            if left:
                raise Red("5 mint", "row file %s keeps %s" % (r, ", ".join(left)))
            p = self.work / "rows" / ("row-%d.txt" % i)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(t, encoding="utf-8")
            out.append(p)
        return out

    def step_mint(self) -> list:
        files = self.row_files()
        if self.given_rows:
            if len(self.given_rows) != len(files):
                raise Red("5 mint", "--rows names %d row(s), the spec %d" % (len(self.given_rows), len(files)))
            self.say("· step 5 mint: skipped — rows %s already minted (--rows), said" % ", ".join(self.given_rows))
            return list(self.given_rows)
        argv = ["mint", "--by", self.s["by"], "--lock-wait", "120"]
        for f in files:
            argv += ["--row-file", str(f)]
        for attempt in range(1, 6):
            rc, out = self.py("mint", "scripts/kanban_write.py", *argv, log="mint.out")
            if rc != 2:
                break
            self.say("· step 5 mint: kanban_write exit 2 (lock busy or board unreadable; nothing written) — retry %d "
                     "of 5 in 30 s, never forced" % attempt)
            self.env.sleep(30)
        if rc == 2 and os.environ.get(NO_RESULT_VAR, "").strip().lower() != "off":
            raise Blocked("5 mint", "kanban_write exit 2 five times — the board's lock was not to be had; nothing minted or "
                          "enqueued; %s — %s" % (NO_TRY, out.strip()[-200:]))
        got = _MINTED.search(out)
        nums = [n.strip() for n in got.group(1).split(",") if n.strip()] if got else []
        if rc != 0 or len(nums) != len(files):
            raise Red("5 mint", "kanban_write exit %d — %s" % (rc, out.strip()[-300:]))
        self.minted_at = self.env.now()
        self.say("· step 5 mint: rows %s minted READY at %s" % (", ".join(nums),
                                                                  time.strftime("%H:%M:%S",
                                                                                time.localtime(self.minted_at))))
        return nums

    def final_text(self, nums: list) -> str:
        text = self.copy.read_text(encoding="utf-8")
        for i, n in enumerate(nums, 1):
            text = re.sub(r"(?<!\d)%d(?!\d)" % (DUMMY_BASE + i), n, text)
        left = placeholders_left(text) + [str(DUMMY_BASE + i) for i in range(1, len(nums) + 1)
                                          if re.search(r"(?<!\d)%d(?!\d)" % (DUMMY_BASE + i), text)]
        if left:
            raise Red("7 enqueue", "the brief keeps %s after the mint — not enqueued" % ", ".join(left))
        return text

    def step_wait(self) -> None:
        gap, kdir = self.s["min_gap_s"], self.kdir()
        floor = getattr(self, "minted_at", 0.0)
        wait_for(self.env, "6 wait", lambda: max(0.0, max(floor, self.env.newest_bump(kdir)) + gap - self.env.now()),
                 self.s["max_wait_s"], "%d s after the newest Kanban bump" % gap)
        self.say("· step 6 wait: >= %d s since the newest Kanban bump (rule #10)" % gap)

    def step_enqueue(self, nums: list) -> None:
        text = self.final_text(nums)
        dest = Path(self.s["briefs_dir"]) / self.s["brief"]
        if dest.exists() and dest.read_text(encoding="utf-8") != text:
            ok, why = self.rerender_check(dest, nums)                # [FINISH-RERENDER-SAME-ROWS-1]
            if not ok:
                raise Red("7 enqueue", "%s exists with other text — a re-cut gets its own name%s" % (dest, why))
            self.say("· step 7 enqueue: replacing this finisher's own earlier render of %s (same brief, rows %s, "
                     "unedited since, not enqueued — FINISH-RERENDER-SAME-ROWS-1)" % (dest, ", ".join(nums)))
        dest.write_text(text, encoding="utf-8")
        self.record_render(dest, nums, text)                        # [FINISH-RERENDER-SAME-ROWS-1]
        rc, out = self.py("prefire-enqueue", "prefire.py", "--enqueue", str(dest), log="prefire.out")
        if rc != 0:
            bad = [l.strip()[2:] for l in out.splitlines() if l.strip().startswith("• ")]
            self.say_all("7 enqueue", bad, self.work / "prefire.out")            # [FINISH-DRAFT-ALL-1]
            raise Red("7 enqueue", "prefire --enqueue exit %d — %s (rows %s stay READY; fix, then re-run with --rows "
                      "%s)" % (rc, " | ".join(b[:160] for b in bad[:6]), ", ".join(nums), ",".join(nums)))
        rc, out = self.py("enqueue", "queue_daemon.py", "enqueue", str(dest), log="enqueue.out")
        if rc != 0:
            raise Red("7 enqueue", "queue_daemon enqueue exit %d — %s" % (rc, out.strip()[-200:]))
        self.say("· step 7 enqueue: prefire --enqueue exit 0; enqueued %s (rows %s)" % (dest.name, ", ".join(nums)))
        self.retire_first_cut(nums)                                 # [PREDECESSOR-RETIRED-1]

    def run(self) -> int:
        """[FINISH-SINGLE-RUN-1] the run lock first: another live run of this brief ⇒ one ⊘ line, exit 4, nothing run,
        written or staged (the live run's stage lines stay its own)."""
        if os.environ.get(SINGLE_VAR, "").strip().lower() == "off":
            self.say("· run lock: %s=off — a second live run of this brief is not refused, said" % SINGLE_VAR)
            return self.run_locked()
        lock = RunLock(run_lock_path(self.s))
        try:
            holder = lock.acquire()
        except (OSError, ImportError) as e:
            self.say("· run lock %s not taken (%s) — running without it, said" % (lock.path, e))
            return self.run_locked()
        if holder:
            self.say("⊘ run lock: another finish_route run of %s is alive — %s; not starting a second (L-874, lock %s)"
                     % (self.s["brief"], holder, lock.path))
            return EXIT_LIVE
        try:
            return self.run_locked()
        finally:
            lock.release()

    def run_locked(self) -> int:
        self.work.mkdir(parents=True, exist_ok=True)
        pre = "dry " if self.dry else ""
        self.stage(pre + "started")                       # [LANE-STRANDED-LINE-1]
        try:
            self.stop_check("0 stop")
            self.row_claim_check()                                 # [ROW-CLAIM-LOCK-1]
            self.path_check()                                      # [FINISH-SHORT-PATH-1]
            if self.s.get("preview") or self.preview_only:         # [FINISH-PREVIEW-1]
                self.step_preview()
                if self.preview_only:
                    self.say("PREVIEW: nothing run, minted, written or enqueued")
                    self.stage("preview PASS")
                    return 0
            self.step_legs()
            self.step_autofill()
            self.overlap_check()                                    # [FINISH-OVERLAP-FIRST-1]
            if self.dry:
                self.step_pin()
                self.step_draft()
                files = self.row_files()
                self.merged_since()                                 # [MERGED-SINCE-CUT-1]
                self.draft_before_mint()                            # [PREDECESSOR-RETIRED-1]
                self.say("DRY: would mint %d row(s) (%s), wait >= %d s after the newest Kanban bump, write %s, run "
                         "prefire --enqueue and enqueue — nothing minted, written or enqueued"
                         % (len(files), ", ".join(str(f) for f in files), self.s["min_gap_s"],
                            Path(self.s["briefs_dir"]) / self.s["brief"]))
                self.stage("dry PASS")
                return 0
            self.quiet_mint_ready()
            self.merged_since()                                     # [MERGED-SINCE-CUT-1]
            if not self.given_rows:
                self.stop_check("5 mint")
            self.draft_before_mint()                                # [PREDECESSOR-RETIRED-1]
            nums = self.step_mint()
            self.stage("minted rows %s" % ", ".join(nums))
            self.step_wait()
            self.stop_check("7 enqueue")
            self.step_enqueue(nums)
            self.stage("enqueued")
        except Blocked as e:                                # [FINISH-FRESH-TREE-1] not a product red
            self.say(str(e))
            m = re.match(r"⊘ step (\d+)", str(e))
            self.stage("%sblocked at step %s (environment)" % (pre, m.group(1) if m else "?"))
            return 3
        except Red as e:
            self.say(str(e))
            m = re.match(r"✗ step (\d+)", str(e))
            self.stage("%sred at step %s" % (pre, m.group(1) if m else "?"))
            return 1
        self.say("FINISHED: %s" % self.s["brief"])
        return 0


def main(argv=None, env: Optional[Env] = None) -> int:
    ap = argparse.ArgumentParser(prog="finish_route.py")
    ap.add_argument("spec")
    ap.add_argument("--dry", action="store_true", help="steps 1-4 only; nothing minted, written to briefs/ or enqueued")
    ap.add_argument("--no-legs", action="store_true", help="skip step 1 (the legs ran already), said")
    ap.add_argument("--rows", help="rows already minted, comma-separated (a re-run after a step-7 red)")
    ap.add_argument("--preview", action="store_true", help="step 0 only: prefire --draft on the draft before any leg "
                    "(FINISH-PREVIEW-1)")
    try:
        a = ap.parse_args(argv)
        spec = load_spec(Path(a.spec).expanduser())
    except SystemExit:
        return 2
    except (OSError, ValueError) as e:
        print("✗ spec: %s" % e)
        return 2
    rows = [r.strip() for r in a.rows.split(",") if r.strip()] if a.rows else None
    return Finisher(spec, env or Env(), dry=a.dry, no_legs=a.no_legs, rows=rows, preview_only=a.preview).run()


if __name__ == "__main__":
    sys.exit(main())
