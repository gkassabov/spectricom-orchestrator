"""[EOS-RESERVE-1] S7-CORE-88 Lane OR2 (weekly retro 12-11 → 12-18 fix 1, 24.0 idle h): two EOS ended with the queue
drained while the Kanban held authorable work, and the queue sat dry overnight. scripts/eos_reserve.py refuses (exit 1)
while the live queue holds fewer than --min-ready briefs and any row is authorable or enqueueable, naming them. RA-3
(a new read-only check). The census is a fake runner; queue on tmp_path.
  ER-1  2 queued (< 5) + 3 authorable ⇒ exit 1, REFUSED line names enqueue rows first, then by tier and row
  ER-2  5 queued ⇒ ok whatever is authorable; < 5 with 0 authorable / enqueueable ⇒ ok (the Roadmap reminder)
  ER-3  census exit 2, unreadable JSON, not run ⇒ exit 2 NOT MEASURED — never a pass
  ER-4  only queue/*.md counts (held/, done/, failed/ do not); --json carries queued, authorable, exit, line
  ER-5  more than SHOW_MAX rows ⇒ the first SHOW_MAX named and "+N more"; hold / queued / fired rows never named
  ER-6  EOS_RESERVE=off ⇒ exit 0, said, no census; --min-ready 0 ⇒ exit 2; TIERS == kanban_census.TIERS
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import eos_reserve as er  # noqa: E402
import kanban_census  # noqa: E402

ROWS = [
    {"row": 1995, "id": "PP-X-1", "tier": "PP", "repo": "clinical-mp", "cls": "author"},
    {"row": 1889, "id": "PORTAL-HOME-V5-SIT-1", "tier": "PP", "repo": "clinical-mp", "cls": "enqueue"},
    {"row": 1990, "id": "ORCH-Y-1", "tier": "ORCH", "repo": "orchestrator", "cls": "author"},
    {"row": 1700, "id": "HOLD-1", "tier": "L", "repo": "clinical-mp", "cls": "hold"},
    {"row": 1701, "id": "Q-1", "tier": "L", "repo": "clinical-mp", "cls": "queued"},
]


def runner(rows=ROWS, rc=0, out=None, calls=None):
    def run(cmd, **kw):
        if calls is not None:
            calls.append(cmd)
        return subprocess.CompletedProcess(cmd, rc, out if out is not None else json.dumps(
            {"board": "SCP_Kanban_v0-9.md", "rows": rows, "next": None}), "")
    return run


@pytest.fixture
def orch(tmp_path, monkeypatch):
    monkeypatch.delenv(er.OFF_VAR, raising=False)
    q = tmp_path / "queue"
    for sub in ("held/parked", "done", "failed"):
        (q / sub).mkdir(parents=True)
    return tmp_path


def queue(orch, n):
    for i in range(n):
        (orch / "queue" / ("0000%d-b.md" % i)).write_text("x")


def test_er1_refused_names_rows(orch, capsys):
    queue(orch, 2)
    calls = []
    assert er.main(["--orch", str(orch)], runner=runner(calls=calls)) == er.EXIT_REFUSED
    line = capsys.readouterr().out.strip()
    assert line.startswith("EOS reserve: REFUSED — 2 brief(s) in the queue (< 5) while 3 row(s) are authorable"), line
    assert ("enqueue row 1889 `PORTAL-HOME-V5-SIT-1` (PP tier); author row 1990 `ORCH-Y-1` (ORCH tier); author row "
            "1995 `PP-X-1` (PP tier) — author and enqueue them before the EOS is done") in line
    assert calls and calls[0][-2:] == ["--json", "--cache"] and calls[0][-3].endswith("scripts/kanban_census.py")


def test_er2_ok_cases(orch, capsys):
    queue(orch, 5)
    assert er.main(["--orch", str(orch)], runner=runner()) == er.EXIT_OK
    assert capsys.readouterr().out.startswith("EOS reserve: ok — 5 brief(s) in the queue (>= 5); 3 authorable")
    for p in (orch / "queue").glob("*.md"):
        p.unlink()
    assert er.main(["--orch", str(orch)], runner=runner(rows=ROWS[3:])) == er.EXIT_OK
    assert "0 authorable or enqueueable on the Kanban (check the Roadmap" in capsys.readouterr().out
    assert er.main(["--orch", str(orch), "--min-ready", "1"], runner=runner()) == er.EXIT_REFUSED


@pytest.mark.parametrize("run", [runner(rc=2, out="✗ no SCP_Kanban_v0-*.md"), runner(out="not json"),
                                 runner(out=json.dumps({"rows": "x"}))])
def test_er3_unread_census_is_not_a_pass(orch, run, capsys):
    assert er.main(["--orch", str(orch)], runner=run) == er.EXIT_UNREADABLE
    assert capsys.readouterr().out.startswith("EOS reserve: NOT MEASURED — census ")


def test_er3_census_not_run(orch, capsys):
    def boom(cmd, **kw):
        raise subprocess.TimeoutExpired(cmd, 1)
    assert er.main(["--orch", str(orch)], runner=boom) == er.EXIT_UNREADABLE
    assert "census not run (TimeoutExpired)" in capsys.readouterr().out


def test_er4_only_live_queue_and_json(orch, capsys):
    queue(orch, 1)
    for sub in ("held/parked", "done", "failed"):
        (orch / "queue" / sub / "0000x-y.md").write_text("x")
    assert er.queued(orch) == ["00000-b.md"]
    assert er.main(["--orch", str(orch), "--json"], runner=runner()) == er.EXIT_REFUSED
    got = json.loads(capsys.readouterr().out)
    assert got["exit"] == 1 and got["queued"] == ["00000-b.md"] and got["min_ready"] == 5
    assert [r["row"] for r in got["authorable"]] == [1889, 1990, 1995] and got["line"].startswith("EOS reserve: REFUSED")


def test_er5_show_max(orch, capsys):
    rows = [{"row": 2000 + i, "id": "A-%d" % i, "tier": "S", "cls": "author"} for i in range(er.SHOW_MAX + 3)]
    rows += [{"row": 1, "id": "H-1", "tier": "SAFETY", "cls": "hold"}, {"row": 2, "id": "F-1", "tier": "L", "cls": "fired"}]
    assert er.main(["--orch", str(orch)], runner=runner(rows=rows)) == er.EXIT_REFUSED
    line = capsys.readouterr().out
    assert "(+3 more: `python3 scripts/kanban_census.py`)" in line and "A-%d`" % (er.SHOW_MAX - 1) in line
    assert "A-%d`" % er.SHOW_MAX not in line and "H-1" not in line and "F-1" not in line


def test_er6_off_usage_tiers(orch, monkeypatch, capsys):
    monkeypatch.setenv(er.OFF_VAR, "off")
    calls = []
    assert er.main(["--orch", str(orch)], runner=runner(calls=calls)) == er.EXIT_OK and calls == []
    assert "EOS reserve off (EOS_RESERVE=off)" in capsys.readouterr().out
    monkeypatch.delenv(er.OFF_VAR)
    assert er.main(["--orch", str(orch), "--min-ready", "0"], runner=runner()) == er.EXIT_UNREADABLE
    assert er.TIERS == kanban_census.TIERS
