# filename: tests/test_lane_state_1.py
"""RESTART-RESUME-1 (Kanban 1427) — a lane's state file and the list of lanes a restart cut (scripts/lane_state.py).

Retro S7-CORE-78 fix 5 (George 2026-12-10 15:55 ET "G1-5 Aligned", G-1): 12-09 restarts cut lanes four times and each
was resumed only by a message (~1 h lane time).
  LS-1  start writes <dir>/lane.json: running, this boot's id, the resume line, one step
  LS-2  step records the step it is on (and a new resume line); steps are capped; step with no state is usage (exit 2)
  LS-3  after a restart (boot id differs) a running lane is listed with its last step and resume line → exit 1
  LS-4  same boot → nothing listed, exit 0; a done lane is never listed, even after a restart
  LS-5  --stale-min lists a running lane whose last step is older than N minutes, same boot
  LS-6  a STOP marker in the root lists nothing (exit 0), L-713
  LS-7  --json shape; an unreadable state file is named, not counted; lane dirs two levels down are read, deeper not
Every path is under tmp_path; the boot id file is a tmp file.
"""
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import lane_state  # noqa: E402


@pytest.fixture
def boot(tmp_path, monkeypatch):
    f = tmp_path / "boot_id"
    f.write_text("boot-A\n")
    monkeypatch.setattr(lane_state, "BOOT_ID_FILE", f)
    return f


@pytest.fixture
def root(tmp_path):
    r = tmp_path / "s7core99"
    r.mkdir()
    return r


def _start(root, name="laneA", resume="resume laneA from its state file"):
    d = root / name
    assert lane_state.main(["start", "--dir", str(d), "--lane", name, "--task", "author bundle",
                            "--resume", resume]) == 0
    return d


def _state(d):
    return json.loads((d / "lane.json").read_text())


class TestLS1Start:
    def test_start_writes_a_running_state_with_this_boot(self, boot, root):
        s = _state(_start(root))
        assert s["status"] == "running" and s["boot_id"] == "boot-A" and s["lane"] == "laneA"
        assert s["resume"] == "resume laneA from its state file" and s["step"] == "started" and len(s["steps"]) == 1

    def test_an_empty_resume_line_is_usage(self, boot, root):
        assert lane_state.main(["start", "--dir", str(root / "x"), "--lane", "x", "--task", "t",
                                "--resume", " "]) == 2
        assert not (root / "x" / "lane.json").exists()


class TestLS2Step:
    def test_step_records_the_step_and_a_new_resume_line(self, boot, root):
        d = _start(root)
        assert lane_state.main(["step", "--dir", str(d), "--step", "dry run done", "--resume", "enqueue next"]) == 0
        s = _state(d)
        assert s["step"] == "dry run done" and s["resume"] == "enqueue next" and len(s["steps"]) == 2

    def test_steps_are_capped(self, boot, root):
        d = _start(root)
        for i in range(lane_state.STEPS_KEPT + 5):
            lane_state.step(d, f"s{i}")
        s = _state(d)
        assert len(s["steps"]) == lane_state.STEPS_KEPT and s["steps"][-1][1] == f"s{lane_state.STEPS_KEPT + 4}"

    def test_step_without_a_state_file_is_usage(self, boot, root):
        assert lane_state.main(["step", "--dir", str(root / "none"), "--step", "x"]) == 2


class TestLS3Restart:
    def test_a_restart_lists_the_running_lane(self, boot, root, capsys):
        d = _start(root)
        lane_state.step(d, "prefire passed")
        boot.write_text("boot-B\n")
        capsys.readouterr()
        assert lane_state.main(["resumable", "--root", str(root)]) == 1
        out = capsys.readouterr().out.strip()
        assert out.startswith(f"↻ laneA ({d}) — restart; last step: prefire passed at ")
        assert out.endswith("resume: resume laneA from its state file")

    def test_an_unreadable_boot_id_reads_as_a_restart(self, boot, root, tmp_path, monkeypatch):
        _start(root)
        monkeypatch.setattr(lane_state, "BOOT_ID_FILE", tmp_path / "missing")
        assert [x["why"] for x in lane_state.resumable(root)["lanes"]] == [["restart"]]


class TestLS4NotListed:
    def test_same_boot_lists_nothing(self, boot, root, capsys):
        _start(root)
        capsys.readouterr()
        assert lane_state.main(["resumable", "--root", str(root)]) == 0
        assert capsys.readouterr().out.strip() == "✅ no lane to resume"

    def test_a_done_lane_is_never_listed(self, boot, root):
        d = _start(root)
        assert lane_state.main(["done", "--dir", str(d), "--note", "enqueued"]) == 0
        boot.write_text("boot-B\n")
        assert lane_state.main(["resumable", "--root", str(root)]) == 0
        assert _state(d)["status"] == "done"


class TestLS5Stale:
    def test_stale_min_lists_an_old_running_lane_on_the_same_boot(self, boot, root):
        d = _start(root)
        s = _state(d)
        s["updated_at"] = (datetime.now() - timedelta(minutes=50)).isoformat(timespec="seconds")
        (d / "lane.json").write_text(json.dumps(s))
        assert lane_state.resumable(root, stale_min=0)["lanes"] == []
        (x,) = lane_state.resumable(root, stale_min=30)["lanes"]
        assert x["why"][0].startswith("stale ") and x["lane"] == "laneA"
        assert lane_state.resumable(root, stale_min=90)["lanes"] == []


class TestLS6Stop:
    def test_a_stop_marker_lists_nothing(self, boot, root, capsys):
        _start(root)
        boot.write_text("boot-B\n")
        (root / "STOP").write_text("George STOP\n")
        capsys.readouterr()
        assert lane_state.main(["resumable", "--root", str(root)]) == 0
        assert capsys.readouterr().out.startswith("⛔ STOP marker present")


class TestLS7Shape:
    def test_json_unreadable_and_depth(self, boot, root, capsys):
        _start(root, "laneA")
        _start(root / "laneB", "inner")                  # two levels down: read
        deep = root / "a" / "b" / "c"
        deep.mkdir(parents=True)
        (deep / "lane.json").write_text(json.dumps({"status": "running", "boot_id": "old"}))   # three down: not read
        (root / "bad").mkdir()
        (root / "bad" / "lane.json").write_text("{not json")
        boot.write_text("boot-B\n")
        capsys.readouterr()
        assert lane_state.main(["resumable", "--root", str(root), "--json"]) == 1
        r = json.loads(capsys.readouterr().out)
        assert set(r) == {"stop", "boot_id", "lanes", "unreadable"} and r["boot_id"] == "boot-B"
        assert sorted(x["lane"] for x in r["lanes"]) == ["inner", "laneA"]
        assert r["unreadable"] == [str(root / "bad" / "lane.json")]

    def test_no_command_is_usage(self, capsys):
        assert lane_state.main([]) == 2
