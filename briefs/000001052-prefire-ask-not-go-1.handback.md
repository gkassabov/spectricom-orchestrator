# HANDBACK — PREFIRE-ASK-NOT-GO-1 (Kanban 1052)

## STATUS: DONE

- Repo: orchestrator · branch `orch-orch-000001052-prefire-ask-not-go-1` · base `0982583` (`git merge-base --is-ancestor 0982583 HEAD` → true; HEAD was `0982583`)
- Commit: `4eee94c` (code + test + this handback; this line amended in a follow-up commit)
- **Daemon restart needed (rule #12):** `queue_daemon.py` imports prefire at start; author / enqueue runs pick the change up at once.

## A0 at HEAD (before any edit) — all match
1. `prefire.py:1168:GO_PLACEHOLDERS = ("OWED", "PENDING", "TBD", "TBC", "TODO", "AWAITING", "NOT YET", "TO BE ASKED", "TO ASK", "PLACEHOLDER")`
2. `prefire.py:1173:_GO_TEMPLATE = re.compile(r'<[^<>\n]*>|\{[^{}\n]*\}')`
3. `prefire.py:1463:def _go_text_problem(text: str) -> Optional[str]:`
4. `prefire.py:1479:        return "template marker '%s'" % m.group(0)`
- Pins: `git grep -n "GO_ASK_WORDS\|_GO_ASK\|_GO_ID" -- tests` → 0 lines before.

## G-1
- `sha256sum ~/_eos/s7core66/dry/o1052/p1052.patch` → `b0064f2f9580de7ed94324f6e34ed512cf2495e3d9180f2506ec61195a9babef` (matches)
- `git apply --check` clean; `git apply` exact → `prefire.py | 57 +-`, `tests/test_prefire_ask_not_go_1.py | 218 +` (2 files changed, 274 insertions(+), 1 deletion(-)). No hand edits.

## RED (base prefire.py, new test in place via `git apply --include=tests/test_prefire_ask_not_go_1.py`)
`python3 -m pytest -q tests/test_prefire_ask_not_go_1.py` → exit 1, **18 failed, 15 passed** in 0.44s (matches the brief).

## GREEN (after G-1) — P-1
`python3 -m pytest -q tests/test_prefire_ask_not_go_1.py` → exit 0, **33 passed** in 0.30s.

## P-2
`python3 -m pytest -q tests/test_prefire_typed_go.py` → **38 passed** at base (prefire.py from `0982583`, restored right after) and **38 passed** after G-1.

## P-3
`git diff --name-only 0982583 | grep -v '^tests/'` → `prefire.py` only.

## Not run (per test scope / TL-2; the gate runs them)
The 24 related prefire test files, the orchestrator suite, the always-run guards. No typecheck applies (Python repo; `python3 -m py_compile prefire.py` OK).

## STOPs
None hit: (a) RED was red · (b) no change outside ALLOWED FILES · (c) no existing test edited · (d) A0 matched · (e) predecessor is an ancestor and the patch applied cleanly.
