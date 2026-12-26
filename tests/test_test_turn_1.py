# filename: tests/test_test_turn_1.py
"""[TEST-TURN-BETWEEN-1] One full turn of the test slot between two builds, for a waiting safety repair (S7-CORE-97 Lane DA, TO1).

  TT1 (RED)     a route has ended, a SAFETY bundle holds the slot: the next brief waits, `status` says so, it fires when the turn ends
  TT2 (RED)     the same for one that is next in line, also behind another run
  TT3 (RED)     one turn, never two in a row: a second bundle, the same bundle again, a refused brief between
  TT4 (RED)     the end in time, from the route's end; idle time before the next brief counts
  TT5 (RED)     a dead, silent or self-locked turn, and a run that does not take the free slot, give way at once
  TT6 (control) an empty line, normal bundles before a safety repair, a parked safety run, a gate's own run: no wait
  TT7           only a P0 is not held, also when a wait has begun; a P1 waits for the one turn (D-S7CORE97-14, GATE-SLOT-TURN-1)
  TT8 (RED)     a restart in the wait: the same turn, the same end; after the turn: no second one
  TT9 (RED)     a pause, a stop and KILL win; a resume adds no time; the wait is no pause
  TT10          what cannot be read: no wait, the loop lives
  TT11          the record is the daemon's own; the slot is found below the module's own folder; off is off
  TT12          a run that takes the slot in the moment of the look is one turn
  TT13 (RED)    beside the parks: after a build that ran out of time (TP1) or a parked safety red (QS-1) the turn comes, the park stands,
                a second timeout in a row still stops the queue; a red that pauses the queue pauses it
  TT14 (RED)    the slot's lock is missing, its line cannot be read: the queue goes on, and says so
  TT15 (RED)    the nightly full gate in the middle of a wait runs as always, and its time counts
  TT16 (RED)    what slot_turn.py restates of scripts/heavy_leg.py is what heavy_leg.py says; the read changes nothing
The runs are real heavy_leg.py runs on a lock in tmp_path; the daemon's loop runs in the test's own thread, its route is a stub."""
import json
import os
import signal
import subprocess
import sys
import time
import types
from datetime import datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(1, str(ROOT / "tests"))
sys.path.append(str(ROOT / "scripts"))
import heavy_leg  # noqa: E402
import queue_daemon  # noqa: E402
from test_queue_pause import Daemon  # noqa: E402
from test_timeout_parks_1 import LC1, RED, T  # noqa: E402

SAFE, SAFE2, PLAIN = "0000000sf1-sign.md", "0000000tk2-reply.md", "00a-plain.md"
CAP, SILENT = 30 * 60, 15 * 60
RUN = "import os, sys, time\nwhile not os.path.exists(sys.argv[1]): time.sleep(0.02)"


def until(pred, what, s=20.0):
    end = time.monotonic() + s
    while time.monotonic() < end:
        if pred():
            return
        time.sleep(0.02)
    raise AssertionError("never: " + what)


