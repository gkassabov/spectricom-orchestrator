#!/usr/bin/env python3
"""[LEG-RUNS-1] One lane test leg over a long file list, told truly.

A lane's pinset / sweep leg names hundreds of test files, but a pre-READY vitest leg may name at most 25
(the U-1 file cap). Lanes split the list in bash and summed the runs' "passed" counts, and three things went
wrong on 2026-12-18 (S7-CORE-87 / -88): a `$n-part-0*` glob ran parts 00-09 of 13 while the leg still claimed all
313 files (lane-PT2 11:30, the same glob in lane-PSV4 legD.sh); a sum of "passed" alone printed "Test Files 308
passed" for a red leg and hid its 4 failed files (00pt2 attempt 1r); a listed file vitest never counted was a silent
gap (M059 Planted.test.tsx). This tool does the split, the runs and the sum in one place:

  run   — LEG-RUNS-SPLIT-1: the list (blank / '#' lines dropped, duplicates once, order kept) is cut into runs of at
          most --max files (1..25, no globbing); each run is `<runner> <out-dir> <name>-part-NN <cwd> <cmd…> <files…>`
          (the lane runner signature of hleg.sh / legrun.sh, which writes <out-dir>/<name>-part-NN.log), or, with no
          --runner, `<cmd…> <files…>` run in --cwd with its output written to that log.
  sum   — LEG-RUNS-SUM-1: the same judgement read back from the logs a run already wrote (nothing is run).
  Both  — LEG-RUNS-COUNT-1: each run's log is read for vitest's "Test Files" / "Tests" lines or pytest's last count
          line; failed files are named (vitest FAIL lines, pytest FAILED / ERROR ids); for vitest, a listed file the
          run never named is "not counted" (said, not a red); a run whose log holds no count line is "no verdict".
          One line goes last to stdout — finish_route.py's {LEG:<name>} reads it — and to <out-dir>/<name>.sum, the
          whole record to <out-dir>/<name>.json.

Exit 0 only when every run exited 0, no file failed and every run gave a verdict; 1 otherwise; 2 usage (an unreadable
list, --max outside 1..25, no command). Read-only on the repo; it writes only under --out-dir.
"""
import argparse
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

MAX_FILES = 25                       # the U-1 file cap: most files one pre-READY vitest leg may name
ANSI = re.compile(r"\x1b\[[0-9;]*m")
TEST_PATH = r"[\w./@()+-]+\.(?:test|spec)\.[cm]?[jt]sx?"
V_FILES = re.compile(r"^\s*Test Files\s+(.*)$")
V_TESTS = re.compile(r"^\s*Tests\s+(\d.*)$")
V_FAIL = re.compile(r"^\s*(?:FAIL|×|✗)\s+(?:\S+\s+)??(" + TEST_PATH + r")(?=\s|$|\s>)")
V_SEEN = re.compile(r"^\s*(?:✓|√|↓|FAIL|×|✗|❯)\s+(?:\S+\s+)??(" + TEST_PATH + r")(?=\s|$)")
COUNT = re.compile(r"(\d+)\s+(failed|passed|skipped|todo|errors?)\b")
TOTAL = re.compile(r"\((\d+)\)\s*$")
P_LAST = re.compile(r"^=*\s*(?:\d+ (?:failed|passed|errors?|skipped|deselected|xfailed|xpassed|warnings?)(?:, )?)+"
                    r"(?:\s+in\s+[\d.]+s)?.*?=*\s*$")
P_FAIL = re.compile(r"^(?:FAILED|ERROR)\s+([\w./-]+\.py)(?:::|\s|$)")


def read_list(path: str) -> list:
    """The list's files in order: blank and '#' lines dropped, a duplicate kept once."""
    out, seen = [], set()
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        f = line.strip()
        if f and not f.startswith("#") and f not in seen:
            seen.add(f)
            out.append(f)
    return out


def chunks(files: list, size: int) -> list:
    return [files[i:i + size] for i in range(0, len(files), size)]


