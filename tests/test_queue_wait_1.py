"""[QUEUE-WAIT-1] S7-CORE-83 Lane B (RA-3: only adds a check). A brief queued past the floor (60 min) is said — at a
jumping enqueue (prefire QWAIT note), at each fire (daemon line) and in `status` — never refused, renamed or reordered.

Evidence: 2026-12-13 `000vm1-…` (S tier) enqueued ~17:0x, fired 19:32 while later higher-tier stems sorted ahead.
QW-1/2 record (QUEUE-WAIT-RECORD-1) · QW-3 queue_waits · QW-4 prefire note (QUEUE-WAIT-JUMP-1) · QW-5 fire line
(QUEUE-WAIT-FIRE-1) · QW-6 status (QUEUE-WAIT-RECORD-1).
"""
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import prefire  # noqa: E402
import queue_daemon  # noqa: E402
from tests.test_control_scope import Daemon  # noqa: E402

NOW = datetime(2026, 12, 13, 19, 30, 0)


def put(qd: Path, name: str, header: str = "#!queue repo=r") -> Path:
    qd.mkdir(parents=True, exist_ok=True)
    p = qd / name
    p.write_text(header + "\n\n# x\n")
    return p


def record(qd: Path, **mins_ago):
    f = prefire.queue_enqueued_file(qd)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({k.replace("_", "-") + ".md": (NOW - timedelta(minutes=m)).isoformat()
                             for k, m in mins_ago.items()}))


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    for var in ("PREFIRE_QUEUE_WAIT", "ORCH_QUEUE_WAIT_MIN"):
        monkeypatch.delenv(var, raising=False)


class TestQW1Record:
    def test_QW1_record_enqueued_writes_now_and_drops_names_no_longer_queued(self, tmp_path, monkeypatch):
        qd = tmp_path / "orch" / "queue"
        monkeypatch.setattr(queue_daemon, "QUEUE_DIR", qd)
        put(qd, "000vm1-a.md")
        record(qd, gone_x=5)
        assert queue_daemon.record_enqueued("000vm1-a.md", now=NOW) is None
        assert json.loads(prefire.queue_enqueued_file(qd).read_text()) == {"000vm1-a.md": "2026-12-13T19:30:00"}
        prefire.queue_enqueued_file(qd).write_text("{not json")
        assert queue_daemon.record_enqueued("000vm1-a.md", now=NOW) is None      # unreadable: replaced, never raises

    def test_QW2_enqueue_records_the_time(self, tmp_path, monkeypatch):
        w = Daemon(tmp_path, monkeypatch)
        monkeypatch.setattr(queue_daemon.prefire, "enqueue_problems", lambda *a, **k: [])
        monkeypatch.setattr(queue_daemon.prefire, "refire_problems", lambda *a, **k: [])
        src = tmp_path / "000vm1-mobile.md"
        src.write_text("#!queue repo=r\n\n# x\n")
        assert w.d.enqueue(str(src))["ok"] is True
        rec = prefire.queue_enqueued(w.queue)
        assert list(rec) == ["000vm1-mobile.md"]
        assert abs((datetime.now() - datetime.fromisoformat(rec["000vm1-mobile.md"])).total_seconds()) < 60


class TestQW3Waits:
    def test_QW3_past_the_floor_in_fire_order_skip_and_unrecorded(self, tmp_path, monkeypatch):
        qd = tmp_path / "queue"
        for n in ("000vm1-s.md", "0000hb-pp.md", "00000orch.md", "000new-s.md"):
            put(qd, n)
        record(qd, **{"000vm1-s": 125, "0000hb-pp": 61, "00000orch": 10})       # 000new-s: no record
        ws = prefire.queue_waits(qd, now=NOW)
        assert [(w["file"], w["waited_min"]) for w in ws] == [("0000hb-pp.md", 61), ("000vm1-s.md", 125)]
        assert ws[1]["tier"] == "stem 3 zero(s)"
        assert [w["file"] for w in prefire.queue_waits(qd, now=NOW, skip=("0000hb-pp.md",))] == ["000vm1-s.md"]
        monkeypatch.setenv("ORCH_QUEUE_WAIT_MIN", "120")
        assert [w["file"] for w in prefire.queue_waits(qd, now=NOW)] == ["000vm1-s.md"]
        assert prefire.queue_waits(tmp_path / "nope", now=NOW) == []


