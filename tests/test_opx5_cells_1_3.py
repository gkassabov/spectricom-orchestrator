"""OPX5-CELLS-1-3 (Kanban 1379; retro S7-CORE-77 P6; EOS §9 OPX-5 cells 1 and 3; the S7-CORE-77 hand count's rules,
Spectricom_S7-CORE-77_Retrospective §OPX-5 footnote).

  C1  a passed fire whose route first-parent commits name is merged: CFR <failures>/<merged>, split by repo, sourced
  C2  a later `Revert` commit naming the route is a change failure
  C3  a passed fire no first-parent commit names is not merged; no merge ⇒ CFR `not measured —`, never 0
  C4  the commit names the route by `fix: <stem> `, its upper-case name, or its row token opening a parenthesis
  E1  red on main: a verdict's `merge-base <sha> … red there too: <files>` makes the route merged at <sha> a change
      failure; first seen → the first later merge touching a red file is one FAIL→merge case
  E2  nightly: a full gate's NEW FAILURES line; its fix = the first later merge touching a failing file; the routes
      the fix's commit message names are change failures
  E3  red at a base no route of the window merged is not counted
  R1  FAIL→merge: the FAIL verdict line → the merging fire's Finished; `r` re-fires and leading zeros are one route
  R2  a FAIL with no merge by --until is open and listed; only open ⇒ `not measured —`
  R3  median / max (H:MM:SS) over closed cases; `blocked` is a case like `failed`; none ⇒ `none`
  T1  zone-less log times are the box's local time; a line clock is read on its log's date
  U1  no repos.yaml / git unreadable / no fire in the window ⇒ the cells say why
  K1  the CLI prints one 7-cell row with no `|` inside a cell
"""

import os
import statistics
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import opx5  # noqa: E402

UTC = timezone.utc
T0 = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)


def _git(repo: Path, *args, at: datetime = None):
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t",
               GIT_COMMITTER_EMAIL="t@t")
    if at is not None:
        env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = at.isoformat()
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, env=env, check=True).stdout


@pytest.fixture
def orch(tmp_path):
    """An orchestrator dir with config/repos.yaml naming one repo `demo` (a git repo on main) and its log dir."""
    repo = tmp_path / "demo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "commit", "-q", "--allow-empty", "-m", "base", at=T0 - timedelta(days=1))
    od = tmp_path / "orch"
    (od / "config").mkdir(parents=True)
    (od / "config" / "repos.yaml").write_text(f"repos:\n  demo:\n    project_dir: {repo}\n    merge_target: main\n")
    (od / "logs" / "demo").mkdir(parents=True)
    return od, repo


def fire(od: Path, stem: str, status: str, start: datetime, mins: int = 20, final: str = " | gate: x"):
    """One route log the daemon's way: zone-less Started / Finished (here UTC, read with log_tz=UTC); the FINAL STATUS
    line 2 s before Finished."""
    end = start + timedelta(minutes=mins)
    name = f"orch-{stem}-{start.strftime('%Y%m%d-%H%M%S')}.log"
    (od / "logs" / "demo" / name).write_text(
        f"=== QUEUE ROUTE ===\nBatch: {stem}.md\nStarted: {start.replace(tzinfo=None).isoformat()}\n\n"
        f"{(end - timedelta(seconds=2)).strftime('%H:%M:%S')} [INFO   ] 🏁 FINAL STATUS: {status}{final}\n"
        f"Finished: {end.replace(tzinfo=None).isoformat()}\n")
    return end


def commit(repo: Path, subject: str, at: datetime, body: str = "", path: str = None) -> str:
    if path:
        p = repo / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(f"{subject}\n")
        _git(repo, "add", path)
    _git(repo, "commit", "-q", "--allow-empty", "-m", subject, *(["-m", body] if body else []), at=at)
    return _git(repo, "rev-parse", "HEAD").strip()


def cells(od: Path, since=T0 - timedelta(hours=1), until=T0 + timedelta(days=1)):
    r = opx5.row("S7-CORE-X", od, since, until, log_tz=UTC)
    return [c.strip() for c in r.strip().strip("|").split("|")]


def merged(od, repo, stem, start, mins=20, path=None, body=""):
    end = fire(od, stem, "passed", start, mins)
    sha = commit(repo, f"fix: {stem} — 1 briefs", start + timedelta(minutes=5), body=body, path=path)
    return end, sha


# ── C · cell 1 CFR ───────────────────────────────────────────────────────────────────────────────────────────────────
def test_C1_a_named_merge_counts_split_by_repo_with_its_source(orch):
    od, repo = orch
    merged(od, repo, "1261-voice-answer-last-lab-1", T0)
    c = cells(od)
    assert c[2].startswith("CFR 0/1 (demo 0/1; change failures: none; ")
    assert "logs/<repo>/orch-*.log + full-gate-*.log + git log --first-parent (demo main)" in c[2]


