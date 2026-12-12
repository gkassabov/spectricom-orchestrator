"""[LOCAL-MODEL-GATE-HOLD-1] Kanban 1501 MINIG-GATE-HOLD-1 (backlog 1489; rule #14; L-688: MiniG listen_ingest + ollama
gemma3 at ~376 % CPU beside routes 1215 / 1205 — 3.7 h of gate time). scripts/gate_hold.py asks heavy_leg.daemon_phase
(the ONE gate reader) before a local-model run starts: a gate open ⇒ wait, then start or skip (exit 1, systemd
ExecCondition = this run skipped); idle / executor ⇒ start at once; unreadable state ⇒ not held (fails OPEN, said);
GATE_HOLD=off ⇒ not held. systemd/minig-gate-hold.conf is the drop-in, SHIPPED NOT INSTALLED.

  H1 (RED)  idle / executor phase ⇒ wait exits 0 at once, no hold line
  H2 (RED)  a gate that ends while waiting ⇒ the waits line, then `gate over after Ns — <unit> starts`, exit 0
  H3 (RED)  still in a gate after --max-s ⇒ `skipped — still in a gate after Ns`, exit 1 (a nightly full gate too)
  H4 (RED)  the max comes from heavy_leg.local_model_hold_wait_s (a positive whole number), else 1500 s
  H5 (RED)  unreadable queue state ⇒ exit 0, `queue state unreadable (…) — not held`
  H6 (RED)  check: gate ⇒ exit 1 with the waits words; idle / unknown ⇒ exit 0
  H7 (RED)  GATE_HOLD=off (any case) ⇒ one off line, exit 0, even in a gate; usage errors exit 2
  H8 (RED)  the drop-in: [Service] + the ExecCondition line, no TimeoutStartSec line, header names row / rule / undo
  H9 (RED)  one reader: no `def daemon_phase` in gate_hold.py; it never starts, stops or signals anything; no
            repos.yaml key
Tmp queue-state, route log and config only — never the daemon's state; nothing is started or signalled."""
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
GH = ROOT / "scripts" / "gate_hold.py"
DROPIN = ROOT / "systemd" / "minig-gate-hold.conf"
UNIT = "minime-listen-ingest.service"
GATING = "Firing Toni\n🧾 Pre-merge gate on orch-mc2-1501: 3 file(s)\n🔧 Running build gate [orchestrator]\n"


def state(tmp: Path, phase: str) -> Path:
    q = tmp / "queue-state.json"
    log = tmp / "orch.log"
    if phase == "idle":
        q.write_text(json.dumps({"daemon_status": "running", "current_batch": None, "full_gate_running": None}))
    elif phase == "executor":
        log.write_text("Firing Toni\n")
        q.write_text(json.dumps({"current_batch": {"file": "0000001501-x.md", "log_file": str(log)}}))
    elif phase == "gate":
        log.write_text(GATING)
        q.write_text(json.dumps({"current_batch": {"file": "0000001501-x.md", "log_file": str(log)}}))
    elif phase == "nightly":
        q.write_text(json.dumps({"current_batch": None, "full_gate_running": {"repo": "clinical-mp"}}))
    return q


def gh(tmp: Path, *args, env=None, timeout=60):
    e = dict(os.environ)
    e.pop("GATE_HOLD", None)
    e.update(env or {})
    cfg = tmp / "repos.yaml"
    if not cfg.exists():
        cfg.write_text(yaml.safe_dump({"repos": {}}))
    return subprocess.run([sys.executable, str(GH), *args], capture_output=True, text=True, env=e, timeout=timeout)


def wait_args(tmp: Path, *extra):
    return ["wait", "--unit", UNIT, "--queue-state", str(tmp / "queue-state.json"), "--config",
            str(tmp / "repos.yaml"), "--poll", "0.2", *extra]


@pytest.mark.parametrize("phase", ["idle", "executor"])
def test_H1_no_gate_starts_at_once(tmp_path, phase):
    state(tmp_path, phase)
    t0 = time.monotonic()
    r = gh(tmp_path, *wait_args(tmp_path, "--max-s", "30"))
    assert r.returncode == 0, r
    assert "waits" not in r.stdout and time.monotonic() - t0 < 10, r


def test_H2_gate_ends_while_waiting_then_the_unit_starts(tmp_path):
    state(tmp_path, "gate")
    def end_gate():
        time.sleep(1.0)
        state(tmp_path, "idle")
    t = threading.Thread(target=end_gate)
    t.start()
    r = gh(tmp_path, *wait_args(tmp_path, "--max-s", "30"))
    t.join()
    assert r.returncode == 0, r
    assert ("gate_hold: %s waits — gate open: 0000001501-x.md in its pre-merge gate (LOCAL-MODEL-GATE-HOLD-1, "
            "rule #14)" % UNIT) in r.stdout, r
    assert "gate_hold: gate over after " in r.stdout and "s — %s starts" % UNIT in r.stdout, r