class TestQW4Jump:
    def test_QW4_a_new_brief_that_fires_before_a_long_wait_gets_a_note_only(self, tmp_path, monkeypatch):
        qd = tmp_path / "queue"
        put(qd, "000vm1-s.md")
        put(qd, "00mr1-o.md")
        record(qd, **{"000vm1-s": 125, "00mr1-o": 90})
        new = put(tmp_path / "briefs", "0000hb24-pp.md")
        line, line2 = prefire.queue_wait_jump_lines(new, qd, now=NOW)         # one line per jumped brief
        assert line.startswith("QWAIT ⚠ 0000hb24-pp.md fires before 000vm1-s.md (stem 3 zero(s)), queued 125 min ago")
        assert "00mr1-o.md" not in line and line2.startswith("QWAIT ⚠ 0000hb24-pp.md fires before 00mr1-o.md")
        assert len(prefire.queue_wait_jump_lines(put(tmp_path / "b2", "000zz-s.md"), qd, now=NOW)) == 1  # only 00mr1
        assert prefire.queue_wait_jump_lines(put(tmp_path / "b3", "0z-late.md"), qd, now=NOW) == []
        monkeypatch.setenv("PREFIRE_QUEUE_WAIT", "OFF")
        assert prefire.queue_wait_jump_lines(new, qd, now=NOW) == []

    def test_QW4b_the_note_never_refuses(self, tmp_path):
        qd = tmp_path / "queue"
        put(qd, "000vm1-s.md")
        record(qd, **{"000vm1-s": 500})
        new = put(tmp_path / "briefs", "0000hb24-pp.md")
        assert all(not l.startswith("QWAIT ❌") for l in prefire.queue_wait_jump_lines(new, qd, now=NOW))


class TestQW5Fire:
    def test_QW5_a_fire_says_which_briefs_still_wait_past_the_floor(self, tmp_path, monkeypatch, capsys):
        w = Daemon(tmp_path, monkeypatch)
        w.brief("0000hb24-pp")
        w.brief("000vm1-s")
        f = prefire.queue_enqueued_file(w.queue)
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({"000vm1-s.md": (datetime.now() - timedelta(minutes=125)).isoformat(),
                                 "0000hb24-pp.md": datetime.now().isoformat()}))
        w.d.start_running = True
        w.stop_after(1)
        w.d.run_loop()
        out = capsys.readouterr().out
        assert w.fired[0] == "0000hb24-pp.md"
        assert "[QUEUE] ⏳ still queued behind 0000hb24-pp.md: 000vm1-s.md (stem 3 zero(s)) — 12" in out


class TestQW6Status:
    def test_QW6_status_line_1_and_json(self, tmp_path, monkeypatch, capsys):
        w = Daemon(tmp_path, monkeypatch)
        w.brief("000vm1-s")
        f = prefire.queue_enqueued_file(w.queue)
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({"000vm1-s.md": (datetime.now() - timedelta(minutes=125)).isoformat()}))
        w.d.is_daemon = True
        w.d._save_state()
        assert queue_daemon.main(["status"]) == 0
        lines = capsys.readouterr().out.splitlines()
        assert "| ⏳ queued >= 60 min: 000vm1-s.md 12" in lines[0], lines[0]
        [q] = json.loads("\n".join(lines[1:]))["queue_wait"]
        assert q["file"] == "000vm1-s.md" and q["waited_min"] >= 124

    def test_QW6b_nothing_past_the_floor_no_segment(self, tmp_path, monkeypatch, capsys):
        w = Daemon(tmp_path, monkeypatch)
        w.brief("000vm1-s")
        w.d.is_daemon = True
        w.d._save_state()
        assert queue_daemon.main(["status"]) == 0
        lines = capsys.readouterr().out.splitlines()
        assert "⏳ queued" not in lines[0] and json.loads("\n".join(lines[1:]))["queue_wait"] == []
