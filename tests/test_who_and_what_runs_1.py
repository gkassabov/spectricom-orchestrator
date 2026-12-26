# filename: tests/test_who_and_what_runs_1.py
"""WHO-AND-WHAT-RUNS-BUNDLE-1 (S7-CORE-99 Lane OR101; Kanban 2643, 2644, 2646, 2647, 2649).

  AR (BOOT-STRANDED-ASSERT-1)    the lanes, processes and finishers that did not come back after a restart
  DC (DAEMON-STALE-CODE-1)       the commit the daemon runs beside main, and what is in force from its next start
  CE (LANE-CLAIM-EVIDENCE-1)     a log line that claims an act carries its proof
  RC (ROW-CLAIM-LOCK-1)          a row another lane claims cannot be given out, nor finished
  KW (PATTERN-KILL-REFUSE-1)     desktop-commander's own list still holds the two words; a script with a pattern kill is named
Every path is under tmp_path; no store, no browser, no network, nothing is ended but what a test started."""
import json
import os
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
import finish_route as fr  # noqa: E402
import lane_log  # noqa: E402
import queue_daemon  # noqa: E402
import tick_status  # noqa: E402
from test_finish_route_preview_drywhen_1 import go, w  # noqa: E402,F401

# ── AR · after a restart ─────────────────────────────────────────────────────────────────────────────────────────────
NOW = datetime.now().replace(microsecond=0)
BOOT = NOW - timedelta(hours=1)


@pytest.fixture
def eos(tmp_path, monkeypatch):
    import after_restart
    (tmp_path / "stat").write_text("cpu 1\nbtime %d\n" % BOOT.timestamp())
    monkeypatch.setattr(after_restart, "PROC_STAT", tmp_path / "stat")
    s = tmp_path / "_eos" / "s7core98"
    s.mkdir(parents=True)

    def lane(name, minutes, words, state=None):
        d = s / ("lane-" + name)
        d.mkdir()
        at = BOOT + timedelta(minutes=minutes)
        (d / "lane-log.md").write_text("- %s — %s\n" % (at.strftime("%Y-%m-%d %H:%M:%S"), words))
        if state:
            (d / "all.state").write_text(json.dumps(state))
            os.utime(d / "all.state", (at.timestamp(), at.timestamp()))
        return d
    return after_restart, s, lane


def test_ar1_only_what_stood_and_did_not_come_back(eos):
    ar, s, lane = eos
    lane("CUT", -10, "writes the brief of row 1")
    lane("BACK", +5, "goes on")
    lane("DONE", -10, "DONE: all of it")
    lane("READY", -10, "PATCH-X: READY /x 12ab")
    lane("OLD", -300, "looks at a thing")
    lane("LINE", -30, "DONE", {"pid": None, "state": "waiting-lock"})
    lane("LIVE", +1, "x", {"pid": os.getpid(), "state": "running"})
    lane("ENDED", -30, "DONE", {"pid": 1, "state": "done"})
    (lane("SEAT", -10, "writes its last page") / "HANDOVER.md").write_text("x")
    d = lane("BUNDLE", -10, "x")
    (d / "lane-log.md").write_text("a line with no time\n")
    os.utime(d / "lane-log.md", (BOOT.timestamp() - 600,) * 2)
    (d / "legs").mkdir()
    (d / "legs" / "a.log").write_text("x")
    os.utime(d / "legs" / "a.log", (BOOT.timestamp() - 600,) * 2)
    f = s / "finish-live"
    f.mkdir()
    (f / "00x-1.md.lock").write_text(json.dumps({"pid": 2 ** 22 + 5, "at": "x", "argv": ["finish_route.py", "r.json"]}))
    (f / "00y-1.md.lock").write_text("")
    for p in f.iterdir():
        os.utime(p, (BOOT.timestamp() - 600,) * 2)
    got = [(e["kind"], e["name"]) for e in ar.scan([s], BOOT)]
    assert got == [("lane", "lane-CUT"), ("process", "lane-LINE"), ("finisher", "00x-1")], got


