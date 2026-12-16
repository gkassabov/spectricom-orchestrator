"""[QUEUE-DRY-LINE-1] S7-CORE-85 Lane ORCH4 (dream DR-2026-12-15-3; George 2026-12-16 09:42 ET "agree with the rest of
the recs") — the queue ran dry for hours (12-14 ~4.1 h of 11 h; 12-15 18:44 → 02:30 ~7¾ h) and nothing said so until
George asked. The daemon records idle_since; status line 1 leads with "queue dry N min"; at 30 min the Kanban census
runs once; ended spells are recorded and opx5 counts > 30 min spells with authorable work. RA-3 (only adds a record
and a line). ORCH_DIR, the queue and the state are tmp_path; the real state/ is never read or written; no census runs.
  QD-1  _dry_step: an empty queue opens a spell (idle_since saved); a queued brief closes it — a spell of ≥ 1 min is
        recorded in state/queue-dry-spells.json with the census answer, a shorter one is not
  QD-2  a firing batch (current or side) is not dry; ORCH_QUEUE_DRY=off ⇒ nothing
  QD-3  at 30 min the census thread runs once per spell (dry_census_run patched) and its answer is saved; not before
  QD-4  dry_census_parse reads kanban_census --quiet's counts and next line; no counts ⇒ authorable None
  QD-5  status line 1 LEADS with the dry segment (next authorable, ≥ 30 min: author now); --json queue_dry_min;
        no idle_since / a queued brief / a dead pid ⇒ no segment and line 1 starts daemon_status= as today
  QD-6  idle_since and dry_census are daemon-owned keys (a CLI save keeps the daemon's)
  QD-7  the spells file keeps the newest QUEUE_DRY_KEEP; an unreadable file is []
  QD-8  opx5's policy cell counts > 30 min spells with authorable work in the window, unmeasured apart; no file ⇒ the cell
        left as before (no 0 written); the row keeps its 7 cells
"""
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
import queue_daemon  # noqa: E402
import opx5  # noqa: E402

T0 = datetime(2026, 12, 15, 18, 44, 0)


@pytest.fixture
def orch(tmp_path, monkeypatch):
    orch = tmp_path / "orch"
    (orch / "state").mkdir(parents=True)
    queue = orch / "queue"
    cfg = tmp_path / "repos.yaml"
    cfg.write_text(yaml.safe_dump({"repos": {}}))
    for name, val in (("ORCH_DIR", orch), ("QUEUE_DIR", queue), ("QUEUE_DONE", queue / "done"),
                      ("QUEUE_FAILED", queue / "failed"), ("QUEUE_STATE", tmp_path / "queue-state.json"),
                      ("REPOS_CONFIG", cfg), ("LOG_DIR", tmp_path / "logs")):
        monkeypatch.setattr(queue_daemon, name, val)
    monkeypatch.delenv(queue_daemon.QUEUE_DRY_VAR, raising=False)
    monkeypatch.setattr(queue_daemon, "dry_census_run",
                        lambda: pytest.fail("the census ran unasked"))
    return orch


def daemon():
    d = queue_daemon.QueueDaemon()
    d.is_daemon, d.status = True, "running"
    return d


def state():
    return json.loads(queue_daemon.QUEUE_STATE.read_text())


def spells(orch):
    f = orch / "state" / queue_daemon.QUEUE_DRY_SPELLS_NAME
    return json.loads(f.read_text()) if f.exists() else []


def test_qd1_spell_opens_and_closes(orch):
    d = daemon()
    d._dry_step(now=T0)
    assert d.idle_since == "2026-12-15T18:44:00" and state()["idle_since"] == "2026-12-15T18:44:00"
    d.dry_census = {"at": "2026-12-15T19:14:00", "authorable": 4, "next": "row 1795 `X-1`"}
    (orch / "queue" / "00001-a.md").write_text("#!queue repo=orchestrator\n")
    d._dry_step(now=T0 + timedelta(hours=7, minutes=46))
    assert d.idle_since is None and state()["idle_since"] is None and state()["dry_census"] is None
    s = spells(orch)
    assert len(s) == 1 and s[0]["start"] == "2026-12-15T18:44:00" and s[0]["min"] == 466.0
    assert s[0]["authorable"] == 4 and s[0]["next"] == "row 1795 `X-1`"
    (orch / "queue" / "00001-a.md").unlink()
    d._dry_step(now=T0 + timedelta(hours=8))
    (orch / "queue" / "00002-b.md").write_text("x")
    d._dry_step(now=T0 + timedelta(hours=8, seconds=30))         # 30 s: not recorded
    assert len(spells(orch)) == 1


def test_qd2_firing_is_not_dry_and_off(orch, monkeypatch):
    d = daemon()
    d.current_batch = {"file": "00001-a.md"}
    d._dry_step(now=T0)
    assert d.idle_since is None
    d.current_batch, d.side_batch = None, {"file": "00002-b.md"}
    d._dry_step(now=T0)
    assert d.idle_since is None
    d.side_batch = None
    monkeypatch.setenv(queue_daemon.QUEUE_DRY_VAR, "off")
    d._dry_step(now=T0)
    assert d.idle_since is None and queue_daemon.queue_dry_line({"idle_since": "x"}) == ""


