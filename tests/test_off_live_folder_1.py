# filename: tests/test_off_live_folder_1.py
"""ORCH-TESTS-OFF-LIVE-FOLDER-BUNDLE-1 (S7-CORE-96 Lane OQ). 2026-12-23 20:23:22 ET: a daemon loop left by test_cancel_current
wrote the live queue-state.json during a gate.

  OL  the guard (tests/live_guard.py, conftest): a second pytest runs small test files against a stand-in live folder
  CP  a cancel given between a route's spawn and the record of its process ends the route
  SO  the state file's owner: written back while the daemon runs, refused at a start, `status` says unknown
  HL  heavy_leg.py: a state that is not the living daemon's holds a lane leg
"""
import importlib.util
import json
import os
import subprocess
import sys
import threading
import time
import types
from pathlib import Path

import pytest

import live_guard
import queue_daemon
from tests.test_queue_gate_log import Fire

ROOT = Path(__file__).resolve().parent.parent
INCIDENT = {"daemon_status": "paused", "paused_reason": "stop-on-failure:701-a.md", "pid": 1340527, "started_at": "2026-12-23T20:22:51",
            "updated_at": "2026-12-23T20:23:22", "consecutive_count": 1, "completed": [
                {"file": "66-cancelled.md", "exit_code": 0,
                 "log_file": "/tmp/pytest-of-gkassa/pytest-102/test_cancel_current0/logs/gl-logs/orch-66-cancelled.log"}]}


def _load(name):
    spec = importlib.util.spec_from_file_location("ol_" + name, ROOT / "scripts" / (name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ── OL: the guard ────────────────────────────────────────────────────────────────────────────────────────────────────
@pytest.fixture
def live(tmp_path):
    d = tmp_path / "live"
    (d / "queue").mkdir(parents=True)
    (d / "state").mkdir()
    (d / "logs").mkdir()
    (d / "queue-state.json").write_text('{"real": true}')
    (d / "queue" / "1-real.md").write_text("real\n")
    (d / "config.txt").write_text("c\n")
    return d


def inner(tmp_path, live, body, more=""):
    """Run `body` as one test of a pytest of its own that loads this suite's conftest; (exit code, output)."""
    f = tmp_path / "inner" / "test_inner.py"
    f.parent.mkdir(exist_ok=True)
    f.write_text("import json, os, shutil, subprocess, sys, threading, time\nfrom pathlib import Path\nimport queue_daemon\n"
                 "LIVE = Path(%r)\n\n\ndef test_it(tmp_path, monkeypatch):\n%s\n%s\n"
                 % (str(live), "\n".join("    " + ln for ln in body.splitlines()), more))
    env = {**os.environ, live_guard.EXTRA_VAR: str(live)}
    env["PYTHONPATH"] = os.pathsep.join([str(ROOT / "tests"), str(ROOT)])
    env.pop("ORCH_TEST_RUN", None)
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "conftest", "-p", "no:cacheprovider", "--rootdir", str(f.parent),
                        "--basetemp", str(tmp_path / "bt"), str(f)], env=env, cwd=f.parent, capture_output=True, text=True, timeout=120)
    return r.returncode, r.stdout + r.stderr


def picture(d):
    return {str(p.relative_to(d)): p.read_bytes() for p in sorted(d.rglob("*")) if p.is_file()} | {
        str(p.relative_to(d)): None for p in sorted(d.rglob("*")) if p.is_dir()}


@pytest.mark.parametrize("body", [
    "(LIVE / 'queue-state.json').write_text('{}')",
    "try:\n    (LIVE / 'queue-state.json').write_text('{}')\nexcept Exception:\n    pass",
    "open(LIVE / 'logs' / 'new.log', 'a').write('x')",
    "os.replace(tmp_path, LIVE / 'state' / 'moved')",
    "p = tmp_path / 'x'\np.write_text('1')\nos.replace(p, LIVE / 'queue-state.json')",
    "(LIVE / 'queue' / '1-real.md').unlink()",
    "(LIVE / 'state' / 'new').mkdir()",
    "shutil.rmtree(LIVE / 'queue')",
    "os.symlink(tmp_path, LIVE / 'link')",
    "os.chmod(LIVE / 'config.txt', 0o600)",
    "(tmp_path / 'way').symlink_to(LIVE)\n(tmp_path / 'way' / 'state' / 'a.json').write_text('1')",
    "(tmp_path / 's.json').symlink_to(LIVE / 'queue-state.json')\n(tmp_path / 's.json').write_text('1')",
    "monkeypatch.chdir(LIVE)\nopen('state/a.json', 'w').write('1')",
    "(LIVE / 'queue-state.json').read_text()",
    "list((LIVE / 'queue').iterdir())",
    "(LIVE / 'queue' / '1-real.md').read_text()",
    "t = threading.Thread(target=lambda: (LIVE / 'state' / 'a.json').write_text('1'))\nt.start()\nt.join()",
    "subprocess.run([sys.executable, '-c', 'open(%r, \"w\")' % str(LIVE / 'queue-state.json')])",
    "subprocess.run('cd %s && python3 -u orchestrator.py run x.md --approve' % LIVE, shell=True)",
    "subprocess.run([sys.executable, 'orchestrator.py', 'full-gate', '--repo', 'x'], cwd=LIVE)",
], ids=lambda b: b.splitlines()[-1][:50])
def test_ol1_each_way_to_the_live_folder_fails_the_test_and_changes_nothing(tmp_path, live, body):
    before = picture(live)
    rc, out = inner(tmp_path, live, body)
    assert rc == 1 and "the live orchestrator folder" in out and "1 failed" in out, out[-1500:]
    assert picture(live) == before


