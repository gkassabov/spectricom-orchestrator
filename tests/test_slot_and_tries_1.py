# filename: tests/test_slot_and_tries_1.py
"""SLOT-AND-TRIES-BUNDLE-1 (S7-CORE-99 Lane OR101; Kanban 2634, 2637, 2639, 2640; George 2026-12-25 20:31 ET Q98-44, Q98-45, D-1).

  GT (GATE-SLOT-TURN-1)        one turn between two builds, before a P1 too, within the cap; only a P0 goes first; before a normal brief
                               every cleared bundle's turn counts, before a safety repair only a safety one
  SL (SLOT-SELF-LOCK-1)        a run that asks for the lock its own turn holds says so and goes on; two runs of one turn go one after
                               the other; anybody else's lock is waited for
  NV (NO-VERDICT-NO-ATTEMPT-1) no slot, a time limit, a signal: exit 3 and no try; anything of a red that was seen is a red; one
                               press of finish.sh full at a time
  PS (PREVIEW-NO-SPIN-1)       every kind of fix in one go; the same brief on the same tree is not looked at twice after a red
The slot tests use the daemon's loop and the real heavy_leg.py of tests/test_test_turn_1.py; the finisher's a fake world. All in tmp_path."""
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(1, str(ROOT / "tests"))
sys.path.append(str(ROOT / "scripts"))
import finish_route as fr  # noqa: E402
import heavy_leg  # noqa: E402
import prefire  # noqa: E402
import queue_daemon  # noqa: E402
from test_finish_route_preview_drywhen_1 import CLEAN, go, w  # noqa: E402,F401
from test_lane_bootstrap_1 import lane as boot_lane, lb as lane_bootstrap, world  # noqa: E402,F401
from test_test_turn_1 import SAFE, SAFE2, S, two, until  # noqa: E402

P1 = ["0000000p%d-repair.md" % i for i in range(5)]


@pytest.fixture
def s(tmp_path, monkeypatch):
    x = S(tmp_path, monkeypatch)
    yield x
    x.close()


def urgent(s, n=4, last=None):
    for name in P1[:n]:
        s.brief(name, "(P1 safety)")
    if last:
        s.brief(*last)


# ── GT · builds and turns in turn ────────────────────────────────────────────────────────────────────────────────────
def held(s):
    """How many builds had run at each wait."""
    return sorted({len(f) for f, _, w in s.seen if w and "test turn" in w})


@pytest.mark.parametrize("body", ["(P1 safety)", "## Micro-fire trigger: P1-safety — a wrong dose\n"])
def test_gt1_one_turn_between_two_builds_of_a_p1_row(s, body, capsys):
    for name in P1:
        s.brief(name, body)
    p, q = s.leg("SF", SAFE), []
    s.at[3] = lambda: (s.end("SF", p), q.append(s.leg("TK", SAFE2)))                    # the next bundle takes the slot at once
    s.at[6] = lambda: s.end("TK", q[0])
    s.run()
    assert s.fired == P1 and held(s) == [1, 2] and len(s.waited()) == 6, s.seen          # build TURN build TURN build build build
    assert s.waited()[0].startswith(P1[1] + " waits for the test turn of 0000000sf1-sign")
    assert capsys.readouterr().out.count("one turn, then the queue goes on") == 2


def test_gt1_the_cap_in_time_holds_for_a_p1_too(s):
    urgent(s, 3)
    s.leg("SF", SAFE)                                                                  # it never ends
    s.at[2] = lambda: setattr(s, "ahead", s.ahead + 31 * 60)
    s.run()
    assert s.fired == P1[:3] and held(s) == [1], s.seen


@pytest.mark.parametrize("body", ["## Micro-fire trigger: P0-safety — a wrong dose\n", "## Bug rows: X-1 (P0)\n"])
def test_gt2_a_p0_is_never_held(s, body):
    for name in P1[:4]:
        s.brief(name, body)
    s.leg("SF", SAFE)
    s.run()
    assert s.fired == P1[:4] and not s.waited()


