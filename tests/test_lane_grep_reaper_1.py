"""[LANE-GREP-REAPER-1] Kanban 1502 LANE-PROC-REAPER-1 (backlog 1490; L-753 / L-786: a desktop-commander lane's grep
over ~/_eos ran 4 h 19 m at 53 % CPU, load 31, during a fix gate). scripts/lane_proc.py: `spawn` starts a lane's long
command in its own process group and records it; `reap` / `reap-all` stop only groups the lane started (or heavy_leg
legs, through heavy_leg's own stop) — never the lane's own or an ancestor's group (the DC server's), never a reused
pid, never by a name or pattern; `wide` lists (and with --stop ends, by its own pid only) a wide grep / find.

  R1 (RED)  spawn records the group (pid = pgid, start_ticks, log); reap ends leader + child; a decoy group survives
  R2 (RED)  a group already gone ⇒ `gone`, record state gone
  R3 (RED)  a reused pid (start_ticks differ) ⇒ skipped, said, nothing signalled (the decoy survives)
  R4 (RED)  pure: own / ancestor group, pgid ≤ 1 ⇒ skipped; gone; a reused pid; own_groups() holds this group
  R5 (RED)  a heavy_leg `.state` leg is stopped through heavy_leg's own stop
  R6 (RED)  reap-all walks R/*/ and R/*/*/ only; --done-only reaps lane.json status done only
  R7 (RED)  wide lists a `grep -r x <tmp HOME>` and not a narrow grep; --stop ends that pid only; a fresh grep is
            under the default 10-min age
  R8 (RED)  spawn refuses a pattern kill (9) and a wide grep (8), nothing run, nothing recorded
  R9 (RED)  LANE_REAPER=off ⇒ reap / reap-all / wide say off and signal nothing; usage errors exit 2
G-3: every process signalled is one this test started with start_new_session (directly, or through `spawn`); the
own-group refusal is tested on a pure function; `wide` always gets --pid <this test's greps> and a tmp HOME."""
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
LP = ROOT / "scripts" / "lane_proc.py"
HL = ROOT / "scripts" / "heavy_leg.py"
GREP = shutil.which("grep", path="/usr/bin:/bin") or "/usr/bin/grep"
SLEEPER = "import time; time.sleep(60)"
# a leader that starts one child in its own group and records the child's pid in argv[1]
LEADER = ("import subprocess, sys, time; c = subprocess.Popen([sys.executable, '-c', %r]); "
          "open(sys.argv[1], 'w').write(str(c.pid)); time.sleep(60)" % SLEEPER)


def _stat(pid: int):
    try:
        s = Path("/proc/%d/stat" % pid).read_text()
    except OSError:
        return None
    return s[s.rindex(")") + 2:].split()


def live(pid: int) -> bool:
    f = _stat(pid)
    return f is not None and f[0] not in ("Z", "X")


def ticks(pid: int):
    f = _stat(pid)
    return int(f[19]) if f else None


def until(pred, s=10.0):
    end = time.monotonic() + s
    while time.monotonic() < end:
        if pred():
            return True
        time.sleep(0.05)
    return pred()


def env(tmp: Path, **kw):
    home = tmp / "home"
    home.mkdir(exist_ok=True)
    e = dict(os.environ, HOME=str(home))
    for k in ("LANE_REAPER", "LANE_PATTERN_KILL", "HEAVY_LOCK"):
        e.pop(k, None)
    e.update(kw)
    return e


def lp(tmp: Path, *args, timeout=60, **kw):
    return subprocess.run([sys.executable, str(LP), *args], capture_output=True, text=True, env=env(tmp, **kw),
                          timeout=timeout, cwd=str(tmp))


def records(d: Path) -> list:
    return json.loads((d / "procs.json").read_text())


@pytest.fixture
def started():
    """Process groups this test started (directly or via spawn); each is ended at teardown only if its leader is
    still the process the test started (same start_ticks)."""
    mine = []
    yield mine
    for pid, t in mine:
        if live(pid) and ticks(pid) == t and os.getpgid(pid) == pid and pid != os.getpgid(0):
            os.killpg(pid, signal.SIGKILL)


def decoy(started) -> subprocess.Popen:
    p = subprocess.Popen([sys.executable, "-c", SLEEPER], start_new_session=True)
    until(lambda: ticks(p.pid) is not None)
    started.append((p.pid, ticks(p.pid)))
    return p


