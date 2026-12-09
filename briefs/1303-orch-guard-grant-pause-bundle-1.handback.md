# ORCH-GUARD-GRANT-PAUSE-BUNDLE-1 — handback (Kanban 1303 + 1304 + 1305 + 1311 + 1312)

## STATUS: DONE

**Commit:** `cf6469c` — one commit for all five items (patch applied verbatim). This handback is a separate commit on top.

## A0 (at HEAD `e5061a4`, before any edit)
- Predecessor: `git merge-base --is-ancestor e5061a4 HEAD` → yes (HEAD = `e5061a4c85045b0464eb565f0d1b698eadb68779`).
1. `config/handback-guard.json:60:      "id": "in-flight",` → 1 line; `git grep -c excuse_before -- config/handback-guard.json canon_assert.py` → no output.
2. `prefire.py:529:        if not _GRANT_GIVEN.search(_MD.sub("", raw).replace("_", "")) or _GRANT_NOT_YET.search(raw):` → 1; `OPEX_NONE_FIX` → 0.
3. `queue_daemon.py:79:CONTROL_ACK_WAIT_S = 15    # how long ...` → 1 (read only; not edited).
4. `wide_grep_refusal` in `scripts/heavy_leg.py` → 0; `scripts/heavy_leg.py:82:EXIT_U1 = 6` → 1.
5. `scripts/queue_take.py`, `scripts/queue_take.sh` and the five new test files → none exist.
6. `python3 orchestrator.py handback-scan …/toni-00000001289-gate-phase-machine-clear-1-20261207-174840.log` → `FAIL … outstanding-work in-flight L15: - **Lane legs (`scripts/heavy_leg.py`):** …`, `1 logs scanned: 1 outstanding-work … in-flight 1 …`, exit 1.

## G-1
- `sha256sum ~/_eos/s7core77/patches/orch-guard-grant-pause-bundle-1.patch` → `9997e9e420eda5cbfde9249ba91f52722673bb1653adea8ab312d7687abe5b63` (match).
- Tests-only `git apply --include=…` (five files) → 0; RED below; `git apply -R` same includes → 0.
- `git apply <patch>` → 0; `git apply -R --check <patch>` → 0; `git diff --shortstat` (after `git add -N`) → `11 files changed, 842 insertions(+), 5 deletions(-)`. No other edit.

## RED (each new file on its own, tests only applied at `e5061a4`)
- `tests/test_handback_guard_prose_fp_1.py` → `2 failed, 7 passed in 0.26s`
- `tests/test_prefire_grant_denyword_1.py` → `8 failed, 6 passed in 0.15s`
- `tests/test_prefire_opx1_bare_line_1.py` → `2 failed, 1 passed in 0.23s`
- `tests/test_heavy_leg_no_wide_grep_1.py` → `19 failed in 0.38s`
- `tests/test_queue_take_ack_wait_1.py` → `1 error in 0.13s`

All five match the brief's RED counts.

## PREDICATES
- **P-1:** `pytest -q` on the five new files → `52 passed in 0.75s`.
- **P-2:** not run by the executor — the run rules for this fire forbid running existing suites (only added/changed test files by path); the pre-merge gate runs the full unit suite, which covers both P-2 sets.
- **P-3:** `python3 -m py_compile canon_assert.py prefire.py scripts/heavy_leg.py scripts/queue_take.py` → 0; `bash -n scripts/queue_take.sh scripts/owner_flow.sh` → 0.
- **P-4:** 1289 log → `1 logs scanned: 0 outstanding-work, 0 no-toni-header, 0 log-unreadable, 1 clean; per rule: … in-flight 0 …`, exit 0.
  Corpus (`logs/clinical-mp` + `logs/orchestrator`, `| tail -1`):
  - HEAD: `2083 logs scanned: 29 outstanding-work, 6 no-toni-header, 0 log-unreadable, 2048 clean; per rule: background 9, waiting 10, will-resume 18, in-flight 10, pending-bullet 2, cli-bg-ceiling 1`
  - patched: `2083 logs scanned: 28 outstanding-work, 6 no-toni-header, 0 log-unreadable, 2049 clean; per rule: background 9, waiting 10, will-resume 18, in-flight 9, pending-bullet 2, cli-bg-ceiling 1`
  - in-flight one lower (10 → 9), every other rule equal. The corpus holds 2083 logs today (dry run saw 2080; three newer logs since), same deltas.

Python used: `~/spectricom-orchestrator/venv/bin/python` (the worktree has no `venv/`).

## Per item
- **1303 HANDBACK-GUARD-PROSE-FP-1** — RED: the 1289 L15 line flags as in-flight; no `excuse_before` support. GREEN: conditional-clause excuse on the in-flight rule only; 1289 log clean, corpus delta exactly that one line. Files: `config/handback-guard.json`, `canon_assert.py`, `tests/test_handback_guard_prose_fp_1.py`.
- **1304 PREFIRE-GRANT-DENYWORD-1** — RED: the 1277 LPA-G1b grant and seven deny-word file paths refused. GREEN: `_grant_words` strips path words from code spans before `_GRANT_NOT_YET` judges. Files: `prefire.py`, `tests/test_prefire_grant_denyword_1.py`.
- **1305 APPLY-PAUSE-ACK-WAIT-1** — RED: no `queue_take` module (collection error). GREEN: `take` / `release` CLI plus sourced `qt_take` / `qt_release`; `queue_daemon.py` and `CONTROL_ACK_WAIT_S` unchanged. Files: `scripts/queue_take.py`, `scripts/queue_take.sh`, `tests/test_queue_take_ack_wait_1.py`.
- **1311 HEAVY-LEG-NO-WIDE-GREP-1** — RED: no `wide_grep_refusal` / `EXIT_WIDE_GREP`. GREEN: recursive grep / rg over a repo root, `~/_eos` or `$HOME` refused with exit 8 before any lock wait. Files: `scripts/heavy_leg.py`, `tests/test_heavy_leg_no_wide_grep_1.py`.
- **1312 PREFIRE-OPX1-BARE-LINE-1** — RED: OPX-1 message carries no FIX. GREEN: `OPEX_NONE_FIX` appended only for a bare none / n/a answer; existing messages unchanged. Files: `prefire.py`, `tests/test_prefire_opx1_bare_line_1.py`.

## Notes
- `apply-g1.sh` / `dgseed.sh` under `~/_eos` keep the old `queue_daemon.py pause` path until Gemma switches them to `qt_take` / `qt_release` (AFTER MERGE).
- No daemon restart owed; the daemon was not touched, paused or signalled; no real `state/` written.