class Slot:
    """A queue's test slot. `at[n]` runs at the n-th sleep of the daemon's loop; a sleep moves the daemon's clock only."""

    def slot(self, tmp_path, monkeypatch):
        for v in ("ORCH_TEST_TURN", "HEAVY_LEG_LINE", "HEAVY_LOCK", "HEAVY_LEG_ORPHAN"):
            monkeypatch.delenv(v, raising=False)
        self.tmp, self.mp, self.ahead, self.at, self.n, self.procs, self.seen = tmp_path, monkeypatch, 0.0, {}, 0, [], []
        self.lock = tmp_path / "_eos" / "s7core59" / "heavy.lock"
        self.lock.parent.mkdir(parents=True)
        (tmp_path / "leg-queue").mkdir()
        (tmp_path / "leg-state.json").write_text('{"current_batch": null}')
        monkeypatch.setattr(queue_daemon, "TEST_TURN_CLOCK", lambda: datetime.now() + timedelta(seconds=self.ahead), raising=False)
        monkeypatch.setattr(queue_daemon, "time", types.SimpleNamespace(sleep=self._sleep, time=time.time, monotonic=time.monotonic))
        self.most = 40

    def _sleep(self, s):
        self.n, self.ahead = self.n + 1, self.ahead + s
        self.seen.append((list(self.fired), self.d.status, self.d.waiting))
        if self.n in self.at:
            self.at.pop(self.n)()
        if not list(self.queue.glob("*.md")) or self.n >= self.most:
            self.d.status = "stopped"

    def lane(self, name, brief):
        d = self.tmp / ("lane-" + name)
        (d / "legs").mkdir(parents=True, exist_ok=True)
        (d / "route.json").write_text(json.dumps({"brief": brief}))
        return d / "all.state"

    def leg(self, name, brief, *extra, holds=True, cmd=None):
        """A run of lane `name`; returns when it holds the slot, or stands in line."""
        state = self.lane(name, brief)
        n = len(heavy_leg.read_waiters(self.lock))
        p = subprocess.Popen([sys.executable, str(ROOT / "scripts" / "heavy_leg.py"), "run", "--state", str(state), "--lock", str(self.lock),
                              "--lock-wait", "60", "--queue-state", str(self.tmp / "leg-state.json"), "--queue-dir",
                              str(self.tmp / "leg-queue"), "--poll", "0.02", "--gate-poll", "0.1", *extra, "--",
                              *(cmd or [sys.executable, "-c", RUN, str(self.tmp / ("end-" + name))])],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.procs.append(p)
        if holds:
            until(lambda: '"running"' in (state.read_text() if state.exists() else ""), name + " runs")
        else:
            until(lambda: len(heavy_leg.read_waiters(self.lock)) == n + 1, name + " in line")
        return p

    def end(self, name, p):
        (self.tmp / ("end-" + name)).write_text("")
        p.wait(20)

    def rec(self):
        return self.state().get("test_turn") or {}

    def waited(self):
        """The sleeps in which the first brief had run and the second was held."""
        return [w for f, s, w in self.seen if f and w and "test turn" in w]

    def close(self):
        for p in self.procs:
            if p.poll() is None:
                p.terminate()
        for f in self.tmp.glob("lane-*/all.state"):
            try:
                os.killpg(json.loads(f.read_text())["pgid"], signal.SIGKILL)
            except (OSError, ValueError, KeyError, TypeError):
                pass
        for p in self.procs:
            p.wait(20)


class S(Slot, Daemon):
    """The pause tests' queue (its routes pass), with a test slot."""

    def __init__(self, tmp_path, monkeypatch, codes=()):
        super().__init__(tmp_path, monkeypatch, exit_codes=codes)
        self.slot(tmp_path, monkeypatch)

    def run(self, d=None):
        if d is not None:
            d._run_route, d.start_running = self.d._run_route, True
            d.config.update(cooldown_seconds=0)
            self.d = d
        self.d.run_loop()
        return self.d

    def brief(self, name, body=""):
        self.queue.mkdir(parents=True, exist_ok=True)
        p = self.queue / name
        p.write_text(f"#!queue repo=r\n\n# {name}\n{body}\n")
        return p


class P(Slot, T):
    """The queue of the timeout tests (its builds run out of time, or go red with the real records), with a test slot."""

    def __init__(self, tmp_path, monkeypatch):
        super().__init__(tmp_path, monkeypatch)
        self.slot(tmp_path, monkeypatch)
        self.state_file, self.most = queue_daemon.QUEUE_STATE, 12


@pytest.fixture
def s(tmp_path, monkeypatch):
    x = S(tmp_path, monkeypatch)
    yield x
    x.close()


@pytest.fixture
def p(tmp_path, monkeypatch):
    x = P(tmp_path, monkeypatch)
    yield x
    x.close()


def two(s, second=PLAIN):
    """A route ends (`000first`), `second` is next."""
    s.brief("0000first.md")
    s.brief(second)


FIRST = "0000first.md"


# ── TT1 · it holds the slot ──────────────────────────────────────────────────────────────────────────────────────────
def test_tt1_the_next_brief_waits_for_the_turn_and_fires_after_it(s, capsys):
    two(s)
    p = s.leg("SF", SAFE)
    s.at[5] = lambda: s.end("SF", p)
    s.run()
    assert s.fired == [FIRST, PLAIN]
    assert len(s.waited()) == 5, s.seen
    assert all(w.startswith(f"{PLAIN} waits for the test turn of 0000000sf1-sign, since ") for w in s.waited())
    assert all(st in ("running",) for _, st, _ in s.seen[:-1])
    out = capsys.readouterr().out
    assert out.count("one turn, then the queue goes on") == 1 and "test turn: the turn has ended" in out
    assert s.state()["waiting"] is None and s.d.paused_reason is None


def test_tt1_the_status_line_says_it_and_no_route_is_live(s, capsys):
    two(s)
    s.leg("SF", SAFE)
    got = {}

    def look():
        got["st"] = s.state()
        got["phase"] = heavy_leg.daemon_phase(s.state_file)
        capsys.readouterr()
        queue_daemon.main(["status"])
        got["line"] = capsys.readouterr().out.splitlines()[0]
        got["json"] = s.state()
        s.d.status = "stopped"
    s.at[2] = look
    s.run()
    since = datetime.fromisoformat(got["st"]["test_turn"]["since"]).strftime("%H:%M")
    assert f"| waiting: {PLAIN} waits for the test turn of 0000000sf1-sign, since {since}" in got["line"], got["line"]
    assert "daemon_status=running paused_reason=-" in got["line"]
    assert got["st"]["current_batch"] is None and got["phase"][0] == "idle", got["phase"]      # nothing holds the turn's own runs
    assert not queue_daemon.pause_notice_file().exists()
    assert got["json"]["test_turn"] == got["st"]["test_turn"] and got["json"]["waiting"] == got["st"]["waiting"]     # TT11


def test_tt1_before_the_first_route_nothing_waits(s):
    s.brief(PLAIN)
    s.leg("SF", SAFE)
    s.run()
    assert s.fired == [PLAIN] and not s.waited()


# ── TT2 · it is next in line ─────────────────────────────────────────────────────────────────────────────────────────
def test_tt2_next_in_line_behind_another_run(s):
    two(s)
    n = s.leg("N", "00n-normal.md")
    p = s.leg("SF", SAFE, holds=False)
    s.at[3] = lambda: (s.end("N", n), until(lambda: '"running"' in s.lane("SF", SAFE).read_text(), "SF runs"))
    s.at[6] = lambda: s.end("SF", p)
    s.run()
    assert s.fired == [FIRST, PLAIN] and len(s.waited()) == 6, s.seen


def test_tt2_the_run_before_it_is_stuck(s):
    two(s)
    s.leg("N", "00n-normal.md")
    s.leg("SF", SAFE, holds=False)
    s.at[2] = lambda: setattr(s, "ahead", SILENT + 60)
    s.run()
    assert s.fired == [FIRST, PLAIN] and len(s.waited()) == 2


# ── TT3 · one turn, never two in a row ───────────────────────────────────────────────────────────────────────────────
def test_tt3_a_second_bundle_takes_the_slot_at_once_and_gets_no_wait(s):
    two(s)
    p = s.leg("SF", SAFE)
    s.leg("TK", SAFE2, holds=False)
    s.at[3] = lambda: (s.end("SF", p), until(lambda: '"running"' in s.lane("TK", SAFE2).read_text(), "TK runs"))
    s.run()
    assert s.fired == [FIRST, PLAIN] and len(s.waited()) == 3, s.seen


def test_tt3_the_same_bundle_again_gets_no_second_wait(s):
    two(s)
    p = s.leg("SF", SAFE)

    def again():
        s.end("SF", p)
        (s.tmp / "end-SF").unlink()
        s.lane("SF", SAFE).unlink()
        s.leg("SF", SAFE)
    s.at[3] = again
    s.run()
    assert s.fired == [FIRST, PLAIN] and len(s.waited()) == 3, s.seen


def test_tt3_after_the_next_route_there_is_a_turn_again(s):
    two(s)
    s.brief("00b-plain.md")
    p = s.leg("SF", SAFE)
    q = s.leg("TK", SAFE2, holds=False)
    s.at[2] = lambda: (s.end("SF", p), until(lambda: '"running"' in s.lane("TK", SAFE2).read_text(), "TK runs"))
    s.at[4] = lambda: s.end("TK", q)
    s.run()
    assert s.fired == [FIRST, PLAIN, "00b-plain.md"]
    assert [("sf1" in w, "tk2" in w) for w in s.waited()] == [(True, False)] * 2 + [(False, True)] * 2, s.seen


def test_tt3_a_brief_refused_before_the_fire_brings_no_new_turn(s):
    two(s)
    s.brief("00b-plain.md")
    p = s.leg("SF", SAFE)
    s.leg("TK", SAFE2, holds=False)
    s.at[2] = lambda: (s.end("SF", p), until(lambda: '"running"' in s.lane("TK", SAFE2).read_text(), "TK runs"))
    s.d.config["stop_on_failure"] = False
    route = s.d._run_route

    def refused(cmd, name, log_path):
        code = route(cmd, name, log_path)
        if name != PLAIN:
            return code
        (s.orch / "state.json").write_text(json.dumps({"failed": [{"batch_file": name, "started": datetime.now().isoformat(),
                                           "status": "failed", "gate_outcome": None, "error": queue_daemon.PREFIRE_REFUSED + ": A1"}]}))
        return 1
    s.d._run_route = refused
    s.run()
    assert s.fired == [FIRST, PLAIN, "00b-plain.md"] and len(s.waited()) == 2, s.seen


# ── TT4 · the end in time ────────────────────────────────────────────────────────────────────────────────────────────
def test_tt4_the_queue_goes_on_when_the_time_is_over(s):
    two(s)
    s.leg("SF", SAFE)

    def writes(at):
        (s.tmp / "lane-SF" / "legs" / "pins.log").write_text("x")
        os.utime(s.tmp / "lane-SF" / "legs" / "pins.log", (time.time() + at,) * 2)
    for i, at in enumerate((600, 1200, CAP - 20, CAP + 10), 1):             # the turn goes on writing
        s.at[i] = lambda at=at: (setattr(s, "ahead", at), writes(at))
    s.run()
    assert s.fired == [FIRST, PLAIN] and len(s.waited()) == 4, s.seen


def test_tt4_the_time_runs_from_the_routes_end(s):
    s.brief(FIRST)
    s.leg("SF", SAFE)
    s.at[1] = lambda: (s.brief(PLAIN), setattr(s, "ahead", CAP + 60))       # the queue was empty for half an hour
    s.run()
    assert s.fired == [FIRST, PLAIN] and not s.waited(), s.seen


def test_tt4_the_numbers():
    st = queue_daemon.slot_turn_module()
    assert (st.CAP_S, st.SILENT_S) == (CAP, SILENT) and st.START_S <= 120
    rec = {"state": "due", "at": "2026-12-24T19:00:00"}
    end = datetime(2026, 12, 24, 19).timestamp()
    slot = {"holders": [{"pid": 7, "state": "/x", "bundle": "b", "safety": True, "alive": True, "own_lock": False, "last": None}], "line": []}
    for now, waits in ((0, True), (CAP - 1, True), (CAP, False), (-3600, False)):       # a clock set back: no wait
        assert bool(st.judge(rec, slot, end + now)[1]) is waits, now
    got, said = st.judge(rec, slot, end + 600)
    assert said == "waits for the test turn of b, since 19:10 (goes on at 19:30 at the latest)"
    assert got["until"] == "2026-12-24T19:30:00"


# ── TT5 · it gives way at once ───────────────────────────────────────────────────────────────────────────────────────
def test_tt5_a_killed_run_whose_child_still_holds_the_slot(s):
    two(s)
    p = s.leg("SF", SAFE)
    s.at[2] = lambda: (p.kill(), p.wait(20))
    s.run()
    assert s.fired == [FIRST, PLAIN] and len(s.waited()) == 2, s.seen
    assert heavy_leg.take_lock(s.lock, 0) is None                           # its child still has the lock
    assert heavy_leg.lock_holders(s.lock) in ([p.pid], [])                  # named by a dead pid, or (another pid namespace) by none


def test_tt5_it_writes_nothing(s, capsys):
    two(s)
    s.leg("SF", SAFE)
    s.at[2] = lambda: setattr(s, "ahead", SILENT - 60)
    s.at[4] = lambda: setattr(s, "ahead", SILENT + 90)
    s.run()
    assert s.fired == [FIRST, PLAIN] and len(s.waited()) == 4, s.seen
    assert "it has written nothing for 16 min" in capsys.readouterr().out


def test_tt5_silence_before_the_routes_end_does_not_count(s):
    two(s)
    p = s.leg("SF", SAFE)
    for f in (s.tmp / "lane-SF").rglob("*"):
        os.utime(f, (time.time() - 3000,) * 2)
    s.at[3] = lambda: s.end("SF", p)
    s.run()
    assert s.fired == [FIRST, PLAIN] and len(s.waited()) == 3, s.seen


def test_tt5_it_waits_for_its_own_lock(s, capsys):
    two(s)
    s.mp.setenv("HEAVY_LEG_SELF_LOCK", "off")            # a run of the older heavy_leg.py; since SLOT-SELF-LOCK-1 it goes on by itself
    inner = [sys.executable, str(ROOT / "scripts" / "heavy_leg.py"), "run", "--state", str(s.tmp / "lane-SF" / "legs" / "pins.state"),
             "--lock", str(s.lock), "--queue-state", str(s.tmp / "leg-state.json"), "--queue-dir", str(s.tmp / "leg-queue"), "--", "true"]
    s.leg("SF", SAFE, cmd=inner)
    until(lambda: heavy_leg.read_waiters(s.lock), "the inner run in line")
    s.run()
    assert s.fired == [FIRST, PLAIN] and not s.waited(), s.seen
    assert "it waits for its own lock" in capsys.readouterr().out


def test_tt5_a_run_that_does_not_take_the_free_slot(s):
    two(s)
    p = s.leg("N", "00n-normal.md")
    q = s.leg("SF", SAFE, holds=False)

    def freeze():
        os.kill(q.pid, signal.SIGSTOP)                                      # in line, alive, and it does not start
        s.end("N", p)
    s.at[1] = freeze
    s.at[3] = lambda: setattr(s, "ahead", s.ahead + 130)
    s.run()
    os.kill(q.pid, signal.SIGCONT)
    assert s.fired == [FIRST, PLAIN] and len(s.waited()) == 3, s.seen


def test_tt5_a_run_that_leaves_the_line(s):
    two(s)
    s.leg("N", "00n-normal.md")
    q = s.leg("SF", SAFE, holds=False)
    s.at[2] = lambda: (q.terminate(), q.wait(20))
    s.run()
    assert s.fired == [FIRST, PLAIN] and len(s.waited()) == 2, s.seen


# ── TT6 · nobody to wait for ─────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("who", ["empty", "normal", "parked", "gate", "seven-and-more"])
def test_tt6_no_wait(s, who):
    first, second = FIRST, PLAIN
    if who in ("normal", "seven-and-more"):              # before a normal brief such a turn counts since GATE-SLOT-TURN-1 (GT3)
        first, second = "0000000aa-first.md", "0000000zz-next.md"
        s.brief(first, "P2")
        s.brief(second, "P2")
    else:
        two(s)
    if who == "normal":
        s.leg("N", "00n-normal.md")
        s.leg("M", "00000m-orch.md", holds=False)
    elif who == "parked":
        s.leg("SF", SAFE, "--priority", "parked", "--at", "2026-12-24T12:00:00-05:00")
    elif who == "gate":
        s.leg("SF", SAFE, "--gate-call", "full-gate")
    elif who == "seven-and-more":
        s.leg("X", "00000000x-eight.md")
    s.run()
    assert s.fired == [first, second] and not s.waited(), s.seen


# ── TT7 · a P0 / P1 safety repair is first in the queue ──────────────────────────────────────────────────────────────
@pytest.mark.parametrize("body, held", [
    ("## Bug rows: X-1 (P1 safety)", True), ("## Bug rows: X-1 (P0 safety), X-2 (P2)", False), ("repairs what route 341 (P0) left", True),
    ("## Micro-fire trigger: P1-safety — a wrong dose", True), ("## Micro-fire trigger: **P0**-safety — a wrong dose", False),
    ("no word of it", True), ("proposed P2 safety", True)])
def test_tt7_a_safety_brief(s, body, held):
    two(s, "0000000zz-next.md")
    (s.queue / FIRST).rename(s.queue / "0000000aa-first.md")
    s.brief("0000000zz-next.md", body)
    p = s.leg("SF", SAFE)
    s.at[2] = lambda: s.end("SF", p)
    s.run()
    assert s.fired == ["0000000aa-first.md", "0000000zz-next.md"] and bool(s.waited()) is held, s.seen


def test_tt7_a_p0_brief_that_comes_in_the_wait_fires_at_once(s, capsys):
    two(s)
    p = s.leg("SF", SAFE)
    s.at[3] = lambda: s.brief("0000000p0-repair.md", "## Micro-fire trigger: P0-safety — a wrong dose")
    s.at[5] = lambda: s.end("SF", p)
    s.run()
    assert s.fired == [FIRST, "0000000p0-repair.md", PLAIN], s.fired
    assert [len(f) for f, _, w in s.seen if w] == [1, 1, 1, 2, 2], s.seen   # its own end gives the turn after it
    assert "0000000p0-repair.md is a P0" in capsys.readouterr().out


def test_tt7_a_named_p0_trigger_is_not_held(s):
    two(s)
    s.brief(PLAIN, "## Micro-fire trigger: P0-infra — the queue\n")
    s.leg("SF", SAFE)
    s.run()
    assert s.fired == [FIRST, PLAIN] and not s.waited()


# ── TT8 · a restart ──────────────────────────────────────────────────────────────────────────────────────────────────
def _stopped_in_the_wait(s):
    two(s)
    p = s.leg("SF", SAFE)
    s.at[3] = lambda: setattr(s.d, "status", "stopped")
    s.run()
    assert s.fired == [FIRST] and s.rec()["state"] == "waiting", s.rec()
    return p, s.rec()


def test_tt8_a_restart_in_the_wait_goes_on_with_the_same_turn(s):
    p, before = _stopped_in_the_wait(s)
    s.seen.clear()
    s.at[s.n + 3] = lambda: (s.at.update(rec=s.rec()), s.end("SF", p))
    s.run(queue_daemon.QueueDaemon())
    assert s.fired == [FIRST, PLAIN] and len(s.waited()) == 3, s.seen
    kept = s.at["rec"]
    assert {k: kept[k] for k in ("since", "until", "pid", "at")} == {k: before[k] for k in ("since", "until", "pid", "at")}


def test_tt8_a_restart_adds_no_time(s):
    _stopped_in_the_wait(s)
    s.ahead = CAP + 1
    s.seen.clear()
    s.run(queue_daemon.QueueDaemon())
    assert s.fired == [FIRST, PLAIN] and not s.waited()


def test_tt8_a_restart_after_the_turn_gives_no_second_one(s):
    p, _ = _stopped_in_the_wait(s)
    d = queue_daemon.QueueDaemon()
    d.is_daemon, d.status = True, "running"
    s.end("SF", p)
    assert d._test_turn_step(s.queue / PLAIN) is False and s.rec()["state"] == "spent"
    s.leg("TK", SAFE2)
    s.seen.clear()
    s.run(queue_daemon.QueueDaemon())
    assert s.fired == [FIRST, PLAIN] and not s.waited(), s.seen


# ── TT9 · pause, stop, KILL ──────────────────────────────────────────────────────────────────────────────────────────
def test_tt9_a_pause_in_the_wait_holds_and_a_resume_adds_no_time(s):
    two(s)
    s.leg("SF", SAFE)
    s.at[2] = lambda: s.d.pause()
    s.at[6] = lambda: (setattr(s, "ahead", CAP + 1), s.d.resume())
    s.run()
    assert s.fired == [FIRST, PLAIN], s.fired
    assert [st for _, st, _ in s.seen[:6]] == ["running"] * 2 + ["paused"] * 4, s.seen
    assert not s.seen[6:] or "test turn" not in str(s.seen[6][2])


def test_tt9_paused_it_is_not_said_to_wait(s, capsys):
    two(s)
    s.leg("SF", SAFE)
    got = []

    def look():
        capsys.readouterr()
        queue_daemon.main(["status"])
        got.append(capsys.readouterr().out.splitlines()[0])
        s.d.status = "stopped"
    s.at[2] = lambda: s.d.pause("operator")
    s.at[4] = look
    s.run()
    assert "daemon_status=paused paused_reason=operator" in got[0] and "waiting:" not in got[0]
    assert s.fired == [FIRST]


def test_tt9_kill_in_the_wait(s):
    two(s)
    p = s.leg("SF", SAFE)
    s.at[2] = lambda: queue_daemon.kill_file().write_text("stop")
    s.at[4] = lambda: s.end("SF", p)
    s.most = 8
    s.run()
    assert s.fired == [FIRST] and "KILL" in str(s.seen[-1][2]).upper(), s.seen


# ── TT10 · what cannot be read ───────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("bad", [{"state": "due"}, {"state": "due", "at": "never"}, {"state": "waiting", "at": "NOW"}, {"state": 5}, [1], "x",
                                 {"state": "due", "at": "2099-01-01T00:00:00"}])
