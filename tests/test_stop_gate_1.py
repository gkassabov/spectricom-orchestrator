# filename: tests/test_stop_gate_1.py
"""[TONI-STOP-GATE-1] S7-CORE-93 Lane OE9 (Kanban 2244; D-S7CORE92-13): the executor's turn ends only when its work is
finished. The real hook as the settings file wires it, on a tmp git tree and a written transcript; no executor is fired.
  SG-1  no handback, one from before the fire, or one with no status line: refused, exit 2, what is missing on stderr
  SG-2  a DONE handback in a repo with no TypeScript change, or no tsconfig: the turn ends; the zero-less name counts
  SG-3  TypeScript changed: refused until a tsc run after the last change shows no error; words about tsc are no run
  SG-4  a STOP or PARTIAL handback ends the turn whatever else is missing
  SG-5  the loop guard: three refusals in one session, then it ends, said in the log; another session starts at none
  SG-6  no TONI_STOP_GATE, KILL, a broken transcript or gate, the hook absent: never refused
  SG-7  the preflight only when the fire asked for one
  SG-8  fire_toni's value: handback, base, type check; none when the brief names no handback, HEAD is unreadable or
        TONI_STOP_HOOK=off; the status-line count is the orchestrator's
"""
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "executor" / "hooks"))
import orchestrator  # noqa: E402
import stop_gate as sg  # noqa: E402

CMD = json.loads((ROOT / "executor/settings/clinical-mp.json").read_text())["hooks"]["Stop"][1]["hooks"][0]["command"]
TSC = "npx --no-install tsc --noEmit -p . ; echo rc=$?"


def git(d, *a):
    return subprocess.run(["git", "-C", str(d), "-c", "user.email=t@t", "-c", "user.name=t", *a], check=True,
                          capture_output=True, text=True).stdout.strip()


class Box:
    def __init__(self, tmp):
        self.home, self.proj, self.t = tmp / "home", tmp / "proj", tmp / "t.jsonl"
        (self.home / "executor/hooks").mkdir(parents=True)
        (self.home / "executor/hooks/stop_gate.py").write_text((ROOT / "executor/hooks/stop_gate.py").read_text())
        (self.proj / "briefs").mkdir(parents=True)
        (self.proj / "a.ts").write_text("1\n")
        git(self.proj, "init", "-q")
        git(self.proj, "add", "-A")
        git(self.proj, "commit", "-q", "-m", "base")
        self.hb = self.proj / "briefs/007-x.handback.md"
        self.t.write_text("")
        self.gate = {"handback": [str(self.hb), str(self.proj / "briefs/7-x.handback.md")], "since": time.time() - 100,
                     "project": str(self.proj), "base": git(self.proj, "rev-parse", "HEAD"), "typecheck": True,
                     "preflight": None}

    def done(self, status="DONE"):
        self.hb.write_text("# X — handback\n\n## STATUS: %s\n" % status)

    def ran(self, cmd, out="rc=0", ago=0, error=False):
        at = datetime.fromtimestamp(time.time() - ago, timezone.utc).isoformat().replace("+00:00", "Z")
        use = {"type": "tool_use", "id": "u%d" % len(self.t.read_text()), "name": "Bash", "input": {"command": cmd}}
        res = {"type": "tool_result", "tool_use_id": use["id"], "is_error": error, "content": out}
        with self.t.open("a") as f:
            f.write(json.dumps({"type": "assistant", "timestamp": at, "message": {"content": [use]}}) + "\n")
            f.write(json.dumps({"type": "user", "timestamp": at, "message": {"content": [res]}}) + "\n")

    def change(self, ago=50):
        p = self.proj / "a.ts"
        p.write_text("2\n")
        os.utime(p, (time.time() - ago,) * 2)

    def stop(self, session="s1", gate=True):
        env = {"PATH": os.environ["PATH"], "HOME": "/nonexistent", "TONI_GUARDS_HOME": str(self.home)}
        if gate:
            env["TONI_STOP_GATE"] = gate if isinstance(gate, str) else json.dumps(self.gate)
        r = subprocess.run(["bash", "-c", CMD], env=env, capture_output=True, text=True, timeout=30,
                           input=json.dumps({"session_id": session, "transcript_path": str(self.t)}))
        return r.returncode, r.stderr

    def log(self):
        return [json.loads(l)["decision"] for l in (self.home / sg.LOG_REL).read_text().splitlines()]


@pytest.fixture
def b(tmp_path):
    return Box(tmp_path)