@pytest.mark.parametrize("phase", ["gate", "nightly"])
def test_H3_still_in_a_gate_after_the_max_skips_with_exit_1(tmp_path, phase):
    state(tmp_path, phase)
    r = gh(tmp_path, *wait_args(tmp_path, "--max-s", "1"))
    assert r.returncode == 1, r
    assert "gate_hold: %s skipped — still in a gate after 1s: " % UNIT in r.stdout, r
    assert "waits — gate open:" in r.stdout, r


def test_H4_max_from_config_else_1500(tmp_path):
    sys.path.insert(0, str(ROOT / "scripts"))
    import gate_hold  # noqa: E402
    cfg = tmp_path / "c.yaml"
    for v in (None, 0, -3, True, 2.5, "600"):
        cfg.write_text(yaml.safe_dump({"heavy_leg": {} if v is None else {"local_model_hold_wait_s": v}}))
        assert gate_hold.max_wait_s(cfg) == 1500 == gate_hold.DEFAULT_MAX_S, v
    cfg.write_text(yaml.safe_dump({"heavy_leg": {"local_model_hold_wait_s": 900}}))
    assert gate_hold.max_wait_s(cfg) == 900
    assert gate_hold.max_wait_s(tmp_path / "missing.yaml") == 1500
    state(tmp_path, "gate")
    (tmp_path / "repos.yaml").write_text(yaml.safe_dump({"heavy_leg": {"local_model_hold_wait_s": 1}}))
    r = gh(tmp_path, *wait_args(tmp_path))
    assert r.returncode == 1 and "still in a gate after 1s" in r.stdout, r


def test_H5_unreadable_state_is_not_held(tmp_path):
    r = gh(tmp_path, "wait", "--unit", UNIT, "--queue-state", str(tmp_path / "nope.json"), "--config",
           str(tmp_path / "repos.yaml"))
    assert r.returncode == 0, r
    assert "gate_hold: queue state unreadable (" in r.stdout and ") — not held" in r.stdout, r
    (tmp_path / "bad.json").write_text("{not json")
    r = gh(tmp_path, "check", "--queue-state", str(tmp_path / "bad.json"))
    assert r.returncode == 0 and "queue state unreadable (" in r.stdout and "— not held" in r.stdout, r


def test_H6_check_is_one_look(tmp_path):
    q = state(tmp_path, "gate")
    r = gh(tmp_path, "check", "--unit", UNIT, "--queue-state", str(q))
    assert r.returncode == 1 and "gate_hold: %s waits — gate open: " % UNIT in r.stdout, r
    state(tmp_path, "idle")
    r = gh(tmp_path, "check", "--queue-state", str(q))
    assert r.returncode == 0 and "waits" not in r.stdout, r


@pytest.mark.parametrize("val", ["off", "OFF", " Off "])
def test_H7_off_switch_and_usage(tmp_path, val):
    state(tmp_path, "gate")
    r = gh(tmp_path, *wait_args(tmp_path, "--max-s", "30"), env={"GATE_HOLD": val})
    assert r.returncode == 0, r
    assert r.stdout.strip() == "gate_hold: off (GATE_HOLD=off) — not held", r
    assert gh(tmp_path).returncode == 2
    assert gh(tmp_path, "wait").returncode == 2                     # --unit is required
    assert gh(tmp_path, "nope").returncode == 2


def test_H8_the_drop_in_is_shipped_not_installed(tmp_path):
    text = DROPIN.read_text()
    lines = [ln.strip() for ln in text.splitlines()]
    assert "[Service]" in lines
    assert ("ExecCondition=/usr/bin/python3 %h/spectricom-orchestrator/scripts/gate_hold.py wait --unit %n"
            in lines), text
    assert not any(ln.startswith("TimeoutStartSec") for ln in lines), "it would override listen-ingest's 6 h"
    head = "\n".join(ln for ln in lines if ln.startswith("#"))
    for word in ("1501", "rule #14", "L-688", "minime-listen-ingest.service.d", "minig-exchange-answer.service.d",
                 "daemon-reload", "Undo"):
        assert word in head, word
    assert lines.index("[Service]") > max(i for i, ln in enumerate(lines) if ln.startswith("#"))


def test_H9_one_reader_never_signals_no_config_key():
    src = GH.read_text()
    assert "def daemon_phase" not in src and "heavy_leg.daemon_phase" in src
    for word in ("systemctl", "kill", "signal", "Popen", "subprocess"):
        assert word not in src, word
    assert "local_model_hold_wait_s" not in (ROOT / "config" / "repos.yaml").read_text()
