# filename: tests/test_leg_env_1.py
"""[LEG-ENV-SIGNAL-1] S7-CORE-93 Lane OE8 (dream DR-2026-12-22-2; Kanban 2247): a lane leg red under an environment signal runs
the named file once more. The real legrun.sh template, leg_reuse.py and leg_env.py on a tmp git tree; heavy_leg.py is a
stand-in that plays a script of results (no lock, no daemon, no real leg).
  LE-1  every test passed and one unhandled error (HB1 12-21 21:43): one rerun of that file alone; it passes → the leg is
        green, FLAKY on stdout, in the log, summary.txt and state/flake-ledger.jsonl; the result line says FLAKY
  LE-2  it fails again → red, one rerun only, nothing in the ledger
  LE-3  a red with no signal, load at 8.0, a step outside the file's own time → red, no rerun
  LE-4  load above 8 over the leg, or a clock step while the failing file ran → one rerun
  LE-5  a safety, privacy, access or source-scan test is never run again, whatever the signal
  LE-6  a `red` leg, SIT, a kill or time-out, an unfinished run, four failing files, a collection error → never
  LE-7  LEG_ENV_SIGNAL=off, the tool absent, or a ledger that cannot be written → the red stands
  LE-8  a FLAKY leg is never lent to another leg
  LE-9  the watcher writes nothing before the leg's first byte and notes when a failing file ended
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT))
import leg_env as le  # noqa: E402
import queue_daemon  # noqa: E402

HEAVY = '''import json, os, sys
a = sys.argv[1:]
if a[0] != "run": sys.exit(1)
log, cmd = a[a.index("--log") + 1], a[a.index("--") + 1:]
open(os.environ["RAN"], "a").write(json.dumps(cmd) + "\\n")
plays = json.load(open(os.environ["PLAYS"]))
rc, text = plays.pop(0)
json.dump(plays, open(os.environ["PLAYS"], "w"))
open(log, "a").write(text)
sys.exit(rc)
'''
VT = ["npx", "vitest", "run", "--project", "app"]
PY = ["python3", "-m", "pytest", "-q"]
A, B = "src/a.test.ts", "src/b.test.ts"


def ok(n):
    return [0, " Test Files  %d passed (%d)\n      Tests  %d passed (%d)\n" % (n, n, n, n)]


def bad(*files, n=2, ms=900):
    ended = "".join(" ❯  app  %s (5 tests | 1 failed) %dms\n" % (f, ms) for f in files)
    named = "".join(" FAIL   app  %s > a thing\nError: x\n" % f for f in files)
    return [1, ended + named + " Test Files  %d failed | %d passed (%d)\n      Tests  %d failed | 9 passed (11)\n"
            % (len(files), n - len(files), n, len(files))]


def unhandled(f, n=2):
    return [1, "⎯⎯ Unhandled Errors ⎯⎯\nReferenceError: window is not defined\nThis error originated in \"%s\" test file. It "
               "doesn't mean\n Test Files  %d passed (%d)\n      Tests  9 passed (9)\n     Errors  1 error\n" % (f, n, n)]


@pytest.fixture
def w(tmp_path, monkeypatch):
    for v in (le.VAR, "LEG_REUSE", "LEG_REUSE_FILES"):
        monkeypatch.delenv(v, raising=False)
    orch, lane, tree = tmp_path / "orch", tmp_path / "s" / "lane-T", tmp_path / "s" / "dry" / "t"
    (orch / "scripts").mkdir(parents=True)
    (orch / "state").mkdir()
    (orch / "scripts" / "heavy_leg.py").write_text(HEAVY)
    for f in ("leg_reuse.py", "leg_env.py"):
        (orch / "scripts" / f).write_text((ROOT / "scripts" / f).read_text())
    (orch / "queue_daemon.py").write_text("print('{}')\n")
    lane.mkdir(parents=True)
    t = (ROOT / "scripts" / "lane_templates" / "legrun.sh.tmpl").read_text()
    for k, v in {"LANE_NAME": "Lane T", "ORCH_DIR": orch, "HEAVY_LOCK": tmp_path / "l", "SESSION_DIR": tmp_path / "s"}.items():
        t = t.replace("@@%s@@" % k, str(v))
    t = t.replace('awk -v l="$L" \'BEGIN{exit !(l<=12)}\' && break', "break").replace('"$HM" -ge 0225', '"$HM" -ge 9999')
    # the live watcher reads this machine's load; the stand-in leg is over before it could: a test writes its events
    t = t.replace("pgrep -f", "false").replace("$E watch ", 'cat "$WATCHED" > "$O/$N.env.jsonl"; true ')
    (lane / "legrun.sh").write_text(t)
    for f in (A, B, "src/crisis.test.ts", "src/c.test.ts", "src/d.test.ts", "tests/test_a.py", "tests/test_b.py",
              "sit/x.test.ts"):
        (tree / f).parent.mkdir(parents=True, exist_ok=True)
        (tree / f).write_text("ok\n")
    for a in (["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "main " + "a" * 40]):
        subprocess.run(["git", "-C", str(tree), "-c", "user.email=t@t", "-c", "user.name=t", *a], check=True)
    monkeypatch.setenv("RAN", str(tmp_path / "ran"))
    monkeypatch.setenv("PLAYS", str(tmp_path / "plays"))
    monkeypatch.setenv("WATCHED", str(tmp_path / "watched"))
    (tmp_path / "watched").write_text("")
    return tmp_path, lane, tree


def leg(w, plays, *cmd, name="pinset", events=()):
    tmp, lane, tree = w
    (tmp / "plays").write_text(json.dumps(plays))
    (tmp / "watched").write_text("".join(json.dumps(e) + "\n" for e in events))
    (tmp / "ran").write_text("")
    r = subprocess.run(["bash", str(lane / "legrun.sh"), str(lane / "legs"), name, str(tree), *cmd],
                       capture_output=True, text=True, timeout=60)
    ran = [json.loads(l) for l in (tmp / "ran").read_text().splitlines()]
    return r.returncode, r.stdout + r.stderr, ran


def ledger(w):
    p = w[0] / "orch" / "state" / "flake-ledger.jsonl"
    return [json.loads(l) for l in p.read_text().splitlines()] if p.is_file() else []


def test_le1_unhandled_error_passes_alone(w):
    rc, out, ran = leg(w, [unhandled(A), ok(1)], *VT, A, B)
    assert rc == 0, out
    assert ran == [VT + [A, B], VT + [A]], "the named file only, once"
    assert "· leg FLAKY: `pinset` src/a.test.ts failed once and passed when run once more alone — every test passed" in out
    legs = w[1] / "legs"
    assert (legs / "pinset.rc").read_text() == "0\n" and "leg FLAKY" in (legs / "summary.txt").read_text()
    assert (legs / "pinset.log").read_text().splitlines()[-1] == " Test Files  1 passed, 1 FLAKY (2)"
    [r] = ledger(w)
    assert (r["file"], r["leg"], r["lane"]) == (A, "pinset", "lane-T") and "window is not defined" in r["error"]


@pytest.mark.parametrize("second", [unhandled(A, 1), bad(A, n=1), [0, "no result line\n"], [1, ok(1)[1]]])
def test_le2_a_red_that_comes_back_is_red(w, second):
    rc, out, ran = leg(w, [unhandled(A), second], *VT, A, B)
    assert rc == 1 and len(ran) == 2 and ledger(w) == [], out
    assert "· leg red: `pinset` — failing file(s): src/a.test.ts; failed again" in out
    assert (w[1] / "legs" / "pinset.rc").read_text() == "1\n"


STEP_AT = "2026-12-21T21:50:20.000"
T = le._epoch(STEP_AT)


def step(w):
    (w[0] / "orch" / "state" / "clock-steps.json").write_text(json.dumps([{"at": STEP_AT, "back_s": 0.459}]))


@pytest.mark.parametrize("events", [[], [{"t": 1, "load": 8.0}, {"t": 6, "load": 8.0}], [{"t": T + 60, "file": A, "ms": 900}],
                                    [{"t": 1, "load": 11.0}, {"t": 6, "load": 3.0}]])
def test_le3_no_signal_no_rerun(w, events):
    step(w)
    rc, out, ran = leg(w, [bad(A)], *VT, A, B, events=events)
    assert rc == 1 and len(ran) == 1 and "no environment signal for src/a.test.ts" in out, out


@pytest.mark.parametrize("events,said", [([{"t": 1, "load": 9.5}, {"t": 6, "load": 8.5}], "load average 9.0 over the leg"),
                                         ([{"t": T + 0.5, "file": A, "ms": 900}], "a clock step of 0.459 s at 21:50:20")])
def test_le4_load_or_a_step_in_the_files_own_time(w, events, said):
    step(w)
    rc, out, ran = leg(w, [bad(A), ok(1)], *VT, A, B, events=events)
    assert rc == 0 and len(ran) == 2 and said in out, out


def test_le4_every_failing_file_needs_a_signal(w):
    step(w)
    rc, out, ran = leg(w, [bad(A, B)], *VT, A, B, events=[{"t": T + 0.5, "file": A, "ms": 900}])
    assert rc == 1 and len(ran) == 1 and "no environment signal for src/b.test.ts" in out


HOT = [{"t": 1, "load": 12.0}]


@pytest.mark.parametrize("name", ["src/crisis.test.ts", "src/lib/x-safety-2.test.ts", "server/__tests__/member-access.test.ts",
                                  "src/phi-scrub.test.ts", "src/__tests__/no-phi.test.ts", "src/privacy-view.test.ts",
                                  "src/consent.test.ts", "scripts/__tests__/gen-member-allowlist.test.ts",
                                  "src/access-policy.test.ts", "src/agent-write-gate-1.test.ts", "src/HardStopX.test.ts"])
def test_le5_a_safety_or_privacy_test_is_never_run_again(w, name):
    p = w[2] / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("ok\n")
    for play in (bad(name), unhandled(name)):
        rc, out, ran = leg(w, [play], *VT, name, B, events=HOT)
        assert rc == 1 and len(ran) == 1 and "safety, privacy or access test, never run again" in out, out
    assert ledger(w) == []


@pytest.mark.parametrize("body", ["const s = readFileSync('src/x.ts')", "for (const f of readdirSync('src')) {}",
                                  "import { files } from '../helpers/scan-tree'", "import.meta.glob('./*.ts')"])
def test_le5_a_scan_test_is_never_run_again(w, body):
    (w[2] / A).write_text(body + "\n")
    rc, out, ran = leg(w, [bad(A)], *VT, A, B, events=HOT)
    assert rc == 1 and len(ran) == 1 and "a scan test, never run again" in out, out


def test_le5_the_safety_globs_are_the_daemons():
    assert le.SAFETY_GLOBS == queue_daemon.SAFETY_SCAN_GLOBS


@pytest.mark.parametrize("play,cmd,name,why", [
    (bad(A), VT + [A, B], "red", None),
    (bad("sit/x.test.ts"), ["npx", "vitest", "run", "--config", "vitest.sit.config.ts", "sit/x.test.ts", A], "pinsit1", "live"),
    ([124, bad(A)[1]], VT + [A, B], "pinset", "exit 124"),
    ([1, " FAIL   app  %s > x\n" % A], VT + [A, B], "pinset", "did not finish"),
    (bad(A, n=1), VT + [A, B], "pinset", "1 of 2 file(s) asked for ran"),
    (bad(A, B, "src/c.test.ts", "src/d.test.ts", n=4), VT + [A, B, "src/c.test.ts", "src/d.test.ts"], "pinset", "at most 3"),
    ([1, "ERROR tests/test_a.py\n1 error in 0.10s\n"], PY + ["tests/test_a.py"], "pinset", "collection"),
    ([1, "error TS2304\n"], ["npx", "tsc", "--noEmit"], "tsc", "not a leg on named test files"),
])
def test_le6_never(w, play, cmd, name, why):
    rc, out, ran = leg(w, [play], *cmd, name=name, events=HOT)
    assert rc == play[0] and len(ran) == 1 and ledger(w) == [], out
    assert ("leg red" not in out) if why is None else why in out, out


def test_le6_pytest_names_and_load(w):
    play = [1, "FAILED tests/test_a.py::test_x - assert 0\n1 failed, 3 passed in 0.10s\n"]
    rc, out, ran = leg(w, [play, [0, "2 passed in 0.10s\n"]], *PY, "tests/test_a.py", "tests/test_b.py", events=HOT)
    assert rc == 0 and ran[1] == PY + ["tests/test_a.py"], out
    assert (w[1] / "legs" / "pinset.log").read_text().splitlines()[-1].startswith("FLAKY: 1 file(s) failed once")


def test_le7_off_absent_or_no_ledger(w, monkeypatch):
    monkeypatch.setenv(le.VAR, "off")
    rc, out, ran = leg(w, [unhandled(A)], *VT, A, B)
    assert rc == 1 and len(ran) == 1 and "LEG_ENV_SIGNAL=off" in out
    monkeypatch.delenv(le.VAR)
    (w[0] / "orch" / "state" / "flake-ledger.jsonl").mkdir()
    rc, out, ran = leg(w, [unhandled(A), ok(1)], *VT, A, B)
    assert rc == 1 and len(ran) == 2 and "the result stands as it was" in out, out
    (w[0] / "orch" / "scripts" / "leg_env.py").unlink()
    rc, out, ran = leg(w, [unhandled(A)], *VT, A, B)
    assert rc == 1 and len(ran) == 1


def test_le8_flaky_is_never_lent(w):
    assert leg(w, [unhandled(A), ok(1)], *VT, A, B)[0] == 0
    rc, out, ran = leg(w, [ok(2)], *VT, A, B, name="calls")
    assert rc == 0 and ran == [VT + [A, B]] and "leg reuse" not in out


def test_le9_the_watcher(tmp_path):
    log, clock = tmp_path / "x.log", [100.0]
    log.write_text("an older run\n")
    le.begin(tmp_path, "x")
    seen = []

    def sleep(_):
        clock[0] += 6
        seen.append(len(le.events(tmp_path, "x")))
        if len(seen) == 1:
            with log.open("a") as f:
                f.write(bad(A)[1])
    le.watch(tmp_path, "x", sleep=sleep, now=lambda: clock[0], load=lambda: 9.0, turns=3)
    ev = le.events(tmp_path, "x")
    assert seen[0] == 0, "nothing before the leg writes: it may still wait for the lock"
    assert [e for e in ev if "file" in e] == [{"t": 106.0, "file": A, "ms": 900}]
    assert [e["load"] for e in ev if "load" in e] == [9.0, 9.0]
