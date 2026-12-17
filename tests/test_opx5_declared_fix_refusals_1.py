"""[OPX5-DECLARED-FIX-1] [OPX5-PREFIRE-REFUSALS-1] [OPX5-FINISHER-REDS-1] S7-CORE-87. The S7-CORE-86 EOS row said
"opx5.py read 0/14 — it does not see a fix route" (hand CFR 1/14: MPR1 eda5ce96 → ORF1, a `## Red-on-main fix:`
brief), every row since S7-CORE-77 said "prefire A12–A14 not measured", and the dream of 12-17 found 26 finisher reds
across 12 routes no session saw. Temp git repos, temp orchestrator dirs and temp logs only.
  DF-1  a merged fire whose done brief is headed `## Red-on-main fix:` and names the culprit's merge sha makes that
        route a change failure "(red on main (declared by <fix>) → <fix>)"
  DF-2  a sha of a commit the culprit's merge brought in (its branch, not first-parent) names it too
  DF-3  `## Fixes route:` declares too; no such header, a sha of no window route, or no brief: as before
  DF-4  of several matches the latest route merged before the fix is the culprit; a route merged after the fix never is
  RF-1  cell 4 counts the window's prefire refusals, the OPX-1/-2/-3 lines and the other classes from the refusal log;
        with no refusal log both old texts stand word for word
  RF-2  refusal log lines out of the window or malformed are skipped
  RF-3  prefire.log_refusal writes one JSON line {at, brief, mode, classes}; nothing with no failure or
        PREFIRE_REFUSAL_LOG=off; an unwritable log never raises
  RF-4  prefire.report hands its failure lines to `refusals`; the CLI logs a refused run
  FR-1  finisher reds: `red at step <k>` / `dry red at step <k>` stage lines in the window, by step, across routes;
        other stages ignored; no file adds nothing
  FR-2  row(stages=…) carries it in cell 4; main() reads ~/_eos/<s7coreNN>/finish-stages.jsonl by default
"""
import io
import json
import os
import subprocess
import sys
import time
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT))
import opx5  # noqa: E402
import prefire  # noqa: E402

UTC = timezone.utc
T0 = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)


def _git(repo: Path, *args, at: datetime = None):
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t",
               GIT_COMMITTER_EMAIL="t@t")
    if at is not None:
        env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = at.isoformat()
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, env=env, check=True).stdout


@pytest.fixture
def orch(tmp_path):
    repo = tmp_path / "demo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "commit", "-q", "--allow-empty", "-m", "base", at=T0 - timedelta(days=1))
    od = tmp_path / "orch"
    (od / "config").mkdir(parents=True)
    (od / "config" / "repos.yaml").write_text(f"repos:\n  demo:\n    project_dir: {repo}\n    merge_target: main\n")
    (od / "logs" / "demo").mkdir(parents=True)
    (od / "queue" / "done").mkdir(parents=True)
    return od, repo


def fire(od, stem, status, start, mins=20):
    end = start + timedelta(minutes=mins)
    (od / "logs" / "demo" / f"orch-{stem}-{start.strftime('%Y%m%d-%H%M%S')}.log").write_text(
        f"=== QUEUE ROUTE ===\nBatch: {stem}.md\nStarted: {start.replace(tzinfo=None).isoformat()}\n\n"
        f"{(end - timedelta(seconds=2)).strftime('%H:%M:%S')} [INFO   ] 🏁 FINAL STATUS: {status} | gate: x\n"
        f"Finished: {end.replace(tzinfo=None).isoformat()}\n")
    return end


def merged(od, repo, stem, start):
    fire(od, stem, "passed", start)
    _git(repo, "commit", "-q", "--allow-empty", "-m", f"fix: {stem} — 1 briefs", at=start + timedelta(minutes=5))
    return _git(repo, "rev-parse", "HEAD").strip()


def merged_branch(od, repo, stem, start):
    """A route merged the daemon's way: a feature commit on a branch, then a --no-ff merge naming the stem."""
    fire(od, stem, "passed", start)
    _git(repo, "checkout", "-q", "-b", f"orch-{stem}")
    _git(repo, "commit", "-q", "--allow-empty", "-m", "FEATURE-X-1 (work)", at=start + timedelta(minutes=3))
    feat = _git(repo, "rev-parse", "HEAD").strip()
    _git(repo, "checkout", "-q", "main")
    _git(repo, "merge", "-q", "--no-ff", "-m", f"fix: {stem} — 1 briefs", f"orch-{stem}",
         at=start + timedelta(minutes=5))
    return feat, _git(repo, "rev-parse", "HEAD").strip()