def test_ol2_what_a_test_may_do_passes(tmp_path, live):
    """tmp_path, a folder whose name only begins like the live one, and reading live code or config."""
    (tmp_path / "live-notes").mkdir()
    rc, out = inner(tmp_path, live, "(tmp_path / 'a').write_text('1')\n(LIVE.parent / 'live-notes' / 'a').write_text('1')\n"
                                    "assert (LIVE / 'config.txt').read_text() == 'c\\n'\n"
                                    "assert not (LIVE / 'nothing').exists()\n"
                                    "subprocess.run([sys.executable, '-c', 'print(1)'], check=True)")
    assert rc == 0, out[-1500:]


def test_ol3_a_loop_left_behind_fails_its_test_and_ends(tmp_path, live):
    """The fault itself: the paths are undone at the end of the test, the loop is not."""
    body = ("o = tmp_path / 'o'\n(o / 'queue').mkdir(parents=True)\n"
            "for k, v in dict(ORCH_DIR=o, QUEUE_DIR=o / 'queue', QUEUE_DONE=o / 'done', QUEUE_FAILED=o / 'failed',\n"
            "                 QUEUE_STATE=o / 'queue-state.json', LOG_DIR=o / 'logs').items():\n"
            "    monkeypatch.setattr(queue_daemon, k, v)\n"
            "monkeypatch.setattr(queue_daemon, 'PAUSED_POLL_S', 0.1)\n"
            "d = queue_daemon.QueueDaemon()\n(o / 'queue' / '1-a.md').write_text('x')\n"
            "threading.Thread(target=d.run_loop, daemon=True, name='left').start()\n"
            "while d.status != 'paused':\n    time.sleep(0.01)")
    rc, out = inner(tmp_path, live, body, "\ndef test_next():\n    assert 'left' not in [t.name for t in threading.enumerate()]")
    assert rc == 1 and "a daemon loop outlived this test (left)" in out and "2 passed, 1 error" in out, out[-1500:]


def test_ol4_the_modules_own_paths_are_not_the_live_ones():
    import admission
    import rate_limiter
    import slack_notify
    dirs = live_guard.live_dirs()
    for p in (queue_daemon.ORCH_DIR, queue_daemon.QUEUE_STATE, queue_daemon.QUEUE_DIR, queue_daemon.LOG_DIR,
              queue_daemon.control_file(), admission.ORCH_DIR, rate_limiter.RATE_FILE, slack_notify.WEBHOOK_FILE):
        assert not any(str(p).startswith(d) for d in dirs), p
    assert queue_daemon.TEST_RUN_VAR in os.environ


def test_ol5_the_live_folder_is_not_taken_from_home(monkeypatch, tmp_path):
    before = live_guard.live_dirs()
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv(live_guard.EXTRA_VAR, str(tmp_path / "more"))
    assert set(before) < set(live_guard.live_dirs())


# ── CP: cancel before the process is recorded ───────────────────────────────────────────────────────────────────────
def test_cp1_a_cancel_before_the_process_is_recorded_ends_the_route(tmp_path, monkeypatch):
    fire = Fire(tmp_path, monkeypatch)
    spawned, go = threading.Event(), threading.Event()

    def slow(*a, **k):
        p = subprocess.Popen(*a, **k)
        spawned.set()
        go.wait(10)
        return p
    monkeypatch.setattr(queue_daemon, "subprocess", types.SimpleNamespace(
        Popen=slow, STDOUT=subprocess.STDOUT, DEVNULL=subprocess.DEVNULL, TimeoutExpired=subprocess.TimeoutExpired))
    fire.spec(sleep=30, exit=0)
    fire.brief("66-early")
    t = threading.Thread(target=fire.d.run_loop, daemon=True)
    t0 = time.monotonic()
    t.start()
    assert spawned.wait(10) and fire.d.current_process is None
    fire.d.cancel_current()
    go.set()
    t.join(12)
    assert not t.is_alive() and time.monotonic() - t0 < 20
    assert fire.d.completed == []                         # it used to be recorded again, as passed
    assert [e["exit_code"] for e in fire.d.failed if e["file"] == "66-early.md"][0] == -9