def test_tt10_a_damaged_record(s, bad):
    s.brief(PLAIN)
    s.leg("SF", SAFE)
    if isinstance(bad, dict) and bad.get("at") == "NOW":
        bad = {**bad, "at": datetime.now().isoformat()}
    s.state_file.write_text(json.dumps({"test_turn": bad}))
    s.run(queue_daemon.QueueDaemon())
    assert s.fired == [PLAIN] and not [w for *_, w in s.seen if w]


@pytest.mark.parametrize("how", ["state", "route", "hang", "raise", "no-line-folder"])
def test_tt10_a_slot_that_cannot_be_read(s, how, monkeypatch, capsys):
    two(s)
    st = queue_daemon.slot_turn_module()
    if how in ("state", "route"):
        s.leg("SF", SAFE)
        (s.tmp / "lane-SF" / ("all.state" if how == "state" else "route.json")).write_text("{no json")
    elif how == "hang":
        monkeypatch.setattr(queue_daemon, "TEST_TURN_READ_S", 0.05)
        monkeypatch.setattr(st, "read_slot", lambda *a: time.sleep(1))
    elif how == "raise":
        monkeypatch.setattr(st, "read_slot", lambda *a: 1 / 0)
    if how == "state":                                                      # the lane's brief still names it: held, until it ends
        s.at[2] = lambda: s.end("SF", s.procs[0])
    s.run()
    assert s.fired == [FIRST, PLAIN] and len(s.waited()) == (2 if how == "state" else 0), s.seen
    if how in ("hang", "raise"):
        assert "the queue goes on with " + PLAIN in capsys.readouterr().out