def test_qd3_census_once_at_thirty_minutes(orch, monkeypatch):
    calls = []
    monkeypatch.setattr(queue_daemon, "dry_census_run",
                        lambda: calls.append(1) or {"at": "t", "authorable": 2, "next": "row 7 `Y-1`"})
    d = daemon()
    d._dry_step(now=T0)
    d._dry_step(now=T0 + timedelta(minutes=29))
    assert calls == []
    d._dry_step(now=T0 + timedelta(minutes=30))
    for _ in range(100):
        if d.dry_census:
            break
        time.sleep(0.02)
    with d.lock:                                   # the thread sets it and saves under the lock
        pass
    assert calls == [1] and d.dry_census["authorable"] == 2 and state()["dry_census"]["next"] == "row 7 `Y-1`"
    d._dry_step(now=T0 + timedelta(minutes=45))
    time.sleep(0.05)
    assert calls == [1]


def test_qd4_census_parse():
    out = ("queued: 1\nparked: 0\nclosable: 0\nfired: 0\nenqueue: 1\nhold: 3\nauthored: 2\nauthor: 3\n"
           "next: row 1795 `ORCH-X-1` (ORCH tier, repo orchestrator) — enqueue\n")
    assert queue_daemon.dry_census_parse(out) == {"authorable": 4, "next": "row 1795 `ORCH-X-1`"}
    assert queue_daemon.dry_census_parse("✗ board unreadable") == {"authorable": None, "next": None}


def _write_state(**kw):
    st = {"daemon_status": "running", "paused_reason": None, "pid": os.getpid(), "queue": [],
          "current_batch": None, "updated_at": "2026-12-16T09:00:00"}
    st.update(kw)
    queue_daemon.QUEUE_STATE.write_text(json.dumps(st))


def test_qd5_status_leads_with_dry(orch, capsys):
    _write_state()
    assert queue_daemon.main(["status"]) == 0
    assert capsys.readouterr().out.splitlines()[0].startswith("daemon_status=running")
    since = (datetime.now() - timedelta(minutes=42)).isoformat(timespec="seconds")
    _write_state(idle_since=since, dry_census={"at": "t", "authorable": 4, "next": "row 1795 `ORCH-X-1`"})
    assert queue_daemon.main(["status"]) == 0
    line1 = capsys.readouterr().out.splitlines()[0]
    assert line1.startswith("🏜 queue dry 42 min · next authorable: row 1795 `ORCH-X-1` (4 on the Kanban) — ≥ 30 min"), line1
    assert " | daemon_status=running" in line1
    assert queue_daemon.main(["status", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["queue_dry_min"] == 42
    (orch / "queue").mkdir(exist_ok=True)
    (orch / "queue" / "00001-a.md").write_text("x")
    assert queue_daemon.main(["status"]) == 0
    assert capsys.readouterr().out.splitlines()[0].startswith("daemon_status=running")
    (orch / "queue" / "00001-a.md").unlink()
    _write_state(idle_since=since, pid=2 ** 22 + 12345)
    assert queue_daemon.queue_dry_line(json.loads(queue_daemon.QUEUE_STATE.read_text())) == ""
    short = {"idle_since": (datetime.now() - timedelta(minutes=5)).isoformat(), "pid": os.getpid()}
    assert queue_daemon.queue_dry_line(short) == "🏜 queue dry 5 min"


def test_qd6_daemon_owned():
    assert {"idle_since", "dry_census"} <= set(queue_daemon.DAEMON_OWNED_KEYS)


def test_qd7_keep_and_unreadable(orch):
    f = orch / "state" / queue_daemon.QUEUE_DRY_SPELLS_NAME
    f.write_text("{not json")
    assert queue_daemon.queue_dry_spells() == []
    d = daemon()
    for i in range(queue_daemon.QUEUE_DRY_KEEP + 3):
        d._end_dry_spell(f"2026-12-15T10:00:{i % 60:02d}", datetime(2026, 12, 15, 11, 0) + timedelta(minutes=i))
    got = json.loads(f.read_text())
    assert len(got) == queue_daemon.QUEUE_DRY_KEEP and got[-1]["end"] == "2026-12-15T14:22:00"


def test_qd8_opx5_counts_slips(tmp_path):
    utc = timezone.utc
    assert opx5.DRY_SPELLS_REL == Path("state") / queue_daemon.QUEUE_DRY_SPELLS_NAME
    since, until = datetime(2026, 12, 15, 0, 0, tzinfo=utc), datetime(2026, 12, 16, 12, 0, tzinfo=utc)
    assert opx5.dry_part(tmp_path, since, until, utc) == ""                   # no record: the cell as before
    (tmp_path / "state").mkdir()
    (tmp_path / "state" / "queue-dry-spells.json").write_text(json.dumps([
        {"start": "2026-12-15T18:44:00", "end": "2026-12-16T02:30:00", "min": 466.0, "authorable": 4},
        {"start": "2026-12-15T10:00:00", "end": "2026-12-15T10:20:00", "min": 20.0, "authorable": 4},
        {"start": "2026-12-15T11:00:00", "end": "2026-12-15T12:00:00", "min": 60.0, "authorable": 0},
        {"start": "2026-12-15T13:00:00", "end": "2026-12-15T14:00:00", "min": 60.0, "authorable": None},
        {"start": "2026-12-10T13:00:00", "end": "2026-12-10T14:00:00", "min": 60.0, "authorable": 9}]))
    part = opx5.dry_part(tmp_path, since, until, utc)
    assert part.startswith("queue dry > 30 min with authorable work 1 (466 min) + 1 not measured (no census)"), part
    r = opx5.row("S7-CORE-85", tmp_path, since, until, log_tz=utc)
    cells = [c.strip() for c in r.strip().strip("|").split("|")]
    assert len(cells) == 7 and "queue dry > 30 min with authorable work 1" in cells[5]
