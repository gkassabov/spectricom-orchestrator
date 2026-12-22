# filename: tests/test_short_output_1.py
"""[ALERTS-SHORT-1] [STATUS-SHORT-1] S7-CORE-93 Lane OE9 (Kanban 2245; D-S7CORE92-13): what a tick reads is short, nothing that
waits is hidden, and the full form is one flag away. tmp_path only.
  SO-1  `owner_alert.py pending`: 2,000 clock-step alerts print a few lines; every waiting kind is named with its count,
        the kinds George is shown come first; the exit code and the last line are as before
  SO-2  --full, OWNER_ALERT_SHORT=off and --json print every alert
  SO-3  plain `status`: line 1 and every key of --json stay; only the histories are cut, and the cut is counted
  SO-4  `status --json` and --full carry every entry; STATUS_SHORT=off = --full
"""
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import owner_alert  # noqa: E402
import queue_daemon  # noqa: E402
from tests.test_control_scope import Daemon  # noqa: E402

T0 = datetime(2026, 12, 21, 9, 0)


@pytest.fixture
def alerts(tmp_path, monkeypatch):
    for v in ("OWNER_ALERT", "OWNER_ALERT_DIR", "OWNER_ALERT_SHORT", "OUTAGE_PUSH"):
        monkeypatch.delenv(v, raising=False)
    d = tmp_path / "state" / "owner-alerts"
    d.mkdir(parents=True)

    def put(kind, n, text):
        for i in range(n):
            at = T0 + timedelta(seconds=30 * i)
            rid = "%s-%s" % (at.strftime("%Y%m%dT%H%M%S"), kind)
            (d / (rid + ".json")).write_text(json.dumps({"id": rid, "kind": kind, "text": "%s %d" % (text, i), "at":
                                                         at.isoformat(), "state": "pending", "toast": "t"}))
    put("clock-step", 400, "the wall clock stepped BACK " + "x" * 330)
    put("owner-stop", 1, "Queue PAUSED")
    put("finish-red", 4, "a lane")
    return tmp_path


def run(capsys, tmp, *args):
    rc = owner_alert.main(["pending", *args], orch_dir=tmp)
    return rc, capsys.readouterr().out


def test_so1_short_names_every_kind(alerts, capsys):
    rc, out = run(capsys, alerts)
    lines = out.splitlines()
    assert rc == 1 and len(out) < 4000 and "owner-stop" in lines[0]
    assert "… and 397 older clock-step alert(s) since 2026-12-21T09:00: `owner_alert.py pending --full`" in out
    assert "… and 1 older finish-red alert(s)" in out and "20261221T120930-clock-step" not in out
    newest = (T0 + timedelta(seconds=30 * 399)).strftime("%Y%m%dT%H%M%S")
    assert newest + "-clock-step" in out, "the newest, with the id `ack` takes"
    assert lines[-1].startswith("405 owner alert(s) pending in ")


def test_so2_full_on_request(alerts, capsys, monkeypatch):
    rc, out = run(capsys, alerts, "--full")
    assert rc == 1 and out.count("🚨") == 405 and "[t]" in out
    assert len(json.loads(run(capsys, alerts, "--json")[1])) == 405
    monkeypatch.setenv("OWNER_ALERT_SHORT", "off")
    assert run(capsys, alerts)[1] == out


def test_so1_none(tmp_path, capsys):
    rc, out = run(capsys, tmp_path)
    assert rc == 0 and out.startswith("0 owner alert(s) pending in ")


def status(capsys, *args):
    assert queue_daemon.main(["status", *args]) == 0
    out = capsys.readouterr().out
    return out, json.loads(out[out.index("{"):])


@pytest.fixture
def st(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("STATUS_SHORT", raising=False)
    w = Daemon(tmp_path, monkeypatch)
    w.d.completed = [{"file": "%02d.md" % i, "exit_code": 0, "finished_at": "t%d" % i, "log_file": "/l" * 40,
                      "kanban": "k" * 200} for i in range(9)]
    w.d.failed = [{"file": "f.md", "exit_code": 1, "reason": "x"}]
    w.d._save_state()
    capsys.readouterr()
    return w


def test_so3_status(st, capsys):
    out, r = status(capsys)
    _, full = status(capsys, "--json")
    assert set(r) == set(full) | {"cut"}
    assert [e["file"] for e in r["completed"]] == ["07.md", "08.md"] and "log_file" not in r["completed"][0]
    assert r["cut"]["older_entries"] == {"completed": 7} and r["failed"][0]["reason"] == "x"
    assert {k: v for k, v in r.items() if k not in queue_daemon.STATUS_ROUTE_LISTS + ("cut",)} == \
        {k: v for k, v in full.items() if k not in queue_daemon.STATUS_ROUTE_LISTS}
    assert out.splitlines()[0].count("daemon_status") == 1


def test_so4_full(st, capsys, monkeypatch):
    out, r = status(capsys, "--full")
    js, full = status(capsys, "--json")
    assert r == full and len(full["completed"]) == 9 and "cut" not in full and js.startswith("{")
    monkeypatch.setenv("STATUS_SHORT", "off")
    assert status(capsys)[0] == out