# ── TT11 · whose record, whose slot, off ─────────────────────────────────────────────────────────────────────────────
def test_tt11_the_slot_is_below_the_modules_own_folder(s):
    assert queue_daemon.slot_lock_path() == s.lock
    live = Path(__import__("pwd").getpwuid(os.getuid()).pw_dir) / "_eos"
    assert live not in queue_daemon.slot_lock_path().parents
    real = queue_daemon.slot_lock_path().relative_to(s.tmp)
    assert Path.home() / real == heavy_leg.HEAVY_LOCK_DEFAULT


def test_tt11_a_cli_save_keeps_the_daemons_record(s):
    p, before = _stopped_in_the_wait(s)
    cli = queue_daemon.QueueDaemon()
    cli.test_turn = {"state": "due", "at": "2026-01-01T00:00:00"}
    cli._save_state()
    assert s.rec() == before and "test_turn" in queue_daemon.DAEMON_OWNED_KEYS
    s.end("SF", p)


@pytest.mark.parametrize("off", ["env", "file"])
def test_tt11_off(s, off, monkeypatch):
    two(s)
    s.leg("SF", SAFE)
    if off == "env":
        monkeypatch.setenv("ORCH_TEST_TURN", "off")
    else:
        s.at[2] = lambda: (s.orch / "state" / "test-turn.off").write_text("")
    s.run()
    assert s.fired == [FIRST, PLAIN] and len(s.waited()) == (0 if off == "env" else 2), s.seen