def done(od, stem, header):
    (od / "queue" / "done" / f"{stem}.md").write_text(f"#!queue repo=demo\n\n<!-- x -->\n\n# T\n\n{header}\n\n## STOP\n")


def cells(od, stages=None):
    r = opx5.row("S7-CORE-X", od, T0 - timedelta(hours=1), T0 + timedelta(days=1), log_tz=UTC, stages=stages)
    return [c.strip() for c in r.strip().strip("|").split("|")]


def test_df1_declared_red_on_main_fix_names_its_culprit(orch):
    od, repo = orch
    bad = merged(od, repo, "00mpr1-ten1-member-practice-bundle-1", T0)
    merged(od, repo, "00orf1-member-revinclude-practice-org-1", T0 + timedelta(hours=4))
    done(od, "00orf1-member-revinclude-practice-org-1",
         f"## Red-on-main fix: sit/x.test.ts\n## Repo: demo\n## Predecessor: main at or after `{bad[:8]}` (MPR1)")
    assert cells(od)[2].startswith("CFR 1/2 (demo 1/2; change failures: 00mpr1-ten1-member-practice-bundle-1 (red on "
                                   "main (declared by 00orf1-member-revinclude-practice-org-1) → "
                                   "00orf1-member-revinclude-practice-org-1);")


def test_df2_a_branch_commit_names_the_culprit(orch):
    od, repo = orch
    feat, merge = merged_branch(od, repo, "00mpr1-a-1", T0)
    merged(od, repo, "00orf1-b-1", T0 + timedelta(hours=4))
    done(od, "00orf1-b-1", f"## Red-on-main fix: sit/x.test.ts\n## Kanban: row 1845 (red-main fix of MPR1 `{feat[:8]}`)")
    assert feat != merge
    assert cells(od)[2].startswith("CFR 1/2 (demo 1/2; change failures: 00mpr1-a-1 (red on main (declared by "
                                   "00orf1-b-1) → 00orf1-b-1);")


def test_df3_fixes_route_header_and_the_cases_left_as_before(orch):
    od, repo = orch
    bad = merged(od, repo, "00hrr1-a-1", T0)
    merged(od, repo, "000000tl1-b-1", T0 + timedelta(hours=2))
    done(od, "000000tl1-b-1", f"## Fixes route: 00hrr1-a-1 `{bad[:10]}` (cleanup script folded in)")
    assert cells(od)[2].startswith("CFR 1/2 (demo 1/2; change failures: 00hrr1-a-1 (red on main (declared by "
                                   "000000tl1-b-1) → 000000tl1-b-1);")
    done(od, "000000tl1-b-1", f"## Predecessor: main at or after `{bad[:10]}`")          # no declaring header
    assert cells(od)[2].startswith("CFR 0/2 (demo 0/2; change failures: none;")
    done(od, "000000tl1-b-1", "## Red-on-main fix: x\n## Predecessor: main at or after `deadbee1`")  # no such route
    assert cells(od)[2].startswith("CFR 0/2 (demo 0/2; change failures: none;")
    (od / "queue" / "done" / "000000tl1-b-1.md").unlink()                                  # no brief
    assert cells(od)[2].startswith("CFR 0/2 (demo 0/2; change failures: none;")
    (od / "queue" / "000000tl1-b-1.md").write_text(f"## Fixes route: `{bad[:10]}`\n")       # still queued copy
    assert "(red on main (declared by 000000tl1-b-1)" in cells(od)[2]


def test_df4_latest_route_before_the_fix(orch):
    od, repo = orch
    a = merged(od, repo, "00a-1", T0)
    b = merged(od, repo, "00b-1", T0 + timedelta(hours=1))
    merged(od, repo, "00fix-1", T0 + timedelta(hours=2))
    c = merged(od, repo, "00c-1", T0 + timedelta(hours=3))
    done(od, "00fix-1", f"## Red-on-main fix: x\n## Kanban: `{a[:8]}` then `{b[:8]}`; also `{c[:8]}`")
    got = cells(od)[2]
    assert got.startswith("CFR 1/4 (demo 1/4; change failures: 00b-1 (red on main (declared by 00fix-1) → 00fix-1);")