def spawn_leader(tmp: Path, d: Path, started, name="child.pid"):
    r = lp(tmp, "spawn", "--dir", str(d), "--", sys.executable, "-c", LEADER, str(tmp / name))
    assert r.returncode == 0, r
    rec = records(d)[-1]
    started.append((rec["pid"], rec["start_ticks"]))
    assert until(lambda: (tmp / name).exists() and (tmp / name).read_text().strip().isdigit())
    return rec, int((tmp / name).read_text())


def test_R1_spawn_records_the_group_and_reap_ends_leader_and_child(tmp_path, started):
    d = tmp_path / "lane"
    dec = decoy(started)
    rec, child = spawn_leader(tmp_path, d, started)
    assert rec["pid"] == rec["pgid"] and rec["state"] == "running", rec
    assert rec["start_ticks"] == ticks(rec["pid"]) and rec["cmd"][0] == sys.executable, rec
    assert Path(rec["log"]) == d / "procs" / "1.log" and Path(rec["log"]).exists() and rec["started"], rec
    assert os.getpgid(child) == rec["pgid"] and live(child)
    r = lp(tmp_path, "reap", "--dir", str(d), "--grace", "3")
    assert r.returncode == 0, r
    assert "reaped pgid %d (pid %d; " % (rec["pgid"], rec["pid"]) in r.stdout and "— TERM" in r.stdout, r
    assert until(lambda: not live(rec["pid"]) and not live(child)), "leader or child survived"
    assert live(dec.pid), "the decoy group was signalled"
    assert records(d)[-1]["state"] == "reaped"
    dec.kill()
    dec.wait()


def test_R1b_spawn_prints_and_does_not_wait(tmp_path, started):
    d = tmp_path / "lane"
    t0 = time.monotonic()
    r = lp(tmp_path, "spawn", "--dir", str(d), "--log", str(tmp_path / "x.log"), "--",
           sys.executable, "-c", "print('hello', flush=True); import time; time.sleep(60)")
    assert r.returncode == 0 and time.monotonic() - t0 < 20, r
    rec = records(d)[-1]
    started.append((rec["pid"], rec["start_ticks"]))
    assert r.stdout.strip() == "spawned pid %d pgid %d log %s" % (rec["pid"], rec["pgid"], tmp_path / "x.log"), r
    assert until(lambda: "hello" in (tmp_path / "x.log").read_text())
    lp(tmp_path, "reap", "--dir", str(d), "--grace", "3")
    assert until(lambda: not live(rec["pid"]))


def test_R2_a_gone_group_is_said_gone(tmp_path):
    d = tmp_path / "lane"
    r = lp(tmp_path, "spawn", "--dir", str(d), "--", sys.executable, "-c", "pass")
    assert r.returncode == 0, r
    rec = records(d)[-1]
    assert until(lambda: not live(rec["pid"]))
    r = lp(tmp_path, "reap", "--dir", str(d))
    assert r.returncode == 0 and "pgid %d" % rec["pgid"] in r.stdout and "— gone" in r.stdout, r
    assert records(d)[-1]["state"] == "gone"


def test_R3_a_reused_pid_is_skipped_and_nothing_is_signalled(tmp_path, started):
    d = tmp_path / "lane"
    d.mkdir()
    dec = decoy(started)
    (d / "procs.json").write_text(json.dumps([{"pid": dec.pid, "pgid": dec.pid, "start_ticks": ticks(dec.pid) + 7,
                                               "cmd": ["old"], "log": "x", "started": "t", "state": "running"}]))
    r = lp(tmp_path, "reap", "--dir", str(d), "--grace", "1")
    assert r.returncode == 0 and "skipped: " in r.stdout and "reused" in r.stdout, r
    time.sleep(0.3)
    assert live(dec.pid) and records(d)[0]["state"] == "running"
    dec.kill()
    dec.wait()


