# filename: tests/test_nightly_window_live_1.py
"""[NIGHTLY-WINDOW-LIVE-1] S7-CORE-92 Lane OE5 (dream DR-2026-12-21-5; D-S7CORE91-07 E-3): the nightly window reopens once
the gate's state file shows today's nightly finished; every doubt keeps the clock. tmp_path files only.
  NW-1  today's nightly finished ⇒ done, and a parked leg inside 02:30–03:15 is no longer held
  NW-2  running, no file, unreadable, yesterday's, another trigger, no end time, an end after now ⇒ not done, held
  NW-3  NIGHTLY_WINDOW_LIVE=off ⇒ not done, held (the clock alone)
  NW-4  a running full gate holds outside the window too, as before
  NW-5  the CLI: exit 0 done, 1 not done
  NW-6  both lane templates keep their clock test and ask `nightly-done` after it
"""
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import heavy_leg  # noqa: E402

AT = datetime.fromisoformat("2026-12-21T03:05:00-05:00")
GOOD = {"trigger": "nightly", "started_at": "2026-12-21T02:30:03-05:00", "finished_at": "2026-12-21T03:01:00-05:00",
        "outcome": "NEW FAILURES"}


@pytest.fixture(autouse=True)
def _on(monkeypatch):
    monkeypatch.delenv("NIGHTLY_WINDOW_LIVE", raising=False)


def world(tmp, gate=GOOD, running=None):
    q = tmp / "queue-state.json"
    q.write_text(json.dumps({"full_gate_running": running}))
    (tmp / "state").mkdir()
    if gate is not None:
        (tmp / "state" / "full-gate-clinical-mp.json").write_text(gate if isinstance(gate, str) else json.dumps(gate))
    return q


def test_nw1_finished_reopens(tmp_path):
    q = world(tmp_path)
    done, why = heavy_leg.nightly_done(q, AT)
    assert done and "finished 03:01 ET" in why
    assert heavy_leg.in_nightly_window(AT) and heavy_leg.nightly_hold(q, AT) == ""


@pytest.mark.parametrize("gate, running", [
    (GOOD, "2026-12-21 02:30 nightly"), (None, None), ("{not json", None), ("[]", None),
    ({**GOOD, "started_at": "2026-12-20T02:30:00-05:00", "finished_at": "2026-12-20T03:40:00-05:00"}, None),
    ({**GOOD, "trigger": "on-demand"}, None), ({**GOOD, "finished_at": None}, None),
    ({**GOOD, "finished_at": "2026-12-21T03:44:58-05:00"}, None), ({**GOOD, "started_at": "soon"}, None)])
def test_nw2_every_doubt_keeps_the_clock(tmp_path, gate, running):
    q = world(tmp_path, gate, running)
    assert heavy_leg.nightly_done(q, AT)[0] is False
    assert heavy_leg.nightly_hold(q, AT) != ""


def test_nw3_off(tmp_path, monkeypatch):
    monkeypatch.setenv("NIGHTLY_WINDOW_LIVE", "off")
    q = world(tmp_path)
    assert heavy_leg.nightly_done(q, AT) == (False, "NIGHTLY_WINDOW_LIVE=off")
    assert "window" in heavy_leg.nightly_hold(q, AT)


def test_nw4_running_gate_holds_outside_the_window(tmp_path):
    q = world(tmp_path, running="x")
    assert "is running" in heavy_leg.nightly_hold(q, datetime.fromisoformat("2026-12-21T10:00:00-05:00"))


@pytest.mark.parametrize("gate, rc", [(GOOD, 0), (None, 1)])
def test_nw5_cli(tmp_path, gate, rc):
    q = world(tmp_path, gate)
    p = subprocess.run([sys.executable, str(ROOT / "scripts" / "heavy_leg.py"), "nightly-done", "--queue-state", str(q),
                        "--at", AT.isoformat()], capture_output=True, text=True)
    assert p.returncode == rc and p.stdout.startswith("nightly done" if rc == 0 else "nightly not done"), p.stdout + p.stderr


@pytest.mark.parametrize("name, start", [("legrun.sh.tmpl", "0225"), ("finish.sh.tmpl", "0220")])
def test_nw6_templates(name, start):
    text = (ROOT / "scripts" / "lane_templates" / name).read_text()
    hit = [l for l in text.splitlines() if '-ge %s ]' % start in l]
    assert len(hit) == 1 and '-lt 0430 ] && ! ' in hit[0] and "nightly-done" in hit[0]
