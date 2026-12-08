"""[GATE-PHASE-MACHINE-CLEAR-1] S7-CORE-76 17:32 — route 1271's BUILD gate timed out three runs in a row (1201 s on a
1200 s budget; a normal build is ~871 s) while lane legs ran beside it: heavy_leg admitted them as "single heavy job
under heavy.lock", but the route gate never holds heavy.lock. (a) A lane leg (no --gate-call) never starts while the
daemon is in a gate phase (a route's pre-merge gate or a full gate): `heavy_leg.gate_phase` wait (default — poll until
the phase ends, up to gate_phase_wait_s) or refuse (exit 7). (b) clinical-mp's build budget 1200 → 1800 s (every check
still runs) and the build leg warns at 80% of its budget, while running and after (L-718).
Tmp queue-state, orch log, config and lock for heavy_leg; a faked build leg for orchestrator — never the daemon's state.

  G-1 (RED)     a lane leg during a route's pre-merge gate waits; when the gate ends it starts; both lines said
  G-2 (RED)     heavy_leg.gate_phase: refuse → exit 7 at once, nothing run
  G-3 (RED)     still in the gate after gate_phase_wait_s → exit 7, nothing run
  G-4 (RED)     a full gate running (full_gate_running) holds a lane leg too
  G-5 (control) a gate's own run (--gate-call route-gate) is not held
  G-6 (control) a route in its executor phase does not hold (its gate may start later — noted, as before)
  B-1 (RED)     a build leg past 80% of its budget warns while it runs and after it
  B-2 (control) a build under 80% says nothing
  B-3 (RED)     shipped config: clinical-mp build_timeout_s 1800; heavy_leg.gate_phase wait, gate_phase_wait_s 7200
"""
import json
import logging
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
HL = ROOT / "scripts" / "heavy_leg.py"
sys.path.insert(0, str(ROOT))
import orchestrator  # noqa: E402

GATING = "Firing Toni\n🧾 Pre-merge gate on orch-mp-1271: 3 file(s)\n🔧 Running build gate [clinical-mp]: npx tsc\n"


def lab(tmp: Path, log_text=GATING, full=None, policy=None, wait_s=None):
    (tmp / "orch.log").write_text(log_text)
    q = {"daemon_status": "running", "current_batch": {"file": "0000001271-x.md", "log_file": str(tmp / "orch.log")}}
    if full:
        q = {"daemon_status": "running", "current_batch": None, "full_gate_running": {"repo": "clinical-mp"}}
    (tmp / "queue-state.json").write_text(json.dumps(q))
    hl = {"gate_workers": 2}
    if policy:
        hl["gate_phase"] = policy
    if wait_s:
        hl["gate_phase_wait_s"] = wait_s
    (tmp / "repos.yaml").write_text(yaml.safe_dump({"repos": {}, "heavy_leg": hl}))
    marker = tmp / "ran.txt"
    return marker


def leg(tmp: Path, *extra, wait=False):
    marker = tmp / "ran.txt"
    args = [sys.executable, str(HL), "run", "--state", str(tmp / "leg.state"), "--lock", str(tmp / "heavy.lock"),
            "--queue-state", str(tmp / "queue-state.json"), "--config", str(tmp / "repos.yaml"),
            "--queue-dir", str(tmp / "queue"), "--gate-poll", "0.2", *extra,
            "--", sys.executable, "-c", f"open({str(marker)!r}, 'w').write('ran')"]
    if wait:
        return subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    return subprocess.run(args, capture_output=True, text=True, timeout=60)


def lines(tmp):
    return "\n".join(json.loads((tmp / "leg.state").read_text()).get("lines", []))


def test_g1_waits_out_the_gate_then_starts(tmp_path):
    marker = lab(tmp_path)
    p = leg(tmp_path, wait=True)
    time.sleep(1.5)
    assert not marker.exists(), "the leg started beside a route's gate"
    assert "waiting — GATE PHASE" in lines(tmp_path) and "0000001271-x.md in its pre-merge gate" in lines(tmp_path)
    (tmp_path / "orch.log").write_text(GATING + "🏁 FINAL STATUS: passed\n")
    out, _ = p.communicate(timeout=30)
    assert p.returncode == 0 and marker.read_text() == "ran", out
    assert "gate phase over after" in lines(tmp_path)


def test_g2_policy_refuse_exits_7(tmp_path):
    marker = lab(tmp_path, policy="refuse")
    r = leg(tmp_path)
    assert r.returncode == 7 and not marker.exists(), r.stdout
    assert "REFUSED — GATE PHASE" in r.stdout and "GATE-PHASE-MACHINE-CLEAR-1" in r.stdout


def test_g3_wait_runs_out(tmp_path):
    marker = lab(tmp_path, wait_s=1)
    r = leg(tmp_path)
    assert r.returncode == 7 and not marker.exists(), r.stdout
    assert "still in a gate after 1s" in r.stdout


def test_g4_a_full_gate_holds_too(tmp_path):
    marker = lab(tmp_path, full=True, policy="refuse")
    r = leg(tmp_path)
    assert r.returncode == 7 and not marker.exists() and "full gate running" in r.stdout


def test_g5_a_gates_own_run_is_not_held(tmp_path):
    marker = lab(tmp_path, policy="refuse")
    r = leg(tmp_path, "--gate-call", "route-gate")
    assert r.returncode == 0 and marker.exists(), r.stdout


def test_g6_executor_phase_does_not_hold(tmp_path):
    marker = lab(tmp_path, log_text="Firing Toni\n", policy="refuse")
    r = leg(tmp_path)
    assert r.returncode == 0 and marker.exists(), r.stdout
    assert "route live or gating (executor" in r.stdout


def _build(monkeypatch, caplog, budget, takes):
    def _leg(kind, archive, cmd, **kw):
        time.sleep(takes)
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr=""), None
    monkeypatch.setattr(orchestrator, "ACTIVE_REPO_CONFIG", {"build_timeout_s": budget})
    monkeypatch.setattr(orchestrator, "_run_leg", _leg)
    with caplog.at_level(logging.WARNING, logger="orch"):
        out = orchestrator.run_build_gate(Path("."))
    return out, [r.getMessage() for r in caplog.records]


def test_b1_past_80_percent_warns_while_running_and_after(monkeypatch, caplog):
    out, msgs = _build(monkeypatch, caplog, 1, 0.95)
    assert out.passed
    assert any("BUILD GATE at 80% of its 1s budget" in m and "still running" in m for m in msgs), msgs
    assert any("BUILD GATE took" in m and "of its 1s budget (over 80%; L-718)" in m for m in msgs), msgs


def test_b2_under_80_percent_is_quiet(monkeypatch, caplog):
    out, msgs = _build(monkeypatch, caplog, 5, 0.1)
    assert out.passed and not any("BUILD GATE" in m for m in msgs), msgs
    assert not [t for t in threading.enumerate() if isinstance(t, threading.Timer) and t.is_alive()]


def test_b3_shipped_config():
    cfg = yaml.safe_load((ROOT / "config" / "repos.yaml").read_text())
    assert cfg["repos"]["clinical-mp"]["build_timeout_s"] == 1800
    assert cfg["heavy_leg"]["gate_phase"] == "wait" and cfg["heavy_leg"]["gate_phase_wait_s"] == 7200
