"""[MINIG-GATE-PAUSE-1] the rest of backlog 1489 LOCAL-MODEL-GATE-HOLD-1 ("pause a running MiniG when a gate opens";
rule #14; L-688: MiniG listen_ingest + ollama at ~376 % CPU beside routes 1215 / 1205 — 3.7 h of gate time). 1501's
drop-in holds a run about to start; systemd/minig-gate-pause.sh pauses one already running while a gate is open, through
the one gate reader (scripts/gate_hold.py check). SHIPPED, NOT INSTALLED (George's go).

  P1  gate open + a named unit running ⇒ SIGSTOP through `systemctl --user kill`, recorded, "paused" said
  P2  gate open + the unit not running ⇒ nothing signalled, nothing recorded
  P3  gate still open on the next tick ⇒ no second SIGSTOP
  P4  gate over (idle / executor) ⇒ SIGCONT to what it paused, record gone, "resumed — gate over"; units it did not
      pause are never signalled
  P5  queue state unreadable ⇒ gate_hold fails open ⇒ resumed
  P6  paused longer than MINIG_PAUSE_MAX_S ⇒ lifted (SIGCONT, said), not paused again while the gate stays open;
      the marker clears when the gate closes
  P7  GATE_HOLD=off ⇒ resumed, nothing paused
  P8  no unit named ⇒ exit 2
  P9  the shipped files: the service names the script and minime-listen-ingest only; the timer ticks every 60 s and
      says SHIPPED, NOT INSTALLED with install and undo lines; the script never signals ollama and never kills by
      pattern (pkill / killall / pgrep)
A fake `systemctl` (SYSTEMCTL) logs every call; a tmp queue-state stands in for the daemon's; nothing real is signalled.
"""
import json
import os
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SH = ROOT / "systemd" / "minig-gate-pause.sh"
SERVICE = ROOT / "systemd" / "minig-gate-pause.service"
TIMER = ROOT / "systemd" / "minig-gate-pause.timer"
UNIT = "minime-listen-ingest.service"
GATING = "Firing Toni\n🧾 Pre-merge gate on orch-x: 3 file(s)\n🔧 Running build gate [orchestrator]\n"
FAKE = """#!/bin/bash
echo "$*" >> "$FAKE_LOG"
if [ "$2" = "is-active" ]; then
  if grep -qx "$3" "$FAKE_RUNNING" 2>/dev/null; then echo activating; exit 0; fi
  echo inactive; exit 3
fi
exit 0
"""


def phase(tmp: Path, which: str) -> Path:
    q = tmp / "queue-state.json"
    log = tmp / "orch.log"
    if which == "idle":
        q.write_text(json.dumps({"daemon_status": "running", "current_batch": None, "full_gate_running": None}))
    elif which == "executor":
        log.write_text("Firing Toni\n")
        q.write_text(json.dumps({"current_batch": {"file": "00000x.md", "log_file": str(log)}}))
    elif which == "gate":
        log.write_text(GATING)
        q.write_text(json.dumps({"current_batch": {"file": "00000x.md", "log_file": str(log)}}))
    elif which == "unreadable":
        q.write_text("{not json")
    return q


def tick(tmp: Path, *units, running=(), env=None):
    fake = tmp / "systemctl"
    if not fake.exists():
        fake.write_text(FAKE)
        fake.chmod(0o755)
    (tmp / "running.txt").write_text("".join("%s\n" % u for u in running))
    e = dict(os.environ)
    e.pop("GATE_HOLD", None)
    e.update({"ORCH_ROOT": str(ROOT), "SYSTEMCTL": str(fake), "FAKE_LOG": str(tmp / "calls.log"),
              "FAKE_RUNNING": str(tmp / "running.txt"), "MINIG_PAUSE_STATE": str(tmp / "paused"),
              "QUEUE_STATE": str(tmp / "queue-state.json")})
    e.update(env or {})
    return subprocess.run(["bash", str(SH), *units], capture_output=True, text=True, env=e, timeout=60)


def calls(tmp: Path) -> list:
    p = tmp / "calls.log"
    return p.read_text().splitlines() if p.exists() else []


def test_P1_gate_open_pauses_a_running_unit(tmp_path):
    phase(tmp_path, "gate")
    r = tick(tmp_path, UNIT, running=[UNIT])
    assert r.returncode == 0, r
    assert "--user kill --signal=SIGSTOP %s" % UNIT in calls(tmp_path)
    assert (tmp_path / "paused" / UNIT).read_text().strip().isdigit()
    assert "%s paused — a route or full gate is open" % UNIT in r.stdout