def _refusals(od, rows):
    f = od / "logs" / "opx" / "prefire-refusals.ndjson"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("\n".join(r if isinstance(r, str) else json.dumps(r) for r in rows) + "\n")


def test_rf1_cell4_counts_refusals_and_keeps_the_old_text_without_a_log(tmp_path):
    since, until = datetime(2026, 12, 16, tzinfo=UTC), datetime(2026, 12, 17, tzinfo=UTC)
    assert opx5.policy_cell(tmp_path, since, until) == ("policy violations not measured — prefire A12–A14 refusals "
                                                        "are not logged to a file this script reads")
    den = tmp_path / "logs" / "opx" / "denials.ndjson"
    den.parent.mkdir(parents=True)
    den.write_text(json.dumps({"at": "2026-12-16T10:00:00Z", "source": "wide-grep"}) + "\n")
    old = opx5.policy_cell(tmp_path, since, until)
    assert old == ("policy violations wide-grep denials 1 (rule -19; logs/opx/denials.ndjson source wide-grep) + "
                   "prefire A12–A14 refusals not measured — not logged to a file this script reads")
    _refusals(tmp_path, [{"at": "2026-12-16T11:00:00+00:00", "brief": "a.md", "mode": "enqueue",
                          "classes": {"OPX-1": 2, "PIN": 3}},
                         {"at": "2026-12-16T12:00:00-05:00", "brief": "b.md", "mode": "enqueue",
                          "classes": {"OPX-3": 1, "A2": 1}}])
    cell = opx5.policy_cell(tmp_path, since, until)
    assert cell == ("policy violations wide-grep denials 1 (rule -19; logs/opx/denials.ndjson source wide-grep) + "
                    "prefire refusals 2 (OPX-1/-2/-3 lines 3: OPX-1 2, OPX-3 1; other lines: PIN 3, A2 1; "
                    "logs/opx/prefire-refusals.ndjson)")
    den.unlink()
    assert opx5.policy_cell(tmp_path, since, until).startswith(
        "policy violations wide-grep not measured — logs/opx/denials.ndjson absent + prefire refusals 2 (")


def test_rf2_window_and_malformed_lines(tmp_path):
    since, until = datetime(2026, 12, 16, tzinfo=UTC), datetime(2026, 12, 17, tzinfo=UTC)
    _refusals(tmp_path, [{"at": "2026-12-15T23:00:00Z", "classes": {"OPX-1": 1}}, "not json", {"brief": "no at"},
                         {"at": "2026-12-16T05:00:00Z", "classes": {"HDR": "x", "ASK": 1}},
                         {"at": "2026-12-16T06:00:00Z", "classes": ["not", "a", "dict"]}])
    assert opx5.refusal_part(tmp_path, since, until) == ("prefire refusals 2 (OPX-1/-2/-3 lines 0; other lines: ASK 1; "
                                                         "logs/opx/prefire-refusals.ndjson)")


def test_rf3_log_refusal(tmp_path, monkeypatch):
    monkeypatch.delenv("PREFIRE_REFUSAL_LOG", raising=False)
    log = tmp_path / "logs" / "opx" / "prefire-refusals.ndjson"
    prefire.log_refusal(Path("/x/00a-b-1.md"), ["OPX-1 ❌ OPERABILITY — x", "OPX-1 ❌ y", "A2 SIZING — z"], True, log)
    e = json.loads(log.read_text().splitlines()[0])
    assert e["brief"] == "00a-b-1.md" and e["mode"] == "enqueue" and e["classes"] == {"OPX-1": 2, "A2": 1}
    assert opx5.utc(e["at"]).tzinfo is not None
    prefire.log_refusal(Path("/x/b.md"), ["PIN ❌ p"], False, log)
    assert json.loads(log.read_text().splitlines()[1])["mode"] == "fire"
    prefire.log_refusal(Path("/x/c.md"), [], True, log)
    monkeypatch.setenv("PREFIRE_REFUSAL_LOG", "off")
    prefire.log_refusal(Path("/x/d.md"), ["PIN ❌ p"], True, log)
    assert len(log.read_text().splitlines()) == 2
    monkeypatch.delenv("PREFIRE_REFUSAL_LOG")
    blocker = tmp_path / "file"
    blocker.write_text("x")
    prefire.log_refusal(Path("/x/e.md"), ["PIN ❌ p"], True, blocker / "sub" / "r.ndjson")   # never raises
    assert prefire.REFUSAL_LOG == ROOT / "logs" / "opx" / "prefire-refusals.ndjson"


