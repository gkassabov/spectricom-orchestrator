"""[QUEUE-DRY-AUTHOR-ALERT-1] + [QUEUE-FEED-WAKE-1] S7-CORE-88 Lane OR2 (weekly retro 12-11 → 12-18 fix 2, ~10.6 idle h;
L-791, L-800, L-808, L-846): the status line said "author now" at 30 min dry and nobody read it. When the dry census
finds authorable work while the spell is still open, one record-only owner alert (kind queue-dry) names the next row;
`owner_alert.py wait` returns on it. RA-3 (adds an alert and a read-only wait). ORCH_DIR, queue and state on tmp_path.
  QA-1  census authorable 3 on the open spell ⇒ one queue-dry record (record only, no toast), keyed on the spell, text
        names the minutes, the count and the next row; a second census on the same spell adds none
  QA-2  authorable 0 / None ⇒ no alert; the spell closed or changed before the census answered ⇒ no alert
  QA-3  ORCH_QUEUE_DRY_ALERT=off ⇒ no alert, the census answer still saved
  QA-4  queue-dry and finish-red are known, record-only kinds
  QA-5  wait: a pending alert of a named kind ⇒ exit 1 and its line; another kind only ⇒ waits to the timeout, exit 0
  QA-6  wait: no kinds named ⇒ any pending alert; acked alerts do not count; it acks nothing
  QA-7  wait: an unknown kind, a negative timeout or a zero poll ⇒ exit 2, nothing waited
"""
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import owner_alert  # noqa: E402
import queue_daemon  # noqa: E402

T0 = datetime(2026, 12, 17, 21, 26, 0)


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
    for var in (queue_daemon.QUEUE_DRY_VAR, queue_daemon.QUEUE_DRY_ALERT_VAR, owner_alert.OFF_VAR,
                owner_alert.DIR_VAR):
        monkeypatch.delenv(var, raising=False)
    return orch


def daemon():
    d = queue_daemon.QueueDaemon()
    d.is_daemon, d.status = True, "running"
    return d


def alerts(orch):
    return owner_alert._records(orch / "state" / "owner-alerts")


def census(monkeypatch, got):
    monkeypatch.setattr(queue_daemon, "dry_census_run", lambda: dict(got))


def test_qa1_alert_once_per_spell(orch, monkeypatch, capsys):
    census(monkeypatch, {"at": "t", "authorable": 3, "next": "row 1889 `PORTAL-HOME-V5-SIT-1`"})
    d = daemon()
    d._dry_step(now=T0)
    since = d.idle_since
    d._dry_census(since)
    a = alerts(orch)
    assert len(a) == 1 and a[0]["kind"] == "queue-dry" and a[0]["key"] == "queue-dry:" + since
    assert a[0]["toast"] == owner_alert.RECORD_ONLY_TOAST and a[0]["state"] == "pending"
    assert "Queue dry since 21:26 (" in a[0]["text"] and "with 3 authorable on the Kanban" in a[0]["text"]
    assert "next row 1889 `PORTAL-HOME-V5-SIT-1` — author and enqueue now (rule #11" in a[0]["text"]
    assert d.dry_census["authorable"] == 3
    d._dry_census(since)
    assert len(alerts(orch)) == 1
    assert "queue dry with authorable work: owner alert" in capsys.readouterr().out


@pytest.mark.parametrize("got", [{"at": "t", "authorable": 0, "next": None},
                                 {"at": "t", "authorable": None, "next": None, "why": "census exit 2"}])
def test_qa2_nothing_authorable_no_alert(orch, monkeypatch, got):
    census(monkeypatch, got)
    d = daemon()
    d._dry_step(now=T0)
    d._dry_census(d.idle_since)
    assert alerts(orch) == []


def test_qa2_spell_changed_no_alert(orch, monkeypatch):
    census(monkeypatch, {"at": "t", "authorable": 3, "next": "row 1 `X-1`"})
    d = daemon()
    d._dry_step(now=T0)
    old = d.idle_since
    d.idle_since = "2026-12-17T22:00:00"
    d._dry_census(old)
    assert alerts(orch) == [] and d.dry_census is None


def test_qa3_off(orch, monkeypatch):
    monkeypatch.setenv(queue_daemon.QUEUE_DRY_ALERT_VAR, "off")
    census(monkeypatch, {"at": "t", "authorable": 3, "next": "row 1 `X-1`"})
    d = daemon()
    d._dry_step(now=T0)
    d._dry_census(d.idle_since)
    assert alerts(orch) == [] and d.dry_census["authorable"] == 3


def test_qa4_kinds():
    for k in (queue_daemon.QUEUE_DRY_ALERT_KIND, queue_daemon.FINISH_RED_KIND):
        assert k in owner_alert.KINDS and k in owner_alert.RECORD_ONLY_KINDS


class Clock:
    def __init__(self):
        self.t = 0.0
        self.slept = []

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.slept.append(s)
        self.t += s


def test_qa5_wait_kind(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv(owner_alert.OFF_VAR, raising=False)
    monkeypatch.delenv(owner_alert.DIR_VAR, raising=False)
    owner_alert.push("queue-dry", "Queue dry since 21:26", key="k1", orch_dir=tmp_path)
    c = Clock()
    rc = owner_alert.main(["wait", "--kinds", "queue-dry,finish-red", "--timeout-min", "5"], orch_dir=tmp_path,
                          sleep=c.sleep, clock=c)
    out = capsys.readouterr().out
    assert rc == owner_alert.EXIT_PENDING and "queue-dry — Queue dry since 21:26" in out and c.slept == []
    c2 = Clock()
    rc = owner_alert.main(["wait", "--kinds", "finish-red", "--timeout-min", "2", "--poll-s", "30"],
                          orch_dir=tmp_path, sleep=c2.sleep, clock=c2)
    out = capsys.readouterr().out
    assert rc == owner_alert.EXIT_OK and "no owner alert of finish-red pending within 2 min" in out
    assert sum(c2.slept) == pytest.approx(120.0) and len(c2.slept) == 4


def test_qa6_wait_any_and_acked(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv(owner_alert.OFF_VAR, raising=False)
    monkeypatch.delenv(owner_alert.DIR_VAR, raising=False)
    owner_alert.push("finish-red", "Finish stopped 16 min ago", key="k2", orch_dir=tmp_path)
    c = Clock()
    assert owner_alert.main(["wait", "--timeout-min", "0"], orch_dir=tmp_path, sleep=c.sleep, clock=c) == 1
    assert len(owner_alert.pending(tmp_path)) == 1                      # wait acks nothing
    owner_alert.ack([], "test", orch_dir=tmp_path, all_=True)
    capsys.readouterr()
    assert owner_alert.main(["wait", "--timeout-min", "0"], orch_dir=tmp_path, sleep=c.sleep, clock=c) == 0
    assert "no owner alert pending within 0 min" in capsys.readouterr().out


@pytest.mark.parametrize("argv", [["wait", "--kinds", "nope"], ["wait", "--timeout-min", "-1"],
                                  ["wait", "--poll-s", "0"]])
def test_qa7_wait_usage(tmp_path, argv, capsys):
    c = Clock()
    assert owner_alert.main(argv, orch_dir=tmp_path, sleep=c.sleep, clock=c) == owner_alert.EXIT_USAGE
    assert c.slept == [] and capsys.readouterr().out.startswith("wait: ")
