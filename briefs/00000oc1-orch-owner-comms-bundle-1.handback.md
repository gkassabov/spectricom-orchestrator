# HANDBACK — ORCH-OWNER-COMMS-BUNDLE-1 (Kanban 1504 + 1505 + 1506)

## STATUS: DONE

**Commit:** `d727025` — 8 files, +1043 −8 (the patch applied verbatim, no G-2 fixes).
**Predecessor:** `git merge-base --is-ancestor 10f4502 HEAD` → rc=0 (HEAD was `10f45022de97`).

## A0 · as built (at HEAD, before any edit)
0. `queue_daemon.py:306:def notify_slack(text: str) -> str:` ✅
1. `queue_daemon.py:260:def owner_stop(reason) -> Optional[str]:` ✅
2. `queue_daemon.py:1239:    if action == "resume" and status == "paused" and owner_stop(st.get("paused_reason")):   # [ORCH-RESUME-GUARD-1]` ✅; `queue_daemon.py:2375:            result = owner_stop_refusal(self.paused_reason, _resume_form(req.get("reason"), reset))` ✅
3. `prefire.py:2413:def refire_problems(filepath: Path) -> list[str]:` ✅; `prefire.py:2922:def check(filepath: Path, enqueue: bool = False) -> list[str]:` ✅
4. `scripts/t2_prompt_check.py:64:KINDS = SOURCE_KINDS + STORE_KINDS + ("typed",)` ✅
5. `scripts/pilot_t1_driver.mjs:87:        for (const name of ['Confirm', 'Remove', 'Dismiss']) {` ✅
6. `git grep -n -E 'OWNER-STOP-ALERT|ASK-LINT|T2-PROMPT-CHOICES|owner_alert|ask_lint' -- '*.py'` → no output (rc=1); `ls` of the 5 new files → none exist ✅

## G-1
- sha256: `02b31b77181a7f8f76e160e788db69b759d204ab410c0a3649b2c917bff3411b` ✅ (matches)
- RED (tests only, each file alone):
  - `tests/test_owner_stop_alert_1.py` → `1 error` (collection: `ModuleNotFoundError: No module named 'owner_alert'`)
  - `tests/test_t2_prompt_choices_1.py` → `3 failed, 1 passed, 9 errors` (`module 't2_prompt_check' has no attribute 'driver_choices'` ×9, no `DRIVER_PY`, `assert 0 == 1`)
  - `tests/test_ask_lint_1.py` → `1 error` (collection: `ModuleNotFoundError: No module named 'ask_lint'`)
- `git apply -R` (3 includes) → clean; `git apply <patch>` → 8 files, +1043 −8; `git apply -R --check <patch>` → rc=0 ✅

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_owner_stop_alert_1.py tests/test_t2_prompt_choices_1.py tests/test_ask_lint_1.py` → `47 passed in 1.32s` (alone: 23 + 13 + 11) ✅
- **P-2:** `python3 -m py_compile queue_daemon.py prefire.py owner_alert.py ask_lint.py scripts/t2_prompt_check.py` → rc=0 ✅
- **P-3:** not run by the executor. The fire's standing order (only the executor's own new or changed tests, by path, never a related set; CLAUDE.md test scope ORCH-LEAN-GATE-1) takes precedence, and the route gate runs that set at merge. The brief's dry run reports `7 failed, 2962 passed, 1 skipped` on that set, where the 7 are `tests/test_executor_auth.py::TestPC2Daemon` (a clock pin, red at `10f4502` too).
- Typecheck: none. This is a Python repo with no tsc project, so P-2's py_compile is the compile step.

## Test safety (G-3)
- `owner_alert.show_toast` returns `toast not shown (under pytest)` when no runner is passed; the tests monkeypatch `show_toast` or pass a fake runner/`toast`. All records land under `tmp_path`, and `state/owner-alerts/` does not exist in the checkout after the run.
- `grep -c subprocess prefire.py` → 0 (the pin in tests/test_depends_on.py is still met).

## Items
- **1504 OWNER-STOP-PUSH-1:** RED = `owner_alert` missing (collection error). GREEN = 23 passed. Files: `owner_alert.py` (new), `queue_daemon.py` (`owner_push`, `owner_stop_alert_text`, `refused_resume_text`, plus the pause notice / refused resume / auth watch push calls), `prefire.py` (`_owner_push_refire` in `refire_problems`), `tests/test_owner_stop_alert_1.py` (new).
- **1505 T2-PROMPT-DRIVER-CHOICES-1:** RED = `t2_prompt_check` had no `driver_choices` / `DRIVER_PY` (3 failed, 9 errors). GREEN = 13 passed. Files: `scripts/t2_prompt_check.py`, `tests/test_t2_prompt_choices_1.py` (new).
- **1506 ASK-REC-LINT-1:** RED = `ask_lint` missing (collection error). GREEN = 11 passed. Files: `ask_lint.py` (new), `prefire.py` (`ask_problems` in `enqueue_problems` and `check(enqueue=True)`), `tests/test_ask_lint_1.py` (new).

## G-2 fixes
- none.

## Not done (as the brief says)
- No daemon restart, no `owner_alert.py test` toast, no push. Those are Gemma's and George's steps AFTER MERGE. No existing test or assertion was edited.
