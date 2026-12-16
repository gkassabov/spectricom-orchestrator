# ORCH-AUTHORING-HYGIENE-BUNDLE-1 — handback (Kanban 1812, 1813, 1814, 1815, 1816)

## STATUS: DONE

Commit: `bf213d0` on `orch-orch-00000ahy1-orch-authoring-hygiene-bundle-1` (patch applied verbatim; 7 modified, 5 new; no G-2 fixes).

## Predecessor
`git merge-base --is-ancestor 01db0bb HEAD` → rc=0 (HEAD was `f3e3c6a`).

## A0 (at HEAD before any edit)
1. `git ls-files scripts/mask_secrets.sh tests/test_kanban_write_escape_1.py tests/test_brief_self_consistency_1.py tests/test_secret_read_guard_1.py tests/test_brief_p2_scope_smoke_1.py` → no output.
2. `prefire.py:913:    return [c.strip() for c in line.strip().strip("|").split("|")]`
3. `scripts/kanban_write.py:443:        print("✗ a row file holds more than one line — one row per file", file=sys.stderr)`
4. `executor/hooks/long_wait.py:354:        if "tool_name" in data and data["tool_name"] != "Bash":`
5. `scripts/brief_autofill.py:116:    text, said = raise_runtime(text)`
6. `tests/test_kanban_mint_lint_1.py:67:    (NEW.replace("why", "lrow|row-27"), "raw '|' inside a cell"),`

## G-1
- `sha256sum ~/_eos/s7core85/patches/orch-ahy1-authoring-hygiene-1.patch` → `9894eb03cd9ba71e84824369a6ad20c6b74239d0713c2fc8e1c009acefaff79c` (matches).
- RED (`git apply --exclude='tests/test_kanban_mint_lint_1.py' --exclude='tests/test_kanban_backlog_mint_1.py' --include='tests/*'`, the four new test files on main's code): **14 failed, 9 passed, 18 errors in 1.07s** (brief: 14 failed, 9 passed, 18 errors).
- That apply reversed (`git apply -R` with the same filters → ok); `git apply <patch>` → ok (7 modified: `executor/hooks/long_wait.py`, `prefire.py`, `scripts/brief_autofill.py`, `scripts/kanban_row.py`, `scripts/kanban_write.py`, `tests/test_kanban_mint_lint_1.py`, `tests/test_kanban_backlog_mint_1.py`; 5 new: `scripts/mask_secrets.sh` (mode 755), the four new tests); `git apply -R --check <patch>` → exit 0.

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_kanban_write_escape_1.py tests/test_brief_self_consistency_1.py tests/test_secret_read_guard_1.py tests/test_brief_p2_scope_smoke_1.py` → **41 passed in 1.58s**.
- **P-2:** `python3 -m pytest -q tests/test_kanban_mint_lint_1.py tests/test_kanban_backlog_mint_1.py` → **21 passed in 1.01s** (the two granted re-pins, AHY1-G1 and AHY1-G2: each changes one parameter line and adds one inline `#` comment; no other line changed).
- **GATE RUNS:** not run by the executor (the route gate runs them unedited).
- **P-3:** `python3 -m py_compile scripts/kanban_write.py scripts/kanban_row.py prefire.py scripts/brief_autofill.py executor/hooks/long_wait.py && bash -n scripts/mask_secrets.sh` → rc=0.
- **P-4:** `git diff --stat main` → only the ALLOWED files (12 files changed, 1012 insertions(+), 17 deletions(-)): the 7 modified and 5 new files listed above.

## G-2 fixes
None.

## Notes
- The only existing tests edited are the two RULE #8 grants. `kanban_write.py`, `prefire.py --enqueue` and `queue_daemon.py` were not run against anything live. The live board, `state/` and `queue/` were not touched, and no `.env` or credential file was read. The only `~/_eos` read was the patch file that G-1 names.
- The repo has no typecheck step (Python), so none was run. P-3's `py_compile` is the compile check.
- `~/_eos/s7core45/kanban_bump.py` and the hook wiring for the lanes' session are Gemma's and George's AFTER MERGE / OPEN ITEMS steps.
