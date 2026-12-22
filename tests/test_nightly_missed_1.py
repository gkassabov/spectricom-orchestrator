"""[NIGHTLY-MISSED-FLAG-1] S7-CORE-85 Lane ORCH: 2026-12-15 a WSL reboot at 02:20 killed the queue daemon; no daemon was
alive at 02:30, so nothing deferred the window and nothing said it was missed (a dead daemon sets no deferred_day, so
the SKIPPED line never comes). At the first scheduler step after a start, a repo whose latest window passed with no run,
deferral or SKIPPED on record is said MISSED once, with one record-only owner alert; today's window still runs at the
next idle moment (the catch-up). RA-3 (George 2026-11-28 10:13 ET "yes on ra 1-8": only adds a check). tmp_path only.
  NM-1  12-15 replay: ran_day 12-14, started 09:10 12-15 → MISSED 2026-12-15 02:30 said, one nightly-missed record
        (record only, no toast), and the full gate runs in the same step
  NM-2  missed_window: no history / ran today / deferred or SKIPPED by a live daemon / a later finish → None
  NM-3  said once per start; a second daemon start the same day keeps one alert (keyed repo + day)
  NM-4  down across midnight, restarted 01:00 before the 02:30 window: yesterday's window said MISSED, today's covers it
        (no full gate runs before 02:30; it runs at 02:30)
  NM-5  ORCH_NIGHTLY_MISSED=off → no line, no alert, the run as before
  NM-6  owner_alert: nightly-missed is a kind and record-only
"""
import json
import sys
from datetime import datetime
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import owner_alert  # noqa: E402
import queue_daemon  # noqa: E402

HIST = {"ran_day": "2026-12-14", "deferred_day": None, "deferred": None, "deferred_kind": None,
        "last": {"at": "2026-12-14T03:43:37.993613", "exit": 0, "outcome": "PASS", "sha": "1199e4c",
                 "log": "/x/full-gate-20261214-023005.log"}}


class Night:
    def __init__(self, tmp_path, monkeypatch):
        self.orch = tmp_path / "orch"
        (self.orch / "state").mkdir(parents=True)
        cfg = tmp_path / "repos.yaml"
        cfg.write_text(yaml.safe_dump({"repos": {"clinical-mp": {"project_dir": str(tmp_path),
                                                                 "full_gate_nightly": "02:30"}}}))
        for name, val in (("ORCH_DIR", self.orch), ("QUEUE_DIR", self.orch / "queue"),
                          ("QUEUE_STATE", tmp_path / "queue-state.json"), ("REPOS_CONFIG", cfg),
                          ("LOG_DIR", tmp_path / "logs")):
            monkeypatch.setattr(queue_daemon, name, val)
        monkeypatch.delenv("OWNER_ALERT", raising=False)
        monkeypatch.delenv("OWNER_ALERT_DIR", raising=False)
        monkeypatch.delenv(queue_daemon.NIGHTLY_MISSED_VAR, raising=False)
        self.now = datetime(2026, 12, 15, 9, 10)
        monkeypatch.setattr(queue_daemon, "FULL_GATE_CLOCK", lambda: self.now)
        monkeypatch.setattr(queue_daemon.admission, "admit", lambda repo, batch=None, **kw: (True, "admitted"))
        self.events = []
        self.d = self.fresh(dict(HIST))

    def fresh(self, rec=None):
        d = queue_daemon.QueueDaemon()
        d.is_daemon, d.status = True, "running"
        if rec is not None:
            d.full_gate = {"clinical-mp": rec}
        d._run_full_gate = lambda repo, hhmm: self.events.append((repo, self.now)) or 0
        return d

    def at(self, h, m, day=15):
        self.now = datetime(2026, 12, day, h, m)
        return self.d._full_gate_step()

    def alerts(self):
        return [json.loads(p.read_text()) for p in sorted((self.orch / "state" / "owner-alerts").glob("*.json"))]


