# ORCH-GUARDS-CLOSE-BUNDLE-1 — handback (Kanban 1508 + 1509 + 1510)

## STATUS: DONE

**Commit:** `a27c627` (`a27c6273317e4fa983b42fb7893ba0411392cf31`) on `orch-orch-00000gc1-orch-guards-close-bundle-1`, 8 files, +820 −1. Not pushed.
**Executor:** claude-opus-5-5. **Predecessor:** `git merge-base --is-ancestor 6196ae9 HEAD` → rc=0.

## A0 · as built (at HEAD, before any edit)
0. `prefire.py:241:def parse_regate(filepath: Path) -> Optional[tuple[str, str]]:` ✓
1. `prefire.py:2454:    shape = queue_header_problems(filepath) + handback_name_problems(filepath) + ask_problems(filepath)   # [ASK-LINT-1]` ✓
2. `prefire.py:3047:        failures += pin_grep_judge(filepath)[0]                         # PIN [PREFIRE-PIN-GREP-1] at enqueue only` ✓
3. `orchestrator.py:8285:    if branch == f"{BRANCH_PREFIX}-{batch_file.stem}":` ✓; `orchestrator.py:8315:    if outcome != GateOutcome.BLOCKED_ENV.value:` ✓
4. `queue_daemon.py:869:def auto_close(brief: Path, batch_name: str, repo_name: str, log_file) -> str:` ✓; `queue_daemon.py:3009:                entry["kanban"] = said` ✓
5. `scripts/owner_flow.sh:123:of_step() {` ✓; `scripts/owner_flow.sh:134:    local name="$1"; shift` ✓
6. `scripts/kanban_write.py:95:def _take(path: str, wait_s: float):` ✓; `config/repos.yaml:414:    meta_fire: true` ✓
7. `git grep -n -E 'REGATE-AT-ENQUEUE|REAL-CLINICIAN-GUARD|BUG-AUTO-CLOSE|bug_registry_write|real_clinician_guard' -- '*.py' '*.sh'` → no output, rc=1; none of the 5 new files existed (`ls` → No such file or directory ×5). ✓

## G-1
- `sha256sum ~/_eos/s7core81/patches/orch-guards-close-bundle-1.patch` → `6206632996360b79d2e9c78811e9b3bfe9a9a0ad933f32eab950119bba998e71` ✓ (matches)
- RED (tests only, `git apply --include=<3 tests>` rc=0, each file run alone):
  - `tests/test_regate_at_enqueue_1.py` → `8 errors in 0.38s` — `AttributeError: module 'prefire' has no attribute 'REGATE_ENQ_ENV'`
  - `tests/test_real_clinician_guard_1.py` → `1 error in 0.09s` (collection) — `FileNotFoundError` (`scripts/real_clinician_guard.py` missing)
  - `tests/test_bug_auto_close_1.py` → `1 error in 0.36s` (collection) — `ModuleNotFoundError: No module named 'bug_registry_write'`
- `git apply -R --include=<3 tests>` rc=0 → `git apply <patch>` rc=0 (`git apply --stat`: 8 files changed, 820 insertions(+), 1 deletion(-)) → `git apply -R --check <patch>` rc=0.

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_regate_at_enqueue_1.py tests/test_real_clinician_guard_1.py tests/test_bug_auto_close_1.py` → `20 passed in 1.93s` ✓
- **P-2:** `python3 -m py_compile prefire.py queue_daemon.py scripts/real_clinician_guard.py scripts/bug_registry_write.py` → 0 ✓; `bash -n scripts/owner_flow.sh` → 0 ✓
- **P-3:** not run by the executor. The session's test-scope rule (CLAUDE.md ORCH-LEAN-GATE-1, D-S7CORE54-77; fire prompt: "Run only the test files you added or changed, by path; never a suite or a related set") limits the executor to the 3 new files. The 88-file RULE #8 set is left to the pre-merge gate, which runs the full unit suite at merge. The author's dry run measured it at `2953 passed, 1 skipped` (DRY RUN above).
- Sibling pins: `grep -c subprocess prefire.py` → 0; `grep -c heavy_leg` over the 5 new files → 0 each; no `claude-(opus|sonnet|haiku|fable)` literal in the 5 new files (grep rc=1).
- G-3: the new tests left no file outside tmp_path (`git status --short` after P-1 showed only the 8 route files and the brief).

## Items
- **1508 REGATE-ENQUEUE-REFUSE-1** — RED: `prefire.REGATE_ENQ_ENV` / `regate_enqueue_problems` missing (AttributeError, 8 errors). GREEN: 8 passed. Files: `prefire.py`, `tests/test_regate_at_enqueue_1.py`.
- **1509 REAL-CLINICIAN-REFUSE-1** — RED: `scripts/real_clinician_guard.py` missing (collection error), and owner_flow gave no exit 5. GREEN: 6 passed. Files: `scripts/owner_flow.sh`, `scripts/real_clinician_guard.py`, `tests/test_real_clinician_guard_1.py`.
- **1510 BUG-ROW-AUTO-CLOSE-1** — RED: `bug_registry_write` missing (ModuleNotFoundError, collection error). GREEN: 6 passed. Files: `queue_daemon.py`, `scripts/bug_registry_write.py`, `tests/test_bug_auto_close_1.py`.

## G-2 fixes
None. The patch was applied verbatim, and no existing test or assertion was edited (no RULE #8 grant used).

## Not done by the executor (by the brief's rules)
No daemon or systemd signal, no write to `queue/` or `state/`, no write to the real Kanban or Bug Registry, no Medplum contact, no push. The daemon restart that loads 1510 is Gemma's AFTER MERGE step.
