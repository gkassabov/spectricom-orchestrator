# PILOT-T1-SIGN-STEP-1 (Kanban 1316) — handback

## STATUS: DONE

- **Commit:** `9e24239` (9e2423988554b0024fac5ceb25942e40e29810c2) on `orch-orch-1316-pilot-t1-sign-step-1`
- **Predecessor:** `git merge-base --is-ancestor c99d4e6 HEAD` → 0 (HEAD was `78fe2e1`)
- **Files changed (3, +129 −13):** `scripts/pilot_t1.py`, `scripts/pilot_t1_driver.mjs`, `tests/test_pilot_t1_journey_1.py` — within ALLOWED FILES. RULE #8: only G-1316-1 (the `world()` fixture's `draft1` gains `"content": [note_attachment()]`, plus the `note_attachment()` helper and `import base64`); no J1–J12 assertion edited.

## A0 (at HEAD `78fe2e1`, before any edit)
1. `git grep -n -F '"op": "waittext", "text": "Drafted"' -- scripts/pilot_t1.py` → 1 line:
   `scripts/pilot_t1.py:517:        self.do({"op": "waittext", "text": "Drafted", "ms": self.cfg["draft_wait_s"] * 1000})`
2. `git grep -n -F 'self.do({"op": "check", "label": attest, "exact": True})' -- scripts/pilot_t1.py` → 2 lines:
   `scripts/pilot_t1.py:542:        self.do({"op": "check", "label": attest, "exact": True})`
   `scripts/pilot_t1.py:550:            self.do({"op": "check", "label": attest, "exact": True})`
3. `git grep -n -E "test_j1[3-5]" -- tests/test_pilot_t1_journey_1.py` → 0 lines.
4. `git grep -n "waitsel" -- scripts/pilot_t1_driver.mjs` → 0 lines.

Matches the dry run (1 → 1 · 2 → 2 · 3 → 0 · 4 → 0).

## G-1
- Patch `~/_eos/s7core77/patches/pilot-t1-sign-step-1.patch` sha256 `b371d20c63fb59a71e5430b900dc9f94f06d3b758ac56777a294717c19efd220`, which matches the brief.
- RED first: `git apply --include=tests/test_pilot_t1_journey_1.py <patch>` → 0; ran the file.
- `git checkout -- tests/test_pilot_t1_journey_1.py`; `git apply` the whole patch → 0 (3 files, +129 −13); `git apply -R --check` → exit 0. No other edit.

## RED
`pytest -q tests/test_pilot_t1_journey_1.py` (test hunks only, script unpatched) → `3 failed, 12 passed in 0.29s`
(J13 `test_j13_visit_waits_for_the_whole_note_draft_and_sign_attests_by_testid`, J14 `test_j14_a_note_without_the_ai_draft_fails_the_visit_not_the_sign`, J15 `test_j15_ai_content_but_no_attest_box_fails_sign_clearly`)

## GREEN / PREDICATES
- **P-1:** `pytest -q tests/test_pilot_t1_journey_1.py tests/test_pilot_refresh_1.py` → `35 passed in 0.80s`
- **P-2:** `python3 -m py_compile scripts/pilot_t1.py` → 0
- **P-3:** `node --check scripts/pilot_t1_driver.mjs` → 0

## Notes
- The worktree has no `venv/`, so the tests ran with the main checkout's interpreter `~/spectricom-orchestrator/venv/bin/python`. The command was otherwise the same.
- No typecheck: the orchestrator is a Python repo with no tsc project.
- Not run (as instructed): `pilot_refresh.py`, `pilot_t1.py run`, the daemon, any full suite. The refresh after merge is Gemma's job (see AFTER MERGE). If visit FAILs with "the AI draft did not reach the note", check the app or the pilot's AI (Groq key / daily cap) first; T1 is not the cause.