def test_ar2_the_command_and_the_tick_line(eos, capsys):
    ar, s, lane = eos
    assert ar.main(["--session", str(s)]) == 0 and "everything came back" in capsys.readouterr().out
    assert ar.tick_line(s) == ""
    lane("CUT", -10, "writes the brief of row 1")
    assert ar.main(["--root", str(s.parent)]) == 1
    out = capsys.readouterr().out
    assert "lane     s7core98 lane-CUT" in out and "did not come back: 1 lane (lane-CUT)" in out
    assert "did not come back: 1 lane (lane-CUT)" in ar.tick_line(s) and ar.tick_line(s, NOW + timedelta(hours=13)) == ""


def test_ar3_no_boot_time_and_a_folder_that_breaks(eos, monkeypatch, capsys):
    ar, s, lane = eos
    monkeypatch.setattr(ar, "PROC_STAT", s / "gone")
    assert ar.main(["--session", str(s)]) == 2 and ar.tick_line(s) == ""
    monkeypatch.undo()
    monkeypatch.setattr(ar, "boot_time", lambda: BOOT)
    monkeypatch.setattr(ar, "scan", lambda *a: 1 / 0)
    assert ar.tick_line(s).startswith("after-restart: not read (ZeroDivisionError")


def test_ar4_what_it_restates_of_the_lanes_process_tool(tmp_path):
    import after_restart as ar
    import lane_proc
    gone = subprocess.Popen([sys.executable, "-c", "pass"])     # it ends and nobody has asked for it yet: a zombie
    for _ in range(500):
        if (lane_proc._stat(gone.pid) or ["Z"])[0] == "Z":
            break
        time.sleep(0.02)
    ticks = lane_proc.start_ticks(os.getpid())
    assert ar._alive(os.getpid()) and ar._alive(os.getpid(), ticks) and not ar._alive(os.getpid(), ticks + 1)
    for pid in (os.getpid(), os.getppid(), gone.pid, 2 ** 22 + 5):
        assert ar._alive(pid) == (pid > 1 and lane_proc.pid_live(pid)), pid
    assert ar._stat(gone.pid)[0] == "Z" and not ar._alive(gone.pid)
    gone.wait()
    (tmp_path / "legs").mkdir()
    for f in ("a.state", "legs/b.state", "legs/c.log"):
        (tmp_path / f).write_text("{}")
    assert ar._states(tmp_path) == lane_proc._state_files(tmp_path) and len(ar._states(tmp_path)) == 2
    assert ar.PROCS == lane_proc.PROCS
    for text, n in (('[{"pid": 1}, 2]', 1), ("{}", 0), ("no json", 0)):
        (tmp_path / ar.PROCS).write_text(text)
        assert ar._records(tmp_path) == lane_proc._read(tmp_path) and len(ar._records(tmp_path)) == n
    for cmd in (["a", "b c"], "x" * 200, "x" * 120, None):
        assert ar._short(cmd) == lane_proc._short(cmd)


def test_ar5_a_recorded_process_that_is_gone(eos):
    ar, s, lane = eos
    d = lane("PROC", +1, "goes on")
    at = (BOOT - timedelta(minutes=20)).isoformat(timespec="seconds")
    (d / "procs.json").write_text(json.dumps([{"pid": 2 ** 22 + 5, "start_ticks": 1, "cmd": ["sleep", "9"], "started": at, "state": "running"},
                                              {"pid": 2 ** 22 + 6, "cmd": ["sleep", "8"], "started": at, "state": "reaped"}]))
    assert [(e["kind"], e["name"], e["what"]) for e in ar.scan([s], BOOT)] == [("process", "lane-PROC", "pid %d: sleep 9" % (2 ** 22 + 5))]