def test_C2_a_revert_naming_the_route_is_a_change_failure(orch):
    od, repo = orch
    merged(od, repo, "1261-voice-answer-last-lab-1", T0)
    merged(od, repo, "1262-other-1", T0 + timedelta(hours=1))
    commit(repo, 'Revert "fix: 1261-voice-answer-last-lab-1 — 1 briefs"', T0 + timedelta(hours=3))
    assert cells(od)[2].startswith("CFR 1/2 (demo 1/2; change failures: 1261-voice-answer-last-lab-1 (reverted);")


def test_C3_no_merge_is_not_measured_never_zero(orch):
    od, repo = orch
    fire(od, "1263-not-merged-1", "passed", T0)
    commit(repo, "an unrelated commit", T0 + timedelta(minutes=15))
    c = cells(od)[2]
    assert c.startswith("CFR not measured — no merged route in the window (1 fire(s);") and " 0/" not in c


@pytest.mark.parametrize("stem, subject", [
    ("000001353-orch-glue-bundle-1", "ORCH-GLUE-BUNDLE-1 (1353 + 1354 + 1355; S7-CORE-78 Lane ORCH)"),
    ("1319-pilot-t1-sign-blockers-1", "PILOT-T1-SIGN-BLOCKERS-1 (1319; P0-infra)"),
    ("1288r-l-omega3-partner-1", "L-OMEGA3 thing (1288r, Kanban 1288): row-27"),
    ("0000001310-main-red-sf23-dexa-pin-1", "fix: 0000001310-main-red-sf23-dexa-pin-1 — 1 briefs"),
    ("1287r-l-fitness-pick-1", "SIT-L-BASELINE-PINS-1 (1320): re-pin the counts that 1287r L-FITNESS-PICK-1 moved"),
])
def test_C4_the_commit_names_the_route(stem, subject):
    assert opx5.names_route(subject, stem)


@pytest.mark.parametrize("stem, subject", [
    ("1306-l-dexa-biennial-1", "L-DEXA-BIENNIAL-12 (13060, Kanban 13060)"),
    ("1288-x-1", "Kanban 12880 (12880, x)"),
    ("1261-voice-answer-last-lab-1", "fix: 1261-voice-answer-last-lab-12 — 1 briefs"),
])
def test_C4_a_near_name_is_not_the_route(stem, subject):
    assert not opx5.names_route(subject, stem)


def test_C4_a_commit_before_the_fire_started_does_not_merge_it(orch):
    od, repo = orch
    commit(repo, "fix: 1264-early-1 — 1 briefs", T0 - timedelta(minutes=5))
    fire(od, "1264-early-1", "passed", T0)
    assert cells(od)[2].startswith("CFR not measured — no merged route")


# ── E · red episodes ─────────────────────────────────────────────────────────────────────────────────────────────────
RED_FINAL = (" | gate: FAIL(product) — unit: regression (…; already-red check: merge-base {base} run of 2 file(s) in "
             "8.2s — red there too: src/sf23.test.ts; green there: sit/other.test.ts (baseline known-reds))")


def test_E1_red_on_main_blames_the_route_merged_at_the_base_and_times_the_fix(orch):
    od, repo = orch
    _, base = merged(od, repo, "1306r-l-dexa-biennial-1", T0, path="src/cadence.ts")
    seen_end = fire(od, "1287-l-fitness-pick-1", "failed", T0 + timedelta(hours=1), final=RED_FINAL.format(base=base[:7]))
    seen = seen_end - timedelta(seconds=2)
    start = T0 + timedelta(hours=4)
    fix_end, _ = merged(od, repo, "0000001310-main-red-sf23-dexa-pin-1", start, path="src/sf23.test.ts")
    c = cells(od)
    assert c[2].startswith("CFR 1/2 (demo 1/2; change failures: 1306r-l-dexa-biennial-1 (red on main → "
                           "0000001310-main-red-sf23-dexa-pin-1);")
    want = opx5._hms((fix_end - seen).total_seconds())
    assert want == "3:00:02"
    assert c[4].startswith(f"FAIL→merge median {want} / max {want} (n 1 closed; 1 open: 1287-l-fitness-pick-1;")
    closed, opened = opx5.repair(opx5.measure(od, T0 - timedelta(hours=1), T0 + timedelta(days=1), UTC),
                                 T0 + timedelta(days=1))
    assert ("red on main at %s" % base[:7], (fix_end - seen).total_seconds()) in [(w, s) for w, s in closed]
    assert opened == ["1287-l-fitness-pick-1"]


NIGHTLY = ("{clock} [ERROR  ] 🌙 full-gate demo @ a170c00 (main): NEW FAILURES — sit FAIL(product) (253 files | "
           "confirmed failing alone: sit/l-baseline.test.ts, sit/assign.test.tsx); local files linked 1/1\n")


