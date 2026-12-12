"""[NO-PATTERN-KILL-HOOK-1] Kanban 1503 LEG-PATTERN-KILL-DENY-1 (backlog 1491; rule #27; L-679: `pkill -f
"api/generate"` killed Gemma's own command, 12-04; L-722: EOS `pkill -f` / `kill $(pgrep -f …)` stopped by George, 12-07).
scripts/heavy_leg.py refuses a leg that is a pattern kill — `pkill` / `killall`, or pgrep|pidof + kill in one leg —
with the executor hook's own judge (executor/hooks/long_wait.py PATTERN-KILL-DENY-1, loaded by path; no second
parser): exit 9, nothing run, before any lock wait. long_wait unloadable ⇒ refused (fails closed).
LANE_PATTERN_KILL=off ⇒ not judged.

  K1 (RED)     pkill / killall / `bash -c "pgrep -f x | xargs kill"` / `kill $(pgrep …)` ⇒ the refusal line
  K2 (control) `echo 'pkill -f x'`, `kill 123`, `pgrep` alone, a python leg ⇒ ""
  K3 (RED)     a sleep before the kill does not hide it (long_wait's long-wait half is not this judge's)
  K4 (RED)     end to end: heavy_leg run ⇒ exit 9, nothing run, state refused, heavy.lock never taken or waited on
  K5 (control) end to end: `echo 'pkill -f x'` and a plain python leg run; LANE_PATTERN_KILL=off ⇒
               `sh -c "true || pkill -f zz-none"` runs
  K6 (RED)     long_wait unloadable ⇒ refused, said (pure function and a lone heavy_leg copy)
  K7 (RED)     EXIT_PATTERN_KILL = 9 in the docstring's exit list; cmd_run judges right after the wide-grep refusal
Every e2e leg asserts the refusal exists BEFORE it runs heavy_leg (RED never runs a pkill); every pattern names no
real process (zz-none-mc2-…). Tmp state, lock, queue-state and HOME only; nothing is signalled."""
import fcntl
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
HL = ROOT / "scripts" / "heavy_leg.py"
sys.path.insert(0, str(ROOT / "scripts"))
import heavy_leg  # noqa: E402

PAT = "zz-none-mc2-1503"
HEAD = "REFUSED — PATTERN KILL: 🛡 pattern kill: "
TAIL = ("(rule #27, NO-PATTERN-KILL-HOOK-1); stop a process by the pid / pgid you recorded (lane_proc.py reap); "
        "nothing run")


@pytest.fixture(autouse=True)
def _judge_on(monkeypatch):
    monkeypatch.delenv("LANE_PATTERN_KILL", raising=False)


KILLS = [
    ["pkill", "-f", PAT],
    ["killall", PAT],
    ["bash", "-c", "pgrep -f %s | xargs kill" % PAT],
    ["bash", "-c", "kill $(pgrep -f %s)" % PAT],
    ["sh", "-c", "for p in $(pidof %s); do kill $p; done" % PAT],
    ["/usr/bin/pkill", "-x", PAT],
]


@pytest.mark.parametrize("cmd", KILLS)
def test_K1_a_pattern_kill_is_refused(cmd):
    why = heavy_leg.pattern_kill_refusal(cmd)
    assert why.startswith(HEAD) and why.endswith(TAIL), (cmd, why)


@pytest.mark.parametrize("cmd", [
    ["echo", "pkill -f x"],
    ["kill", "123"],
    ["kill", "--", "-4242"],
    ["pgrep", "-f", PAT],
    [sys.executable, "-c", "print('pkill')"],
    ["bash", "-c", "git log --grep killall | head -3"],
])
def test_K2_no_pattern_kill_passes(cmd):
    assert heavy_leg.pattern_kill_refusal(cmd) == "", cmd


def test_K3_a_long_sleep_does_not_hide_a_kill():
    cmd = ["sh", "-c", "sleep 600; sh -c 'pkill -f %s'" % PAT]
    assert heavy_leg.pattern_kill_refusal(cmd).startswith(HEAD)
    assert heavy_leg.pattern_kill_refusal(["sh", "-c", "sleep 600"]) == ""        # not this judge's half