def test_tt11_the_red_main_repair_is_not_held(s):
    s.brief(PLAIN)
    s.leg("SF", SAFE)
    s.d.is_daemon, s.d.status, s.d.red_lane = True, "running", PLAIN
    s.d.test_turn = {"state": "due", "at": datetime.now().isoformat()}
    assert s.d._test_turn_step(s.queue / PLAIN) is False
    s.d.red_lane = None
    assert s.d._test_turn_step(s.queue / PLAIN) is True


# ── TT12 · the moment of the look ────────────────────────────────────────────────────────────────────────────────────
def test_tt12_it_takes_the_slot_between_the_two_reads(s, monkeypatch):
    two(s)
    n = s.leg("N", "00n-normal.md")
    p = s.leg("SF", SAFE, holds=False)
    st = queue_daemon.slot_turn_module()
    holders = st.lock_holders
    done = []

    def late(lock, *a):
        if s.n == 2 and not done:                                           # the line has been read; now the slot changes hands
            done.append(1)
            s.end("N", n)
            until(lambda: '"running"' in s.lane("SF", SAFE).read_text(), "SF runs")
        return holders(lock, *a)
    monkeypatch.setattr(st, "lock_holders", late)
    s.at[5] = lambda: s.end("SF", p)
    s.run()
    assert done and s.fired == [FIRST, PLAIN] and len(s.waited()) == 5, s.seen


