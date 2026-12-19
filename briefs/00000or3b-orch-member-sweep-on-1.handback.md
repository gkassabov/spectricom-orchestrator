# ORCH-MEMBER-SWEEP-ON-1 — handback

## STATUS: DONE

Commit: `3acfae0` (config key + new test; this handback is committed separately on top).

## Predecessor
`git grep -n -F '_sit_member_read_links' -- orchestrator.py` → 2 lines (`orchestrator.py:2848` the (g) call in `_sit_related_files`, `orchestrator.py:6146` the def) at HEAD `393ebe3`

## G-1
- sha256: `bcb77546c966ff7a87cfb1d1821f625f0b8955b66a6245c1397f85551a91ddf7` — matches
- `git apply --stat <patch>` → `config/repos.yaml` +16, `tests/test_member_sit_sweep_on_1.py` +68 (2 files, 84 insertions) — only ALLOWED files
- `git apply <patch>` → rc=0; `git apply -R --check <patch>` → rc=0
- The shipped key (clinical-mp, just above `PREFIRE-MEMBER-POLICY-SIT-SWEEP-1`) matches the brief's Delivers line exactly: 9 `when` globs, `from: [server/fhir-proxy.ts]`, 3 `markers`

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_member_sit_sweep_on_1.py tests/test_member_sit_sweep_gate_1.py tests/test_gate_related_links_1.py` → `25 passed in 1.02s`
- **P-3:** `python3 -c "import yaml; yaml.safe_load(open('config/repos.yaml'))"` → rc=0
- Scope: `git diff --cached --stat main` before commit → `config/repos.yaml`, `tests/test_member_sit_sweep_on_1.py` — 2 files changed, 84 insertions(+)

## G-2 fixes
None. No F- lines.

## Scope notes
- No existing test edited. No orchestrator code changed.
- The executor did not run the pinset, the RULE #8 files or the full unit suite (test scope: targeted). The route gate runs them.
- Takes effect at the next clinical-mp route the daemon fires after merge. Kill switch: `ORCH_MEMBER_READ_LINKS=off`.
