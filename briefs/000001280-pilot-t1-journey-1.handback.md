# 000001280-pilot-t1-journey-1 — handback

## STATUS: DONE

**Commit:** `a69baec` — PILOT-T1-JOURNEY-1 (1280; route PILOT-REFRESH 2/4)

## A0 (at HEAD 1ead827, before any edit)
1. `scripts/pilot_refresh.py:571:def post_switch_checks(cfg: dict, host: Host, sha: str, args, log: Log) -> dict:` → 1 line ✔
2. `scripts/pilot_refresh.py:572:    return {"outcome": "NOT RUN", "summary": "no post-switch check yet"}` → 1 line ✔
3. `git ls-files scripts/pilot_t1.py scripts/pilot_t1_driver.mjs scripts/pilot_t1_notes.txt tests/test_pilot_t1_journey_1.py` → 0 lines ✔
4. `tests/test_pilot_refresh_1.py:51`, `tests/test_pilot_refresh_1.py:316` → 2 lines ✔
5. `scripts/pilot_refresh.py:66:    "freeze_markers": ["~/scp-review/FREEZE", "~/scp-review/FREEZE-PILOT"],` → 1 line ✔

All match the dry run.

## G-1
- `sha256sum ~/_eos/s7core76/orch/pr/patches/pT1.patch` → `70bb0ea91b6103a22a13c9f2a459269b9ae9657d5e1c56ad884ab79dd1bc99e4` (matches)
- `git apply --check` → exit 0; stat: 5 files changed, 1288 insertions(+), 4 deletions(-)
- `git apply --include='tests/test_pilot_t1_journey_1.py'` → exit 0 → RED
- `git apply --exclude='tests/test_pilot_t1_journey_1.py'` → exit 0 → GREEN
- `git apply -R --check` → exit 0

## RED / GREEN
- **RED:** `python3 -m pytest -q -p no:cacheprovider tests/test_pilot_t1_journey_1.py` → exit 2, 1 error (`ModuleNotFoundError: No module named 'pilot_t1'`)
- **GREEN (P-1):** the same → exit 0, **11 passed** in 0.42s

## Predicates
- **P-2:** `python3 -m pytest -q -p no:cacheprovider tests/test_pilot_refresh_1.py` → exit 0, **20 passed** in 0.89s
- **P-3:** `node --check scripts/pilot_t1_driver.mjs` (node v22.22.1) → exit 0; `python3 -m py_compile scripts/pilot_t1.py scripts/pilot_refresh.py` → exit 0
- **P-4:** `git diff --name-only HEAD~1 | grep -v '^tests/'` →
  ```
  scripts/pilot_refresh.py
  scripts/pilot_t1.py
  scripts/pilot_t1_driver.mjs
  scripts/pilot_t1_notes.txt
  ```

## Scope notes
- Only the ALLOWED FILES changed; no existing test edited (RULE #8).
- Not run (by brief): the orchestrator suite (the gate runs it); nothing run against the live pilot, its Medplum, its DB or a real browser; no `.env` / p2 env / credential read.
- STOP conditions: none hit.