def test_ar6_no_path_of_the_build_machine_loads_the_lanes_runner(tmp_path):
    """What the pin O1 of HEAVY-LEG-REFUSE-RELATED-1 protects, asked of the loaded modules and not of the spelling: the daemon, its brief check
    and every script of this route run without the lanes' slot runner, so its refusals and its waiting line cannot reach a gate. (orchestrator.py writes a log when it is loaded; O1 reads its text.)"""
    code = ("import sys; sys.path[:0] = [%r, %r]\n"
            "import queue_daemon, prefire, finish_route, tick_status, after_restart, kill_words, row_claim, red_reason, slot_turn, lane_log\n"
            "import pathlib; after_restart.scan([pathlib.Path(%r)], after_restart.datetime.now()); after_restart.tick_line(pathlib.Path(%r))\n"
            "queue_daemon.slot_turn_module(); print(sorted({'heavy_leg', 'lane_proc', 'gate_hold'} & set(sys.modules)))"
            % (str(ROOT), str(ROOT / "scripts"), str(tmp_path), str(tmp_path)))
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60, cwd=tmp_path, env={**os.environ, "HOME": str(tmp_path)})
    assert r.returncode == 0 and r.stdout.strip().splitlines()[-1] == "[]", r.stdout[-300:] + r.stderr[-800:]


# ── DC · the code the daemon runs ────────────────────────────────────────────────────────────────────────────────────
A, B = "a" * 40, "b" * 40


@pytest.mark.parametrize("st, diff, words", [
    ({"code": A, "daemon_status": "running"}, None, ""), ({"code": B, "daemon_status": "running"}, "queue_daemon.py\nprefire.py", "in force from its next start"),
    ({"code": B}, "", ""), ({"code": B}, None, "cannot be read"), ({"daemon_status": "running"}, "", "did not record what it runs"),
    ({}, "", ""), ({"code": A + "+"}, "", "files that were in no commit")])
def test_dc1_the_words(st, diff, words):
    got = queue_daemon.code_state(st, git=lambda *a: A if a[0] == "rev-parse" else diff)
    assert (words in got["words"]) if words else got["words"] == "", got
    if diff and "code" in st:
        assert got["stale"] == ["prefire.py", "queue_daemon.py"] and "bbbbbbbb" in got["words"] and "aaaaaaaa" in got["words"]
    assert queue_daemon.code_state(st, git=lambda *a: None)["words"] == ""


def test_dc2_the_daemon_records_it_and_status_says_it(tmp_path, monkeypatch, capsys):
    from test_queue_pause import Daemon
    monkeypatch.setattr(queue_daemon, "code_commit", lambda: B)
    monkeypatch.setattr(queue_daemon, "_code_git", lambda *a: A if a[0] == "rev-parse" else "queue_daemon.py")
    monkeypatch.setattr(queue_daemon.code_state, "__defaults__", (queue_daemon._code_git,))
    x = Daemon(tmp_path, monkeypatch)
    x.queue.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(queue_daemon.time, "sleep", lambda s: setattr(x.d, "status", "stopped"))
    x.d.run_loop()
    assert json.loads(queue_daemon.QUEUE_STATE.read_text())["code"] == B
    queue_daemon.main(["status"])
    assert "code: the daemon runs bbbbbbbb, main is aaaaaaaa; queue_daemon.py in force from its next start" in capsys.readouterr().out


def test_dc3_the_files_are_the_daemons_own_imports():
    src = (ROOT / "queue_daemon.py").read_text()
    assert all((ROOT / f).is_file() for f in queue_daemon.CODE_FILES)
    for mod in ("admission", "executor_auth", "prefire", "canon_assert", "agentic_pin"):
        assert "import %s" % mod in src and mod + ".py" in queue_daemon.CODE_FILES
    sha = queue_daemon.code_commit()
    assert sha is None or len(sha.rstrip("+")) == 40


