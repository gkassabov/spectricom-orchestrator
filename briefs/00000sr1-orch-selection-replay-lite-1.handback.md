# HANDBACK — ORCH-SELECTION-REPLAY-LITE-1 (Kanban 1511; S7-CORE-81 Lane SR)

## STATUS: DONE

**Commit:** `120a8df` — 3 files, +714 −0 (`prefire.py`, `scripts/selection_replay.py`, `tests/test_selection_replay_lite_1.py`), on branch `orch-orch-00000sr1-orch-selection-replay-lite-1`. Not pushed.

## Predecessor
`git merge-base --is-ancestor 4e3c9db HEAD` → rc=0 (HEAD = `4e3c9db`).

## A0 · as built (at HEAD, before any edit)
0. `prefire.py:3009:def check(filepath: Path, enqueue: bool = False) -> list[str]:`
1. `prefire.py:3109:        failures += pin_grep_judge(filepath)[0]                         # PIN [PREFIRE-PIN-GREP-1] at enqueue only` · `prefire.py:3245:            pin = pin_grep_judge(filepath)[1]`
2. `prefire.py:2772:def _pin_patch_texts(filepath: Path) -> list[str]:`
3. `orchestrator.py:5450:def _unit_scope(repo_path: Path, test_cmd: str, diff: "BranchDiff") -> UnitScope:` · `orchestrator.py:2781:def _sit_related_files(repo_path: Path, plan: SitPlan, diff: "BranchDiff") -> tuple:`
4. `orchestrator.py:153:def set_active_repo(name: str) -> str:` · `orchestrator.py:6440:def branch_changed_paths(repo_path: Path, base_sha: str, branch: Optional[str]) -> Optional[tuple]:`
5. `orchestrator.py:5239:_UNIT_LITERAL_MAX_FILES_DEFAULT = 150`
6. `git grep -n -E 'SELECTION-REPLAY|selection_replay' -- '*.py' '*.sh'` → no output, rc=1; `scripts/selection_replay.py` and `tests/test_selection_replay_lite_1.py` did not exist.

Every anchor is at the line the brief names.

## G-1
- `sha256sum ~/_eos/s7core81/patches/orch-selection-replay-lite-1.patch` → `4c286c1593b7bac32f64fb7437eb965f664a069df936f99786e6552e1cf44b30` (matches).
- RED: `git apply --include='tests/test_selection_replay_lite_1.py' <patch>`, then `python3 -m pytest -q tests/test_selection_replay_lite_1.py` → **`1 error in 0.12s`**: a collection error, `FileNotFoundError: [Errno 2] No such file or directory: '…/scripts/selection_replay.py'`.
- `git apply -R --include=…` → ok; `git apply <patch>` → 3 files, +714 −0; `git apply -R --check <patch>` → exit 0.

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_selection_replay_lite_1.py` → **`8 passed in 3.97s`**.
- **P-2:** `python3 -m py_compile prefire.py scripts/selection_replay.py tests/test_selection_replay_lite_1.py` → **0**. `grep -c subprocess prefire.py` → 0.
- **P-3:** not run by the executor. The fire instruction and CLAUDE.md (ORCH-LEAN-GATE-1, D-S7CORE54-77) allow only the new or changed test files, run by path, and the pre-merge gate runs the full suite right after this. The brief's dry run measured this set at `2019 passed, 1 skipped` (66 files, heavy_leg exit 0), and the patch is applied byte-for-byte (sha above), so the gate's run is the check on P-3.
- Typecheck: none for this repo (Python only, no tsconfig); P-2 is the compile check.

## 1511
ORCH-SELECTION-REPLAY-LITE-1 — RED: `scripts/selection_replay.py` missing (collection error, FileNotFoundError, `1 error`) · GREEN: P-1 `8 passed`, P-2 0 · files: `prefire.py` (modified), `scripts/selection_replay.py` (new), `tests/test_selection_replay_lite_1.py` (new).

## G-2 fixes
None — the patch was applied verbatim; no `F-` lines.

## Safety
No existing test or assertion edited (no RULE #8 grant used). Nothing outside ALLOWED FILES changed. No daemon, systemd unit or process signalled; no clinical-mp checkout, Kanban or live log read or written; no server contacted; no push.
