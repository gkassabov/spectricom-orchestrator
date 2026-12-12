# EXEC-AUTH-FIXTURE-CLOCK-1 (Kanban 1507) — handback

## STATUS: DONE

**Commit:** `38a1031` — `tests/test_executor_auth.py` +6 −0 (the saved patch, applied verbatim). No product file changed.

## Predecessor
`git merge-base --is-ancestor 10f4502 HEAD` → rc=0 (HEAD = main = `6a8213a`).

## A0 · as built (at HEAD, before the edit)
1. `NOW = datetime(2026, 11, 11, 9, 0, 0, tzinfo=timezone.utc)` → `tests/test_executor_auth.py:34`. The brief says `:35`, but the line is already `:34` at the brief's own base `10f4502` (`git grep … 10f4502` → `:34`). The brief's number is off by one; the text matches exactly.
2. `def status_json(logged_in=True, expires=NOW + timedelta(days=29)) -> str:` → `:44` (matches).
3. `monkeypatch.setattr(slack_notify, "send_slack", lambda text, blocks=None: True)` → `:214`, one hit (matches).
4. `v = executor_auth.probe()` → `queue_daemon.py:3211`. The brief says `:3170`, which is the line at `10f4502`. The only commit since then that touches this file is `d727025` (ORCH-OWNER-COMMS-BUNDLE-1 / 00000oc1, +41 lines above this call). The brief expected 00000oc1 to merge first (OPEN ITEMS 2). That diff does not touch `probe` or `executor_auth`, and the call text is unchanged.
5. `grep -c "assert" tests/test_executor_auth.py` → `80`.

**Executor's call on STOP (a):** A0 1 and 4 differ only in line number. Both anchor texts match exactly, and each shift has a cause that can be checked (the brief's off-by-one, and the 00000oc1 merge it anticipated). The real check that main had not changed is STOP (d), and it held: 7 failed / 39 passed, with the same 7 names and the same captured cause. So I proceeded and did not stop.

## G-1
- `sha256sum ~/_eos/s7core81/patches/exec-auth-fixture-clock-1.patch` → `99b4a8473b41a214023e4072e421baf9a2da755f1d55e5bbedde90802ef74347` (matches).
- **RED at HEAD:** `python3 -m pytest -q tests/test_executor_auth.py` → `7 failed, 39 passed in 0.66s`. The 7 are all `TestPC2Daemon::`: `test_a_refused_refresh_pauses_executor_auth_and_leaves_the_brief_queued`, `test_a_live_timeout_pauses_executor_check_never_executor_auth`, `test_a_later_poll_with_the_probe_ok_does_not_lift_the_pause[live0]`, `[live1]`, `test_ok_fires_as_today_and_names_the_check_to_the_route`, `test_admission_waits_three_times_then_one_live_call_after_the_claim`, `test_a_refusal_releases_the_claim`. Captured line: `🛡 executor-auth: BLOCKED — the executor's login expired at 2026-12-10T09:00:00Z`.
- `git apply <patch>` → rc=0 (1 file, +6 −0). `git apply -R --check <patch>` → rc=0.
- `probe`'s signature (`executor_auth.py:101`) is `probe(env=None, now=None, within_s=None)`. The wrapper passes the same defaults through, so only `now` changes.

## G-2
None.

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_executor_auth.py` → `46 passed in 0.41s`; second run → `46 passed in 0.41s`.
- **P-2:** `git diff --name-only main` → `tests/test_executor_auth.py` (plus this handback).
- **P-3:** `git diff main -- tests/test_executor_auth.py | grep -c '^[-+].*assert'` → `0`; `grep -c "assert"` → `80` (equals A0-5).
- **P-4:** `python3 -m py_compile tests/test_executor_auth.py` → rc=0.

## Not run
The full suite and the related set, which the route gate runs.