# ── TT13 · beside the parks (TP1, QS-1) ──────────────────────────────────────────────────────────────────────────────
def test_tt13_after_a_build_that_ran_out_of_time(p, capsys):
    p.two()
    q = p.leg("SF", SAFE)
    p.at[2] = lambda: (capsys.readouterr(), queue_daemon.main(["status"]), p.at.update(line=capsys.readouterr().out.splitlines()[0]))
    p.at[4] = lambda: p.end("SF", q)
    d = p.run()
    assert p.fired == [LC1, "00z-next.md"] and d.paused_reason is None and len(p.waited()) == 4, (p.seen, d.paused_reason)
    assert p.at["line"].index(LC1) < p.at["line"].index("waiting: 00z-next.md waits for the test turn of 0000000sf1-sign"), p.at["line"]
    assert (p.queue / "held" / "parked" / LC1).exists() and "ran out of time" in p.reason()


def test_tt13_a_turn_between_two_timeouts_does_not_end_the_row(p):
    second = "00y-second.md"
    p.two()
    p.brief(second, ["src/y.ts"])
    p.out_of_time(second)
    q = p.leg("SF", SAFE)
    p.leg("TK", SAFE2, holds=False)
    p.at[2] = lambda: (p.end("SF", q), until(lambda: '"running"' in p.lane("TK", SAFE2).read_text(), "TK runs"))
    d = p.run()
    assert p.fired == [LC1, second] and d.paused_reason == f"stop-on-failure:{second}", (p.fired, d.paused_reason)
    assert len(p.waited()) == 2 and not [w for _, st, w in p.seen if st == "paused" and w], p.seen      # paused: nothing waits, nothing fires