def test_dc5_nothing_that_breaks_in_the_git_call_reaches_the_loop(monkeypatch):
    for stand_in in (types.SimpleNamespace(Popen=subprocess.Popen), types.SimpleNamespace(run=lambda *a, **k: 1 / 0),
                     types.SimpleNamespace(run=lambda *a, **k: None)):
        monkeypatch.setattr(queue_daemon, "subprocess", stand_in)
        assert queue_daemon._code_git("rev-parse", "HEAD") is None and queue_daemon.code_commit() is None


@pytest.mark.parametrize("words", ["", "code: the daemon runs x, main is y"])
def test_dc4_the_tick_says_it_and_keeps_its_exit(words):
    st = {"daemon_status": "running", "pid": os.getpid(), "code_state": {"words": words}}

    class P:
        returncode, stdout, stderr = 0, json.dumps(st), ""
    out = []
    assert tick_status.main([], run=lambda *a, **k: P, out=out.append) == 0
    assert out[1:] == ([words] if words else [])


# ── CE · a claim and its proof ───────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("text, named", [
    ("the driver started", True), ("board checked, all good", True), ("patch changed as asked", True), ("Done.", True),
    ("started pid 4711", False), ("prefire.py:120 changed", False), ("changed @@ -1,2 +1,3 @@", False), ("merged at a96b4c70", False),
    ("checked against SCP_Kanban_v0-2758", False), ("own cases done, 12 passed", False), ("finished rc=0", False), ("written to brief.log", False),
    ("not started", False), ("to be checked tomorrow", False), ("was it checked?", False), ("next: started again after the gate", False),
    ("waits until it is merged", False), ("reads the row", False), ("6 of 6 checked", False), ("row 2634 done", False)])
def test_ce1_a_line(text, named):
    got = lane_log.claims_text(["- 2026-12-25 21:33:00 EST — " + text, text])
    assert bool(got) is named and all(k == "no-proof" and n == 1 for n, k, _ in got), got


def test_ce3_a_line_with_its_day_and_no_dash_and_a_log_with_no_stamp(tmp_path, capsys):
    assert lane_log.claims_text(["2026-12-25 21:33 ET the driver started"]) and not lane_log.claims_text(["2026-12-25 was started"])
    f = tmp_path / "lane-log.md"
    f.write_text("a word\n")
    assert lane_log.main(["lint", str(f), "--claims"]) == 0 and "lane-log.md: 0 stamped lines read" in capsys.readouterr().out
    assert lane_log.main(["lint", str(f)]) == 0 and "stamped lines read" not in capsys.readouterr().out


def test_ce2_only_when_asked(tmp_path, capsys):
    f = tmp_path / "lane-log.md"
    f.write_text("- 2026-12-25 21:33:00 EST — the driver started\n")
    assert lane_log.main(["lint", str(f)]) == 0 and "no-proof" not in capsys.readouterr().out
    assert lane_log.main(["lint", str(f), "--claims"]) == 1
    out = capsys.readouterr().out
    assert "lane-log.md:1: no-proof — 2026-12-25 21:33:00 says 'started'" in out and out.rstrip().endswith("ahead 0, no-proof 1)")


# ── RC · one row, one lane ───────────────────────────────────────────────────────────────────────────────────────────
@pytest.fixture
def two_lanes(tmp_path):
    for s, l in (("s7core98", "lane-A"), ("s7core98", "lane-B"), ("s7core97", "lane-C")):
        (tmp_path / "_eos" / s / l).mkdir(parents=True)
    return tmp_path / "_eos"


def test_rc1_a_row_is_given_once(two_lanes, capsys):
    import row_claim
    a, b, c = two_lanes / "s7core98" / "lane-A", two_lanes / "s7core98" / "lane-B", two_lanes / "s7core97" / "lane-C"
    assert row_claim.main(["claim", str(a), "2634", "B136"]) == 0
    assert row_claim.main(["claim", str(b), "2635", "2634"]) == 1 and not (b / "ROWS").exists()
    assert "row 2634 is with s7core98/lane-A (ROWS)" in capsys.readouterr().out
    assert row_claim.main(["claim", str(c), "B136"]) == 1 and row_claim.main(["claim", str(a), "2634", "2636"]) == 0
    assert (a / "ROWS").read_text().split() == ["2634", "B136", "2636"]
    assert row_claim.main(["free", str(a), "2634"]) == 0 and row_claim.main(["claim", str(b), "2634"]) == 0
    row_claim.main(["who", str(two_lanes / "s7core98"), "2634", "9"])
    assert "row 2634: s7core98/lane-B (ROWS)\nrow 9: no lane" in capsys.readouterr().out


