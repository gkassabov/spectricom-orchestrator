# LANE CARD — the only rules an authoring lane must read
Printed by `scripts/lane_bootstrap.py` (LANE-CARD-1, D-S7CORE90-03). The Boot Card, LESSONS and the brief template stay
canon: grep them at the point of use for a rule number, a D-id or an L-id; do not read them whole.

1. **No `$` or backtick in a desktop-commander command.** Write the command into a script in your lane dir and run
   `bash <script>` (card #27; L-891, L-902: broken every session). Timed-out bridge call: verify, never repeat blind.
2. **Path-scoped greps only.** Name the folder or the files; never a repo-wide, `~/_eos`-wide or home-wide grep
   (D-S7CORE76-19). Under a live route read git only with log / show / ls-files / rev-parse / cat-file, and read code
   from your own dry copy (`setup.sh` cut it at main); never checkout / stash / reset / fetch / merge in a live
   checkout. Never print `.env` or a credential file. A script a permission check refused: `scripts/lane_proc.py refuse <script>`.
3. **Measure first.** Grep main for what already does part of the job and build on it. Every premise gets a `file:line`;
   a cause is a hypothesis until a count or a replay shows it (card #7). Paste what you measured into the DRY RUN.
4. **BUNDLE RULE.** One route = 3–6 briefs of one feature area, one repo; 1–2 only for a P1 / SAFETY blocker or a
   red-main fix (the header says which). Take the bundle from `python3 scripts/bug_census.py --bundle` (or the Kanban
   census) — do not spend tokens picking by hand. Stem zeros by class: SAFETY `0000000` · L / Dr K fix `000000` ·
   ORCH `00000` · clinical / Yorsie `00`.
5. **Legs only through `leg.sh`** (`scripts/heavy_leg.py` under heavy.lock, STOP marker, nightly window; `heavy_leg.py line` says who holds the slot and who is next). Lean E1: py_compile or
   tsc, the change's own tests (RED on main, GREEN patched). No older test before the queue, on any route (George 2026-12-25
   09:57 ET, D-S7CORE98-09) but a run prefire demands (agent-write-gate-1); the finisher names every other for the gate, which runs it once.
   A light probe goes through `python3 scripts/light_probe.py <copy> <test files> -- <command>`: it refuses an older file.
6. **Finish only via `finish_route.py`** (`scripts/finish_route.py`, run by `finish.sh`): `finish.sh dry` (legs, autofill, PIN refresh, `prefire --draft`; nothing
   minted), then one `finish.sh full` (mint, wait, enqueue). Never mint Kanban rows or enqueue by hand.
7. **Two failed attempts → stop.** `finish.sh full` refuses a third; report the evidence instead of retrying.
   Exit 3, "another lane goes first" (L-926): it is no attempt; run it again once that lane's route is merged.
   Exit 3 of any other kind and exit 4 (no slot, a time limit, the machine, a run already alive) are no attempt either:
   only a judged run counts (NO-VERDICT-NO-ATTEMPT-1). Look why it ended before you run it again.
8. **Log every step** with `log.sh "…"` (lane log + session log, ET). A STOP marker in the session dir: stand down.
9. **Report (≤150 words):** route stem · rows minted · each brief and what it delivers · anything dropped and why ·
   `python3 queue_daemon.py status --json` (repo root, not scripts/) daemon_status + queue_count · your token estimate · slips (DC `$`, live-git refusals)
   · any ask for George with a one-line recommendation.
