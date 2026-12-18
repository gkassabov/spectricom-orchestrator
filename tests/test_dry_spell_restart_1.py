"""[DRY-SPELL-RESTART-1] S7-CORE-88 Lane OR2 (weekly retro 12-11 → 12-18 §4: "the dry-spell tracker missed this spell"):
the queue was dry 12-16 22:15 → 12-17 09:39, but state/queue-dry-spells.json holds 21:41–22:08 and then 09:19 —
Measured: the daemon restarted 12-17 09:19:23 (journalctl) and idle_since was "never loaded", so the open spell was
dropped. Now the spell saved in the state file is carried across a restart while the queue is still dry, and recorded
(end_reason daemon-restart) when it is not. RA-3 (only adds a record). ORCH_DIR, queue and state are tmp_path.
  DS-1  saved idle_since + census, queue still dry at the first step ⇒ the same spell goes on (idle_since and census
        restored and saved), nothing recorded yet; a later queued brief closes it with the full length
  DS-2  saved idle_since, queue not dry at the first step ⇒ one spell recorded ending then, end_reason daemon-restart,
        the saved census answer kept; no spell opened
  DS-3  no saved idle_since ⇒ as before (a new spell opens); the carry happens once only
  DS-4  a carried spell 30+ min old with no census answer starts the census at the next step
  DS-5  ORCH_QUEUE_DRY=off ⇒ nothing carried or recorded
"""
import json
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import queue_daemon  # noqa: E402

SINCE = "2026-12-16T22:15:00"
RESTART = datetime(2026, 12, 17, 9, 19, 23)
CEN = {"at": "2026-12-16T22:45:00", "authorable": 5, "next": "row 1889 `PORTAL-HOME-V5-SIT-1`"}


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
    monkeypatch.setattr(queue_daemon, "dry_census_run", lambda: pytest.fail("the census ran unasked"))
    return orch


def saved_state(**kw):
    st = {"daemon_status": "running", "pid": 99999, "queue": [], "current_batch": None}
    st.update(kw)
    queue_daemon.QUEUE_STATE.write_text(json.dumps(st))


def daemon():
    d = queue_daemon.QueueDaemon()
    d.is_daemon, d.status = True, "running"
    return d


def spells(orch):
    f = orch / "state" / queue_daemon.QUEUE_DRY_SPELLS_NAME
    return json.loads(f.read_text()) if f.exists() else []


def state():
    return json.loads(queue_daemon.QUEUE_STATE.read_text())


def test_ds1_carried_while_dry(orch, capsys):
    saved_state(idle_since=SINCE, dry_census=CEN)
    d = daemon()
    d._dry_step(now=RESTART)
    assert d.idle_since == SINCE and d.dry_census == CEN and state()["idle_since"] == SINCE
    assert spells(orch) == []
    assert "queue dry spell carried across the daemon restart: dry since 22:15" in capsys.readouterr().out
    (orch / "queue").mkdir(exist_ok=True)
    (orch / "queue" / "00001-a.md").write_text("x")
    d._dry_step(now=datetime(2026, 12, 17, 9, 39, 0))
    s = spells(orch)
    assert len(s) == 1 and s[0]["start"] == SINCE and s[0]["min"] == 684.0 and s[0]["authorable"] == 5
    assert "end_reason" not in s[0]


def test_ds2_recorded_when_not_dry(orch):
    saved_state(idle_since=SINCE, dry_census=CEN)
    (orch / "queue").mkdir(exist_ok=True)
    (orch / "queue" / "00001-a.md").write_text("x")
    d = daemon()
    d._dry_step(now=RESTART)
    s = spells(orch)
    assert len(s) == 1 and s[0]["start"] == SINCE and s[0]["end"] == "2026-12-17T09:19:23"
    assert s[0]["end_reason"] == "daemon-restart" and s[0]["authorable"] == 5 and s[0]["min"] == 664.4
    assert d.idle_since is None


def test_ds3_no_saved_spell_and_once(orch):
    saved_state()
    d = daemon()
    d._dry_step(now=RESTART)
    assert d.idle_since == "2026-12-17T09:19:23" and spells(orch) == []
    saved_state(idle_since=SINCE)
    d2 = daemon()
    d2._dry_step(now=RESTART)
    assert d2.idle_since == SINCE
    d2.idle_since = None                                   # as if a brief had closed it
    d2._dry_step(now=RESTART + timedelta(minutes=1))
    assert d2.idle_since == "2026-12-17T09:20:23" and spells(orch) == []


def test_ds4_census_on_carried_spell(orch, monkeypatch):
    calls = []
    monkeypatch.setattr(queue_daemon, "dry_census_run", lambda: calls.append(1) or dict(CEN))
    monkeypatch.setattr(queue_daemon, "owner_push", lambda kind, text, key=None: "pushed")
    saved_state(idle_since=SINCE)
    d = daemon()
    d._dry_step(now=RESTART)
    assert calls == [] and d.dry_census is None
    d._dry_step(now=RESTART + timedelta(seconds=5))
    for _ in range(100):
        if d.dry_census:
            break
        time.sleep(0.02)
    with d.lock:
        pass
    assert calls == [1] and d.dry_census["authorable"] == 5


def test_ds5_off(orch, monkeypatch):
    monkeypatch.setenv(queue_daemon.QUEUE_DRY_VAR, "off")
    saved_state(idle_since=SINCE, dry_census=CEN)
    (orch / "queue").mkdir(exist_ok=True)
    (orch / "queue" / "00001-a.md").write_text("x")
    d = daemon()
    d._dry_step(now=RESTART)
    assert spells(orch) == [] and d.idle_since is None