def test_E2_a_nightly_red_blames_the_routes_its_fix_names(orch):
    od, repo = orch
    merged(od, repo, "1287r-l-fitness-pick-1", T0, path="src/fitness.ts")
    merged(od, repo, "1288r-l-omega3-partner-1", T0 + timedelta(hours=1), path="src/omega.ts")
    red = T0 + timedelta(hours=5)
    (od / "logs" / "demo" / "full-gate-20261208-163000.log").write_text(
        f"Started: {(red - timedelta(hours=1)).replace(tzinfo=None).isoformat()}\n"
        + NIGHTLY.format(clock=red.strftime("%H:%M:%S"))
        + f"Finished: {(red + timedelta(seconds=5)).replace(tzinfo=None).isoformat()}\n")
    start = red + timedelta(hours=1)
    end = fire(od, "1320-sit-l-baseline-pins-1", "passed", start)
    commit(repo, "SIT-L-BASELINE-PINS-1 (1320): re-pin the two counts that 1287r L-FITNESS-PICK-1 moved",
           start + timedelta(minutes=5), path="sit/assign.test.tsx")
    c = cells(od)
    assert c[2].startswith("CFR 1/3 (demo 1/3; change failures: 1287r-l-fitness-pick-1 (nightly a170c00 → "
                           "1320-sit-l-baseline-pins-1);")
    assert c[4].startswith(f"FAIL→merge median {opx5._hms((end - red).total_seconds())} / max ")
    assert "(n 1 closed; 0 open;" in c[4]


def test_E2_a_nightly_with_no_fix_is_open(orch):
    od, repo = orch
    merged(od, repo, "1287r-l-fitness-pick-1", T0, path="src/fitness.ts")
    red = T0 + timedelta(hours=5)
    (od / "logs" / "demo" / "full-gate-20261208-163000.log").write_text(
        f"Started: {(red - timedelta(hours=1)).replace(tzinfo=None).isoformat()}\n"
        + NIGHTLY.format(clock=red.strftime("%H:%M:%S")))
    c = cells(od)
    assert c[2].startswith("CFR 0/1 (")
    assert c[4].startswith("FAIL→merge not measured — nothing repaired yet (1 open: nightly a170c00;")


def test_E3_red_at_a_base_no_window_route_merged_is_not_counted(orch):
    od, repo = orch
    merged(od, repo, "1261-a-1", T0)
    fire(od, "1262-b-1", "failed", T0 + timedelta(hours=1), final=RED_FINAL.format(base="deadbee"))
    c = cells(od)
    assert c[2].startswith("CFR 0/1 (demo 0/1; change failures: none;")
    assert "red on main" not in c[4]


# ── R · cell 3 FAIL→merge ────────────────────────────────────────────────────────────────────────────────────────────
def test_R1_fail_to_merge_runs_from_the_fail_verdict_to_the_merging_fire(orch):
    od, repo = orch
    failed_end = fire(od, "1306-l-dexa-biennial-1", "failed", T0, mins=42)
    start = failed_end + timedelta(hours=2)
    merged_at, _ = merged(od, repo, "1306r-l-dexa-biennial-1", start)
    c = cells(od)[4]
    assert merged_at - (failed_end - timedelta(seconds=2)) == timedelta(hours=2, minutes=20, seconds=2)
    assert c.startswith("FAIL→merge median 2:20:02 / max 2:20:02 (n 1 closed; 0 open; FAIL / blocked verdict")


def test_R1_leading_zeros_and_refire_marks_are_one_route():
    assert opx5.route_key("00001298r-signin-policy-canary-1") == opx5.route_key("1298-signin-policy-canary-1")
    assert opx5.route_key("1306rr-x-1") == "1306-x-1"
    assert opx5.route_key("0000l5a-l-omega3-order-partner-1") == "l5a-l-omega3-order-partner-1"


def test_R2_an_unmerged_fail_is_open_and_listed(orch):
    od, repo = orch
    fire(od, "1287-l-fitness-pick-1", "failed", T0)
    c = cells(od)[4]
    assert c.startswith("FAIL→merge not measured — nothing repaired yet (1 open: 1287-l-fitness-pick-1;")


def test_R2_a_merge_after_until_is_still_open(orch):
    od, repo = orch
    fail_end = fire(od, "1287-l-fitness-pick-1", "failed", T0)
    start = fail_end + timedelta(hours=5)
    merged(od, repo, "1287r-l-fitness-pick-1", start)
    assert "1 open: 1287-l-fitness-pick-1" in cells(od, until=start + timedelta(minutes=10))[4]


