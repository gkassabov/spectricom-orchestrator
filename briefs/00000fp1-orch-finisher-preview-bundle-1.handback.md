# ORCH-FINISHER-PREVIEW-BUNDLE-1 — handback (Kanban 1849, 1850, 1851)

## STATUS: DONE

Commit: `c86e1c3` (on `orch-orch-00000fp1-orch-finisher-preview-bundle-1`, parent `22edc25`) — the saved patch applied verbatim: `prefire.py`, `scripts/finish_route.py` modified; `tests/test_finish_route_preview_drywhen_1.py` new. No existing test edited; no file outside ALLOWED FILES touched.

## Predecessor
- `git merge-base --is-ancestor 22edc25 HEAD` → rc 0 (HEAD `22edc25`)

## A0 (pasted at HEAD before any edit)
1. `git ls-files tests/test_finish_route_preview_drywhen_1.py` → (no output)
2. `git grep -n -F 'def dry_required_when_problems(filepath: Path)' -- prefire.py` → `prefire.py:3854:def dry_required_when_problems(filepath: Path) -> list[str]:`
3. `git grep -n -F 'dry_required_when_due' -- prefire.py scripts/finish_route.py` → (no output)
4. `git grep -n -F 'def step_autofill(self)' -- scripts/finish_route.py` → `scripts/finish_route.py:407:    def step_autofill(self) -> None:`
5. `git grep -n -F 'QUEUE-STEM-CLASS-CENSUS-1] read-only' -- prefire.py` → `prefire.py:5847:    if sys.argv[1:2] == ["--stems"]:                                    # [QUEUE-STEM-CLASS-CENSUS-1] read-only`

Counts 0 1 0 1 1 (matches the brief).

## G-1
- Patch sha256: `65a46d81021956d064f22375576024ba466a8331b9fccb30a7fd3fd0a89f5213` (matches)
- `git apply --include='tests/*' <patch>` → rc 0
- RED (new test file on main's code): `19 failed in 0.51s`
- `git apply -R --include='tests/*' <patch>` → rc 0; `git apply <patch>` → rc 0 (2 modified, 1 new); `git apply -R --check <patch>` → rc 0

## G-2
None. No `F-` lines; every P-line went green on the first run.

## Predicates
- **P-1:** `python3 -m pytest -q tests/test_finish_route_preview_drywhen_1.py` → `19 passed in 0.84s`
- **P-2:** none (the patch changes no other test file)
- **P-3:** `python3 -m py_compile prefire.py scripts/finish_route.py` → rc 0
- **P-4:** `git diff --stat main` → `prefire.py | 38`, `scripts/finish_route.py | 172`, `tests/test_finish_route_preview_drywhen_1.py | 430`; 3 files changed, 628 insertions(+), 12 deletions(-) — only the ALLOWED files
- **GATE RUNS:** the pinset files are left to the route gate. Following the brief's test scope, the executor did not run them.

## Shipped
- **a · FINISH-PREVIEW-1:** `finish_route.py` step 0 `preview` (spec `"preview": true` or `--preview`; `FINISH_PREVIEW=off` skips it): `prefire.py --draft` on the work copy before any leg; `PREVIEW_TEXT` classes are a red, every other class is listed as leg/autofill work.
- **b · FINISH-DRYWHEN-AUTOLEG-1:** `prefire.py` `dry_required_when_due` + read-only `--drywhen-due` CLI (`dry_required_when_problems` output unchanged); `finish_route.py` step 2 runs each due DRYWHEN run through the spec's `run_leg` and writes the result line into the work copy's DRY RUN block.
- **c · FINISH-DRAFT-ALL-1:** step-4 / step-7 reds say a count line with class counts plus every problem line; the ✗ line is unchanged.

## Notes
- No gate, daemon, pilot or clinical-mp checkout was run or touched. The only `~/_eos` file read was the saved patch that G-1 names, to hash and apply it.