def test_R4_pure_own_ancestor_low_gone_reused():
    sys.path.insert(0, str(ROOT / "scripts"))
    import lane_proc  # noqa: E402
    own = lane_proc.own_groups()
    assert os.getpgid(0) in own and os.getpgid(os.getppid()) in own
    alive, tk = (lambda g: True), (lambda p: 100)
    rec = {"pid": 4242, "pgid": 4242, "start_ticks": 100}
    assert lane_proc.judge_record(rec, {1, 7}, alive, tk) == ("signal", "")
    act, why = lane_proc.judge_record(dict(rec, pid=7, pgid=7), {1, 7}, alive, tk)
    assert act == "skip" and "own" in why and "ancestor" in why, why
    for bad in (0, 1, -5, None, "12"):
        act, why = lane_proc.judge_record(dict(rec, pgid=bad), set(), alive, tk)
        assert act == "skip" and "pgid" in why, (bad, why)
    assert lane_proc.judge_record(rec, set(), lambda g: False, tk) == ("gone", "")
    act, why = lane_proc.judge_record(rec, set(), alive, lambda p: 101)
    assert act == "skip" and "reused" in why, why
    assert lane_proc.judge_record(rec, set(), alive, lambda p: None) == ("signal", ""), \
        "leader gone, group alive: the pgid stays held by its members"


def test_R5_a_heavy_leg_state_is_stopped_through_heavy_leg(tmp_path, started):
    d = tmp_path / "lane"
    (d / "legs").mkdir(parents=True)
    q = tmp_path / "queue-state.json"
    q.write_text(json.dumps({"current_batch": None, "full_gate_running": None}))
    st = d / "legs" / "a.state"
    hl = subprocess.Popen([sys.executable, str(HL), "run", "--state", str(st), "--lock", str(tmp_path / "heavy.lock"),
                           "--lock-wait", "5", "--queue-state", str(q), "--queue-dir", str(tmp_path / "queue"),
                           "--", sys.executable, "-c", LEADER, str(tmp_path / "hl-child.pid")],
                          start_new_session=True, env=env(tmp_path), stdout=subprocess.DEVNULL, cwd=str(tmp_path))
    try:
        assert until(lambda: st.exists() and json.loads(st.read_text()).get("state") == "running", 20)
        leg = json.loads(st.read_text())
        started.append((leg["pid"], ticks(leg["pid"])))
        assert until(lambda: (tmp_path / "hl-child.pid").exists() and
                     (tmp_path / "hl-child.pid").read_text().strip().isdigit())
        child = int((tmp_path / "hl-child.pid").read_text())
        r = lp(tmp_path, "reap", "--dir", str(d))
        assert r.returncode == 0, r
        assert "heavy_leg: stopped pgid %d" % leg["pgid"] in r.stdout, r
        assert "reaped pgid %d (pid %d; " % (leg["pgid"], leg["pid"]) in r.stdout, r
        assert until(lambda: not live(leg["pid"]) and not live(child))
        assert hl.wait(timeout=20) != 0
    finally:
        if hl.poll() is None:
            os.killpg(hl.pid, signal.SIGKILL)
            hl.wait()


def _gone_record(d: Path, tag: str):
    p = subprocess.Popen([sys.executable, "-c", "pass"], start_new_session=True)
    t = ticks(p.pid)
    p.wait()
    d.mkdir(parents=True, exist_ok=True)
    (d / "procs.json").write_text(json.dumps([{"pid": p.pid, "pgid": p.pid, "start_ticks": t or 0, "cmd": [tag],
                                               "log": "x", "started": "t", "state": "running"}]))


def test_R6_reap_all_two_levels_and_done_only(tmp_path):
    root = tmp_path / "s81"
    _gone_record(root / "laneA", "tag-a")
    (root / "laneA" / "lane.json").write_text(json.dumps({"status": "done"}))
    _gone_record(root / "laneMC" / "sub", "tag-b")
    (root / "laneMC" / "sub" / "lane.json").write_text(json.dumps({"status": "running"}))
    _gone_record(root / "x" / "y" / "deep", "tag-c")                 # three levels: never walked
    r = lp(tmp_path, "reap-all", "--root", str(root), "--done-only")
    assert r.returncode == 0 and "tag-a" in r.stdout and "tag-b" not in r.stdout and "tag-c" not in r.stdout, r
    assert records(root / "laneMC" / "sub")[0]["state"] == "running"
    r = lp(tmp_path, "reap-all", "--root", str(root))
    assert r.returncode == 0 and "tag-b" in r.stdout and "tag-c" not in r.stdout, r
    assert records(root / "laneMC" / "sub")[0]["state"] == "gone"
    assert records(root / "x" / "y" / "deep")[0]["state"] == "running"


