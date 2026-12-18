#!/usr/bin/env python3
# filename: scripts/lane_log.py
"""[LANE-LOG-STAMP-1] [LANE-LOG-LINT-1] S7-CORE-88 Lane OR (rule #2 "a time → which file, never invent one"; lane
prompts "stamp every log line from `date`, never estimate"; RA-3: a new lane tool and a read-only lint).

Measured 2026-12-18: Lane GT wrote four lines stamped "15:3x" / "15:4x" between 15:20 and 15:29 (its own slip line
15:29:51); Lane PT's 13:50-13:57 stamps ran ~7 min ahead of the clock (`date` read 13:48:09); the session log carries
"15:0x". A stamp typed by hand is a guess; a guess in a log becomes a "measured" time in the next report.

  python3 scripts/lane_log.py add <log> <words…>      one line `- YYYY-MM-DD HH:MM:SS <TZ> — <words>` appended,
                                                     stamped from this machine's clock (the file is made if missing)
  python3 scripts/lane_log.py lint <log>… [--tolerance-min N] [--json]

lint reads each bullet line's leading stamp (`- [YYYY-MM-DD ]HH:MM[:SS] …`; a bold `**` before it is allowed) and
says three kinds, one line each (`<file>:<n>: <kind> — <stamp>`):
  estimated     a stamp with a guessed digit (`15:3x`) or a `~` before it — never read from a clock
  out-of-order  a stamp more than --tolerance-min (default 5) minutes BEFORE the latest stamp above it in the file,
                and less than 12 h before it (a bigger drop is a new day) — one of the two was not read from the clock;
                said as `<stamp> after <that latest stamp>`
  ahead         the file's last stamped line more than --tolerance-min minutes LATER than the file's own mtime (same
                day, under 12 h) — written ahead of the clock
Lines without a leading stamp are not judged. Last line: `lane_log lint: N finding(s) in F file(s) (estimated E,
out-of-order O, ahead A)`. Exit 0 clean, 1 any finding, 2 usage / unreadable file.
"""
import argparse
import json
import os
import re
import sys
from datetime import datetime

_STAMP = re.compile(r"^\s*[-*]\s+(?:\*\*)?(?P<date>\d{4}-\d{2}-\d{2}[ T])?(?P<tilde>~\s?)?"
                    r"(?P<h>\d{1,2}):(?P<m1>\d)(?P<m2>[\dxX])(?::(?P<s>\d{2}))?(?![\d])")
DAY_MIN = 24 * 60
HALF_DAY_MIN = 12 * 60


def stamp_line(now: datetime = None) -> str:
    """`YYYY-MM-DD HH:MM:SS <TZ>` read from the clock (local time)."""
    now = (now or datetime.now()).astimezone()
    return now.strftime("%Y-%m-%d %H:%M:%S ") + (now.tzname() or "")


def add(path: str, words: str, now: datetime = None) -> str:
    line = "- %s — %s" % (stamp_line(now).rstrip(), words.strip())
    d = os.path.dirname(os.path.abspath(path))
    os.makedirs(d, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(line + "\n")
    return line


def read_stamp(line: str):
    """(stamp text, estimated?, minute of day as a float or None, date or None) of a line's leading stamp, or None."""
    m = _STAMP.match(line)
    if not m:
        return None
    h, m1, m2 = int(m.group("h")), m.group("m1"), m.group("m2")
    text = m.group(0).lstrip(" \t-*").lstrip("*").strip()
    if m.group("tilde") or m2 in "xX":
        return text, True, None, None
    if h > 23 or int(m1) > 5:
        return None
    minute = h * 60 + int(m1 + m2) + (int(m.group("s")) / 60.0 if m.group("s") else 0.0)
    return text, False, minute, (m.group("date") or "").strip() or None


def lint_text(lines: list, mtime: datetime = None, tolerance: float = 5.0) -> list:
    """[(line no, kind, stamp)] for one file's lines; `mtime` is the file's local modification time."""
    found, top, top_text, top_date, last = [], None, "", None, None
    for n, raw in enumerate(lines, 1):
        got = read_stamp(raw)
        if not got:
            continue
        text, guessed, minute, date = got
        if guessed:
            found.append((n, "estimated", text))
            continue
        if date and top_date and date != top_date:
            top = None                                     # a dated new day starts the order again
        if top is not None:
            drop = top - minute
            if tolerance < drop < HALF_DAY_MIN:
                found.append((n, "out-of-order", "%s after %s" % (text, top_text)))
            elif drop >= HALF_DAY_MIN:
                top, top_text = minute, text               # an undated new day
        if top is None or minute > top:
            top, top_text = minute, text
        top_date = date or top_date
        last = (n, text, minute, date)
    if last and mtime is not None:
        n, text, minute, date = last
        same_day = date is None or date == mtime.strftime("%Y-%m-%d")
        at = mtime.hour * 60 + mtime.minute + mtime.second / 60.0
        if same_day and tolerance < minute - at < HALF_DAY_MIN:
            found.append((n, "ahead", text))
    return found


def lint_files(paths: list, tolerance: float = 5.0) -> tuple:
    """(findings [{file, line, kind, stamp}], unreadable [paths])."""
    out, bad = [], []
    for p in paths:
        try:
            with open(p, encoding="utf-8", errors="replace") as f:
                lines = f.read().splitlines()
            mtime = datetime.fromtimestamp(os.path.getmtime(p))
        except OSError:
            bad.append(p)
            continue
        for n, kind, text in lint_text(lines, mtime, tolerance):
            out.append({"file": p, "line": n, "kind": kind, "stamp": text})
    return out, bad


def summary(found: list, files: int) -> str:
    c = {k: sum(1 for f in found if f["kind"] == k) for k in ("estimated", "out-of-order", "ahead")}
    return ("lane_log lint: %d finding(s) in %d file(s) (estimated %d, out-of-order %d, ahead %d)"
            % (len(found), files, c["estimated"], c["out-of-order"], c["ahead"]))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd")
    a1 = sub.add_parser("add", help="append one clock-stamped line")
    a1.add_argument("log")
    a1.add_argument("words", nargs="+")
    a2 = sub.add_parser("lint", help="judge the leading stamps of log lines")
    a2.add_argument("logs", nargs="+")
    a2.add_argument("--tolerance-min", type=float, default=5.0)
    a2.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "add":
        print(add(a.log, " ".join(a.words)))
        return 0
    if a.cmd == "lint":
        if a.tolerance_min < 0:
            print("usage: --tolerance-min must be >= 0", file=sys.stderr)
            return 2
        found, bad = lint_files(a.logs, a.tolerance_min)
        if a.json:
            print(json.dumps({"findings": found, "unreadable": bad}, indent=1))
        else:
            for f in found:
                print("%s:%d: %s — %s" % (f["file"], f["line"], f["kind"], f["stamp"]))
            for p in bad:
                print("unreadable: %s" % p)
            print(summary(found, len(a.logs) - len(bad)))
        if bad:
            return 2
        return 1 if found else 0
    ap.print_usage(sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
