"""[LEG-RUNS-SPLIT-1] [LEG-RUNS-COUNT-1] [LEG-RUNS-SUM-1] S7-CORE-88 Lane PT (RA-3: a new lane tool, no gate / verdict /
merge rule changes). 2026-12-18: a `$n-part-0*` glob ran 10 of 13 parts while the leg claimed 313 files (lane-PT2
11:30; the same glob in lane-PSV4 legD.sh), a sum of "passed" alone printed "Test Files 308 passed" for a red leg
and hid 4 failed files (00pt2 attempt 1r), and a listed file vitest never counted went unsaid (M059). Temp folders
and a stand-in runner only; nothing here runs vitest, a gate or the daemon.
  LR-1  split: runs of at most --max files in list order, blank / '#' / duplicate lines dropped, 13 parts from 313
        files (no glob: part 10, 11, 12 run); --max outside 1..25 and a missing command are usage (exit 2)
  LR-2  run: each part goes to the runner as `<out-dir> <name>-part-NN <cwd> <cmd…> <files…>`, or, with no runner,
        the command runs in --cwd with its output in that part's log
  LR-3  count (vitest): a red run's failed files are counted and named; the leg exits 1 and its last line says
        "· N failed" and "failed: <files>" — never "N passed" alone
  LR-4  count (vitest): a listed file the run never named is "not counted" (said); a green leg exits 0
  LR-5  count: a run whose log holds no count line is "no verdict" and the leg exits 1; a run rc 1 with no failed file
        is still exit 1
  LR-6  count (pytest): FAILED / ERROR ids named, the count line read
  LR-7  sum: the record re-read from logs and .rc files a run already wrote, nothing run; <name>.sum and <name>.json
  LR-8  finish_route.leg_summary reads the tool's last line as the leg's {LEG:<name>} value
"""
import json
import stat
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import finish_route as fr  # noqa: E402
import leg_runs as lr  # noqa: E402

RUNNER = r'''#!/usr/bin/env bash
# stand-in lane runner: <out-dir> <name> <cwd> <cmd...> <files...>; writes <out-dir>/<name>.log and .rc like hleg.sh
O=$1; N=$2; D=$3; shift 3
echo "$D|$*" >> "$O/calls.txt"
rc=0; p=0; f=0; t=0
{
for a in "$@"; do
  case $a in
    *.test.ts|*.test.tsx)
      case $a in
        *nocount*) ;;
        *fail*) echo " FAIL   app  $a > a test"; echo "AssertionError: expected 1 to be 2"; f=$((f+1)); t=$((t+1)); rc=1;;
        *) echo " ✓  app  $a (2 tests) 12ms"; p=$((p+1)); t=$((t+1));;
      esac;;
  esac
done
if [ "$f" -gt 0 ]; then echo " Test Files  $f failed | $p passed ($t)"; echo "      Tests  $f failed | $((p*2)) passed ($((f+p*2)))";
else echo " Test Files  $p passed ($t)"; echo "      Tests  $((p*2)) passed ($((p*2)))"; fi
} > "$O/$N.log"
echo $rc > "$O/$N.rc"
exit $rc
'''


def _runner(tmp_path):
    r = tmp_path / "runner.sh"
    r.write_text(RUNNER)
    r.chmod(r.stat().st_mode | stat.S_IEXEC)
    return r


def _list(tmp_path, files, extra=""):
    p = tmp_path / "list.txt"
    p.write_text(extra + "\n".join(files) + "\n")
    return p


def _run(tmp_path, files, *, mx=25, extra="", runner=True):
    lst = _list(tmp_path, files, extra)
    out = tmp_path / "legs"
    argv = ["run", "--name", "pinset", "--list", str(lst), "--out-dir", str(out), "--cwd", str(tmp_path),
            "--max", str(mx)]
    if runner:
        argv += ["--runner", "bash %s" % _runner(tmp_path)]
    return lr.main(argv + ["--", "vitest", "run"]), out


def test_lr1_split_no_glob(tmp_path, capsys):
    files = ["src/a%03d.test.ts" % i for i in range(313)]
    assert [len(c) for c in lr.chunks(files, 25)] == [25] * 12 + [13]
    lst = _list(tmp_path, ["src/b.test.ts", "", "# note", "src/a.test.ts", "src/b.test.ts"])
    assert lr.read_list(lst) == ["src/b.test.ts", "src/a.test.ts"]
    rc, out = _run(tmp_path, files)
    assert rc == 0
    calls = (out / "calls.txt").read_text().splitlines()
    assert len(calls) == 13
    assert sorted(p.name for p in out.glob("pinset-part-*.log"))[-1] == "pinset-part-12.log"
    assert "src/a312.test.ts" in calls[-1]
    line = capsys.readouterr().out.strip().splitlines()[-1]
    assert line.startswith("pinset (313 files, 13 runs) rc=0: Test Files 313 passed · 0 failed")
    assert lr.main(["run", "--name", "x", "--list", str(lst), "--out-dir", str(tmp_path / "o"), "--max", "26",
                    "--", "vitest"]) == 2
    assert lr.main(["run", "--name", "x", "--list", str(lst), "--out-dir", str(tmp_path / "o")]) == 2
    assert lr.main(["sum", "--name", "x", "--list", str(tmp_path / "missing.txt"), "--out-dir", str(tmp_path)]) == 2