def test_sg1_no_handback(b):
    rc, err = b.stop()
    assert rc == 2 and "007-x.handback.md is not written" in err and "STATUS: STOP" in err
    b.done()
    os.utime(b.hb, (time.time() - 900,) * 2)
    assert b.stop()[0] == 2, "a handback of an earlier fire"
    b.hb.write_text("# X\n\nall good\n")
    rc, err = b.stop()
    assert rc == 2 and "no `## STATUS:` line" in err


def test_sg2_done(b):
    b.done()
    assert b.stop() == (0, "")
    b.hb.rename(b.proj / "briefs/7-x.handback.md")
    b.change()
    assert b.stop()[0] == 2
    b.gate["typecheck"] = False
    assert b.stop()[0] == 0


def test_sg3_typecheck_after_the_last_change(b):
    b.done()
    b.change(ago=50)
    rc, err = b.stop("a")
    assert rc == 2 and "no type check ran" in err
    b.ran("cat > briefs/007-x.handback.md <<'EOF'\nran npx tsc --noEmit\nEOF")
    assert "no type check ran" in b.stop("a")[1], "words in a handback are no run"
    b.ran(TSC, ago=80)
    assert "changed after the last type check" in b.stop("b")[1]
    b.ran(TSC, out="a.ts(1,1): error TS2304: x\nrc=2")
    assert "not clean" in b.stop("b")[1]
    b.ran(TSC, error=True)
    assert "not clean" in b.stop("c")[1]
    b.ran(TSC)
    assert b.stop("c") == (0, "")
    (b.proj / "new.tsx").write_text("3\n")
    os.utime(b.proj / "new.tsx", (time.time() + 5,) * 2)
    assert "changed after" in b.stop("d")[1], "an untracked file counts"


@pytest.mark.parametrize("status", ["STOP (d) the patch differs", "**PARTIAL** — two of three", "Held for George"])
def test_sg4_a_stopped_route_may_stop(b, status):
    b.done(status)
    b.change()
    assert b.stop() == (0, "")


def test_sg5_loop_guard(b):
    assert [b.stop()[0] for _ in range(5)] == [2, 2, 2, 0, 0]
    assert b.log() == ["refused"] * 3 + ["ended by the loop guard"] * 2
    assert b.stop("s2")[0] == 2


def test_sg6_never_strands(b):
    assert b.stop(gate=None) == (0, "") and b.stop(gate="{not json")[0] == 0
    b.done()
    b.change()
    b.t.unlink()
    rc, err = b.stop()
    assert rc == 0 and "not judged" in err
    b.hb.unlink()
    (b.home / "KILL").write_text("{}")
    assert b.stop() == (0, "")
    (b.home / "KILL").unlink()
    (b.home / "executor/hooks/stop_gate.py").unlink()
    assert b.stop() == (0, "")


def test_sg7_preflight(b, tmp_path):
    b.done()
    rec = tmp_path / "p.json"
    b.gate["preflight"] = str(rec)
    assert "preflight has not passed" in b.stop("a")[1]
    rec.write_text(json.dumps({"exit": 1}))
    assert b.stop("b")[0] == 2
    rec.write_text(json.dumps({"exit": 0}))
    assert b.stop("b")[0] == 0


def test_sg8_the_fires_value(b, monkeypatch):
    monkeypatch.delenv("TONI_STOP_HOOK", raising=False)
    monkeypatch.setattr(orchestrator, "ACTIVE_REPO_CONFIG", {"briefs_subdir": "briefs"})
    brief = b.proj / "briefs/007-x.md"
    brief.write_text("## HANDBACK\nWrite `briefs/007-x.handback.md`\n")
    (b.proj / "tsconfig.json").write_text("{}")
    g = json.loads(orchestrator.stop_gate_env(brief, b.proj, False))
    assert g["handback"] == b.gate["handback"] and g["base"] == b.gate["base"]
    assert g["typecheck"] is True and g["preflight"] is None and abs(g["since"] - time.time()) < 30
    assert json.loads(orchestrator.stop_gate_env(brief, b.proj, True))["preflight"].endswith(".json")
    assert orchestrator.STOP_GATE_VAR == sg.VAR and orchestrator.HANDBACK_STATUS_LINES == sg.STATUS_LINES
    assert orchestrator.stop_gate_env(brief, b.home, False) is None, "no git tree"
    monkeypatch.setenv("TONI_STOP_HOOK", "off")
    assert orchestrator.stop_gate_env(brief, b.proj, False) is None
    monkeypatch.delenv("TONI_STOP_HOOK")
    brief.write_text("nothing\n")
    assert orchestrator.stop_gate_env(brief, b.proj, False) is None


def test_sg8_every_settings_file_has_it():
    for p in sorted((ROOT / "executor/settings").glob("*.json")):
        assert json.loads(p.read_text())["hooks"]["Stop"][1]["hooks"][0]["command"] == CMD, p.name