def part_name(name: str, i: int) -> str:
    return "%s-part-%02d" % (name, i)


def _counts(text: str) -> dict:
    c = {}
    for n, word in COUNT.findall(text):
        key = "error" if word.startswith("error") else word
        c[key] = c.get(key, 0) + int(n)
    return c


def judge_log(text: str, listed: list) -> dict:
    """What one run's log says: kind (vitest / pytest / none), file and test counts, failed files, uncounted files."""
    lines = [ANSI.sub("", l).rstrip() for l in text.splitlines()]
    r = {"kind": "none", "files_passed": 0, "files_failed": 0, "files_total": None, "tests_passed": 0,
         "tests_failed": 0, "failed": [], "not_counted": []}
    vf = [V_FILES.match(l) for l in lines]
    vf = [m.group(1) for m in vf if m]
    if vf:
        r["kind"] = "vitest"
        c = _counts(vf[-1])
        r["files_passed"], r["files_failed"] = c.get("passed", 0), c.get("failed", 0)
        t = TOTAL.search(vf[-1])
        r["files_total"] = int(t.group(1)) if t else None
        vt = [m.group(1) for m in (V_TESTS.match(l) for l in lines) if m]
        if vt:
            tc = _counts(vt[-1])
            r["tests_passed"], r["tests_failed"] = tc.get("passed", 0), tc.get("failed", 0)
        failed, seen = [], set()
        for l in lines:
            m = V_FAIL.match(l)
            if m and m.group(1) not in failed:
                failed.append(m.group(1))
            s = V_SEEN.match(l)
            if s:
                seen.add(s.group(1))
        r["failed"] = failed
        if r["files_total"] is not None and r["files_total"] < len(listed):
            r["not_counted"] = [f for f in listed if f not in seen]
        if r["files_failed"] and not failed:
            r["failed"] = ["(%d unnamed)" % r["files_failed"]]
        return r
    last = [l for l in lines if P_LAST.match(l) and COUNT.search(l)]
    if last:
        r["kind"] = "pytest"
        c = _counts(last[-1])
        r["tests_passed"], r["tests_failed"] = c.get("passed", 0), c.get("failed", 0) + c.get("error", 0)
        failed = []
        for l in lines:
            m = P_FAIL.match(l)
            if m and m.group(1) not in failed:
                failed.append(m.group(1))
        r["failed"] = failed
        r["files_failed"] = len(failed) if failed else (1 if r["tests_failed"] else 0)
        r["files_passed"] = max(len(listed) - r["files_failed"], 0)
        r["files_total"] = None
    return r


def judge(name: str, files: list, runs: list) -> dict:
    """The leg's record from its runs: [{part, files, rc, log_text}] → totals, the summary line and the exit code."""
    rec = {"name": name, "listed": len(files), "runs": [], "files_passed": 0, "files_failed": 0, "counted": 0,
           "tests_passed": 0, "tests_failed": 0, "failed": [], "not_counted": [], "no_verdict": [], "rc": 0}
    vitest_total = True
    for run in runs:
        j = judge_log(run.get("log_text", ""), run["files"])
        rec["runs"].append({"part": run["part"], "files": len(run["files"]), "rc": run["rc"], **j})
        if run["rc"] != 0:
            rec["rc"] = 1
        if j["kind"] == "none":
            rec["no_verdict"].append(run["part"])
            rec["rc"] = 1
            continue
        rec["files_passed"] += j["files_passed"]
        rec["files_failed"] += j["files_failed"]
        rec["tests_passed"] += j["tests_passed"]
        rec["tests_failed"] += j["tests_failed"]
        rec["failed"] += [f for f in j["failed"] if f not in rec["failed"]]
        rec["not_counted"] += j["not_counted"]
        if j["files_total"] is None:
            vitest_total = False
        else:
            rec["counted"] += j["files_total"]
    if rec["files_failed"] or rec["tests_failed"]:
        rec["rc"] = 1
    parts = ["%s (%d files, %d runs) rc=%d: Test Files %d passed · %d failed"
             % (name, rec["listed"], len(runs), rec["rc"], rec["files_passed"], rec["files_failed"])]
    if vitest_total and runs:
        parts.append("counted %d of %d" % (rec["counted"], rec["listed"]))
    parts.append("Tests %d passed · %d failed" % (rec["tests_passed"], rec["tests_failed"]))
    if rec["failed"]:
        shown = rec["failed"][:6]
        parts.append("failed: %s%s" % (", ".join(shown), " (+%d more)" % (len(rec["failed"]) - 6)
                                        if len(rec["failed"]) > 6 else ""))
    if rec["not_counted"]:
        parts.append("not counted: %s" % ", ".join(rec["not_counted"][:6]))
    if rec["no_verdict"]:
        parts.append("no verdict (no count line): %s" % ", ".join(rec["no_verdict"]))
    rec["line"] = " · ".join(parts)
    return rec


