# filename: tests/test_no_kill_by_name_1.py
"""[NO-KILL-BY-NAME-1] S7-CORE-102 Lane WV108 (Kanban 2853; DR-2026-12-26-5; George 2026-12-30 10:47 ET "all recs"): the lanes' gate (the slot
runner and lane_proc.py spawn) refuses a kill by name also as `fuser -k`, as a kill fed by a search for a name, and inside the
scripts a command starts; the script is then renamed. Judged as text: every name here is a process that does not exist, and no case
runs a kill.
  KB-1  refused as a command   KB-2 allowed as before: a kill by pid, a look, a quoted word, one known process looked at
  KB-3  refused in a script the command starts: bash F, setsid nohup bash F, . F, F itself, through a variable, two and three deep
  KB-4  allowed in a script: pgrep that only looks beside the end of the own watcher (every lane's legrun.sh, started by its leg.sh),
        a here-document, a comment
  KB-5  what cannot be found or is no shell script is not judged; two scripts that start each other end
  KB-6  the rename: only a file of its own below ~/_eos, never over another, no longer executable
  KB-7  spawn and the slot runner: refused, nothing run, the script renamed; `refuse` for a script another check refused
  KB-8  the switch; a judge that breaks refuses
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import heavy_leg  # noqa: E402
import lane_proc  # noqa: E402

N = "zz-none-wv108-2853"
HEAD = "REFUSED — PATTERN KILL: 🛡 pattern kill: "


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.delenv("LANE_PATTERN_KILL", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    lane = tmp_path / "home" / "_eos" / "s1" / "lane-X"
    lane.mkdir(parents=True)
    monkeypatch.chdir(lane)
    return lane


def sh(text):
    return ["bash", "-c", text]


FED = ["ps aux | grep %s | awk '{print $2}' | xargs kill -9" % N, "kill $(ps aux | grep %s | awk '{print $2}')" % N,
       "kill -9 `ps -ef | awk '/%s/ {print $2}'`" % N, "P=$(ps aux | grep %s | cut -c1-6); kill $P" % N,
       'P="$(pgrep -f %s)"\nkill "$P"' % N, "for p in $(ps -eo pid,args | grep %s | cut -c1-6); do kill $p; done" % N,
       "ps -eo pid,args | grep %s | while read -r p x; do kill -TERM ${p}; done" % N,
       "ps aux \\\n | grep %s \\\n | awk '{print $2}' |\n xargs kill" % N]


@pytest.mark.parametrize("cmd", [["fuser", "-k", "65530/tcp"], ["fuser", "-vk", "65530/tcp"], ["fuser", "--kill", "/tmp/" + N],
                                 ["setsid", "nohup", "pkill", "-f", N], ["nice", "-n", "5", "killall", N],
                                 sh("sleep 1; fuser -k -n tcp 65530")] + [sh(t) for t in FED])
def test_kb1_refused_as_a_command(cmd):
    why = heavy_leg.pattern_kill_refusal(cmd)
    assert why.startswith(HEAD) and why.endswith("nothing run"), (cmd, why)
    assert heavy_leg.kill_judged(cmd)[1] is None


@pytest.mark.parametrize("cmd", [
    ["kill", "4711"], sh("kill -TERM -- -4711"), sh("kill -0 $PID"), ["fuser", "65530/tcp"], ["fuser", "-v", "-n", "tcp", "65530"],
    sh("ps aux | grep %s" % N), sh("ps -p 4711 -o args= | grep -q node && kill 4711"), sh("ps -o pid= --ppid 5 | xargs kill"),
    sh("echo 'fuser -k 3000/tcp'"), sh("ps aux | grep node; kill 4711"), sh("P=$!; ps aux | grep node; kill $P"), ["echo", "ps | grep x | xargs kill"],
    [sys.executable, "-c", "print('kill $(ps aux | grep x)')"], sh("kill -l"), ["bash", "gone.sh"]])
def test_kb2_allowed(cmd):
    assert heavy_leg.pattern_kill_refusal(cmd) == "", cmd


def script(lane, name, text):
    p = lane / name
    p.write_text(text if text.startswith("#!") else "#!/bin/bash\n" + text)
    p.chmod(0o755)
    return p


BAD = "echo a\nps aux | grep %s | awk '{print $2}' | xargs kill\n" % N


@pytest.mark.parametrize("cmd", [["bash", "a.sh"], ["bash", "-x", "a.sh", "arg"], ["setsid", "nohup", "bash", "a.sh"], ["./a.sh"],
                                 sh(". ./a.sh"), sh("source a.sh"), sh("cd . && nohup bash a.sh > x 2>&1 &"),
                                 ["timeout", "60", "bash", "a.sh"], sh('W=$HOME/_eos/s1; L="$W/lane-X"; bash $L/a.sh')])
def test_kb3_refused_in_a_script(home, cmd):
    a = script(home, "a.sh", BAD)
    why, where = heavy_leg.kill_judged(cmd)
    assert why.startswith(HEAD) and "a.sh:3]" in why and where.resolve() == a.resolve(), (cmd, why)


@pytest.mark.parametrize("text", ["pkill -f %s\n" % N, "x=1\nkillall %s\n" % N, "fuser -k 65530/tcp\n"] + [t + "\n" for t in FED])
def test_kb3_every_kind_in_a_script(home, text):
    a = script(home, "a.sh", text)
    why, where = heavy_leg.kill_judged(["bash", "a.sh"])
    assert why.startswith(HEAD) and where == home / "a.sh" == a, why


def test_kb3_two_and_three_deep(home):
    c = script(home, "c.sh", BAD)
    script(home, "b.sh", "W=%s\nbash $W/c.sh\n" % home)
    script(home, "a.sh", "if true; then\n  bash b.sh &\nfi\n")
    assert heavy_leg.kill_judged(["bash", "b.sh"])[1] == c == heavy_leg.kill_judged(["bash", "a.sh"])[1]


LEGRUN = """W=$(dirname $0)
pgrep -f '^python3[^ ]* [^ ]*orchestrator.py full-gate' > /dev/null && { echo waits; sleep 60; }
sleep 600 & WP=$!
bash -c "$2"; rc=$?
kill $WP 2>/dev/null
kill -0 $HP 2>/dev/null
exit $rc
"""


def test_kb4_a_lanes_legrun(home):
    script(home, "legrun.sh", LEGRUN)
    script(home, "leg.sh", "W=%s\nbash $W/legrun.sh x 'echo a'\n" % home)
    assert heavy_leg.kill_judged(["bash", "leg.sh"]) == ("", None)
    why, where = heavy_leg.kill_judged(["bash", "legrun.sh"])        # a plain path, which the older judge follows: refused as before, not set aside
    assert why.startswith(HEAD) and where is None


@pytest.mark.parametrize("text", [
    "# pkill -f x\nkill $PID\n", "cat > n.md <<'EOF'\npkill -f x\nps aux | grep y | xargs kill\nEOF\n", "echo 'fuser -k 1/tcp'\n",
    "ps -o pid,args -p $1 | grep -q relay || exit 1\nkill $1\n", "grep -n 'kill' notes.md; ps aux | grep node\nkill 4711\n"])
def test_kb4_allowed_in_a_script(home, text):
    script(home, "a.sh", text)
    assert heavy_leg.kill_judged(["bash", "a.sh"]) == ("", None), text


def test_kb5_not_judged(home):
    script(home, "p.py", "#!/usr/bin/env python3\n# pkill -f x\npkill = 1\n")
    script(home, "a.sh", "bash b.sh\n")
    script(home, "b.sh", "bash a.sh\n")
    script(home, "n.sh", BAD)
    for cmd in (["./p.py"], ["bash", "a.sh"], ["bash", "-n", "n.sh"], ["bash", "$X/n.sh"], ["cat", "n.sh"]):
        assert heavy_leg.kill_judged(cmd) == ("", None), cmd


# ── KB-6 ────────────────────────────────────────────────────────────────────────────────────────────────────────────
def test_kb6_the_rename(home, tmp_path):
    a = script(home, "a.sh", BAD)
    said = heavy_leg.refuse_script(a, "a kill by name")
    to = home / "a.sh.refused"
    assert said == "%s is now a.sh.refused (a kill by name)" % a and to.read_text().endswith(BAD) and not a.exists()
    assert not os.access(to, os.X_OK)
    script(home, "a.sh", "echo again\n")
    assert "a.sh.refused-2" in heavy_leg.refuse_script(a) and to.read_text().endswith(BAD)
    out = script(tmp_path, "o.sh", BAD)
    link = home / "l.sh"
    link.symlink_to(out)
    for p, words in ((out, "does not lie under ~/_eos"), (link, "no file of its own"), (home / "gone.sh", "no file of its own"), (to, "set aside already")):
        assert words in heavy_leg.refuse_script(p), p
    assert out.exists() and link.is_symlink() and to.exists()


# ── KB-7 ────────────────────────────────────────────────────────────────────────────────────────────────────────────
def test_kb7_spawn(home, capsys):
    script(home, "a.sh", "touch ran\n" + BAD)
    assert lane_proc.main(["spawn", "--dir", str(home), "--", "bash", "a.sh"]) == 9
    out = capsys.readouterr().out
    assert HEAD in out and "a.sh is now a.sh.refused (a kill by name)" in out
    assert not (home / "ran").exists() and not (home / "procs.json").exists() and (home / "a.sh.refused").exists()


def test_kb7_the_slot_runner(home, tmp_path):
    script(home, "a.sh", "touch ran\n" + BAD)
    q = tmp_path / "queue-state.json"
    q.write_text(json.dumps({"current_batch": None, "full_gate_running": None}))
    env = {k: v for k, v in os.environ.items() if k not in ("HEAVY_LOCK", "LANE_PATTERN_KILL")}
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "heavy_leg.py"), "run", "--state", str(tmp_path / "s.json"), "--lock",
                        str(tmp_path / "heavy.lock"), "--lock-wait", "30", "--queue-state", str(q), "--queue-dir", str(tmp_path / "queue"),
                        "--log", str(tmp_path / "leg.log"), "--", "bash", "a.sh"], capture_output=True, text=True, env=env, timeout=60, cwd=str(home))
    st = json.loads((tmp_path / "s.json").read_text())
    assert r.returncode == 9 and st["state"] == "refused" and any(HEAD in l for l in st["lines"]) and "is now a.sh.refused" in st["lines"][-1], r
    assert not (home / "ran").exists() and not (home / "a.sh").exists()


def test_kb7_refuse_by_hand(home, capsys):
    script(home, "a.sh", "echo x\n")
    assert lane_proc.main(["refuse", "a.sh"]) == 0 and (home / "a.sh.refused").exists()
    assert lane_proc.main(["refuse", "a.sh"]) == 1 and "not renamed" in capsys.readouterr().out


# ── KB-8 ────────────────────────────────────────────────────────────────────────────────────────────────────────────
def test_kb8_the_switch_and_a_broken_judge(home, monkeypatch):
    script(home, "a.sh", BAD)
    monkeypatch.setenv("LANE_PATTERN_KILL", "off")
    assert heavy_leg.kill_judged(["bash", "a.sh"]) == ("", None)
    monkeypatch.delenv("LANE_PATTERN_KILL")
    monkeypatch.setattr(heavy_leg, "_script_kill", lambda *a: 1 / 0)
    why = heavy_leg.pattern_kill_refusal(["bash", "a.sh"])
    assert "fails closed" in why and why.endswith("nothing run") and (home / "a.sh").exists()
