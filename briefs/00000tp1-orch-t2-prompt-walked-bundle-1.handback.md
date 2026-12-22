# ORCH-T2-PROMPT-WALKED-BUNDLE-1 — handback

## STATUS: DONE

**Commit:** `b0380c8` (patch applied verbatim; 6 edited, 11 new; same `git patch-id` as the patch file). Kanban 2279, 2280, 2281, 2282.

## Predecessor
HEAD was `88a7110`.

## A0 (at HEAD, before any edit)
1. `git ls-files scripts/t2_walk.py tests/t2_records.py tests/fixtures/t2_prompts_20261222` → no output
2. `git grep -c -F 'walk-proof' -- scripts/t2_prompt_check.py` → no output
3. `git grep -n -F "case 'control'" -- scripts/pilot_t1_driver.mjs` → no output

## G-1
- `sha256sum ~/_eos/s7core93/patches/00000tp1-orch-t2-prompt-walked-bundle-1.patch` → `bf7ea34fb83ea7bfc21b8ea1e1ca671fb118830702c0b2759ef855e3f9636263` (matches)
- RED (`git apply --include='tests/*'`, the four P-1 files on main's code): **1 error in 0.54s** — `tests/test_t2_walk_1.py`, `ModuleNotFoundError: No module named 't2_walk'` (brief: 1 error). The collection error stopped the run, so the other three files ran no test on main's code.
- `git apply -R --include='tests/*'` → rc=0; `git apply <patch>` → rc=0 (one trailing-whitespace warning, in a fixture prompt); `git apply -R --check <patch>` → rc=0

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_t2_prompt_values_1.py tests/test_t2_prompt_walked_1.py tests/test_t2_walk_1.py tests/test_t2_prompt_pilot_store_1.py` → **63 passed in 2.07s**
- **P-2:** `python3 -m pytest -q tests/test_t2_prompt_build_check_1.py tests/test_t2_prompt_build_stamp_1.py tests/test_t2_prompt_choices_1.py tests/test_t2_prompt_login_email_1.py` → **57 passed in 4.35s**
- **P-3:** `python3 -m py_compile scripts/t2_prompt_check.py scripts/t2_walk.py` → rc=0; `node --check scripts/pilot_t1_driver.mjs` → rc=0
- **P-4:** `python3 scripts/t2_prompt_check.py tests/fixtures/t2_prompts_20261222/dev-507b5bbc.md --ref 507b5bbcdcc1654c6cf7e633700be349efde6dc0` → **exit 1**, `NOT READY — 37 missing or uncovered`. The two lines:
  - `❌ number 3.28 in check A3's PASS line (hs-CRP) — no `- value:` entry reads it from Patient/abfdd5da-ab36-434d-828f-74501aae2e04 — Patient/abfdd5da-ab36-434d-828f-74501aae2e04's record reads hs-CRP 1.21 (Observation/2d1e8b8d-855b-4df6-b82f-a266872e6def valueQuantity.value): add `- value: hs-CRP <number> = <Type>/<id> <path>` with what the record holds (George 2026-12-22 13:12 ET (S7-CORE-93), T2-PROMPT-VALUES-1)`
  - `❌ step A5 type "General plan" — not walked — Encounter/05ea2bbd-e28a-4329-b0f6-11f11f432d98 has the booked reason "Longevity review: baseline results and plan", and a visit's boxes differ with it (T2-PROMPT-WALKED-1)`
  - Also refused, not named in the brief: `fact Encounter/05ea2bbd… status = "planned"` — the dev store now reads `finished`.
- **P-5:** `git diff --stat main` (before this handback was added) → only ALLOWED files: 17 files changed, 2483 insertions(+), 25 deletions(-)

## RULE #8
GRANT TP1-G1 used, as the patch carries it: one `T2_PROMPT_WALK=off` line in one test of each of the four files. In `tests/test_t2_prompt_build_check_1.py` that test's signature also gains the `monkeypatch` fixture the line needs. No assertion changed.

## G-2 fixes
None. No F- lines.

## Observations on the shipped code (not changed: the patch is locked and the predicates are green)
From reading `onlypatient` in `scripts/pilot_t1_driver.mjs`; not reproduced in a browser.
1. **The hold stops writes that name another patient, not every write off the twin.** A PATCH or DELETE on another patient's Observation or Encounter carries no `Patient/<id>`, so it would pass. So would a write to a record that belongs to no patient. What limits this is the walk itself: it stops on another patient's page, and it presses nothing on `/admin` and `/settings`.
2. **Any `$graphql` POST counts as a read,** so a GraphQL mutation naming another patient would pass too. I did not check whether the app sends any.

## Not run by the executor
- The pinset and the full unit suite: left to the route gate per the test-scope rule.
- No typecheck: this repo has no `tsconfig.json`; P-3 stands in.
- `scripts/t2_walk.py` was not run for real, and no browser was opened. The brief's LIVE RUN results were not re-measured here.
- P-4 was the only store access (dev store, GET only). The only `~/_eos` file read was the G-1 patch the brief names.