def test_rc2_a_brief_of_its_own_is_a_claim_and_a_stopped_lane_has_none(two_lanes):
    import row_claim
    a, b = two_lanes / "s7core98" / "lane-A", two_lanes / "s7core98" / "lane-B"
    (a / "brief.draft.md").write_text("# x\n## Kanban: SCP_Kanban rows 2634, 2635 and 2636\n")
    assert row_claim.other(b, ["2635", "1"]) == {"2635": "s7core98/lane-A (its brief)"} and row_claim.other(a, ["2635"]) == {}
    (a / "STOPPED").write_text("George")
    assert row_claim.main(["claim", str(b), "2635"]) == 0


@pytest.mark.parametrize("holder, args, page, me, word", [
    ("lane-OR101", ["--for", "lane-OR1"], None, "lane-OR1", ""), ("lane-OR101", ["--for", "lane-OR1"], None, "lane-OR1R", ""),
    ("lane-OR101", ["--for", "lane-OR1"], None, "lane-OR2", "with"), ("lane-OR101", [], None, "lane-OR1", "with"),
    ("lane-RT1", [], None, "lane-RT1R", ""), ("lane-RT1", [], None, "lane-RT1T2", ""), ("lane-RT1", [], None, "lane-RT12", "with"),
    ("lane-RT1R", [], None, "lane-RT1", "with"), ("lane-X", [], "STOPPED", "lane-OR1", ""), ("lane-SN99", [], "HANDOVER.md", "lane-SN100", "said")])
def test_rc6_whose_work_it_is(w, two_lanes, holder, args, page, me, word):  # noqa: F811
    import row_claim
    s = two_lanes / "s7core98"
    h, m = s / holder, s / me
    h.mkdir(), m.mkdir()
    assert row_claim.main(["claim", str(h), "2634", *args]) == 0
    if page:
        (h / page).write_text("x")
    f, out = finisher(w[0], ["2634"], me)
    if word == "with":
        with pytest.raises(fr.Blocked, match="another lane goes first, nothing minted: row 2634 is with s7core98/%s" % holder):
            f.row_claim_check()
    else:
        f.row_claim_check()
        assert bool(out) is (word == "said"), out
    assert row_claim.main(["claim", str(m), "2634"]) == (1 if word == "with" else 0)


def test_rc6_a_handover_older_than_the_claim_does_not_free_it(two_lanes):
    import row_claim
    a, b = two_lanes / "s7core98" / "lane-A", two_lanes / "s7core98" / "lane-B"
    (a / "HANDOVER.md").write_text("an earlier end")
    os.utime(a / "HANDOVER.md", (1, 1))
    assert row_claim.main(["claim", str(a), "2634"]) == 0 and row_claim.refuses(row_claim.other(b, ["2634"])["2634"])


def test_rc7_the_refusal_uses_no_try_and_enqueues_nothing(w, two_lanes):  # noqa: F811
    import row_claim
    tmp, env = w
    a, b = two_lanes / "s7core98" / "lane-A", two_lanes / "s7core98" / "lane-B"
    assert row_claim.main(["claim", str(a), "1900"]) == 0
    s = dict(json.loads((tmp / "spec.json").read_text()), work=str(b / "finish"))
    (tmp / "spec.json").write_text(json.dumps(s))
    out = []
    assert fr.Finisher(fr.load_spec(tmp / "spec.json"), env, rows=["1900"], say=out.append).run() == 3 and env.kinds() == []
    tmpl = (ROOT / "scripts" / "lane_templates" / "finish.sh.tmpl").read_text()
    words = "another lane goes first, nothing minted"
    assert words in tmpl and words in out[-1] and out[-1].startswith("⊘ step 0 rows: BLOCKED(environment)")


