# ORCH-OPX5-TRUTH-BUNDLE-1 — handback (Kanban 1852, 1853, 1854)

## STATUS: DONE

Commit: `4e05095` (on `orch-orch-00000oxt1-orch-opx5-truth-bundle-1`, parent `cc8f702`) — the saved patch applied verbatim: `prefire.py`, `scripts/opx5.py` modified; `tests/test_opx5_declared_fix_refusals_1.py` new. No existing test edited; no file outside ALLOWED FILES touched.

## Predecessor
- `git merge-base --is-ancestor cc8f702 HEAD` → rc 0 (HEAD `cc8f702`)

## A0 (pasted at HEAD before any edit)
1. `git ls-files tests/test_opx5_declared_fix_refusals_1.py` → (no output)
2. `git grep -n -F 'def policy_cell(orch_dir: Path, since: datetime, until: datetime, log_tz=None)' -- scripts/opx5.py` → `scripts/opx5.py:120:def policy_cell(orch_dir: Path, since: datetime, until: datetime, log_tz=None) -> str:`
3. `git grep -n -F 'prefire-refusals' -- prefire.py scripts/opx5.py` → (no output)
4. `git grep -n -F 'ok = report(p, enqueue=enqueue) and ok' -- prefire.py` → `prefire.py:5881:        ok = report(p, enqueue=enqueue) and ok`

Counts 0 1 0 1 (matches the brief).

## G-1
- Patch sha256: `557a410c5639547613aa991e51c052ce1da354a262840272c716cc3e681f9f25` (matches)
- `git apply --include='tests/*' <patch>` → rc 0
- RED (new test file on main's code): `10 failed in 0.38s`
- `git apply -R --include='tests/*' <patch>` → rc 0; `git apply <patch>` → rc 0 (2 modified, 1 new); `git apply -R --check <patch>` → rc 0

## G-2
None. No `F-` lines; every P-line went green on the first run.

## Predicates
- **P-1:** `python3 -m pytest -q tests/test_opx5_declared_fix_refusals_1.py` → `10 passed in 0.43s`
- **P-2:** none (the patch changes no other test file)
- **P-3:** `python3 -m py_compile prefire.py scripts/opx5.py` → rc 0
- **P-4:** `git diff --stat main` → `prefire.py | 47`, `scripts/opx5.py | 146`, `tests/test_opx5_declared_fix_refusals_1.py | 270`; 3 files changed, 455 insertions(+), 8 deletions(-) — only the ALLOWED files
- **GATE RUNS:** the pinset files are left to the route gate. Following the brief's test scope, the executor did not run them.

## Shipped
- **a · OPX5-DECLARED-FIX-1:** `opx5.py` `brief_header` / `branch_commits` / `declared_culprit`: a merged fire whose brief carries `## Red-on-main fix:` or `## Fixes route:` names its culprit by sha; the latest matching merged route of the window (same repo, before the fix) becomes a change failure "red on main (declared by <fix>) → <fix>".
- **b · OPX5-PREFIRE-REFUSALS-1:** `prefire.py` `REFUSAL_LOG` (`logs/opx/prefire-refusals.ndjson`), `refusal_classes`, `log_refusal`, `report(…, refusals=None)`; the CLI loop logs a refused run (best effort; `PREFIRE_REFUSAL_LOG=off` writes nothing). `opx5.py` `refusal_part()` puts the refusal count in cell 4 when the log exists; with no log the old texts stand.
- **c · OPX5-FINISHER-REDS-1:** `opx5.py` `finisher_part()`, `row(…, stages=None)`, `policy_cell(…, stages=None)`, CLI `--stages`: cell 4 adds the finisher-red count from the session's `finish-stages.jsonl`; no file, nothing added.

## Notes
- No gate, daemon, pilot or clinical-mp checkout was run or touched. The only `~/_eos` file read was the saved patch that G-1 names, to hash and apply it.
