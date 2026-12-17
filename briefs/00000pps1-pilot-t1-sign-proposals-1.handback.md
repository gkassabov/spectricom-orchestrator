# PILOT-T1-SIGN-PROPOSALS-1 — handback (Kanban 1844)

## STATUS: DONE

**Commit:** `933cd20` on `orch-orch-00000pps1-pilot-t1-sign-proposals-1` (parent `f7ec0b9`).
Shipped: the saved patch applied verbatim — `scripts/pilot_t1.py` (`SIGN_WARNING_SEL`, `PROPOSAL_REASON_LABEL`, `PROPOSAL_DISMISS_REASON`, `note_json`, `css_attr`, `Journey.answer_proposals`, `Journey.readback_dismissed`), `scripts/pilot_t1_driver.mjs` (`click` / `fill` take `within`; `signstate` returns `warning` / `proposals` / `force`, read only), and the new `tests/test_pilot_t1_sign_proposals_1.py` (SP-1 … SP-9). No existing test edited.

## Predecessor
`git merge-base --is-ancestor f7ec0b9 HEAD` → rc=0 (HEAD `f7ec0b908014207546f672c8dbe41feee4c69c37`).

## A0 (at HEAD before any edit)
1. `git ls-files tests/test_pilot_t1_sign_proposals_1.py` → no output ✔
2. `scripts/pilot_t1.py:831:        self.do({"op": "click", "text": "Sign and submit →", "exact": True, "timeout": 15000, "ms": 12000})` → one line ✔
3. `scripts/pilot_t1_driver.mjs:98:    case 'signstate': return await page.evaluate(() => {` → one line ✔
4. `scripts/pilot_t1.py:227:def note_ai(doc: dict) -> dict:` → one line ✔

## G-1
- `sha256sum ~/_eos/s7core86/patches/orch-pps1-pilot-t1-sign-proposals-1.patch` → `6c628ab436eb1c3420ff2b0e083a1ba2912b338a8f8c093de3d283de268871aa` ✔ (matches)
- RED: `git apply --include='tests/*'` → `python3 -m pytest -q tests/test_pilot_t1_sign_proposals_1.py` → **8 failed, 1 passed in 0.39s** (matches the brief's 8 failed / 1 passed; SP-6 passes on main by design)
- `git apply -R --include='tests/*'` → ok; `git apply <patch>` → ok (2 modified, 1 new); `git apply -R --check <patch>` → rc=0 ✔

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_pilot_t1_sign_proposals_1.py` → **9 passed in 0.21s** ✔
- **P-2:** none (per brief).
- **P-3:** `python3 -m py_compile scripts/pilot_t1.py tests/test_pilot_t1_sign_proposals_1.py` → rc=0 ✔; `node --check scripts/pilot_t1_driver.mjs` → rc=0 ✔
- **P-4:** `python3 scripts/pilot_t1.py readback --patient 1b11e675-78ce-48dd-ab3a-1d04676bc943 --since 2026-12-16T23:25:00Z` → **exit 1**, one `readback <step>:` line per step 1–9, no traceback (GET only — `readback` builds its `Fhir` client's `get` / `search`; nothing written):
  - request PASS (`Communication/8f03e861…`)
  - booking PASS (`Task/33795fbe…`, `Appointment/8ed09ad5…` checked-in)
  - intake PASS
  - rooming PASS (`Encounter/e6bef403…`)
  - visit PASS (draft `DocumentReference/b20c6267…`, `Composition/9e4ffcd2…`)
  - sign FAIL "read-back: a final Composition for Encounter/e6bef403-b63e-4aa3-acb2-9d26478c9124 not found within 60 s" (as expected — the abandoned 18:25 twin was never signed)
  - baseline FAIL (active Longevity CarePlan not found within 60 s), release FAIL (released visit summary not found within 60 s), ack FAIL `'avs'` — downstream of the unsigned visit
- **P-5:** `git diff --stat main` → `scripts/pilot_t1.py | 93`, `scripts/pilot_t1_driver.mjs | 14`, `tests/test_pilot_t1_sign_proposals_1.py | 232` — 3 files, 333 insertions, 6 deletions; only the ALLOWED files ✔

## GATE RUNS
Not run by the executor (per brief): `tests/test_pilot_t1_journey_1.py`, `tests/test_pilot_t1_shadow_booking_1.py`, `tests/test_t2_prompt_choices_1.py`, `tests/test_script_live_probe_1.py` — the route gate runs them.

## G-2 fixes
None — every P-line green on the verbatim patch.

## Notes
- The brief's line 18 / STOP (e) says not to touch or read `~/_eos`, but G-1 names the patch at `~/_eos/s7core86/patches/…`. I read only that one patch file (sha256 + `git apply`), as G-1 directs; nothing else under `~/_eos` was read. Flagging the wording for the next brief template.
- P-4 ran from this worktree against the pilot's FHIR in `readback` mode only. `pilot_t1.py run`, `pilot_refresh.py` and `queue_daemon.py` were not run.
