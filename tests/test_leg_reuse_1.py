# filename: tests/test_leg_reuse_1.py
"""[LEG-REUSE-1] [LEG-ONCE-PER-TREE-1] S7-CORE-92 Lane OE7: a leg that already passed on this very tree is not run again,
and nothing else is skipped. The real legrun.sh template and scripts/leg_reuse.py on a tmp git tree; heavy_leg.py and
queue_daemon.py are stand-ins (no lock, no daemon, no real leg).
  LR-1  the same command, files and tree after a green: not run; .rc 0, the source run named on stdout, in the log and
        in summary.txt
  LR-2  a red is never reused, and a green of the other leg stands: after a red only that leg runs again
  LR-3  a changed file, a new untracked file, another main, another command, another environment value, other packages
        or a changed ignored file: everything runs
  LR-4  a green older than 6 h, a store line that cannot be read, a leg on the live store (sit): it runs
  LR-5  LEG_REUSE=off: said, everything runs and nothing is recorded; a folder that is no git tree: said, it runs
  LR-6  files in a second set (calls, pin_leg) that passed in the first run are not run again; the rest are, alone, and
        a red among the rest keeps the leg red
  LR-7  LEG_REUSE_FILES=off: only the identical set is reused
  LR-8  a vitest run whose 'Test Files' total is not the files asked for lends no file to another set
  LR-9  the tree changes while a part-reused leg runs: the leg is red; a full run on a changing tree is not recorded
  LR-11 the tool absent, or failing in record: a leg run in full keeps its own exit code
  LR-10 the environment is stored only as part of one hash
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import leg_reuse as lr  # noqa: E402

# heavy_leg.py's stand-in: notes the command, then plays the files: a file holding FAIL is red
HEAVY = '''import json, os, sys
a = sys.argv[1:]
if a[0] != "run": sys.exit(1)
log, cmd = a[a.index("--log") + 1], a[a.index("--") + 1:]
open(os.environ["RAN"], "a").write(json.dumps(cmd) + "\\n")
files = [c for c in cmd if ".test." in c or "test_" in c]
bad = [f for f in files if "FAIL" in open(f).read()]
if os.environ.get("TOUCH"): open(os.environ["TOUCH"], "a").write("x")
n = len(files) + int(os.environ.get("EXTRA", "0"))
with open(log, "a") as f:
    if "vitest" in cmd:
        f.write(" Test Files  %s%d passed (%d)\\n      Tests  %d passed (%d)\\n" % ("%d failed | " % len(bad) if bad else "", n - len(bad), n, n, n))
    else:
        f.write("%s%d passed in 0.1s\\n" % ("%d failed, " % len(bad) if bad else "", n - len(bad)))
sys.exit(1 if bad else 0)
'''
PY = ["python3", "-m", "pytest", "-q"]
VT = ["npx", "vitest", "run", "--project", "app"]


def git(d, *a):
    return subprocess.run(["git", "-C", str(d), "-c", "user.email=t@t", "-c", "user.name=t", *a], check=True,
                          capture_output=True, text=True).stdout


@pytest.fixture
def w(tmp_path, monkeypatch):
    for v in (lr.VAR, lr.FILES_VAR, "TOUCH", "EXTRA"):
        monkeypatch.delenv(v, raising=False)
    orch, lane, tree = tmp_path / "orch", tmp_path / "s" / "lane-T", tmp_path / "s" / "dry" / "t"
    (orch / "scripts").mkdir(parents=True)
    (orch / "scripts" / "heavy_leg.py").write_text(HEAVY)
    (orch / "scripts" / "leg_reuse.py").write_text((ROOT / "scripts" / "leg_reuse.py").read_text())
    (orch / "queue_daemon.py").write_text("print('{}')\n")
    lane.mkdir(parents=True)
    tree.mkdir(parents=True)
    t = (ROOT / "scripts" / "lane_templates" / "legrun.sh.tmpl").read_text()
    for k, v in {"LANE_NAME": "Lane T", "ORCH_DIR": orch, "HEAVY_LOCK": tmp_path / "l", "SESSION_DIR": tmp_path / "s"}.items():
        t = t.replace("@@%s@@" % k, str(v))
    # the waits are not under test: no load, nightly-window or full-gate wait in a test run
    t = t.replace('awk -v l="$L" \'BEGIN{exit !(l<=12)}\' && break', "break").replace('"$HM" -ge 0225', '"$HM" -ge 9999')
    t = t.replace("pgrep -f", "false")
    assert "@@" not in t
    (lane / "legrun.sh").write_text(t)
    for n in "abcd":
        (tree / ("%s.test.ts" % n)).write_text("ok\n")
        (tree / ("test_%s.py" % n)).write_text("ok\n")
    (tree / ".gitignore").write_text("node_modules\n.env\n")
    git(tree, "init", "-q")
    git(tree, "add", "-A")
    git(tree, "commit", "-q", "-m", "main " + "a" * 40)
    monkeypatch.setenv("RAN", str(tmp_path / "ran"))
    return tmp_path, lane, tree


def leg(w, name, *cmd):
    tmp, lane, tree = w
    before = ran(w)
    r = subprocess.run(["bash", str(lane / "legrun.sh"), str(lane / "legs"), name, str(tree), *cmd],
                       capture_output=True, text=True, timeout=60)
    return r.returncode, r.stdout + r.stderr, ran(w)[len(before):]


def ran(w):
    p = w[0] / "ran"
    return [json.loads(l) for l in p.read_text().splitlines()] if p.exists() else []


def test_lr1_a_green_is_not_run_again(w):
    rc, out, r = leg(w, "green", *PY, "test_a.py", "test_b.py")
    assert rc == 0 and len(r) == 1 and "leg reuse" not in out
    rc, out, r = leg(w, "green", *PY, "test_a.py", "test_b.py")
    assert rc == 0 and r == [], out
    assert "· leg reuse: `green` 2 of 2 file(s) passed before on this tree and not run again — from green " in out
    assert "main aaaaaaaa, patch " in out
    legs = w[1] / "legs"
    assert (legs / "green.rc").read_text() == "0\n"
    assert (legs / "green.log").read_text().splitlines()[-1] == "reused: 2 passed file(s) from earlier on this tree"
    assert "== green reused " in (legs / "summary.txt").read_text()
    rc, out, r = leg(w, "tsc", "true")
    rc, out, r = leg(w, "tsc", "true")
    assert rc == 0 and r == [] and "`tsc` the whole command passed before" in out


def test_lr2_after_a_red_only_that_leg_runs(w):
    bad = w[2] / "test_c.py"
    bad.write_text("FAIL\n")
    assert leg(w, "one", *PY, "test_a.py")[0] == 0
    assert leg(w, "two", *PY, "test_c.py")[0] == 1
    assert leg(w, "one", *PY, "test_a.py")[2] == []
    rc, out, r = leg(w, "two", *PY, "test_c.py")
    assert rc == 1 and len(r) == 1 and "leg reuse" not in out


@pytest.mark.parametrize("what", ["edit", "new", "main", "cmd", "env", "packages", "ignored"])
def test_lr3_anything_different_runs(w, what, monkeypatch):
    tree, cmd = w[2], list(PY)
    (tree / "node_modules").mkdir()
    (tree / "node_modules" / ".package-lock.json").write_text("1")
    (tree / ".env").write_text("A=1\n")
    assert leg(w, "g", *cmd, "test_a.py")[2]
    assert leg(w, "g", *cmd, "test_a.py")[2] == []
    if what == "edit":
        (tree / "b.test.ts").write_text("other\n")
    elif what == "new":
        (tree / "src.py").write_text("x\n")
    elif what == "main":
        git(tree, "commit", "-q", "--amend", "-m", "main " + "b" * 40)
    elif what == "cmd":
        cmd.append("-x")
    elif what == "env":
        monkeypatch.setenv("SOME_FLAG", "1")
    elif what == "packages":
        (tree / "node_modules" / ".package-lock.json").write_text("2")
    else:
        (tree / ".env").write_text("A=22\n")
    rc, out, r = leg(w, "g", *cmd, "test_a.py")
    assert rc == 0 and len(r) == 1 and "leg reuse" not in out, out


def test_lr4_old_unreadable_or_live(w):
    store = w[1] / "leg-reuse.jsonl"
    assert leg(w, "g", *PY, "test_a.py")[2]
    rec = json.loads(store.read_text())
    store.write_text(json.dumps(dict(rec, ts=time.time() - lr.MAX_AGE_S - 5)) + "\nnot json\n")
    assert len(leg(w, "g", *PY, "test_a.py")[2]) == 1
    live = ["npx", "vitest", "run", "--config", "vitest.sit.config.ts", "a.test.ts"]
    assert leg(w, "s", *live)[2] and leg(w, "s", *live)[2]
    assert lr.live_store(["npx", "playwright"]) and lr.live_store(["x", "sit/a.test.ts"])
    assert not lr.live_store(["npx", "vitest", "src/visit/site.test.ts"])


def test_lr5_off_and_no_git(w, monkeypatch):
    monkeypatch.setenv(lr.VAR, "off")
    for _ in 1, 2:
        rc, out, r = leg(w, "g", *PY, "test_a.py")
        assert rc == 0 and len(r) == 1 and out.count("LEG_REUSE=off") == 1
    assert not (w[1] / "leg-reuse.jsonl").exists()
    monkeypatch.delenv(lr.VAR)
    plain = w[0] / "plain"
    plain.mkdir()
    (plain / "test_a.py").write_text("ok\n")
    for _ in 1, 2:
        rc, out, r = leg((w[0], w[1], plain), "g", *PY, "test_a.py")
        assert rc == 0 and len(r) == 1 and "`g` plan not done (git " in out


@pytest.mark.parametrize("base, ext", [(PY, "test_%s.py"), (VT, "%s.test.ts")])
def test_lr6_a_file_runs_once_per_tree(w, base, ext):
    a, b, c, d = [ext % n for n in "abcd"]
    assert leg(w, "pinset", *base, a, b)[0] == 0
    rc, out, r = leg(w, "calls", *base, b, c)
    assert rc == 0 and r == [[*base, c]], r
    assert "`calls` 1 of 2 file(s) passed before" in out and "from pinset " in out
    rc, out, r = leg(w, "pin_leg", *base, a, b, c)
    assert rc == 0 and r == [] and "3 of 3 file(s)" in out
    assert "calls " in out and "pinset " in out
    (w[2] / d).write_text("FAIL\n")
    assert leg(w, "x", *base, a)[2] == [[*base, a]]                 # the tree changed: nothing stands
    rc, out, r = leg(w, "y", *base, a, d)
    assert rc == 1 and r == [[*base, d]]
    assert "1 failed" in (w[1] / "legs" / "y.log").read_text().replace("run now: ", "")
    assert leg(w, "y", *base, a, d)[2] == [[*base, d]]              # the red again, never reused


def test_lr7_files_off(w, monkeypatch):
    monkeypatch.setenv(lr.FILES_VAR, "off")
    assert leg(w, "pinset", *PY, "test_a.py", "test_b.py")[0] == 0
    assert leg(w, "calls", *PY, "test_b.py")[2] == [[*PY, "test_b.py"]]
    assert leg(w, "pinset", *PY, "test_b.py", "test_a.py")[2] == []


def test_lr8_a_count_that_differs_lends_no_file(w, monkeypatch):
    monkeypatch.setenv("EXTRA", "1")
    assert leg(w, "pinset", *VT, "a.test.ts", "b.test.ts")[0] == 0
    assert leg(w, "calls", *VT, "b.test.ts")[2] == [[*VT, "b.test.ts"]]
    assert leg(w, "pinset", *VT, "a.test.ts", "b.test.ts")[2] == []


def test_lr9_the_tree_changes_under_the_leg(w, monkeypatch):
    assert leg(w, "pinset", *PY, "test_a.py")[0] == 0
    out_dir, tree = w[1] / "legs", w[2]
    assert lr.plan(out_dir, "calls", tree, [*PY, "test_a.py", "test_b.py"], say=lambda s: None) == lr.PART
    (tree / "src.py").write_text("x\n")
    (out_dir / "calls.log").write_text("1 passed in 0.1s\n")
    said = []
    assert lr.record(out_dir, "calls", tree, 0, say=said.append) == 1
    assert "the tree changed while the leg ran" in said[0]
    n = len((w[1] / "leg-reuse.jsonl").read_text().splitlines())
    monkeypatch.setenv("TOUCH", str(tree / "late.txt"))
    assert leg(w, "g", *PY, "test_a.py")[0] == 0
    assert len((w[1] / "leg-reuse.jsonl").read_text().splitlines()) == n


def test_lr11_a_missing_or_broken_tool_changes_nothing(w):
    tool = w[0] / "orch" / "scripts" / "leg_reuse.py"
    for body in ("import sys\nsys.exit(0 if sys.argv[1] == 'plan' else 1)\n", None):
        tool.write_text(body) if body else tool.unlink()
        for _ in 1, 2:
            rc, out, r = leg(w, "g", *PY, "test_a.py")
            assert rc == 0 and len(r) == 1, out


def test_lr10_no_environment_value_is_written(w, monkeypatch):
    monkeypatch.setenv("SOME_TOKEN", "s3cretvalue")
    assert leg(w, "g", *PY, "test_a.py")[0] == 0
    for p in w[1].rglob("*"):
        if p.is_file():
            assert "s3cretvalue" not in p.read_text(errors="replace"), p
    e = {"PATH": "/a:/b:/a", "X": "1"}
    assert lr.env_key(e) == lr.env_key({"PATH": "/a:/b", "X": "1", "PWD": "/q"}) != lr.env_key({"PATH": "/a:/b", "X": "2"})
    assert os.environ["SOME_TOKEN"]