def write_record(out_dir: Path, rec: dict) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / ("%s.sum" % rec["name"])).write_text(rec["line"] + "\n", encoding="utf-8")
    (out_dir / ("%s.json" % rec["name"])).write_text(json.dumps(rec, indent=1) + "\n", encoding="utf-8")


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def cmd_run(a, cmd: list) -> int:
    files = read_list(a.list)
    out_dir = Path(a.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    runs = []
    for i, batch in enumerate(chunks(files, a.max)):
        part = part_name(a.name, i)
        log = out_dir / ("%s.log" % part)
        if a.runner:
            argv = shlex.split(a.runner) + [str(out_dir), part, a.cwd] + cmd + batch
            rc = subprocess.run(argv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode
        else:
            with open(log, "w", encoding="utf-8") as fh:
                rc = subprocess.run(cmd + batch, cwd=a.cwd, stdout=fh, stderr=subprocess.STDOUT).returncode
        runs.append({"part": part, "files": batch, "rc": rc, "log_text": _read(log)})
    rec = judge(a.name, files, runs)
    write_record(out_dir, rec)
    print(rec["line"])
    return rec["rc"]


def cmd_sum(a) -> int:
    files = read_list(a.list)
    out_dir = Path(a.out_dir)
    runs = []
    for i, batch in enumerate(chunks(files, a.max)):
        part = part_name(a.name, i)
        log = out_dir / ("%s.log" % part)
        rc_file = out_dir / ("%s.rc" % part)
        text = _read(log)
        rc_text = _read(rc_file).strip()
        rc = int(rc_text) if rc_text.lstrip("-").isdigit() else (0 if text else 1)
        runs.append({"part": part, "files": batch, "rc": rc, "log_text": text})
    rec = judge(a.name, files, runs)
    write_record(out_dir, rec)
    print(rec["line"])
    return rec["rc"]


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = []
    if "--" in argv:
        i = argv.index("--")
        argv, cmd = argv[:i], argv[i + 1:]
    p = argparse.ArgumentParser(prog="leg_runs.py", description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="sub", required=True)
    for s in ("run", "sum"):
        q = sub.add_parser(s)
        q.add_argument("--name", required=True)
        q.add_argument("--list", required=True)
        q.add_argument("--out-dir", required=True)
        q.add_argument("--max", type=int, default=MAX_FILES)
        if s == "run":
            q.add_argument("--cwd", default=os.getcwd())
            q.add_argument("--runner", default="")
    try:
        a = p.parse_args(argv)
    except SystemExit as e:
        return 2 if e.code else 0
    if not 1 <= a.max <= MAX_FILES:
        print("leg_runs: --max %d is outside 1..%d (the U-1 file cap)" % (a.max, MAX_FILES), file=sys.stderr)
        return 2
    try:
        read_list(a.list)
    except OSError as e:
        print("leg_runs: list %s unreadable: %s" % (a.list, e), file=sys.stderr)
        return 2
    if a.sub == "run":
        if not cmd:
            print("leg_runs: run needs the test command after --", file=sys.stderr)
            return 2
        return cmd_run(a, cmd)
    return cmd_sum(a)


if __name__ == "__main__":
    sys.exit(main())