# ── SO: whose state is it ───────────────────────────────────────────────────────────────────────────────────────────
@pytest.fixture
def daemon(tmp_path, monkeypatch):
    f = Fire(tmp_path, monkeypatch)
    (f.orch / "state").mkdir()
    f.d.is_daemon, f.d.status, f.d.started_at = True, "running", "2026-12-23T08:00:00"
    f.d._save_state()
    return f.d


def _state():
    return json.loads(queue_daemon.QUEUE_STATE.read_text())


def test_so1_the_running_daemon_writes_its_own_state_back_and_says_it_once(daemon, capsys):
    assert daemon._own_state_step() is None
    queue_daemon.QUEUE_STATE.write_text(json.dumps(INCIDENT))
    daemon._own_state_step()
    out = capsys.readouterr().out
    assert out.count("\n") == 1 and "stop-on-failure:701-a.md" in out and "pid 1340527" in out and "own state written back" in out
    assert (_state()["pid"], _state()["daemon_status"], _state()["completed"]) == (os.getpid(), "running", [])
    assert daemon._own_state_step() is None and capsys.readouterr().out == ""


def test_so2_another_start_a_missing_and_a_broken_file_are_mended_too(daemon):
    queue_daemon.QUEUE_STATE.write_text(json.dumps({**_state(), "started_at": "other"}))
    assert daemon._own_state_step()
    queue_daemon.QUEUE_STATE.unlink()
    assert "missing" in daemon._own_state_step()
    queue_daemon.QUEUE_STATE.write_text("{half")
    assert daemon._own_state_step() and _state()["started_at"] == daemon.started_at


def test_so3_a_cli_call_beside_the_daemon_is_nobody_else(daemon):
    queue_daemon.QueueDaemon()._save_state()              # what enqueue does
    assert daemon._own_state_step() is None


def test_so4_a_daemon_not_yet_running_or_stopped_writes_nothing(daemon):
    queue_daemon.QUEUE_STATE.write_text(json.dumps(INCIDENT))
    for k, v in (("status", "stopped"), ("is_daemon", False), ("_state_saved", False)):
        was = getattr(daemon, k)
        setattr(daemon, k, v)
        assert daemon._own_state_step() is None and _state()["pid"] == 1340527
        setattr(daemon, k, was)


def test_so5_the_heartbeat_looks_too(daemon):
    queue_daemon.QUEUE_STATE.write_text(json.dumps(INCIDENT))
    queue_daemon.start_heartbeat(daemon, every_s=0.05)
    end = time.monotonic() + 5
    while _state()["pid"] != os.getpid() and time.monotonic() < end:
        time.sleep(0.02)
    queue_daemon.stop_heartbeat(daemon)
    assert _state()["pid"] == os.getpid()


@pytest.fixture
def start(daemon, monkeypatch):
    """A daemon start outside a test run, over whatever state the test wrote; run_loop itself is not entered."""
    seen = {}
    monkeypatch.setattr(queue_daemon, "test_run_mark", lambda: None)
    for n in ("auth_watch", "clock_watch", "heartbeat"):
        monkeypatch.setattr(queue_daemon, "start_" + n, lambda d: None)
        monkeypatch.setattr(queue_daemon, "stop_" + n, lambda d: None)
    monkeypatch.setattr(queue_daemon.QueueDaemon, "run_loop", lambda self: seen.update(d=self))
    daemon.completed = [{"file": "9-real.md", "exit_code": 0}]
    daemon._save_state()

    def go():
        assert queue_daemon.main([]) == 0
        return seen["d"]
    return go


@pytest.mark.parametrize("state", [INCIDENT, {**INCIDENT, "completed": [], "test_run": "1340527"}], ids=["by its logs", "by its mark"])
def test_so6_a_start_refuses_a_test_runs_state_and_loads_its_own_copy(start, state, capsys):
    queue_daemon.QUEUE_STATE.write_text(json.dumps(state))
    d = start()
    assert [e["file"] for e in d.completed] == ["9-real.md"] and not d.memory_lost
    assert "REFUSED" in capsys.readouterr().out and _state()["pid"] == os.getpid()
    aside = list(queue_daemon.QUEUE_STATE.parent.glob("queue-state.json.refused-*"))
    assert [json.loads(p.read_text()) for p in aside] == [state]


@pytest.mark.parametrize("own", [None, INCIDENT], ids=["no own copy", "own copy from a test too"])
def test_so7_with_no_own_copy_the_start_is_a_pause(start, own, capsys):
    queue_daemon.own_state_file().unlink()
    if own:
        queue_daemon.own_state_file().write_text(json.dumps(own))
    queue_daemon.QUEUE_STATE.write_text(json.dumps(INCIDENT))
    d = start()
    assert d.completed == [] and d.memory_lost and "PAUSED" in capsys.readouterr().out