def test_rc3_two_at_the_same_moment(two_lanes):
    s = two_lanes / "s7core98"
    ps = [subprocess.Popen([sys.executable, str(ROOT / "scripts" / "row_claim.py"), "claim", str(s / l), "7"], stdout=subprocess.DEVNULL)
          for l in ("lane-A", "lane-B")]
    assert sorted(p.wait(60) for p in ps) == [0, 1]


@pytest.mark.parametrize("args", [["claim", "gone", "1"], ["claim", ".", "abc"], ["claim", "."], ["claim", ".", "1"]])
def test_rc4_usage(tmp_path, args, monkeypatch):
    import row_claim
    monkeypatch.chdir(tmp_path)
    assert row_claim.main(args) == 2


def finisher(tmp_path, rows, lane="lane-B"):
    out = []
    s = json.loads((tmp_path / "spec.json").read_text())
    s["work"] = str(tmp_path / "_eos" / "s7core98" / lane / "finish")
    (tmp_path / "spec.json").write_text(json.dumps(s))
    f = fr.Finisher(fr.load_spec(tmp_path / "spec.json"), None, rows=rows, say=out.append)
    return f, out


def test_rc5_the_finisher_asks(w, two_lanes, monkeypatch):  # noqa: F811
    a = two_lanes / "s7core98" / "lane-A"
    f, out = finisher(w[0], ["2634"])
    f.row_claim_check()
    (a / "brief.draft.md").write_text("## Kanban: row 2634\n")
    f.row_claim_check()
    assert out == ["· step 0 rows: row 2634 is named by s7core98/lane-A (its brief) too, said"]
    (a / "ROWS").write_text("2634\n")
    with pytest.raises(fr.Blocked, match="row 2634 is with s7core98/lane-A"):
        f.row_claim_check()
    monkeypatch.setenv("FINISH_ROW_CLAIM", "off")
    f.row_claim_check()
    assert "self.row_claim_check()" in (ROOT / "scripts" / "finish_route.py").read_text().split("def run_locked")[1]


# ── KW · a pattern kill ──────────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("text, rc", [
    ('{"blockedCommands": ["sudo", "pkill", "killall"]}', 0), ('{"blockedCommands": ["sudo", "pkill"]}', 1), ('{"blockedCommands": []}', 1),
    ("{}", 2), ("no json", 2), ("[]", 2)])
def test_kw1_the_list_of_desktop_commander(tmp_path, capsys, text, rc):
    import kill_words
    f = tmp_path / "config.json"
    f.write_text(text)
    assert kill_words.main(["config", "--file", str(f)]) == rc and f.read_text() == text
    assert ("does NOT refuse" in capsys.readouterr().out) is (rc == 1)


@pytest.mark.parametrize("body, hits", [
    ("#!/bin/bash\n# never pkill\necho skill\nkill 4711\n", []), ("#!/bin/bash\nx=1\npkill -f goeach\n", [2 + 1]),
    ("kill $(pgrep -f goeach.py)\n", [1]), ("pgrep -f goeach.py | xargs kill\n", [1]), ("kill -- -4711\n", []),
    ("pgrep -f x\nkill -- -4711\n", [0])])
def test_kw2_a_script(tmp_path, body, hits):                  # 0: looked up by name and ended in one script, as the executor hook judges it
    import lane_proc
    (tmp_path / "a.sh").write_text(body)
    assert [n for n, _ in lane_proc.script_hits(tmp_path / "a.sh")] == hits
    assert lane_proc.main(["kills", str(tmp_path)]) == (1 if hits else 0) and lane_proc.main(["kills", str(tmp_path / "gone.sh")]) == 2