def test_rf4_report_hands_failures_and_the_cli_logs(tmp_path, monkeypatch):
    b = tmp_path / "00zz-nothing-1.md"
    b.write_text("# no header at all\n")
    got = []
    with redirect_stdout(io.StringIO()):
        ok = prefire.report(b, refusals=got)
    assert ok is False and got and all(isinstance(g, str) for g in got)
    src = (ROOT / "prefire.py").read_text()
    main = src[src.index('if __name__ == "__main__":'):]
    assert "passed = report(p, enqueue=enqueue, refusals=refused)" in main
    assert "log_refusal(p, refused, enqueue)" in main


def _stages(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(r) if not isinstance(r, str) else r for r in rows) + "\n")


STAGES = [{"at": "2026-12-16T12:55:00", "lane": "laneL", "brief": "000000hmw1-x.md", "stage": "dry red at step 4"},
          {"at": "2026-12-16T13:06:00", "lane": "laneSD", "brief": "00tlr1-y.md", "stage": "dry red at step 1"},
          {"at": "2026-12-16T13:23:00", "lane": "laneSD", "brief": "00tlr1-y.md", "stage": "dry red at step 3"},
          {"at": "2026-12-16T13:38:00", "lane": "laneSD", "brief": "00tlr1-y.md", "stage": "dry red at step 4"},
          {"at": "2026-12-16T13:49:00", "lane": "laneSD", "brief": "00tlr1-y.md", "stage": "dry PASS"},
          {"at": "2026-12-16T21:15:00", "lane": "lanePX", "brief": "00orf1-z.md", "stage": "red at step 7"},
          {"at": "2026-12-15T21:15:00", "lane": "x", "brief": "old.md", "stage": "red at step 4"},
          "not json", {"stage": "red at step 2"}]


def test_fr1_finisher_reds(tmp_path):
    f = tmp_path / "finish-stages.jsonl"
    _stages(f, STAGES)
    since, until = datetime(2026, 12, 16, tzinfo=UTC), datetime(2026, 12, 17, tzinfo=UTC)
    assert opx5.finisher_part(f, since, until, log_tz=UTC) == (
        f"finisher reds 5 across 3 route(s) (step 1 1, step 3 1, step 4 2, step 7 1; {f})")
    assert opx5.finisher_part(tmp_path / "none.jsonl", since, until, log_tz=UTC) == ""
    assert opx5.finisher_part(None, since, until, log_tz=UTC) == ""


def test_fr2_row_and_main_default(orch, tmp_path, monkeypatch):
    od, repo = orch
    merged(od, repo, "00a-1", T0)
    f = tmp_path / "home" / "_eos" / "s7corex" / "finish-stages.jsonl"
    _stages(f, STAGES)
    c = cells(od, stages=f)
    assert c[5].startswith("policy violations not measured — prefire A12–A14 refusals are not logged to a file this "
                           "script reads; finisher reds 5 across 3 route(s) (step 1 1,")
    assert "finisher reds" not in cells(od)[5]
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    buf = io.StringIO()
    old_tz = os.environ.get("TZ")
    os.environ["TZ"] = "America/New_York"                      # main() reads zone-less stage times as the box's
    time.tzset()
    try:
        with redirect_stdout(buf):
            rc = opx5.main(["--session", "S7-CORE-X", "--since", "2026-12-16T05:00:00Z", "--until",
                            "2026-12-17T05:00:00Z", "--orch-dir", str(od)])
    finally:
        if old_tz is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = old_tz
        time.tzset()
    assert rc == 0 and "finisher reds 5 across 3 route(s)" in buf.getvalue()
    assert str(f) in buf.getvalue() and buf.getvalue().count(" | ") == 6