def test_so8_lost_memory_holds_even_a_start_running(tmp_path, monkeypatch):
    f = Fire(tmp_path, monkeypatch)
    f.brief("70-waits")
    f.d.memory_lost = True
    f.d.run_loop()
    assert f.d.paused_reason == queue_daemon.STATE_REFUSED_REASON and f.d.completed == f.d.failed == []


def test_so9_an_ordinary_state_is_loaded_as_before(start, capsys):
    d = start()
    assert [e["file"] for e in d.completed] == ["9-real.md"] and "REFUSED" not in capsys.readouterr().out
    assert list(queue_daemon.QUEUE_STATE.parent.glob("*.refused-*")) == []


def test_so10_status_says_unknown_when_no_living_daemon_wrote_it(daemon, capsys):
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        queue_daemon.QUEUE_STATE.write_text(json.dumps({**INCIDENT, "pid": p.pid}))
        assert queue_daemon.main(["status", "--json"]) == 0
        r = json.loads(capsys.readouterr().out)
        assert r["daemon_status"] == "unknown" and r["paused_reason"] is None and str(p.pid) in r["state_unknown"]
        assert r["state_says"]["paused_reason"] == "stop-on-failure:701-a.md"
        assert queue_daemon.main(["status"]) == 0
        assert capsys.readouterr().out.startswith("⚠ the daemon's state is UNKNOWN")
    finally:
        p.kill()
        p.wait()


def test_so11_a_test_runs_state_carries_its_mark_and_a_cli_call_keeps_it(daemon, monkeypatch):
    assert _state()["test_run"] == os.environ["ORCH_TEST_RUN"]
    monkeypatch.setattr(queue_daemon, "test_run_mark", lambda: None)
    queue_daemon.QueueDaemon()._save_state()
    assert _state()["test_run"] == os.environ["ORCH_TEST_RUN"]
    daemon._save_state()
    assert "test_run" not in _state()                     # the real daemon's own never has one


# ── HL: may a test run start beside a gate ──────────────────────────────────────────────────────────────────────────
def test_hl1_whose_state_heavy_leg_believes(tmp_path, monkeypatch):
    hl, q = _load("heavy_leg"), tmp_path / "queue-state.json"
    other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    fake = tmp_path / "queue_daemon.py"
    fake.write_text("import time\ntime.sleep(30)\n")
    real = subprocess.Popen([sys.executable, "-u", str(fake)])
    dead = subprocess.Popen(["true"])
    dead.wait()
    try:
        time.sleep(0.3)                                   # the new programs' command lines are in /proc after their exec
        for pid, phase in ((other.pid, "unknown"), (dead.pid, "unknown"), (real.pid, "idle"), (os.getpid(), "idle")):
            q.write_text(json.dumps({"pid": pid, "current_batch": None}))
            got = hl.daemon_phase(q)
            assert got[0] == phase and hl.holds(*got) is (phase == "unknown"), (pid, got)
        q.write_text(json.dumps({"current_batch": None}))
        assert hl.daemon_phase(q)[0] == "idle"            # a file that is not the live one and names nobody: as before
        monkeypatch.setattr(hl, "QUEUE_STATE", q)
        assert hl.holds(*hl.daemon_phase(q))              # the live one always names its daemon
        q.write_text(json.dumps({"pid": other.pid, "current_batch": None}))
        monkeypatch.setenv(hl.STATE_OWNER_ENV, "off")
        assert hl.daemon_phase(q)[0] == "idle"
    finally:
        for p in (other, real):
            p.kill()
            p.wait()


@pytest.mark.parametrize("line", [True, False], ids=["in line", "old wait"])
def test_hl2_a_lane_run_does_not_start_on_a_foreign_state(tmp_path, line):
    q, ran = tmp_path / "queue-state.json", tmp_path / "ran"
    q.write_text(json.dumps(INCIDENT))
    (tmp_path / "c.yaml").write_text("heavy_leg:\n  gate_phase: wait\n  gate_phase_wait_s: 1\n")
    (tmp_path / "queue").mkdir()
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "heavy_leg.py"), "run", "--state", str(tmp_path / "s"), "--lock",
                        str(tmp_path / "l"), "--queue-state", str(q), "--config", str(tmp_path / "c.yaml"), "--queue-dir",
                        str(tmp_path / "queue"), "--gate-poll", "0.2", "--", "touch", str(ran)], capture_output=True, text=True, timeout=60,
                       env={**os.environ, "HEAVY_LEG_LINE": "" if line else "off"})
    assert r.returncode == 7 and not ran.exists(), r.stdout + r.stderr
    assert "not the living daemon's" in r.stdout
