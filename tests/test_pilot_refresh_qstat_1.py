"""[PILOT-REFRESH-QSTAT-1] qstat.sh says, in words, which build the SYNTHETIC pilot (:3006) runs, how far behind
clinical-mp main it is, its last refresh (when, how triggered, the outcome) and that refresh's T1 journey result.
HOME is a tmp dir (qstat reads ~/spectricom-orchestrator, ~/spectricom-clinical-mp, ~/.config/systemd/user) — never
the live units, state or repo.

  Q-1 no pilot unit and no refresh state → no PILOT line at all
  Q-2 a PASS refresh → the build, "last refresh … scheduled: ✅ PASS", the T1 summary and its report path
  Q-3 a refresh rolled back after a T1 FAIL → "↩️ ROLLED BACK" and the T1 FAIL summary
  Q-4 a refresh running now → "refreshing now … no route fires until it ends"
  Q-5 the scheduled refresh switched off → "scheduled refresh OFF … on demand only"
  Q-6 a tester FREEZE marker → said
  Q-7 the pilot two commits behind clinical-mp main → "2 commit(s) behind main <sha8>"
  Q-8 a failed rollback → the ⛔ needs-a-human line
"""
import json
import os
import subprocess
from datetime import datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SHA = "b" * 40


@pytest.fixture
def home(tmp_path):
    orch = tmp_path / "spectricom-orchestrator"
    (orch / "state").mkdir(parents=True)
    (orch / "queue").mkdir()
    (orch / "config").mkdir()
    (orch / "queue-state.json").write_text(json.dumps({"daemon_status": "running", "pid": os.getpid()}))
    return tmp_path


def unit(home, sha=SHA):
    u = home / ".config" / "systemd" / "user"
    u.mkdir(parents=True, exist_ok=True)
    (u / "spectricom-pilot-app.service").write_text(f"[Service]\nWorkingDirectory={home}/scp-review/pilot-{sha}\n")


def refresh_state(home, **last):
    st = {"last": {"at": (datetime.now() - timedelta(hours=3)).isoformat(timespec="seconds"), **last},
          "last_scheduled_day": datetime.now().date().isoformat()}
    (home / "spectricom-orchestrator" / "state" / "pilot-refresh.json").write_text(json.dumps(st))


def qstat(home) -> list:
    r = subprocess.run(["bash", str(ROOT / "qstat.sh")], capture_output=True, text=True, timeout=60,
                       env={**os.environ, "HOME": str(home)})
    out = (r.stdout + r.stderr).splitlines()
    i = next((k for k, ln in enumerate(out) if ln.startswith("🧪 PILOT")), None)
    if i is None:
        return []
    block = [out[i]]
    for ln in out[i + 1:]:
        if not ln.startswith("   "):
            break
        block.append(ln)
    return block


def test_q1_no_pilot_says_nothing(home):
    assert qstat(home) == []


def test_q2_pass_refresh(home):
    unit(home)
    refresh_state(home, trigger="scheduled", outcome="PASS", detail=f"switched aaaaaaaa → {SHA[:8]}",
                  t1={"outcome": "PASS", "summary": "T1 PASS 10/10 steps · pilot bbbbbbbb · 1008 px · 24 min",
                      "report": "/x/state/pilot-refresh/t1-20261209-034100.md"})
    b = "\n".join(qstat(home))
    assert "🧪 PILOT :3006 | runs build bbbbbbbb" in b
    assert "last refresh" in b and "(3 h ago), scheduled: ✅ PASS — switched aaaaaaaa → bbbbbbbb" in b
    assert "T1 journey: T1 PASS 10/10 steps · pilot bbbbbbbb · 1008 px · 24 min — report /x/state/pilot-refresh/" in b
    assert "next scheduled: after the 02:30 nightly on" in b


def test_q3_rolled_back_after_t1_fail(home):
    unit(home, "a" * 40)
    refresh_state(home, trigger="on-demand", outcome="ROLLED BACK", detail="T1 FAIL on bbbbbbbb; rollback PASS",
                  t1={"outcome": "FAIL", "summary": "T1 FAIL 2/10 steps · first FAIL booking: read-back"})
    b = "\n".join(qstat(home))
    assert "runs build aaaaaaaa" in b and "on-demand: ↩️ ROLLED BACK — T1 FAIL on bbbbbbbb" in b
    assert "T1 journey: T1 FAIL 2/10 steps · first FAIL booking" in b


def test_q4_running_now(home):
    unit(home)
    (home / "spectricom-orchestrator" / "state" / "pilot-refresh-running.json").write_text(json.dumps(
        {"pid": os.getpid(), "trigger": "on-demand", "phase": "build", "started_at": datetime.now().isoformat()}))
    b = "\n".join(qstat(home))
    assert "▶ refreshing now: on-demand, phase build" in b and "no route fires until it ends" in b
    assert "never refreshed by pilot-refresh" in b


def test_q5_scheduled_off(home):
    unit(home)
    (home / "spectricom-orchestrator" / "config" / "pilot-refresh.json").write_text(json.dumps({"scheduled": False}))
    assert any("scheduled refresh OFF" in ln and "on demand only" in ln for ln in qstat(home))


def test_q6_freeze_marker(home):
    unit(home)
    (home / "scp-review").mkdir()
    (home / "scp-review" / "FREEZE").write_text("")      # Dr K's :3002 review-stack freeze: not the pilot's
    assert not any("tester FREEZE" in ln for ln in qstat(home))
    (home / "scp-review" / "FREEZE-PILOT").write_text("")
    assert any("tester FREEZE" in ln and "FREEZE-PILOT" in ln for ln in qstat(home))


def test_q7_behind_main(home):
    repo = home / "spectricom-clinical-mp"
    repo.mkdir()
    g = lambda *a: subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True, check=True).stdout  # noqa
    g("init", "-q", "-b", "main")
    for i in range(3):
        (repo / "f").write_text(str(i))
        g("add", "f")
        g("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", str(i))
    first = g("rev-list", "--max-parents=0", "main").strip()
    unit(home, first)
    head = g("rev-parse", "--short=8", "main").strip()
    assert any(f"runs build {first[:8]} — 2 commit(s) behind main {head}" in ln for ln in qstat(home))


def test_q8_failed_rollback_needs_a_human(home):
    unit(home)
    refresh_state(home, trigger="scheduled", outcome="ROLLBACK FAILED", detail="T1 FAIL; rollback FAILED")
    assert any("the pilot needs a human" in ln for ln in qstat(home))