def test_P2_gate_open_unit_not_running(tmp_path):
    phase(tmp_path, "gate")
    r = tick(tmp_path, UNIT)
    assert r.returncode == 0 and r.stdout == ""
    assert not any("kill" in c for c in calls(tmp_path)) and not (tmp_path / "paused" / UNIT).exists()


def test_P3_no_second_stop(tmp_path):
    phase(tmp_path, "gate")
    tick(tmp_path, UNIT, running=[UNIT])
    tick(tmp_path, UNIT, running=[UNIT])
    assert sum("SIGSTOP" in c for c in calls(tmp_path)) == 1


def test_P4_gate_over_resumes_only_what_it_paused(tmp_path):
    phase(tmp_path, "gate")
    tick(tmp_path, UNIT, running=[UNIT])
    for which in ("executor", "idle"):
        phase(tmp_path, which)
        r = tick(tmp_path, UNIT, "other.service", running=[UNIT, "other.service"])
        assert r.returncode == 0
    assert calls(tmp_path).count("--user kill --signal=SIGCONT %s" % UNIT) == 1
    assert not any("other.service" in c and "kill" in c for c in calls(tmp_path))
    assert not (tmp_path / "paused" / UNIT).exists()


def test_P5_unreadable_state_fails_open(tmp_path):
    phase(tmp_path, "gate")
    tick(tmp_path, UNIT, running=[UNIT])
    phase(tmp_path, "unreadable")
    r = tick(tmp_path, UNIT, running=[UNIT])
    assert "%s resumed — gate over" % UNIT in r.stdout, r.stdout
    assert "--user kill --signal=SIGCONT %s" % UNIT in calls(tmp_path)


def test_P6_max_pause_is_lifted_and_not_repeated(tmp_path):
    phase(tmp_path, "gate")
    tick(tmp_path, UNIT, running=[UNIT])
    (tmp_path / "paused" / UNIT).write_text(str(int(time.time()) - 4000))
    r = tick(tmp_path, UNIT, running=[UNIT])
    assert "lifted with the gate still open" in r.stdout and "MINIG_PAUSE_MAX_S" in r.stdout, r.stdout
    tick(tmp_path, UNIT, running=[UNIT])
    assert sum("SIGSTOP" in c for c in calls(tmp_path)) == 1
    phase(tmp_path, "idle")
    tick(tmp_path, UNIT)
    assert not (tmp_path / "paused" / (UNIT + ".lifted")).exists()
    phase(tmp_path, "gate")
    tick(tmp_path, UNIT, running=[UNIT], env={"MINIG_PAUSE_MAX_S": "60"})
    assert sum("SIGSTOP" in c for c in calls(tmp_path)) == 2


def test_P7_off_resumes_and_never_pauses(tmp_path):
    phase(tmp_path, "gate")
    tick(tmp_path, UNIT, running=[UNIT])
    r = tick(tmp_path, UNIT, running=[UNIT], env={"GATE_HOLD": "off"})
    assert "resumed" in r.stdout
    tick(tmp_path, UNIT, running=[UNIT], env={"GATE_HOLD": "OFF"})
    assert sum("SIGSTOP" in c for c in calls(tmp_path)) == 1


def test_P8_usage(tmp_path):
    phase(tmp_path, "gate")
    assert tick(tmp_path).returncode == 2


def test_P9_shipped_files():
    svc = SERVICE.read_text()
    assert "minig-gate-pause.sh minime-listen-ingest.service\n" in svc and "minig-exchange-answer" not in svc
    tmr = TIMER.read_text()
    assert "OnUnitActiveSec=60s" in tmr and "SHIPPED, NOT INSTALLED" in tmr and "enable --now" in tmr
    assert "Undo:" in tmr and "GATE_HOLD=off" in tmr
    src = SH.read_text()
    assert "SHIPPED, NOT INSTALLED" in src
    body = "\n".join(l for l in src.splitlines() if not l.lstrip().startswith("#"))
    for word in ("pkill", "killall", "pgrep", "ollama"):
        assert word not in body, word
    assert body.count("--signal=SIGSTOP") == 1 and body.count("--signal=SIGCONT") == 1