def test_gt2_a_brief_that_cannot_be_read_goes_first(tmp_path):
    st = queue_daemon.slot_turn_module()
    assert st.urgent(tmp_path / "gone.md") and st.urgent(tmp_path)
    (tmp_path / "a.md").write_text("## Micro-fire trigger: none — no P0 trigger\n")
    assert not st.urgent(tmp_path / "a.md", prefire.parse_microfire_trigger)


def test_gt3_a_normal_bundle_before_a_normal_brief(s):
    two(s)
    p = s.leg("N", "00n-normal.md")
    s.at[3] = lambda: s.end("N", p)
    s.run()
    assert len(s.waited()) == 3 and "test turn of 00n-normal" in s.waited()[0], s.seen


@pytest.mark.parametrize("body", ["proposed P2 safety", "(P1 safety)"])
def test_gt3_a_normal_bundle_never_before_a_safety_repair(s, body):
    for n in "abc":
        s.brief("0000000%s-x.md" % n, body)
    s.leg("N", "00n-normal.md")
    s.run()
    assert len(s.fired) == 3 and not s.waited(), s.seen


def test_gt3_a_single_run_of_a_tester_is_nobodys_turn(s):
    two(s)
    s.leg("IT", "")
    s.run()
    assert len(s.fired) == 2 and not s.waited()


# ── SL · the turn's own lock ─────────────────────────────────────────────────────────────────────────────────────────
def leg_argv(tmp, name, lock, *cmd, wait="1"):
    (tmp / "q").mkdir(exist_ok=True)
    (tmp / "st.json").write_text('{"current_batch": null}')
    return [sys.executable, str(ROOT / "scripts" / "heavy_leg.py"), "run", "--state", str(tmp / (name + ".state")), "--lock", str(lock),
            "--lock-wait", wait, "--poll", "0.05", "--gate-poll", "0.1", "--queue-state", str(tmp / "st.json"), "--queue-dir",
            str(tmp / "q"), "--", *cmd]


def test_sl1_a_run_inside_its_own_turn_goes_on_and_says_so(tmp_path):
    lock = tmp_path / "heavy.lock"
    r = subprocess.run(leg_argv(tmp_path, "all", lock, *leg_argv(tmp_path, "pins", lock, "true")), capture_output=True, text=True,
                       timeout=60)
    st = json.loads((tmp_path / "pins.state").read_text())
    outer = json.loads((tmp_path / "all.state").read_text())
    assert r.returncode == 0 and st["exit"] == 0, r.stdout
    assert "held by this turn itself" in r.stdout and st["lock"].startswith("%s (held by this turn itself, pid " % lock)
    assert outer["lock"].endswith("(taken)") and not heavy_leg.read_waiters(lock)
    assert heavy_leg.take_lock(lock, 0) is not None                 # free after it


def test_sl1_the_same_below_a_bare_flock_and_with_the_variable(tmp_path):
    lock = tmp_path / "heavy.lock"
    argv = leg_argv(tmp_path, "pins", lock, "true")
    i = argv.index("--lock")
    r = subprocess.run(["flock", str(lock), *argv[:i], *argv[i + 2:]], capture_output=True, text=True, timeout=60,
                       env=dict(os.environ, HEAVY_LOCK=str(lock)))
    assert r.returncode == 0 and "held by this turn itself" in r.stdout, r.stdout + r.stderr


def spans(tmp, names):
    return sorted(tuple(float((tmp / (n + e)).read_text()) for e in (".a", ".b")) for n in names)


def test_sl1_two_runs_of_one_turn_go_one_after_the_other(tmp_path):
    lock, names = tmp_path / "heavy.lock", ("one", "two", "three")
    legs = [leg_argv(tmp_path, n, lock, "bash", "-c", "date +%%s.%%N > %s; sleep 0.4; date +%%s.%%N > %s" % (tmp_path / (n + ".a"),
                                                                                                      tmp_path / (n + ".b")), wait="60")
            for n in names]
    turn = "import json, subprocess, sys\nps = [subprocess.Popen(c) for c in json.loads(sys.argv[1])]\nsys.exit(sum(p.wait() for p in ps))"
    r = subprocess.run(leg_argv(tmp_path, "all", lock, sys.executable, "-c", turn, json.dumps(legs)), capture_output=True, text=True, timeout=90)
    got = spans(tmp_path, names)
    assert r.returncode == 0 and all(b[0] >= a[1] for a, b in zip(got, got[1:])), got
    assert not list(tmp_path.glob("heavy.lock.own-*"))                  # the second lock's file is gone after the last