def test_lr2_runner_signature_and_direct(tmp_path, capsys):
    rc, out = _run(tmp_path, ["src/a.test.ts", "src/b.test.ts"], mx=1)
    assert rc == 0
    calls = (out / "calls.txt").read_text().splitlines()
    assert calls == ["%s|vitest run src/a.test.ts" % tmp_path, "%s|vitest run src/b.test.ts" % tmp_path]
    lst = _list(tmp_path, ["one.test.ts"])
    out2 = tmp_path / "direct"
    rc = lr.main(["run", "--name", "d", "--list", str(lst), "--out-dir", str(out2), "--cwd", str(tmp_path),
                  "--", "bash", "-c", 'echo " ✓  app  $0 (1 tests)"; echo " Test Files  1 passed (1)"; '
                  'echo "      Tests  1 passed (1)"'])
    assert rc == 0
    assert "Test Files  1 passed (1)" in (out2 / "d-part-00.log").read_text()


def test_lr3_failed_files_named(tmp_path, capsys):
    files = ["src/ok%02d.test.tsx" % i for i in range(30)] + ["src/careplan-fail-1.test.tsx",
                                                               "src/presign-fail-2.test.tsx"]
    rc, out = _run(tmp_path, files)
    assert rc == 1
    line = capsys.readouterr().out.strip().splitlines()[-1]
    assert "rc=1" in line and "Test Files 30 passed · 2 failed" in line
    assert "failed: src/careplan-fail-1.test.tsx, src/presign-fail-2.test.tsx" in line
    rec = json.loads((out / "pinset.json").read_text())
    assert rec["files_failed"] == 2 and rec["failed"] == ["src/careplan-fail-1.test.tsx", "src/presign-fail-2.test.tsx"]
    assert fr.leg_summary(out / "pinset.sum") == line


def test_lr4_not_counted_said(tmp_path, capsys):
    rc, out = _run(tmp_path, ["src/a.test.tsx", "src/Planted-nocount.test.tsx", "src/c.test.tsx"])
    assert rc == 0
    line = capsys.readouterr().out.strip().splitlines()[-1]
    assert "counted 2 of 3" in line and "not counted: src/Planted-nocount.test.tsx" in line


def test_lr5_no_verdict_and_bare_rc(tmp_path, capsys):
    rec = lr.judge("p", ["a.test.ts"], [{"part": "p-part-00", "files": ["a.test.ts"], "rc": 1,
                                         "log_text": "No test files found, exiting with code 1\n"}])
    assert rec["rc"] == 1 and rec["no_verdict"] == ["p-part-00"]
    assert "no verdict (no count line): p-part-00" in rec["line"]
    rec = lr.judge("p", ["a.test.ts"], [{"part": "p-part-00", "files": ["a.test.ts"], "rc": 1,
                                         "log_text": " ✓  app  a.test.ts (1 tests)\n Test Files  1 passed (1)\n"
                                                     "      Tests  1 passed (1)\n"}])
    assert rec["rc"] == 1 and rec["files_failed"] == 0


def test_lr6_pytest(tmp_path):
    log = ("....F\nFAILED tests/test_b.py::test_x - AssertionError\nERROR tests/test_c.py - ImportError\n"
           "2 failed, 4 passed in 0.31s\n")
    rec = lr.judge("p", ["tests/test_a.py", "tests/test_b.py", "tests/test_c.py"],
                   [{"part": "p-part-00", "files": ["tests/test_a.py", "tests/test_b.py", "tests/test_c.py"],
                     "rc": 1, "log_text": log}])
    assert rec["rc"] == 1 and rec["failed"] == ["tests/test_b.py", "tests/test_c.py"]
    assert rec["tests_passed"] == 4 and rec["tests_failed"] == 2
    ok = lr.judge("p", ["tests/test_a.py"], [{"part": "p-part-00", "files": ["tests/test_a.py"], "rc": 0,
                                              "log_text": "...\n3 passed in 0.10s\n"}])
    assert ok["rc"] == 0 and "Test Files 1 passed · 0 failed" in ok["line"]


def test_lr7_sum_reads_written_logs(tmp_path, capsys):
    files = ["src/ok%02d.test.ts" % i for i in range(26)] + ["src/x-fail.test.ts"]
    rc, out = _run(tmp_path, files)
    first = capsys.readouterr().out.strip().splitlines()[-1]
    (out / "calls.txt").unlink()
    lst = tmp_path / "list.txt"
    assert lr.main(["sum", "--name", "pinset", "--list", str(lst), "--out-dir", str(out)]) == 1
    again = capsys.readouterr().out.strip().splitlines()[-1]
    assert again == first
    assert not (out / "calls.txt").exists()
    assert (out / "pinset.sum").read_text().strip() == first
    (out / "pinset-part-01.log").unlink()
    (out / "pinset-part-01.rc").unlink()
    assert lr.main(["sum", "--name", "pinset", "--list", str(lst), "--out-dir", str(out)]) == 1
    assert "no verdict (no count line): pinset-part-01" in capsys.readouterr().out


def test_lr8_finish_route_reads_last_line(tmp_path, capsys):
    rc, out = _run(tmp_path, ["src/a.test.ts", "src/b-fail.test.ts"])
    line = capsys.readouterr().out.strip().splitlines()[-1]
    leg_log = tmp_path / "leg.log"
    leg_log.write_text("heavy_leg: exit 1\n" + line + "\n")
    assert fr.leg_summary(leg_log) == line
    assert "1 failed" in fr.leg_summary(leg_log)