def test_R3_median_and_max_over_closed_cases_blocked_counts(orch):
    od, repo = orch
    t = T0
    for stem, gap_h in (("1301-a-1", 1), ("1302-b-1", 3), ("1303-c-1", 2)):
        end = fire(od, stem, "failed", t)
        start = end - timedelta(seconds=2) + timedelta(hours=gap_h) - timedelta(minutes=20)
        merged(od, repo, stem.replace("-", "r-", 1), start)
        t += timedelta(minutes=30)
    fire(od, "1304-d-1", "blocked", T0 + timedelta(hours=1))
    fire(od, "1305-e-1", "failed", T0 + timedelta(hours=2))
    c = cells(od)[4]
    assert c.startswith("FAIL→merge median 2:00:00 / max 3:00:00 (n 3 closed; 2 open: 1304-d-1, 1305-e-1;")


def test_R3_median_of_an_even_count_rounds_half_up():
    assert opx5._hms(statistics.median([15388, 15692])) == "4:19:00"     # S7-CORE-77: 4:16:28 and 4:21:32
    assert opx5._hms(15539.5) == "4:19:00"


def test_R3_no_fail_is_a_measured_none(orch):
    od, repo = orch
    merged(od, repo, "1304-d-1", T0)
    assert cells(od)[4].startswith("FAIL→merge none — no FAIL or red episode among 1 fire(s) (")


# ── T · zone ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def test_T1_zone_less_log_times_are_the_box_local_time():
    naive = datetime(2026, 12, 8, 14, 49, 35)
    assert opx5._local("2026-12-08T14:49:35") == naive.astimezone().astimezone(UTC)
    assert opx5._local("2026-12-08T14:49:35", UTC) == naive.replace(tzinfo=UTC)


def test_T1_a_line_clock_reads_on_its_logs_date_across_midnight():
    near = datetime(2026, 12, 9, 0, 0, 3, tzinfo=UTC)
    assert opx5._clock("23:59:58", near, UTC) == datetime(2026, 12, 8, 23, 59, 58, tzinfo=UTC)
    assert opx5._clock("00:00:01", near, UTC) == datetime(2026, 12, 9, 0, 0, 1, tzinfo=UTC)
    start = datetime(2026, 12, 8, 23, 59, 50, tzinfo=UTC)              # a nightly: lines after its Started
    assert opx5._clock_after("00:41:41", start, UTC) == datetime(2026, 12, 9, 0, 41, 41, tzinfo=UTC)
    assert opx5._clock_after("23:59:59", start, UTC) == datetime(2026, 12, 8, 23, 59, 59, tzinfo=UTC)


# ── U · what cannot be measured says why ─────────────────────────────────────────────────────────────────────────────
def test_U1_no_repos_yaml(tmp_path):
    c = cells(tmp_path)
    assert c[2] == "CFR not measured — config/repos.yaml unreadable (FileNotFoundError)"
    assert c[4] == "FAIL→merge not measured — config/repos.yaml unreadable (FileNotFoundError)"


def test_U1_no_fire_in_the_window(orch):
    od, repo = orch
    fire(od, "1261-x-1", "passed", T0 - timedelta(days=3))
    assert cells(od)[2] == "CFR not measured — no route log (logs/<repo>/orch-*.log) started in the window"


def test_U1_git_unreadable_is_said(orch):
    od, repo = orch
    fire(od, "1261-x-1", "passed", T0)
    (od / "config" / "repos.yaml").write_text(f"repos:\n  demo:\n    project_dir: {repo}-gone\n    merge_target: main\n")
    c = cells(od)
    assert c[2].startswith("CFR not measured — no merged route in the window (1 fire(s);")
    assert "git unreadable for demo" in c[2] and "git unreadable for demo" in c[4]


# ── K · the CLI ──────────────────────────────────────────────────────────────────────────────────────────────────────
def test_K1_the_cli_prints_one_row_of_seven_cells(orch):
    od, repo = orch
    now = datetime.now(UTC).replace(microsecond=0)
    start = (now - timedelta(hours=2)).astimezone().replace(tzinfo=None)   # the daemon's local, zone-less time
    log = od / "logs" / "demo" / f"orch-1290-k-1-{start.strftime('%Y%m%d-%H%M%S')}.log"
    log.write_text(f"Started: {start.isoformat()}\n🏁 FINAL STATUS: passed | gate: PASS\n"
                   f"Finished: {(start + timedelta(minutes=9)).isoformat()}\n")
    commit(repo, "K-1 (1290; route)", now - timedelta(hours=1, minutes=55))
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "opx5.py"), "--session", "S7-CORE-X", "--since",
                        (now - timedelta(hours=3)).isoformat(), "--orch-dir", str(od)],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    out = r.stdout.strip()
    assert out.count("\n") == 0 and out.count(" | ") == 6
    assert out.startswith("| OPX-5 | S7-CORE-X | CFR 0/1 (")
