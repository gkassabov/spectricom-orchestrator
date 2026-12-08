# HANDBACK — PILOT-REFRESH-1 (Kanban 1279) — route PILOT-REFRESH 1 of 4

## STATUS: DONE

**Commit:** `9bb3239` — PILOT-REFRESH-1 (scripts/pilot_refresh.py + tests/test_pilot_refresh_1.py)
**Branch:** `orch-orch-000001279-pilot-refresh-1`
**Base:** f744658 (`git merge-base --is-ancestor 663f61e HEAD` → exit 0)

## A0 (at HEAD, before any edit)
1. `git ls-files scripts/pilot_refresh.py tests/test_pilot_refresh_1.py` → 0 lines ✔
2. `git grep -n -F 'pilot_refresh' -- '*.py' '*.sh'` → 0 lines ✔
3. `git grep -n -F 'def stop_markers() -> list:' -- queue_daemon.py` → `queue_daemon.py:140:def stop_markers() -> list:` (1 line) ✔

## G-1
- `sha256sum ~/_eos/s7core76/orch/pr/patches/pREFRESH.patch` → `7c57fa31953ffb7bd8350649819bb30e66ef2048ff63717b8a62813ae38c5e99` (matches)
- stat: scripts/pilot_refresh.py +799 · tests/test_pilot_refresh_1.py +323 · 2 files, 1122 insertions(+)
- `git apply --include='tests/test_pilot_refresh_1.py' …` → RED → `git apply --exclude='tests/test_pilot_refresh_1.py' …` → applied
- `git apply -R --check …pREFRESH.patch` → exit 0

## RED / GREEN
- **RED** (test file alone): `python3 -m pytest -q -p no:cacheprovider tests/test_pilot_refresh_1.py` → exit 2, 1 error during collection: `ModuleNotFoundError: No module named 'pilot_refresh'`
- **GREEN** (G-1 whole): the same → exit 0, **20 passed** in 1.43s

## PREDICATES
- **P-1:** 20 passed (GREEN above) ✔
- **P-2:** `python3 -m py_compile scripts/pilot_refresh.py` → exit 0 ✔
- **P-3:** `git diff --name-only 663f61e | grep -v '^tests/'` at HEAD lists `scripts/pilot_refresh.py` **plus** files from the commits that merged after 663f61e (3333373 / 539987e LITERAL-EXPANSION-CAP-1, d60bf9c / f744658 GATE-PHASE-MACHINE-CLEAR-1): `briefs/00000001283-literal-expansion-cap-1.handback.md`, `briefs/00000001289r-gate-phase-machine-clear-1.handback.md`, `config/repos.yaml`, `orchestrator.py`, `scripts/heavy_leg.py`. Scoped to this change alone: `git diff --name-only HEAD~1 HEAD | grep -v '^tests/'` → `scripts/pilot_refresh.py` only ✔. (The extra lines come from the base having moved forward, which the brief allows with "at or after"; this change adds nothing outside the two allowed files.)
- **P-4:** `python3 scripts/pilot_refresh.py status` → `pilot runs ddc133ce · never refreshed by pilot-refresh` (exit 0). Before running it I checked that `status` only reads: the app unit's `WorkingDirectory=` line and `state/pilot-refresh*.json`. It makes no HTTP call, runs no systemctl, starts no subprocess and writes nothing. No `plan`, `health`, `build`, `switch`, `run` or `rollback` was run against the live pilot.

## Test scope
Only the new test file, by path. No suite run and no build (the gate runs those). The tests fake the Host (git / tar / npm / systemctl / HTTP), and ORCH_DIR, units, trees and the daemon log all live in tmp_path.

## Secrets
No `.env`, `config/slack-webhook.json` or credential was read or printed.

## Notes
- The brief file `briefs/000001279-pilot-refresh-1.md` is still untracked (as at fire time) and is not committed.
- OPEN ITEMS (FREEZE narrowing, old-tree pruning) are untouched and left to George / Gemma.
