# ORCH-OWNER-STEP-READY-BUNDLE-1 — handback (Kanban 1855, 1856, 1857)

## STATUS: DONE

Commit: `36cc95d` (on `orch-orch-00000own1-orch-owner-step-ready-bundle-1`, parent `4ce29f0`) — the saved patch applied verbatim: `scripts/owner_ready.py` new, `tests/test_owner_ready_1.py` new. No existing test edited; no file outside ALLOWED FILES touched.

## Predecessor
- `git merge-base --is-ancestor cc8f702 HEAD` → rc 0

## A0 (pasted at HEAD before any edit)
1. `git ls-files scripts/owner_ready.py tests/test_owner_ready_1.py` → (no output)
2. `git grep -n -F 'REAL_CLINICIAN_IDS = (' -- scripts/real_clinician_guard.py` → `scripts/real_clinician_guard.py:32:REAL_CLINICIAN_IDS = ("824403cc", "ab0def82")`

Counts 0 1 (matches the brief).

## G-1
- Patch sha256: `d20d735062a9591331f497aa11d1518430e6fe16fbb60e1db5455a8484c3341b` (matches)
- `git apply --include='tests/*' <patch>` → rc 0
- RED (new test file on main's code): `1 error in 0.10s` (`ModuleNotFoundError: No module named 'owner_ready'`)
- `git apply -R --include='tests/*' <patch>` → rc 0; `git apply <patch>` → rc 0 (2 new); `git apply -R --check <patch>` → rc 0

## G-2
None. No `F-` lines; every P-line went green on the first run.

## Predicates
- **P-1:** `python3 -m pytest -q tests/test_owner_ready_1.py` → `7 passed in 0.24s`
- **P-2:** none (the patch changes no other test file)
- **P-3:** `python3 -m py_compile scripts/owner_ready.py` → rc 0
- **P-4:** `git diff --stat main` → `scripts/owner_ready.py | 226`, `tests/test_owner_ready_1.py | 144`; 2 files changed, 370 insertions(+) — only the ALLOWED files
- **GATE RUNS:** the pinset files are left to the route gate. Following the brief's test scope, the executor did not run them.

## Shipped
- **a · OWNER-DRY-STAMP-1:** `scripts/owner_ready.py run <script> --repo <dir> [--ref main] [--out F] -- <cmd…>` writes the dry-run record (`<script>.dry.out` by default) with the `# owner_ready` header (script sha256, repo, ref, head, at) and the `rc=` footer. A command that names a real clinician id is refused before it runs (exit 5, no record).
- **b · OWNER-READY-CHECK-1:** `check` prints `READY owner step …` (exit 0) only when the script sha256, the ref's head and rc 0 all still hold. Otherwise it prints `NOT READY owner step … — <every reason>` (exit 1). `OWNER_READY=off` is reported and the check is skipped.
- **c · OWNER-READY-CENSUS-1:** `census <dir>` gives one READY / NOT READY / UNREADABLE line for every `*.dry.out` record (depth ≤ 4), then a count line. It exits 0 only when every record is READY.

## Notes
- No gate, daemon, pilot or clinical-mp checkout was run or touched. The only `~/_eos` file read was the saved patch that G-1 names, to hash and apply it.