@pytest.fixture
def night(tmp_path, monkeypatch):
    return Night(tmp_path, monkeypatch)


def test_nm1_reboot_replay_says_missed_and_runs(night, capsys):
    assert night.at(9, 10) is True and night.events == [("clinical-mp", datetime(2026, 12, 15, 9, 10))]
    out = capsys.readouterr().out
    assert ("[QUEUE] 🌙 full-gate clinical-mp: MISSED 2026-12-15 02:30 — no daemon was running at the window "
            "(last full gate PASS 2026-12-14T03:43); the catch-up full gate runs at the next idle moment today") in out
    al = night.alerts()
    assert len(al) == 1 and al[0]["kind"] == "nightly-missed" and al[0]["key"] == "nightly-missed:clinical-mp:2026-12-15"
    assert al[0]["toast"] != owner_alert.RECORD_ONLY_TOAST      # OUTAGE-PUSH-1: shown, never record only
    assert night.d.full_gate["clinical-mp"]["ran_day"] == "2026-12-15"


@pytest.mark.parametrize("rec,now,want", [
    ({}, datetime(2026, 12, 15, 9, 10), None),
    ({"ran_day": "2026-12-15"}, datetime(2026, 12, 15, 9, 10), None),
    ({"ran_day": "2026-12-14", "deferred_day": "2026-12-15"}, datetime(2026, 12, 15, 9, 10), None),
    ({"ran_day": "2026-12-13", "skipped_day": "2026-12-14"}, datetime(2026, 12, 15, 1, 0), None),
    ({"ran_day": "2026-12-14", "last": {"at": "2026-12-15T02:40:00"}}, datetime(2026, 12, 15, 9, 10), None),
    ({"ran_day": "2026-12-14"}, datetime(2026, 12, 15, 2, 29), None),
    ({"ran_day": "2026-12-14"}, datetime(2026, 12, 15, 2, 30), "2026-12-15"),
    ({"ran_day": "2026-12-13"}, datetime(2026, 12, 15, 1, 0), "2026-12-14"),
    ({"last": {"at": "2026-12-13T03:40:00"}}, datetime(2026, 12, 15, 9, 10), "2026-12-15"),
    ("garbage", datetime(2026, 12, 15, 9, 10), None),
])
def test_nm2_missed_window(rec, now, want):
    assert queue_daemon.missed_window(rec, 2, 30, now) == want


def test_nm3_said_once_per_start_and_one_alert_per_day(night, capsys):
    night.d._run_full_gate = lambda repo, hhmm: 0        # the run does not land: ran_day is set before it anyway
    night.at(9, 10)
    night.at(9, 20)
    assert capsys.readouterr().out.count("MISSED 2026-12-15") == 1
    night.d = night.fresh(dict(HIST))                     # a second start the same day, record as before the run
    night.at(9, 30)
    assert "MISSED 2026-12-15" in capsys.readouterr().out
    assert len(night.alerts()) == 1, "keyed repo + day: one alert"


def test_nm4_down_across_midnight_today_covers_it(night, capsys):
    night.d = night.fresh({"ran_day": "2026-12-13", "last": {"at": "2026-12-13T03:40:00", "outcome": "PASS"}})
    assert night.at(1, 0) is False and night.events == []
    out = capsys.readouterr().out
    assert "MISSED 2026-12-14 02:30" in out and "today's 02:30 window (in 90 min) runs a full gate" in out
    assert night.at(2, 30) is True and len(night.events) == 1


def test_nm5_kill_switch(night, capsys, monkeypatch):
    monkeypatch.setenv(queue_daemon.NIGHTLY_MISSED_VAR, "off")
    assert night.at(9, 10) is True and len(night.events) == 1
    assert "MISSED" not in capsys.readouterr().out and night.alerts() == []


def test_nm6_owner_alert_kind():
    assert "nightly-missed" in owner_alert.KINDS and not owner_alert.record_only("nightly-missed")
