# PILOT-T1-COMPOSE-MODAL-1 (Kanban 1309) — handback

## STATUS: DONE

- **Commit:** `c99d4e6` (c99d4e61bfb2f2320b0b6774925c70a930410e98) on `orch-orch-1309-pilot-t1-compose-modal-1`
- **Predecessor:** `git merge-base --is-ancestor cde5497 HEAD` → 0 (HEAD was `cde5497`)
- **Files changed (2, +12 −1):** `scripts/pilot_t1.py`, `tests/test_pilot_t1_journey_1.py` — within ALLOWED FILES; no existing test or assertion edited (RULE #8: none).

## A0 (at HEAD `cde5497`, before any edit)
1. `git grep -n -F 'self.do({"op": "fill", "sel": "main textarea", "value": REQUEST_TEXT})' -- scripts/pilot_t1.py` → 1 line:
   `scripts/pilot_t1.py:376:        self.do({"op": "fill", "sel": "main textarea", "value": REQUEST_TEXT})`
2. `git grep -n "test_j12" -- tests/test_pilot_t1_journey_1.py` → 0 lines.

Matches the dry run (1 → 1 · 2 → 0).

## G-1
- Patch `~/_eos/s7core77/patches/pilot-t1-compose-modal-1.patch` sha256 `e4d7b3cb90b0aa39cea651c8cb708e6de27293d58b1684ed57c6a295be8bf3f5` — matches.
- RED first: applied only the test hunk (`git apply --include='tests/*'`), ran the file.
- `git checkout -- tests/test_pilot_t1_journey_1.py`; `git apply` the full patch (2 files, +12 −1); `git apply -R --check` → exit 0. No other edit.

## RED
`pytest -q tests/test_pilot_t1_journey_1.py` (new test only, script unpatched) → `1 failed, 11 passed in 53.51s`
(`test_j12_request_types_into_the_compose_dialog`: `At index 0 diff: 'main textarea' != '[role=dialog] textarea'`)

## GREEN / PREDICATES
- **P-1:** `pytest -q tests/test_pilot_t1_journey_1.py tests/test_pilot_refresh_1.py` → `32 passed in 1.20s`
- **P-2:** `python3 -m py_compile scripts/pilot_t1.py` → 0

## Notes
- The worktree has no `venv/`; the tests ran with the main checkout's interpreter `~/spectricom-orchestrator/venv/bin/python` (same command otherwise).
- No typecheck: the orchestrator is a Python repo with no tsc project.
- Not run (as instructed): `pilot_refresh.py`, `pilot_t1.py run`, the daemon, any full suite. The refresh after merge is Gemma's (AFTER MERGE).