@pytest.mark.parametrize("error, parks", [(None, True), ("FAIL(product) — unit: not readable", False)])
def test_tt13_after_a_safety_red(p, error, parks):
    first = "0000000aa-first.md"
    p.brief(first, ["src/a.ts"])
    p.brief("00x-shares.md", ["src/a.ts"])                                  # held by the park: it is neither fired nor waited for
    p.brief("00z-next.md", ["src/z.ts"])
    p.patch[first] = RED if parks else {**RED, "error": error}
    q = p.leg("SF", SAFE)
    p.at[3] = lambda: p.end("SF", q)
    d = p.run()
    if parks:
        assert p.fired == [first, "00z-next.md"] and d.paused_reason is None and (p.queue / "held" / "parked" / first).exists()
        assert [w.split()[0] for w in p.waited()] == ["00z-next.md"] * 3, p.seen
    else:
        assert p.fired == [first] and d.paused_reason == f"safety-red:{first}" and not p.waited(), (p.fired, d.paused_reason)


# ── TT14 · the slot or its line cannot be read ───────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("how, says", [("no-lock", "FileNotFoundError"), ("line-shut", "PermissionError"), ("line-broken", "99.json in its line"),
                                       ("line-is-a-file", "NotADirectoryError")])
def test_tt14_the_queue_goes_on_and_says_so(s, how, says, capsys):
    two(s)
    line = heavy_leg.waiters_dir(s.lock)
    if how != "no-lock":
        s.lock.write_text("")
    if how in ("line-shut", "line-broken"):
        line.mkdir()
    if how == "line-broken":
        (line / "99.json").write_text('{"pid": ')
    elif how == "line-is-a-file":
        line.write_text("")
    elif how == "line-shut":
        line.chmod(0)
    try:
        s.run()
    finally:
        if how == "line-shut":
            line.chmod(0o755)
    out = capsys.readouterr().out
    assert s.fired == [FIRST, PLAIN] and not s.waited()
    said = [x for x in out.splitlines() if "test turn: the test slot" in x]
    assert len(said) == 1 and says in said[0] and "the queue goes on with " + PLAIN in said[0], out


def test_tt14_a_broken_file_beside_a_running_turn_does_not_hide_it(s):
    two(s)
    q = s.leg("SF", SAFE)
    (heavy_leg.waiters_dir(s.lock) / "99.json").write_text("{")
    s.at[2] = lambda: s.end("SF", q)
    s.run()
    assert s.fired == [FIRST, PLAIN] and len(s.waited()) == 2