def test_R7_wide_lists_and_stops_a_wide_grep_only(tmp_path, started):
    home = tmp_path / "home"
    (home / "sub").mkdir(parents=True)
    wide = subprocess.Popen([GREP, "-r", "x", str(home), "-"], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                            start_new_session=True, cwd=str(tmp_path))
    narrow = subprocess.Popen([GREP, "-r", "x", str(home / "sub"), "-"], stdin=subprocess.PIPE,
                              stdout=subprocess.DEVNULL, start_new_session=True, cwd=str(tmp_path))
    try:
        for p in (wide, narrow):
            assert until(lambda: ticks(p.pid) is not None and Path("/proc/%d/exe" % p.pid).exists())
            started.append((p.pid, ticks(p.pid)))
        pids = ["--pid", str(wide.pid), str(narrow.pid)]
        r = lp(tmp_path, "wide", *pids)                                   # default 10 min: too young
        assert r.returncode == 0 and "wide pid %d " % wide.pid not in r.stdout, r
        r = lp(tmp_path, "wide", "--min-age-min", "0", *pids)
        assert r.returncode == 0 and "wide pid %d " % wide.pid in r.stdout, r
        assert "wide pid %d " % narrow.pid not in r.stdout, r
        assert wide.poll() is None and narrow.poll() is None, "listing signalled a process"
        r = lp(tmp_path, "wide", "--stop", "--grace", "2", "--min-age-min", "0", *pids)
        assert r.returncode == 0 and "stopped pid %d" % wide.pid in r.stdout, r
        assert wide.wait(timeout=10) == -signal.SIGTERM
        assert narrow.poll() is None
    finally:
        for p in (wide, narrow):
            p.stdin.close()
            try:
                p.wait(timeout=10)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()


def test_R7b_wide_reader_pure(tmp_path):
    sys.path.insert(0, str(ROOT / "scripts"))
    import lane_proc  # noqa: E402
    home = tmp_path / "home"
    (home / "_eos" / "s").mkdir(parents=True)
    assert lane_proc.wide_why("find", ["find", str(home / "_eos"), "-name", "a"], tmp_path, home)
    assert not lane_proc.wide_why("find", ["find", str(home / "_eos" / "s"), "-name", "a"], tmp_path, home)
    assert lane_proc.wide_why("grep", ["grep", "-rn", "x", "~/_eos"], tmp_path, home)
    assert not lane_proc.wide_why("grep", ["grep", "-n", "x", str(home)], tmp_path, home)


def test_R8_spawn_refuses_a_pattern_kill_and_a_wide_grep(tmp_path):
    d = tmp_path / "lane"
    r = lp(tmp_path, "spawn", "--dir", str(d), "--", "bash", "-c", "touch ran.txt; pkill -f zz-none-mc2-1502")
    assert r.returncode == 9 and "REFUSED — PATTERN KILL: 🛡 pattern kill:" in r.stdout, r
    home = tmp_path / "home"
    r = lp(tmp_path, "spawn", "--dir", str(d), "--", "grep", "-rn", "x", str(home))
    assert r.returncode == 8 and "SESSION-BOOT rule -19 (d) no repo-wide greps" in r.stdout and "nothing run" in r.stdout, r
    assert not (tmp_path / "ran.txt").exists() and not (d / "procs.json").exists()


def test_R9_off_switch_and_usage(tmp_path, started):
    d = tmp_path / "lane"
    rec, child = spawn_leader(tmp_path, d, started)
    for args in (["reap", "--dir", str(d)], ["reap-all", "--root", str(tmp_path)],
                 ["wide", "--stop", "--min-age-min", "0", "--pid", str(rec["pid"])]):
        r = lp(tmp_path, *args, LANE_REAPER="Off")
        assert r.returncode == 0 and r.stdout.strip() == "lane_proc: off (LANE_REAPER=off) — nothing signalled", r
    assert live(rec["pid"]) and live(child) and records(d)[-1]["state"] == "running"
    lp(tmp_path, "reap", "--dir", str(d), "--grace", "3")
    assert until(lambda: not live(rec["pid"]) and not live(child))
    assert lp(tmp_path).returncode == 2
    assert lp(tmp_path, "spawn", "--dir", str(d)).returncode == 2               # no command
    assert lp(tmp_path, "reap").returncode == 2                                 # no --dir
