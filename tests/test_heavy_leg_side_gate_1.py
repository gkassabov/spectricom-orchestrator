# filename: tests/test_heavy_leg_side_gate_1.py
"""HEAVY-LEG-SIDE-GATE-1 — heavy_leg reads the daemon's side lane (queue-state `side_batch`, PARALLEL-ORCH-ROUTE-1) as a
live route: a lane leg waits while an orchestrator route beside the main one is in its pre-merge gate. 2026-12-13: a
2000-test lane leg ran beside 00000mc3's gate (only `current_batch` was read); mc3's unit leg hit 900 s, BLOCKED
(environment), the queue stopped 15:47. Scratch queue-state and logs under tmp_path.
  SG-1  side lane in its gate, main idle → ("gate", "side lane: <file> in its pre-merge gate")
  SG-2  side lane in its executor phase / past its verdict → "executor", "side lane: …"
  SG-3  main executor + side gate → the gate wins; main gate + side executor → the main gate, words as before
  SG-4  HEAVY_LEG_SIDE_LANE=off → the side lane is not read (idle when only it is live)
  SG-5  main batch alone → the same (phase, detail) as before the change; gate_phase_hold refuses beside a side gate
"""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import heavy_leg as hl  # noqa: E402


def log(tmp_path, name, text):
    p = tmp_path / name
    p.write_text(text)
    return str(p)


def state(tmp_path, current=None, side=None):
    p = tmp_path / "queue-state.json"
    p.write_text(json.dumps({"current_batch": current, "side_batch": side, "full_gate_running": None}))
    return p


GATING = "x\n%s orch-orch-s: 3 file(s) changed\n🔧 Running build gate\n" % hl.GATE_START
DONE = GATING + "🏁 FINAL STATUS: passed | gate: PASS\n"
EXEC = "Firing Toni: s.md\n"


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.delenv(hl.SIDE_LANE_ENV, raising=False)


def test_sg1_side_lane_in_its_gate(tmp_path):
    st = state(tmp_path, side={"file": "00000s-x.md", "log_file": log(tmp_path, "s.log", GATING)})
    assert hl.daemon_phase(st) == ("gate", "side lane: 00000s-x.md in its pre-merge gate")


@pytest.mark.parametrize("text, words", [(EXEC, "live, executor phase"), (DONE, "past its gate verdict")])
def test_sg2_side_lane_executor_or_past(tmp_path, text, words):
    st = state(tmp_path, side={"file": "00000s-x.md", "log_file": log(tmp_path, "s.log", text)})
    phase, detail = hl.daemon_phase(st)
    assert phase == "executor" and detail.startswith("side lane: 00000s-x.md") and words in detail


def test_sg3_a_gate_in_either_wins(tmp_path):
    main_exec = {"file": "000000m-x.md", "log_file": log(tmp_path, "m.log", EXEC)}
    side_gate = {"file": "00000s-x.md", "log_file": log(tmp_path, "s.log", GATING)}
    assert hl.daemon_phase(state(tmp_path, main_exec, side_gate))[0] == "gate"
    main_gate = {"file": "000000m-x.md", "log_file": log(tmp_path, "m2.log", GATING)}
    side_exec = {"file": "00000s-x.md", "log_file": log(tmp_path, "s2.log", EXEC)}
    assert hl.daemon_phase(state(tmp_path, main_gate, side_exec)) == ("gate", "000000m-x.md in its pre-merge gate")


def test_sg4_off_switch(tmp_path, monkeypatch):
    monkeypatch.setenv(hl.SIDE_LANE_ENV, "off")
    st = state(tmp_path, side={"file": "00000s-x.md", "log_file": log(tmp_path, "s.log", GATING)})
    assert hl.daemon_phase(st) == ("idle", "no route live")


def test_sg5_main_alone_unchanged_and_hold_refuses(tmp_path, monkeypatch):
    main = {"file": "000000m-x.md", "log_file": log(tmp_path, "m.log", EXEC)}
    assert hl.daemon_phase(state(tmp_path, main)) == (
        "executor", "000000m-x.md live, executor phase (its gate may start during the leg)")
    assert hl.daemon_phase(state(tmp_path)) == ("idle", "no route live")
    st = state(tmp_path, side={"file": "00000s-x.md", "log_file": log(tmp_path, "s.log", GATING)})
    monkeypatch.setattr(hl, "gate_phase_policy", lambda cfg: ("refuse", 0, "test policy"))
    a = SimpleNamespace(gate_call=None, queue_state=str(st), config=None)
    out = {}
    assert hl.gate_phase_hold(a, tmp_path / "leg.state", out) == hl.EXIT_GATE_PHASE
    assert out["state"] == "refused"
