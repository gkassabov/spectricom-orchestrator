"""[FINISH-RED-WAKE-1] S7-CORE-88 Lane OR2 (dream DR-2026-12-18-3, L-680): PSV2T's chained finish went red at step 1
21:43 and was seen at the 22:08 tick; PSV4T's at 00:31, seen 00:41 — the queue sat dry 45 + 20 min. A finish whose last
stage is a red (or a BLOCKED) with no later stage for FINISH_RED_AFTER_MIN is stranded at once, the daemon scans every
FINISH_RED_SCAN_EVERY_S and pushes one record-only owner alert per red. RA-3 (adds a record and an alert; nothing is
re-run or enqueued). queue_daemon on tmp_path; finish-stages.jsonl seeded.
  FW-1  stranded_scan: `red at step 1` 16 min old is listed, 14 min old is not; `dry red at step 4` and
        `blocked at step 3 (environment)` count as reds; a `dry PASS` 50 min old still waits for 2 h
  FW-2  ORCH_FINISH_RED_WAKE=off ⇒ a red waits 2 h as before
  FW-3  _finish_red_step: the first call only sets the clock; nothing before FINISH_RED_SCAN_EVERY_S; at it the
        scan writes state/stranded-lanes.json and pushes one finish-red alert per red (record only), keyed on its
        stage line, text naming the lane, stem, stage and minutes; a stranded non-red is recorded, not alerted
  FW-4  the next scan with the same red adds no alert; a new red stage line adds one
  FW-5  a red whose brief is since in queue/ (enqueued by hand) is neither listed nor alerted
  FW-6  ORCH_FINISH_RED_WAKE=off or ORCH_STRANDED=off ⇒ the step scans nothing
"""
import json
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import owner_alert  # noqa: E402
import queue_daemon  # noqa: E402

NOW = datetime(2026, 12, 17, 22, 0, 0)
EVERY = queue_daemon.FINISH_RED_SCAN_EVERY_S


@pytest.fixture
def qd(tmp_path, monkeypatch):
    orch = tmp_path / "orch"
    (orch / "state").mkdir(parents=True)
    queue = orch / "queue"
    (queue / "done").mkdir(parents=True)
    cfg = tmp_path / "repos.yaml"
    cfg.write_text(yaml.safe_dump({"repos": {}}))
    for name, val in (("ORCH_DIR", orch), ("QUEUE_DIR", queue), ("QUEUE_DONE", queue / "done"),
                      ("QUEUE_FAILED", queue / "failed"), ("QUEUE_STATE", tmp_path / "queue-state.json"),
                      ("REPOS_CONFIG", cfg), ("LOG_DIR", tmp_path / "logs")):
        monkeypatch.setattr(queue_daemon, name, val)
    for var in (queue_daemon.STRANDED_VAR, queue_daemon.FINISH_RED_WAKE_VAR, owner_alert.OFF_VAR, owner_alert.DIR_VAR):
        monkeypatch.delenv(var, raising=False)
    return tmp_path


def e(lane, brief, stage, at):
    return {"at": at.isoformat(timespec="seconds"), "lane": lane, "brief": brief, "stage": stage}


def seed(root, entries, session="s7corex"):
    d = root / "_eos" / session
    d.mkdir(parents=True, exist_ok=True)
    f = d / queue_daemon.FINISH_STAGES_NAME
    f.write_text("".join(json.dumps(x) + "\n" for x in entries))
    os.utime(f, (NOW.timestamp(), NOW.timestamp()))
    return f


def alerts(qd):
    return owner_alert._records(qd / "orch" / "state" / "owner-alerts")


def test_fw1_red_after_fifteen_minutes(qd):
    seed(qd, [e("lane-PSV2", "00psv2t-x.md", "red at step 1", NOW - timedelta(minutes=16)),
              e("lane-PSV4", "00psv4t-y.md", "red at step 1", NOW - timedelta(minutes=14)),
              e("lane-A", "00a-z.md", "dry red at step 4", NOW - timedelta(minutes=20)),
              e("lane-B", "00b-w.md", "blocked at step 3 (environment)", NOW - timedelta(minutes=30)),
              e("lane-C", "00c-v.md", "dry PASS", NOW - timedelta(minutes=50))])
    got = queue_daemon.stranded_scan(NOW)
    assert sorted(x["lane"] for x in got) == ["lane-A", "lane-B", "lane-PSV2"]


