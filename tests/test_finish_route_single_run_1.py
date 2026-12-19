"""[FINISH-SINGLE-RUN-1] S7-CORE-89 Lane E4 (L-874; George 2026-12-19 11:11 ET "agree with all recs", D-S7CORE89-05;
RA-3: only adds a check). PSV4D 12-18 15:25: a full finish ran beside a live `--no-legs` run of the same brief (13 s
overlap, killed by hand); lanes guarded it with a hand `pgrep` in each launch script. The fake world of
tests/test_finish_route_1.py; the only real things are the lock file under tmp_path and the holder processes.
  SR-1  a live run holds the brief's lock: a second run says who holds it and exits 4; nothing runs or is staged
  SR-2  the holder dies: the next run takes the lock and finishes; the lock is free afterwards
  SR-3  a lock file a dead pid left (no flock) never blocks
  SR-4  --dry, --no-legs, --rows, --preview and main() are refused the same way while it is held
  SR-5  the lock is keyed by the brief: another spec of the same brief is refused; another brief is not; run_lock
        overrides the path
  SR-6  while a run is live it holds the lock with its own pid; a process a leg starts does not inherit it
  SR-7  FINISH_SINGLE_RUN=off takes no lock, said; a lock that cannot be made is said and the run goes on
"""
import json
import os
import signal
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
import finish_route as fr  # noqa: E402
from tests.test_finish_route_1 import go, w  # noqa: E402,F401  (w: the shared fixture)

BRIEF = "00000t1-x.md"
HOLD = ("import fcntl, json, os, sys, time\n"
        "fd = os.open(sys.argv[1], os.O_RDWR | os.O_CREAT, 0o644)\n"
        "fcntl.flock(fd, fcntl.LOCK_EX)\n"
        "os.ftruncate(fd, 0)\n"
        "os.pwrite(fd, json.dumps({'pid': os.getpid(), 'at': '2026-12-18T15:25:00', "
        "'argv': ['scripts/finish_route.py', 'route.json', '--no-legs']}).encode(), 0)\n"
        "print('held', flush=True)\n"
        "time.sleep(120)\n")


def lock_of(tmp: Path) -> Path:
    return tmp / fr.LIVE_DIR / ("%s.lock" % BRIEF)


def holder(path: Path) -> subprocess.Popen:
    path.parent.mkdir(parents=True, exist_ok=True)
    p = subprocess.Popen([sys.executable, "-c", HOLD, str(path)], stdout=subprocess.PIPE, text=True)
    assert p.stdout.readline().strip() == "held"
    return p


def stop(p: subprocess.Popen) -> None:
    p.send_signal(signal.SIGKILL)
    p.wait(timeout=30)


def test_sr1_a_live_run_refuses_a_second(w):
    tmp, env = w
    assert fr.run_lock_path(fr.load_spec(tmp / "spec.json")) == lock_of(tmp)
    p = holder(lock_of(tmp))
    try:
        rc, out = go(tmp, env)
    finally:
        stop(p)
    assert rc == fr.EXIT_LIVE == 4
    assert out.startswith("⊘ run lock: another finish_route run of %s is alive — pid %d since 2026-12-18T15:25:00 "
                          "(scripts/finish_route.py route.json --no-legs); not starting a second (L-874, lock %s)"
                          % (BRIEF, p.pid, lock_of(tmp))), out
    assert out.count("\n") == 0
    assert env.kinds() == []
    assert not (tmp / "work").exists() and not (tmp / "finish-stages.jsonl").exists()


def test_sr2_the_holder_dies_and_the_next_run_finishes(w):
    tmp, env = w
    p = holder(lock_of(tmp))
    assert go(tmp, env)[0] == 4
    stop(p)
    rc, out = go(tmp, env)
    assert rc == 0, out
    assert "FINISHED: %s" % BRIEF in out and env.kinds().count("enqueue") == 1
    assert lock_of(tmp).exists() and lock_of(tmp).read_text() == ""
    lock = fr.RunLock(lock_of(tmp))
    assert lock.acquire() is None
    lock.release()


def test_sr3_a_dead_pids_lock_file_never_blocks(w):
    tmp, env = w
    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait(timeout=30)
    lock_of(tmp).parent.mkdir(parents=True)
    lock_of(tmp).write_text(json.dumps({"pid": dead.pid, "at": "2026-12-18T15:25:00", "argv": ["x"]}))
    rc, out = go(tmp, env)
    assert rc == 0 and "run lock" not in out, out


def test_sr4_every_mode_is_refused_while_held(w):
    tmp, env = w
    p = holder(lock_of(tmp))
    try:
        for args in (("--dry",), ("--no-legs",), ("--rows", "1700,1701")):
            rc, out = go(tmp, env, *args)
            assert rc == 4 and "another finish_route run of %s is alive" % BRIEF in out, (args, out)
        said = []
        spec = fr.load_spec(tmp / "spec.json")
        assert fr.Finisher(spec, env, say=said.append, preview_only=True).run() == 4
        assert fr.main([str(tmp / "spec.json"), "--dry"], env=env) == 4
    finally:
        stop(p)
    assert env.kinds() == []


def test_sr5_keyed_by_the_brief(w):
    tmp, env = w
    p = holder(lock_of(tmp))
    try:
        rc, out = go(tmp, env, work=str(tmp / "other-work"))               # another spec of the same brief
        assert rc == 4 and not (tmp / "other-work").exists(), out
        rc, out = go(tmp, env, brief="00000t2-y.md")                        # another brief
        assert rc == 0, out
        rc, out = go(tmp, env, "--dry", brief=BRIEF, run_lock=str(tmp / "elsewhere.lock"))
        assert rc == 0, out
    finally:
        stop(p)
    assert (tmp / "elsewhere.lock").exists()


def test_sr6_held_with_its_own_pid_and_not_inherited(w):
    tmp, env = w
    seen, kids = [], []

    def leg(argv):
        seen.append(fr.RunLock(lock_of(tmp)).acquire())
        kids.append(subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], close_fds=False))
        return (1, "3 failed in 0.1s") if argv[2] == "false" else (0, "5 passed in 0.1s")
    env.h["leg"] = leg
    try:
        rc, out = go(tmp, env, "--dry")
        assert rc == 0, out
        assert seen and all(s and s.startswith("pid %d since " % os.getpid()) for s in seen), seen
        assert all(k.poll() is None for k in kids)                          # the leg's children still live
        lock = fr.RunLock(lock_of(tmp))
        assert lock.acquire() is None                                      # ... and hold nothing
        lock.release()
    finally:
        for k in kids:
            stop(k)


def test_sr7_switch_off_and_a_lock_that_cannot_be_made(w, monkeypatch):
    tmp, env = w
    p = holder(lock_of(tmp))
    try:
        monkeypatch.setenv(fr.SINGLE_VAR, "off")
        rc, out = go(tmp, env, "--dry")
        assert rc == 0 and "· run lock: FINISH_SINGLE_RUN=off — a second live run of this brief is not refused, said" \
            in out, out
    finally:
        stop(p)
    monkeypatch.delenv(fr.SINGLE_VAR)
    (tmp / "a-file").write_text("x")
    rc, out = go(tmp, env, "--dry", run_lock=str(tmp / "a-file" / "x.lock"))
    assert rc == 0 and "· run lock %s not taken (" % (tmp / "a-file" / "x.lock") in out and "running without it, said" \
        in out, out
