# ORCH-MEMBER-SWEEP-STATUS-TRUTH-BUNDLE-1 — handback

## STATUS: DONE

Commit: `dad9955` (code + tests; this handback is committed separately on top).

## Predecessor
`git merge-base --is-ancestor 9457aba HEAD` → rc=0

## A0 · as built (at HEAD before any edit)
1. `git ls-files scripts/tick_status.py tests/test_member_sit_sweep_gate_1.py tests/test_tick_status_json_1.py tests/test_daemon_singleton_1.py` → no output
2. `git grep -n -F '    policy, policy_said = _sit_policy_links(...)   # (f) [GATE-RELATED-LINKS-1]' -- orchestrator.py` → `orchestrator.py:2845:    policy, policy_said = _sit_policy_links(repo_path, plan.files, changed, chosen)   # (f) [GATE-RELATED-LINKS-1]` (one line)
3. `git grep -n -E 'sit_member_read_links|singleton_refusal' -- orchestrator.py queue_daemon.py config/repos.yaml` → no output
4. `git grep -n -F '    sys.exit(main(sys.argv[1:]))' -- queue_daemon.py` → `queue_daemon.py:4900:    sys.exit(main(sys.argv[1:]))` (one line)

## G-1
- sha256: `edf62c00258a9ea321c153697308f5dfb07bd6b16b66d522eae824c05c748b09` — matches
- RED (`git apply --include='tests/*'`, three new test files on main's code): `1 error in 0.33s` (`ModuleNotFoundError: No module named 'tick_status'` collecting `tests/test_tick_status_json_1.py`)
- `git apply -R --include='tests/*'` → ok; `git apply <patch>` → ok (2 edited, 4 new; git warned `1 line adds whitespace errors` — new blank line at EOF at patch line 580, applied verbatim); `git apply -R --check <patch>` → rc=0

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_member_sit_sweep_gate_1.py tests/test_tick_status_json_1.py tests/test_daemon_singleton_1.py` → `43 passed in 0.49s`
- **P-2:** none (the patch changes no test file outside P-1)
- **P-3:** `python3 -m py_compile orchestrator.py queue_daemon.py scripts/tick_status.py` → rc=0
- **P-4:** `git diff --stat main` → `orchestrator.py`, `queue_daemon.py`, `scripts/tick_status.py`, `tests/test_daemon_singleton_1.py`, `tests/test_member_sit_sweep_gate_1.py`, `tests/test_tick_status_json_1.py` — 6 files changed, 617 insertions(+), 1 deletion(-); only ALLOWED files

## G-2 fixes
None. No F- lines.

## Scope notes
- No existing test edited. No gate, daemon command, vitest or pilot run; no `config/repos.yaml` key added, so (a) ships dark.
- The pinset files and the full unit suite were not run by the executor (test scope: targeted); the route gate runs them.
