"""TICK-STOP-MARKER-1 (Kanban 1259; L-713, ruled George 2026-12-07 09:51 ET, D-S7CORE75-05 E-2).

S7-CORE-74: the tick in flight when George said STOP kept its lanes going; they enqueued 1243 and 1245. An owner STOP
now writes a marker — ORCH_DIR/STOP, or a session marker ~/_eos/<session>/STOP — and while one exists
`queue_daemon.py enqueue` refuses and says so, `stop-check` exits 1, and `status` shows it. Clearing is the owner's step.
ORCH_DIR, the queue and the state are patched into tmp_path; the real queue, state and markers are never read.
"""
import json
import os
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import prefire  # noqa: E402
import queue_daemon  # noqa: E402

HEAD = "#!queue model=claude-opus-5-5 effort=high repo=orchestrator\n"
BODY = "## Kanban: SCP_Kanban row 1\n## Estimated runtime: 30-45 min\n"


@pytest.fixture
def q(tmp_path, monkeypatch):
    canon = tmp_path / "canon"
    canon.mkdir()
    (canon / "SCP_Kanban_v0-1.md").write_text("| # | Item | State |\n|---|---|---|\n| 1 | x | **READY** |\n")
    cfg = tmp_path / "repos.yaml"
    cfg.write_text(yaml.safe_dump({"kanban_dir": str(canon), "repos": {}}))   # DRY off: the shape guards alone
    home = tmp_path / "home"
    orch = home / "spectricom-orchestrator"
    queue = orch / "queue"
    orch.mkdir(parents=True)
    for name, val in (("ORCH_DIR", orch), ("QUEUE_DIR", queue), ("QUEUE_DONE", queue / "done"),
                      ("QUEUE_FAILED", queue / "failed"), ("QUEUE_STATE", tmp_path / "queue-state.json"),
                      ("REPOS_CONFIG", cfg)):
        monkeypatch.setattr(queue_daemon, name, val)
    monkeypatch.setattr(prefire, "REPOS_CONFIG", cfg)
    return queue


def orch_dir() -> Path:
    return queue_daemon.ORCH_DIR


def session_marker(name="s7core99") -> Path:
    p = orch_dir().parent / "_eos" / name / "STOP"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def brief(tmp_path, name="000001259-tick-stop-marker-probe-1.md") -> Path:
    p = tmp_path / name
    p.write_text(HEAD + BODY, encoding="utf-8")
    return p


def enq(path):
    return queue_daemon.QueueDaemon().enqueue(str(path))


class TestEnqueue:
    def test_s1_the_fixed_marker_refuses_the_enqueue_and_copies_nothing(self, tmp_path, q):
        marker = orch_dir() / "STOP"
        marker.write_text("George 12:40 STOP\n")
        p = brief(tmp_path)
        r = enq(p)
        assert r["ok"] is False, r
        assert "STOP marker present" in r["error"] and str(marker) in r["error"], r
        assert "not enqueued" in r["error"] and p.name in r["error"], r
        assert r["stop_marker"] == [str(marker)]
        assert not (q / p.name).exists()

    def test_s2_a_session_marker_refuses_the_same_way(self, tmp_path, q):
        marker = session_marker()
        marker.touch()
        r = enq(brief(tmp_path))
        assert r["ok"] is False and str(marker) in r["error"], r

    def test_s3_no_marker_the_enqueue_goes_through(self, tmp_path, q):
        session_marker()            # a session dir with no STOP in it is not a marker
        assert queue_daemon.stop_markers() == []
        p = brief(tmp_path)
        r = enq(p)
        assert r["ok"] is True, r
        assert (q / p.name).exists()

    def test_s4_the_marker_is_read_before_anything_else(self, tmp_path, q):
        (orch_dir() / "STOP").touch()
        r = enq(tmp_path / "no-such-brief.md")
        assert r["ok"] is False and "STOP marker present" in r["error"], r

    def test_s5_a_refusal_never_clears_the_marker_and_removing_it_lets_work_in(self, tmp_path, q):
        marker = orch_dir() / "STOP"
        marker.touch()
        p = brief(tmp_path)
        assert enq(p)["ok"] is False
        assert marker.exists(), "only the owner clears a STOP marker"
        marker.unlink()
        assert enq(p)["ok"] is True

    def test_s6_the_cli_enqueue_exits_1_and_prints_the_refusal(self, tmp_path, q, capsys):
        (orch_dir() / "STOP").touch()
        assert queue_daemon.main(["enqueue", str(brief(tmp_path))]) == 1
        out = json.loads(capsys.readouterr().out)
        assert out["ok"] is False and "STOP marker present" in out["error"]

    def test_s7_a_dangling_symlink_marker_still_counts(self, tmp_path, q):
        os.symlink(tmp_path / "nowhere", orch_dir() / "STOP")
        assert enq(brief(tmp_path))["ok"] is False

    def test_s8_both_markers_are_named(self, tmp_path, q):
        fixed = orch_dir() / "STOP"
        fixed.touch()
        sess = session_marker()
        sess.touch()
        assert queue_daemon.stop_markers() == [fixed, sess]
        r = enq(brief(tmp_path))
        assert str(fixed) in r["error"] and str(sess) in r["error"], r


class TestStopCheck:
    def test_c1_stop_check_exits_1_and_names_the_marker(self, q, capsys):
        marker = session_marker("s7core76")
        marker.touch()
        assert queue_daemon.main(["stop-check"]) == 1
        out = capsys.readouterr().out
        assert "STOP marker present" in out and str(marker) in out, out

    def test_c2_stop_check_exits_0_when_there_is_none(self, q, capsys):
        assert queue_daemon.main(["stop-check"]) == 0
        assert "no STOP marker" in capsys.readouterr().out

    def test_c3_stop_check_takes_no_arguments(self, q):
        assert queue_daemon.main(["stop-check", "extra"]) == 2


class TestStatus:
    def test_t1_status_json_lists_the_markers(self, q, capsys):
        marker = orch_dir() / "STOP"
        marker.touch()
        assert queue_daemon.main(["status", "--json"]) == 0
        assert json.loads(capsys.readouterr().out)["stop_marker"] == [str(marker)]

    def test_t2_status_json_says_none_as_an_empty_list(self, q, capsys):
        assert queue_daemon.main(["status", "--json"]) == 0
        assert json.loads(capsys.readouterr().out)["stop_marker"] == []

    def test_t3_status_line_1_shows_the_marker(self, q, capsys):
        (orch_dir() / "STOP").touch()
        assert queue_daemon.main(["status"]) == 0
        line1 = capsys.readouterr().out.splitlines()[0]
        assert "STOP marker" in line1 and "enqueue refused" in line1, line1