def _run(tmp_path, *cmd, env=None, script=HL):
    assert getattr(heavy_leg, "EXIT_PATTERN_KILL", None) == 9, "no refusal yet — the leg is not run (RED)"
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    q = tmp_path / "queue-state.json"
    q.write_text(json.dumps({"current_batch": None, "full_gate_running": None}))
    e = dict(os.environ, HOME=str(home))
    e.pop("HEAVY_LOCK", None)
    e.pop("LANE_PATTERN_KILL", None)
    e.update(env or {})
    args = ["run", "--state", str(tmp_path / "s.json"), "--lock", str(tmp_path / "heavy.lock"), "--lock-wait", "30",
            "--queue-state", str(q), "--queue-dir", str(tmp_path / "queue"), "--watch-every", "0.2",
            "--log", str(tmp_path / "leg.log"), "--", *cmd]
    t0 = time.monotonic()
    r = subprocess.run([sys.executable, str(script), *args], capture_output=True, text=True, env=e, timeout=60,
                       cwd=str(tmp_path))
    return r, time.monotonic() - t0


@pytest.mark.parametrize("cmd", [
    ["pkill", "-f", PAT],
    ["bash", "-c", "touch ran.txt; pgrep -f %s | xargs kill" % PAT],
    ["killall", PAT],
])
def test_K4_end_to_end_refused_nothing_run_before_the_lock(tmp_path, cmd):
    lock = tmp_path / "heavy.lock"
    fd = os.open(str(lock), os.O_RDWR | os.O_CREAT, 0o644)
    fcntl.flock(fd, fcntl.LOCK_EX)                     # heavy.lock busy: a leg that reached the lock would wait 30 s
    try:
        r, took = _run(tmp_path, *cmd)
    finally:
        os.close(fd)
    assert r.returncode == heavy_leg.EXIT_PATTERN_KILL == 9, r
    assert took < 20, "the refusal waited for heavy.lock"
    st = json.loads((tmp_path / "s.json").read_text())
    assert st["state"] == "refused" and st["pid"] is None, st
    assert HEAD in st["lines"][-1] and TAIL in st["lines"][-1], st
    assert not (tmp_path / "ran.txt").exists() and not (tmp_path / "leg.log").exists()
    assert not (tmp_path / "heavy.lock.waiters").exists(), "the refused leg queued for heavy.lock"


def test_K5_quoted_text_and_plain_legs_run_and_the_off_switch(tmp_path):
    r, _ = _run(tmp_path, "echo", "pkill -f x")
    assert r.returncode == 0 and "pkill -f x" in (tmp_path / "leg.log").read_text(), r
    r, _ = _run(tmp_path, sys.executable, "-c", "open('ran.txt', 'w').write('ok')")
    assert r.returncode == 0 and (tmp_path / "ran.txt").read_text() == "ok", r
    leg = ["sh", "-c", "true || pkill -f %s" % PAT]
    r, _ = _run(tmp_path, *leg)
    assert r.returncode == 9, r
    for val in ("off", "OFF"):
        r, _ = _run(tmp_path, *leg, env={"LANE_PATTERN_KILL": val})
        assert r.returncode == 0, r


def test_K6_long_wait_unloadable_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(heavy_leg, "LONG_WAIT", tmp_path / "no" / "long_wait.py", raising=False)
    why = heavy_leg.pattern_kill_refusal([sys.executable, "-c", "print(1)"])
    assert why.startswith("REFUSED — PATTERN KILL: ") and "could not be loaded" in why, why
    assert "fails closed" in why and "LANE_PATTERN_KILL=off" in why and why.endswith("nothing run"), why
    monkeypatch.undo()
    lone = tmp_path / "lone" / "scripts" / "heavy_leg.py"   # a copy with no executor/hooks beside it
    lone.parent.mkdir(parents=True)
    shutil.copy(HL, lone)
    r, _ = _run(tmp_path, sys.executable, "-c", "open('ran.txt', 'w').write('ok')", script=lone)
    assert r.returncode == 9 and "could not be loaded" in r.stdout, r
    assert not (tmp_path / "ran.txt").exists()


def test_K7_exit_code_and_order_in_cmd_run():
    assert heavy_leg.EXIT_PATTERN_KILL == 9
    doc = heavy_leg.__doc__
    assert "9 refused (NO-PATTERN-KILL-HOOK-1" in doc, doc[-800:]
    src = HL.read_text()
    run = src[src.index("def cmd_run("):src.index("def _alive(")]
    i_grep = run.index("why = wide_grep_refusal(")
    i_kill = run.index("pattern_kill_refusal(")
    i_lock = run.index("take_lock_ranked(")
    assert i_grep < i_kill < i_lock
    assert "executor/hooks/long_wait.py" in src or '"long_wait.py"' in src
