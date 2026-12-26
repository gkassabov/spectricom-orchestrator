"""[HEAVY-LEG-ORPHAN-WAIT-1] a leg whose starting shell is gone while it waits for heavy.lock never takes it
(S7-CORE-83 Lane B 2026-12-13: a killed dry-run script left two legs waiting that would have run, under the lock, in a
tree the next run had deleted). rule #27 / #31 (h); RA-3 (a change that only adds a check).

  O1  the starting shell exits while the leg waits (queue empty: ranked wait) ⇒ exit 10, "REFUSED — HEAVY-LEG-ORPHAN-
      WAIT-1", nothing run, its waiter file removed
  O2  the same while work is queued (the blocking flock wait) ⇒ exit 10, nothing run
  O3  a leg whose shell stays ⇒ takes the lock when it frees and runs (exit 0)
  O4  HEAVY_LEG_ORPHAN=off ⇒ an orphan keeps waiting (the old behaviour) until its --lock-wait
  O5  take_lock with no `wanted` keeps the one-shot timer: a plain timeout still returns None
A tmp lock held by a stranger (tests/stranger_lock.py) stands in for heavy.lock; tmp queue dir / queue-state; nothing real is locked.
"""
import fcntl
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HL = ROOT / "scripts" / "heavy_leg.py"
sys.path.insert(0, str(ROOT / "scripts"))
import heavy_leg  # noqa: E402
from tests.stranger_lock import Stranger  # noqa: E402


def setup(tmp: Path, queued: bool):
    lock = tmp / "heavy.lock"
    other = Stranger(lock)
    qd = tmp / "queue"
    qd.mkdir()
    if queued:
        (qd / "00000x.md").write_text("x")
    qs = tmp / "queue-state.json"
    qs.write_text(json.dumps({"daemon_status": "running", "current_batch": None, "full_gate_running": None}))
    return other, lock, qd, qs


def leg_cmd(tmp: Path, lock: Path, qd: Path, qs: Path, wait: int = 60) -> str:
    marker = tmp / "ran.txt"
    return ("%s %s run --state %s --lock %s --lock-wait %d --queue-dir %s --queue-state %s --poll 0.2 -- %s -c "
            "\"open('%s','w').write('ran')\"" % (sys.executable, HL, tmp / "leg.state", lock, wait, qd, qs,
                                                 sys.executable, marker))


def orphan(tmp: Path, cmd: str, env=None) -> None:
    """Start the leg from a shell that exits 2 s later, while the leg waits: the leg is reparented mid-wait."""
    e = dict(os.environ)
    e.pop("HEAVY_LEG_ORPHAN", None)
    e.update(env or {})
    subprocess.run(["bash", "-c", "%s > %s 2>&1 &\nsleep 2\nexit 0" % (cmd, tmp / "leg.out")], env=e, timeout=30)


def wait_for(pred, s: float = 20.0) -> bool:
    end = time.monotonic() + s
    while time.monotonic() < end:
        if pred():
            return True
        time.sleep(0.2)
    return False


def state(tmp: Path) -> dict:
    try:
        return json.loads((tmp / "leg.state").read_text())
    except (OSError, ValueError):
        return {}


def test_O1_orphan_in_the_ranked_wait(tmp_path):
    other, lock, qd, qs = setup(tmp_path, queued=False)
    try:
        orphan(tmp_path, leg_cmd(tmp_path, lock, qd, qs))
        assert wait_for(lambda: "HEAVY-LEG-ORPHAN-WAIT-1" in (tmp_path / "leg.out").read_text()
                        if (tmp_path / "leg.out").exists() else False), (tmp_path / "leg.out").read_text()
        assert state(tmp_path).get("state") == "refused"
        assert not (tmp_path / "ran.txt").exists()
        assert not list(Path(str(lock) + ".waiters").glob("*.json"))
    finally:
        other.free()


def test_O2_orphan_in_the_blocking_wait(tmp_path):
    other, lock, qd, qs = setup(tmp_path, queued=True)
    try:
        orphan(tmp_path, leg_cmd(tmp_path, lock, qd, qs))
        assert wait_for(lambda: "HEAVY-LEG-ORPHAN-WAIT-1" in (tmp_path / "leg.out").read_text()
                        if (tmp_path / "leg.out").exists() else False), (tmp_path / "leg.out").read_text()
        assert not (tmp_path / "ran.txt").exists()
    finally:
        other.free()


def test_O3_a_wanted_leg_waits_then_runs(tmp_path):
    other, lock, qd, qs = setup(tmp_path, queued=True)
    e = dict(os.environ)
    e.pop("HEAVY_LEG_ORPHAN", None)
    p = subprocess.Popen(leg_cmd(tmp_path, lock, qd, qs), shell=True, env=e, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True)
    time.sleep(1.5)
    assert p.poll() is None
    other.free()
    out, _ = p.communicate(timeout=60)
    assert p.returncode == 0, out
    assert (tmp_path / "ran.txt").read_text() == "ran"


def test_O4_off_keeps_the_orphan_waiting(tmp_path):
    other, lock, qd, qs = setup(tmp_path, queued=False)
    try:
        orphan(tmp_path, leg_cmd(tmp_path, lock, qd, qs, wait=4), env={"HEAVY_LEG_ORPHAN": "off"})
        assert wait_for(lambda: "not taken within 4s" in (tmp_path / "leg.out").read_text()
                        if (tmp_path / "leg.out").exists() else False), (tmp_path / "leg.out").read_text()
        assert "HEAVY-LEG-ORPHAN-WAIT-1" not in (tmp_path / "leg.out").read_text()
    finally:
        other.free()


def test_O5_plain_timeout_unchanged(tmp_path):
    lock = tmp_path / "l.lock"
    fd = os.open(str(lock), os.O_RDWR | os.O_CREAT, 0o644)
    fcntl.flock(fd, fcntl.LOCK_EX)
    try:
        t0 = time.monotonic()
        assert heavy_leg.take_lock(lock, 0.6) is None
        assert time.monotonic() - t0 < 5
        assert heavy_leg.take_lock(lock, 0.6, wanted=lambda: True, wake_s=0.2) is None
    finally:
        os.close(fd)