def test_fw2_off_waits_two_hours(qd, monkeypatch):
    monkeypatch.setenv(queue_daemon.FINISH_RED_WAKE_VAR, "off")
    seed(qd, [e("lane-PSV2", "00psv2t-x.md", "red at step 1", NOW - timedelta(minutes=45))])
    assert queue_daemon.stranded_scan(NOW) == []


def daemon():
    d = queue_daemon.QueueDaemon()
    d.is_daemon, d.status = True, "running"
    return d


def test_fw3_scan_and_alert(qd, capsys):
    seed(qd, [e("lane-PSV2", "00psv2t-portal-trends-v5-bundle-1.md", "red at step 1", NOW - timedelta(minutes=17)),
              e("lane-C", "00c-v.md", "dry PASS", NOW - timedelta(hours=3))])
    d = daemon()
    d._finish_red_step(mono=1000.0, now=NOW)
    d._finish_red_step(mono=1000.0 + EVERY - 1, now=NOW)
    assert alerts(qd) == [] and not (qd / "orch" / "state" / queue_daemon.STRANDED_NAME).exists()
    d._finish_red_step(mono=1000.0 + EVERY, now=NOW)
    rec = json.loads((qd / "orch" / "state" / queue_daemon.STRANDED_NAME).read_text())
    assert sorted(x["lane"] for x in rec["stranded"]) == ["lane-C", "lane-PSV2"]
    a = alerts(qd)
    assert len(a) == 1 and a[0]["kind"] == "finish-red" and a[0]["toast"] == owner_alert.RECORD_ONLY_TOAST
    assert a[0]["key"] == "finish-red:s7corex:lane-PSV2:00psv2t-portal-trends-v5-bundle-1.md:2026-12-17T21:43:00"
    assert a[0]["text"].startswith("Finish stopped 17 min ago with no later stage: lane-PSV2 "
                                   "00psv2t-portal-trends-v5-bundle-1 at red at step 1 since 12-17 21:43")
    assert "re-run scripts/finish_route.py (rule #11)" in a[0]["text"]
    assert "⛔ finish red: lane-PSV2 00psv2t-portal-trends-v5-bundle-1 at red at step 1" in capsys.readouterr().out


def test_fw4_once_per_red_line(qd):
    f = seed(qd, [e("lane-PSV4", "00psv4t-y.md", "red at step 1", NOW - timedelta(minutes=20))])
    d = daemon()
    d._finish_red_step(mono=0.0, now=NOW)
    d._finish_red_step(mono=EVERY, now=NOW)
    d._finish_red_step(mono=2 * EVERY, now=NOW)
    assert len(alerts(qd)) == 1
    later = NOW + timedelta(minutes=40)
    f.write_text(f.read_text() + json.dumps(e("lane-PSV4", "00psv4t-y.md", "started", NOW)) + "\n"
                 + json.dumps(e("lane-PSV4", "00psv4t-y.md", "red at step 1", NOW + timedelta(minutes=12))) + "\n")
    os.utime(f, (later.timestamp(), later.timestamp()))
    d._finish_red_step(mono=3 * EVERY, now=later)
    assert len(alerts(qd)) == 2


def test_fw5_brief_since_queued(qd):
    seed(qd, [e("lane-PSV4", "00psv4t-y.md", "red at step 1", NOW - timedelta(minutes=30))])
    (qd / "orch" / "queue" / "00psv4t-y.md").write_text("x")
    d = daemon()
    d._finish_red_step(mono=0.0, now=NOW)
    d._finish_red_step(mono=EVERY, now=NOW)
    assert alerts(qd) == [] and queue_daemon.stranded_scan(NOW) == []


@pytest.mark.parametrize("var", [queue_daemon.FINISH_RED_WAKE_VAR, queue_daemon.STRANDED_VAR])
def test_fw6_off(qd, monkeypatch, var):
    monkeypatch.setenv(var, "off")
    seed(qd, [e("lane-PSV4", "00psv4t-y.md", "red at step 1", NOW - timedelta(minutes=30))])
    d = daemon()
    d._finish_red_step(mono=0.0, now=NOW)
    d._finish_red_step(mono=EVERY, now=NOW)
    assert alerts(qd) == [] and not (qd / "orch" / "state" / queue_daemon.STRANDED_NAME).exists()