def test_sl1_the_second_run_is_refused_when_its_wait_is_over_and_a_run_below_a_run_goes_on(tmp_path):
    lock = tmp_path / "heavy.lock"
    slow, late = leg_argv(tmp_path, "slow", lock, "sleep", "3"), leg_argv(tmp_path, "late", lock, "true", wait="0.3")
    turn = "import json, subprocess, sys, time\na, b = map(json.loads, sys.argv[1:])\np = subprocess.Popen(a); time.sleep(1.2)\nr = subprocess.call(b); p.wait(); sys.exit(r)"
    r = subprocess.run(leg_argv(tmp_path, "all", lock, sys.executable, "-c", turn, json.dumps(slow), json.dumps(late)), capture_output=True, text=True, timeout=90)
    assert r.returncode == heavy_leg.EXIT_LOCK and "another run of the same turn has it" in r.stdout, r.stdout
    deep = leg_argv(tmp_path, "mid", lock, *leg_argv(tmp_path, "deep", lock, "true"))
    r = subprocess.run(leg_argv(tmp_path, "all", lock, *deep), capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and json.loads((tmp_path / "deep.state").read_text())["exit"] == 0, r.stdout


def test_sl1_a_child_that_lives_on_keeps_the_next_run_waiting(tmp_path):
    lock, pid = tmp_path / "heavy.lock", tmp_path / "pid"
    leaves = leg_argv(tmp_path, "one", lock, "bash", "-c", "sleep 30 & echo $! > %s" % pid)
    late = leg_argv(tmp_path, "two", lock, "true", wait="0.3")
    turn = "import json, subprocess, sys\na, b = map(json.loads, sys.argv[1:])\nsubprocess.call(a, stdout=subprocess.DEVNULL); sys.exit(subprocess.call(b))"
    try:
        r = subprocess.run(leg_argv(tmp_path, "all", lock, sys.executable, "-c", turn, json.dumps(leaves), json.dumps(late)), stdout=subprocess.DEVNULL, timeout=60)
    finally:
        os.kill(int(pid.read_text()), signal.SIGKILL)
    assert r.returncode == heavy_leg.EXIT_LOCK


def test_sl2_another_ones_lock_is_waited_for(tmp_path):
    lock = tmp_path / "heavy.lock"
    p = subprocess.Popen(["flock", str(lock), "sleep", "30"])
    try:
        until(lambda: heavy_leg.lock_holders(lock), "held")
        r = subprocess.run(leg_argv(tmp_path, "x", lock, "true", wait="0.3"), capture_output=True, text=True, timeout=60)
    finally:
        p.kill()
        p.wait()
    assert r.returncode == heavy_leg.EXIT_LOCK and "nothing run" in r.stdout and "itself" not in r.stdout


def test_sl3_off_it_waits_as_before(tmp_path):
    lock = tmp_path / "heavy.lock"
    r = subprocess.run(leg_argv(tmp_path, "all", lock, *leg_argv(tmp_path, "pins", lock, "true", wait="0.3")), capture_output=True,
                       text=True, timeout=60, env=dict(os.environ, HEAVY_LEG_SELF_LOCK="off"))
    assert r.returncode == heavy_leg.EXIT_LOCK and "itself" not in r.stdout


def test_sl4_the_other_refusals_stand(tmp_path):
    lock = tmp_path / "heavy.lock"
    inner = leg_argv(tmp_path, "pins", lock, "npx", "vitest", "related", "src/a.ts")
    r = subprocess.run(leg_argv(tmp_path, "all", lock, *inner), capture_output=True, text=True, timeout=60)
    assert r.returncode == heavy_leg.EXIT_U1 and "itself" not in r.stdout


def test_sl4_a_gate_holds_it_as_with_lock_held(tmp_path):
    lock = tmp_path / "heavy.lock"
    cfg, log = tmp_path / "c.yaml", tmp_path / "route.log"
    cfg.write_text("heavy_leg: {gate_phase: refuse}\n")
    log.write_text("x Pre-merge gate on b\n")
    inner = leg_argv(tmp_path, "pins", lock, "true")
    i = inner.index("--")
    inner[i:i] = ["--config", str(cfg), "--queue-state", str(tmp_path / "gate.json")]
    (tmp_path / "gate.json").write_text(json.dumps({"current_batch": {"file": "a.md", "log_file": str(log)}}))
    r = subprocess.run(leg_argv(tmp_path, "all", lock, *inner), capture_output=True, text=True, timeout=60)
    assert r.returncode == heavy_leg.EXIT_GATE_PHASE and "GATE PHASE" in r.stdout


# ── NV · the finisher ────────────────────────────────────────────────────────────────────────────────────────────────
NO_SLOT = "heavy_leg: REFUSED — /x/heavy.lock not taken within 7200s; nothing run\n"
GATE = "heavy_leg: REFUSED — GATE PHASE: still in a gate after 7200s (x); nothing run\n"
PARKED = "heavy_leg: REFUSED — PARKED LEG HELD: it is the nightly full gate's window; nothing run\n"
ORPHAN = "heavy_leg: REFUSED — HEAVY-LEG-ORPHAN-WAIT-1: the shell that started this leg (pid 3) is gone; nothing run\n"


@pytest.mark.parametrize("rc, out", [(4, NO_SLOT), (7, GATE), (5, PARKED), (10, ORPHAN), (124, "timed out after 3600s: x"), (-9, ""),
                                     (143, "collected 5 items"), (137, "")])
def test_nv1_a_leg_without_a_result_is_blocked(w, rc, out):  # noqa: F811
    tmp, env = w
    env.h["leg"] = (rc, out)
    code, said = go(tmp, env, "--dry")
    assert code == 3 and "⊘ step 1 legs: BLOCKED(environment) — leg red exit %d" % rc in said and "uses no try" in said, said
    assert env.kinds().count("leg") == 1                            # the RED leg, too: ended so it has not "failed as expected"


@pytest.mark.parametrize("rc, out", [(1, "1 failed, 4 passed"), (4, "ERROR: file or directory not found: x.py"), (5, "no tests ran"),
                                     (6, "heavy_leg: REFUSED — D-S7CORE70-04 U-1: a related run"), (2, "error: usage"),
                                     (124, "FAILED tests/test_a.py::test_x - assert 1 == 2"), (143, "Tests  2 failed | 3 passed (5)"),
                                     (124, "..F..."), (124, "tests/test_a.py ..F   [ 40%]"), (143, " × src/a.test.ts > a 5ms"), (-9, ".E"),
                                     (124, "src/a.ts(3,1): error TS2304: Cannot find name"), (137, "✖ 3 problems (3 errors, 0 warnings)"),
                                     (124, "Traceback (most recent call last):"), (143, "   ❌ a line"), (124, "TypeError: x is not a function")])
def test_nv2_what_was_judged_or_refused_for_itself_stays_a_red(w, rc, out):  # noqa: F811
    tmp, env = w
    env.h["leg"] = lambda argv: (1, "3 failed in 0.1s") if argv[2] == "false" else (rc, out)
    code, said = go(tmp, env, "--dry")
    assert code == 1 and "✗ step 1 legs: leg green exit %d" % rc in said, said


@pytest.mark.parametrize("cmd, rc", [("echo '..F.'; sleep 20", 1), ("echo ' FAIL  src/a.test.ts > a' >&2; sleep 20", 1), ("echo 'collected 5'; echo '..'; sleep 20", 3),
                                     ("sleep 20", 3)])
def test_nv2_what_was_said_before_the_time_limit_is_read(w, cmd, rc):  # noqa: F811
    tmp, env = w
    fake = env.run
    env.run = lambda kind, argv, cwd=None, timeout=None, log=None: fr.Env.run(env, kind, argv, cwd, 1, log) if kind == "leg" else fake(kind, argv, cwd, timeout, log)
    code, said = go(tmp, env, "--dry", legs=[{"name": "green", "cmd": cmd}])
    assert code == rc, said
    assert "timed out after 1s" in (tmp / "work" / "legs" / "green.log").read_text()


@pytest.mark.parametrize("name, age, rc", [("green.log", 0, 1), ("greensrv.log", 0, 1), ("red.log", 0, 3), ("green.log", 3600, 3)])
def test_nv2_the_lanes_own_log_of_that_leg_is_read(w, name, age, rc):  # noqa: F811
    tmp, env = w
    (tmp / "legs").mkdir()

    def leg(argv):
        if argv[2] == "false":
            return 1, "3 failed in 0.1s"
        (tmp / "legs" / name).write_text(" × src/a.test.ts > a\n")
        os.utime(tmp / "legs" / name, (time.time() - age,) * 2)
        return 124, "timed out"
    env.h["leg"] = leg
    code, said = go(tmp, env, "--dry")
    assert code == rc, said


def test_nv3_off_is_as_before(w, monkeypatch):  # noqa: F811
    monkeypatch.setenv("FINISH_NO_RESULT", "off")
    tmp, env = w
    env.h["leg"] = lambda argv: (1, "3 failed in 0.1s") if argv[2] == "false" else (4, NO_SLOT)
    code, said = go(tmp, env, "--dry")
    assert code == 1 and "✗ step 1 legs: leg green exit 4" in said


def test_nv4_the_boards_lock_and_the_quiet_window(w):  # noqa: F811
    tmp, env = w
    env.h["mint"] = (2, "lock not taken")
    code, said = go(tmp, env)
    assert code == 3 and env.kinds().count("mint") == 5 and "nothing minted" in said and "enqueue" not in env.kinds(), said
    env.enqueued = lambda orch: {"a": __import__("datetime").datetime.fromtimestamp(env.t + 10 ** 6).isoformat()}
    code, said = go(tmp, env)
    assert code == 3 and "⊘ step 5 mint: BLOCKED(environment) — a quiet window" in said, said


def test_nv4_after_the_mint_it_is_a_red_as_before(w):  # noqa: F811
    tmp, env = w
    env.newest_bump = lambda kdir: env.t + 10 ** 6
    code, said = go(tmp, env)
    assert code == 1 and "✗ step 6 wait" in said and "minted READY" in said, said


def test_nv5_the_exits_are_heavy_legs_own():
    assert fr._SLOT_RCS == (heavy_leg.EXIT_LOCK, heavy_leg.EXIT_NIGHTLY, heavy_leg.EXIT_GATE_PHASE, heavy_leg.EXIT_ORPHAN)
    assert heavy_leg.ORPHAN_RULE == "HEAVY-LEG-ORPHAN-WAIT-1"
    src = (ROOT / "scripts" / "heavy_leg.py").read_text()
    for said in ("REFUSED — %s not taken within %ds", "REFUSED — GATE PHASE: ", "REFUSED — PARKED LEG HELD: "):
        assert said in src
    assert 'print("heavy_leg: %s" % line, flush=True)' in src       # how it signs its lines; the finisher reads any `<name>_leg: `
    for line in (NO_SLOT, GATE, PARKED, ORPHAN):
        assert fr._SLOT_REFUSED.findall(line) == [line.strip()[len("heavy_leg: "):]]
        assert not fr._SLOT_REFUSED.findall("  " + line) and not fr._SLOT_REFUSED.findall(line.replace("heavy_leg", "pytest"))


@pytest.fixture
def full(world):  # noqa: F811
    """finish.sh full of a fresh lane, with a finisher that prints and ends as told."""
    assert lane_bootstrap.bootstrap("s7core91", "QX", "demo", copies=False, **world["kw"]) == 0
    d, orch = boot_lane(world), world["kw"]["orch_dir"]
    (orch / "scripts").mkdir(parents=True, exist_ok=True)
    (orch / "scripts" / "heavy_leg.py").write_text("")

    def run(rc, words="x"):
        end = "import os, signal; os.kill(os.getpid(), %d)" % -rc if rc < 0 else "sys.exit(%d)" % rc
        (orch / "scripts" / "finish_route.py").write_text("import sys\nprint(%r, flush=True)\n%s\n" % (words, end))
        return subprocess.run(["bash", str(d / "finish.sh"), "full"], capture_output=True, text=True).returncode
    run.dir = d
    return run


def test_nv6_only_judged_runs_are_counted(full):
    assert [full(3, "⊘ a"), full(4, "⊘ run lock"), full(-15), full(-9), full(3)] == [3, 4, 143, 137, 3]
    assert [full(1, "✗ step 4"), full(3), full(2), full(1)] == [1, 3, 2, 23]
    log = (full.dir / "finish.attempts").read_text()
    assert log.count(" ended without a result") == 6 and log.count(" start\n") == 2
    assert len(list(full.dir.glob("finish1.out.no-result-*"))) >= 1             # an earlier answer is kept


def test_nv6_a_run_whose_end_was_never_written(full):
    f = full.dir / "finish.attempts"
    f.write_text("2026-12-25 21:18:00 EST start\n")
    assert [full(1), full(1), full(1)] == [1, 1, 23]


def test_nv6_a_dead_run_that_had_come_to_a_red_counts(full):
    f = full.dir / "finish.attempts"
    f.write_text("2026-12-25 21:18:00 EST start\n")
    (full.dir / "finish1.out").write_text("· step 3 pin: ok\n✗ step 4 draft: x\n")
    assert [full(1), full(1)] == [1, 23]
    assert [full(-15, "✗ step 4 draft: x")] == [23]


# the real finisher with its own run lock; stand-ins for the brief check and the board (cases of Lane IT102)
DRIVER = """import os, sys, time
sys.path[:0] = [%r, %r, %r]
import finish_route as fr
from test_finish_route_preview_drywhen_1 import Fake
class E(Fake):
    def mint(self, argv):
        open(%r, "a").write("mint\\n")
        return super().mint(argv)
    def run(self, kind, argv, cwd=None, timeout=None, log=None):
        if kind == "draft" and os.environ.get("IT_SLOW"):
            open(%r, "w").write(str(os.getpid()))
            time.sleep(float(os.environ["IT_SLOW"]))
        if kind == "prefire-enqueue" and os.environ.get("IT_KILL"):
            os.kill(os.getpid(), 9)
        return super().run(kind, argv, cwd, timeout, log)
e = E()
e.h["leg"] = lambda argv: (1, "3 failed in 0.1s") if argv[2] == "false" else (0, "5 passed in 0.1s")
e.h["prefire-enqueue"] = (1, "=== b: 1 problem(s)\\n  \\u2022 A1 red\\n")
sys.exit(fr.main(sys.argv[1:], env=e))
"""


@pytest.fixture
def press(full, w, world, monkeypatch):  # noqa: F811
    monkeypatch.setenv("FINISH_STAGES", "off")
    d, orch, tmp = full.dir, world["kw"]["orch_dir"], w[0]
    (orch / "queue" / "done").mkdir(parents=True, exist_ok=True)
    log, pid, script = tmp / "mints", tmp / "pid", orch / "scripts" / "finish_route.py"
    script.write_text(DRIVER % (str(ROOT), str(ROOT / "tests"), str(ROOT / "scripts"), str(log), str(pid)))
    spec = dict(json.loads((tmp / "spec.json").read_text()), work=str(d / "finish"), orch_dir=str(orch))
    (d / "route.json").write_text(json.dumps(spec))
    dry = subprocess.run([sys.executable, str(script), str(d / "route.json"), "--dry"], capture_output=True, text=True)
    assert dry.returncode == 0, dry.stdout + dry.stderr

    def go_(wait=True, **env):
        p = subprocess.Popen(["bash", str(d / "finish.sh"), "full"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=dict(os.environ, **env))
        return p.wait(60) if wait else p
    go_.dir, go_.pid, go_.mints = d, pid, lambda: log.read_text().count("mint")
    return go_


@pytest.mark.parametrize("how, first", [({}, 1), ({"IT_KILL": "1"}, 137)])
def test_nv8_a_second_press_while_the_first_lives_is_refused_and_counts_nothing(press, how, first):
    a = press(False, IT_SLOW="2", **how)
    until(press.pid.exists, "the first run is in its brief check")
    before = (press.dir / "finish.attempts").read_text()
    assert press(**how) == 4 and press(**how) == 4 and (press.dir / "finish.attempts").read_text() == before
    assert a.wait(60) == first and [press(**how) for _ in range(3)] == [first, 23, 23]
    assert press.mints() == 2                                          # as with single presses: one mint a judged run, never a third


def test_nv8_the_script_is_dead_and_its_finisher_lives(press):
    a = press(False, IT_SLOW="3")
    until(press.pid.exists, "the first run is in its brief check")
    a.kill()
    a.wait()
    assert press() == 4
    until(lambda: not Path("/proc/%s" % press.pid.read_text()).exists(), "the finisher has ended", 30)
    assert [press(), press()] == [1, 23] and press.mints() == 2         # its red stands in its output: counted at the next press


def test_nv6_rows_once_minted_always_count(full):
    minted = "· step 5 mint: rows 1900 minted READY at 21:18:00"
    assert [full(-15, minted), full(3, minted), full(1)] == [143, 3, 23]
    (full.dir / "finish.attempts").write_text("2026-12-25 21:18:00 EST start\n")
    (full.dir / "finish1.out").write_text(minted + "\n")
    assert [full(1), full(1)] == [1, 23]


@pytest.mark.parametrize("final, counts", [
    ("FAIL(product) — unit: exit -9 (no summary)", False), ("FAIL(product) — sit: exit -15", False),
    ("FAIL(product) — build: exit -9 (src/a.ts: error TS2304)", True), ("FAIL(product) — unit: exit -9 (1 error)", True),
    ("FAIL(product) — sit: exit -15 (2 failed assertions; confirmed failing alone: a.test.ts)", True),
    ("FAIL(product) — unit: regression (REGRESSED against merge-base ab — newly-failing file(s): a.test.ts)", True),
    ("FAIL(product) — build: exit 2 | unit: exit -9", True), ("FAIL(product) — sit: exit 1 (x)", True)])
def test_nv7_a_gate_a_signal_ended_is_no_failed_attempt(tmp_path, monkeypatch, final, counts):
    from test_refire_cap_2 import World
    x = World(tmp_path, monkeypatch)
    x.brief("failed", "0000d3-x-1", [1389])
    x.log("0000d3-x-1", "20261209-230000", "🏁 FINAL STATUS: failed | gate: " + final + "\n")
    got = prefire.failed_attempts(x.brief("", "0000d3-x-1r", [1389]))
    assert bool(got["1389"]) is counts
    assert not counts and queue_daemon.KILLED_LEG.search(final) or counts        # the daemon's own reading of the same words


# ── PS · step 0 ──────────────────────────────────────────────────────────────────────────────────────────────────────
RED = "=== b: DRAFT ⛔ 2 problem(s)\n  • OPX-1 ❌ OPERABILITY — no Telemetry reason\n  • SITSTR ❌ sit/a.test.ts — pins a string\n"


@pytest.fixture
def g(w):  # noqa: F811
    """The finisher's fake world with a real repo, so that live main can be read."""
    tmp, env = w
    git(tmp / "repo", "init", "-q", "-b", "main")
    commit(tmp / "repo")
    env.h["preview"] = (1, RED)
    return tmp, env


def git(d, *a):
    d.mkdir(exist_ok=True)
    subprocess.run(["git", "-C", str(d), "-c", "user.email=t@t", "-c", "user.name=t", *a], check=True, capture_output=True)


def commit(d):
    git(d, "commit", "-q", "--allow-empty", "-m", "x")


def previews(env):
    return env.kinds().count("preview")


def test_ps1_every_kind_is_said_in_one_go(g):
    tmp, env = g
    d = tmp / "draft.md"
    d.write_text(d.read_text() + "\n- {LEG:agentgate}\n- {LEG:other}\n")
    rc, out = go(tmp, env, "--preview")
    last = out.splitlines()[-1]
    assert rc == 1 and last.startswith("✗ step 0 preview: 2 problem(s) in the brief's own words"), out
    assert "AND, to be fixed in the same go: the draft names {LEG:agentgate}, {LEG:other}" in last
    assert "    • SITSTR ❌" in out and "    • OPX-1 ❌" in out


def test_ps2_the_same_brief_on_the_same_tree_is_not_looked_at_twice(g):
    tmp, env = g
    go(tmp, env, "--preview")
    for args in (("--preview",), ("--preview",)):
        rc, out = go(tmp, env, *args)
        assert rc == 1 and "not looked at again" in out and "(PREVIEW-NO-SPIN-1)" in out
        assert "    • SITSTR ❌" in out and "    • OPX-1 ❌" in out and "2 problem(s) in the brief's own words" in out
        assert out.rstrip().endswith("FINISH_PREVIEW_SPIN=off")
    assert previews(env) == 1


@pytest.mark.parametrize("what", ["draft", "row", "main", "queue", "callset", "prefire", "switch", "patch", "spec", "base", "config", "module", "named", "board"])
def test_ps3_a_change_is_looked_at(g, what, monkeypatch):
    tmp, env = g
    base, over = tmp / "base.patch", {}
    base.write_text("old\n")
    (tmp / "k").mkdir()
    (tmp / "k" / "SCP_Kanban_v0-9.md").write_text("a\n")
    for d in ("config", "scripts"):
        (tmp / "orch" / d).mkdir()
    if what == "base":
        over = {"base_patches": [str(base)]}
    elif what == "named":
        monkeypatch.setenv("HOME", str(tmp))
        (tmp / "draft.md").write_text((tmp / "draft.md").read_text() + "\nthe log `~/note.md`\n")
        (tmp / "note.md").write_text("a\n")
    go(tmp, env, "--preview", **over)
    if what == "base":
        base.write_text("mended\n")
    elif what == "config":
        (tmp / "orch" / "config" / "repos.yaml").write_text("a: 1\n")
    elif what == "module":
        (tmp / "orch" / "scripts" / "brief_autofill.py").write_text("# mended\n")
    elif what == "named":
        (tmp / "note.md").write_text("mended\n")
    elif what == "board":
        (tmp / "k" / "SCP_Kanban_v0-9.md").write_text("mended\n")
    elif what == "draft":
        (tmp / "draft.md").write_text((tmp / "draft.md").read_text() + "\none word\n")
    elif what == "row":
        (tmp / "row-1.txt").write_text((tmp / "row-1.txt").read_text().replace("what", "what else"))
    elif what == "main":
        commit(tmp / "repo")
    elif what == "queue":
        (tmp / "orch" / "queue" / "00a.md").write_text("x")
    elif what == "callset":
        (tmp / "callset.txt").write_text("tests/test_b.py\n")
    elif what == "prefire":
        (tmp / "orch" / "prefire.py").write_text("# new\n")
    elif what == "switch":
        monkeypatch.setenv("PREFIRE_X", "off")
    elif what == "patch":
        env.h["sha"] = (0, "ef" * 32 + "  own.patch")
    else:
        over = {"depends_on": ["00000a-b"]}
    env.h["preview"] = (0, CLEAN)
    if what in ("queue", "board"):                             # others move these two: looked at when ten minutes are over (PREVIEW-TEN-MINUTES-1)
        env.t += 600
    rc, out = go(tmp, env, "--preview", **over)
    assert rc == 0 and previews(env) == 2, out


def test_ps4_off_and_a_main_that_cannot_be_read_look_again(g, monkeypatch):
    tmp, env = g
    go(tmp, env, "--preview")
    monkeypatch.setenv("FINISH_PREVIEW_SPIN", "off")
    go(tmp, env, "--preview")
    monkeypatch.delenv("FINISH_PREVIEW_SPIN")
    assert previews(env) == 2
    go(tmp, env, "--preview", repo_dir=str(tmp / "gone"))
    go(tmp, env, "--preview", repo_dir=str(tmp / "gone"))
    assert previews(env) == 4


@pytest.mark.parametrize("line", ["OPX-1 ❌ the registry cannot be read", "OPX-1 ❌ '~/x' does not exist", "ASK ❌ git timed out"])
def test_ps5_a_red_that_may_change_by_itself_is_not_kept(g, line):
    tmp, env = g
    env.h["preview"] = (1, "=== b: DRAFT ⛔ 1 problem(s)\n  • %s\n" % line)
    go(tmp, env, "--preview")
    go(tmp, env, "--preview")
    assert previews(env) == 2


def test_ps5_no_report_and_a_green_are_not_kept(g):
    tmp, env = g
    env.h["preview"] = (1, "Traceback")
    go(tmp, env, "--preview")
    env.h["preview"] = (0, CLEAN)
    assert go(tmp, env, "--preview")[0] == 0 and go(tmp, env, "--preview")[0] == 0 and previews(env) == 3