def test_tt14_a_slot_nobody_uses_is_no_fault(s, capsys):
    two(s)
    s.lock.write_text("")
    s.run()
    assert s.fired == [FIRST, PLAIN] and "test turn" not in capsys.readouterr().out


# ── TT15 · the nightly at 02:30 ──────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("minutes, waits", [(10, 5), (40, 2)])
def test_tt15_the_nightly_in_the_middle_of_a_wait(s, monkeypatch, minutes, waits):
    two(s)
    clock, ran = [datetime(2026, 12, 25, 2, 29)], []
    monkeypatch.setattr(queue_daemon, "full_gate_schedule", lambda: {"r": (2, 30, "02:30")})
    monkeypatch.setattr(queue_daemon, "FULL_GATE_CLOCK", lambda: clock[0])

    def nightly(repo, hhmm):
        ran.append((s.n, list(s.fired)))
        s.ahead += minutes * 60
        return 0
    s.d._run_full_gate = nightly
    q = s.leg("SF", SAFE)
    s.at[2] = lambda: clock.__setitem__(0, datetime(2026, 12, 25, 2, 30))

    def writes():                                                           # its runs waited for the nightly and go on now
        f = s.tmp / "lane-SF" / "legs" / "pins.log"
        f.write_text("x")
        os.utime(f, (time.time() + s.ahead,) * 2)
    s.at[3] = writes
    s.at[5] = lambda: s.end("SF", q)
    s.run()
    assert ran == [(2, [FIRST])], ran                                       # at once, once, before the next route
    assert s.fired == [FIRST, PLAIN] and len(s.waited()) == waits, s.seen


# ── TT16 · one truth with heavy_leg.py ───────────────────────────────────────────────────────────────────────────────
def test_tt16_the_rules_are_the_same():
    st = queue_daemon.slot_turn_module()
    assert st.SAFETY_BRIEF.pattern == heavy_leg.SAFETY_BRIEF.pattern == queue_daemon.SAFETY_TIER.pattern
    assert st.LINE_SILENT_S == heavy_leg.SILENT_S


def test_tt16_the_same_holder_the_same_line_the_same_brief(s):
    st = queue_daemon.slot_turn_module()
    s.leg("N", "00n-normal.md")
    for name, brief, more in (("A", "00a-x.md", ()), ("B", "00000b-x.md", ("--priority", "refill")), ("SF", SAFE, ()), ("TK", SAFE2, ())):
        s.leg(name, brief, *more, holds=False)
    mine, slot = st.in_line(s.lock)[0], st.read_slot(s.lock)
    assert [w["pid"] for w in mine] == [w["pid"] for w in sorted(heavy_leg.read_waiters(s.lock), key=lambda w: heavy_leg.line_key(w, False))]
    assert [Path(w["state"]).parent.name for w in mine] == ["lane-SF", "lane-TK", "lane-A", "lane-B"]
    assert [h["pid"] for h in slot["holders"]] == heavy_leg.lock_holders(s.lock) == st.lock_holders(s.lock) == [s.procs[0].pid]
    for x in slot["holders"] + slot["line"]:
        assert Path(heavy_leg.lane_brief(Path(x["state"]))).stem == x["bundle"], x
        assert x["safety"] is (heavy_leg.line_priority("normal", Path(x["state"])) == "safety")


def test_tt16_ended_and_silent_runs_hold_nobody_and_nothing_is_cleared(s):
    st, lock = queue_daemon.slot_turn_module(), s.tmp / "still.lock"          # a line nobody else reads
    lock.write_text("")
    folder = heavy_leg.waiters_dir(lock)
    folder.mkdir()
    dead = subprocess.Popen(["true"])
    dead.wait()
    for name, pid in (("1.json", dead.pid), ("2.json", os.getpid())):
        (folder / name).write_text(json.dumps({"pid": pid, "priority": "safety", "since": 1, "line": 1, "state": "/x"}))
    os.utime(folder / "2.json", (time.time() - 90,) * 2)                    # alive, and silent for more than a minute
    assert st.read_slot(lock) == {"holders": [], "line": [], "unread": ""}
    assert sorted(f.name for f in folder.iterdir()) == ["1.json", "2.json"]
    assert heavy_leg.read_waiters(lock) == []                               # the same answer
    os.utime(folder / "2.json")
    assert [w["pid"] for w in st.in_line(lock)[0]] == [os.getpid()] == [w["pid"] for w in heavy_leg.read_waiters(lock)]


def test_tt16_an_ended_process_that_is_still_listed_is_not_alive():
    st = queue_daemon.slot_turn_module()
    p = subprocess.Popen(["true"])
    until(lambda: not st.alive(p.pid), "ended")                             # not waited for: a zombie
    assert st.alive(os.getpid())
    p.wait()
    q = subprocess.Popen(["sleep", "5"])
    assert os.getpid() in st.parents(q.pid) == heavy_leg._ancestors(q.pid)[1:]
    q.kill()
    q.wait()
