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
[LANE-CLAIM-EVIDENCE-1] (Kanban 2646; L-919, L-928, L-973; George 2026-12-25 20:31 ET Q98-44; S7-CORE-99 Lane OR101; RA-3)
`lint --claims` also names, as `no-proof`, a stamped line that says changed / edited / written / checked / verified / started /
done / merged / stored and carries nothing that shows it. Proof is: a diff hunk (`@@ -1,2 +1,3 @@`, `+12 -3`), a file with its
line or version (`prefire.py:120`, `…_v0-37`), a commit or sha (7+ hex), a process id (`pid 123`), an exit (`rc=0`, `exit 0`), a
count of a run (`12 passed`, `8 of 8`), a row (`row 2634`), an output file. "not started", "to be checked", a question and a plan
("next: …") claim nothing. A line that begins with its day but no "- " is read too, and a log in which no stamped line was read
is said ("0 stamped lines read"). PS1 logged a refused write as done and LH1 a driver as started that was not.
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
_CLAIM = re.compile(r"\b(?:changed|edited|written|wrote|checked|verified|started|restarted|done|finished|merged|stored|enqueued|"
                    r"deleted|removed)\b", re.IGNORECASE)
_NO_CLAIM = re.compile(r"\b(?:not|never|no|nothing|un|to be|will be|must be|is|are|when|once|until|before|after|if|unless|gets?|being)\s+(?:yet\s+|been\s+|"
                       r"it\s+is\s+|all\s+)?$", re.IGNORECASE)
_PLAN = re.compile(r"\b(?:next|then|plan|todo|open)\s*:", re.IGNORECASE)
_PROOF = re.compile(
    r"@@ -\d|(?<!\w)[+]\d+\s*/?\s*[-−]\d+\b|\b[\w./-]+\.\w{1,5}:\d+|_v\d+-\d+|\bv\d+-\d+\b|\b(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{7,40}\b"
    r"|\bpids?\s*[=:]?\s*\d+|\b(?:rc|exit|returncode)\s*[=:]?\s*-?\d+|\b\d+\s+(?:passed|failed|green|red|tests?|cases?|files?|rows?|lines?|hits?|errors?)\b"
    r"|\b\d+\s+(?:of|/)\s*\d+\b|\b\d+/\d+\b|\brows?\s+\d+|\bB?\d+\s+rows?\b|[\w-]+\.(?:out|log|txt|patch|state|json|sum)\b", re.IGNORECASE)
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


def _as_bullet(raw: str) -> str:
    return "- " + raw if re.match(r"\d{4}-\d{2}-\d{2}[ T]\d{1,2}:\d", raw) else raw


def claims_text(lines: list) -> list:
    """[LANE-CLAIM-EVIDENCE-1] [(line no, "no-proof", "<stamp> <word>")]: a stamped line that claims an act and shows nothing of it."""
    out = []
    for n, raw in enumerate(map(_as_bullet, lines), 1):
        got = read_stamp(raw)
        if not got or _PROOF.search(raw[raw.find(got[0]) + len(got[0]):]):
            continue
        plan = _PLAN.search(raw)
        body = raw[:plan.start()] if plan else raw
        hit = next((m for m in _CLAIM.finditer(body) if not _NO_CLAIM.search(body[:m.start()])
                    and not re.match(r"[^.;·]*\?", body[m.end():])), None)
        if hit:
            out.append((n, "no-proof", "%s says '%s'" % (got[0], hit.group(0))))
    return out


def lint_files(paths: list, tolerance: float = 5.0, claims: bool = False) -> tuple:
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
        for n, kind, text in sorted(lint_text(lines, mtime, tolerance) + (claims_text(lines) if claims else [])):
            out.append({"file": p, "line": n, "kind": kind, "stamp": text})
    return out, bad


def summary(found: list, files: int) -> str:
    c = {k: sum(1 for f in found if f["kind"] == k) for k in ("estimated", "out-of-order", "ahead")}
    none = sum(1 for f in found if f["kind"] == "no-proof")
    return ("lane_log lint: %d finding(s) in %d file(s) (estimated %d, out-of-order %d, ahead %d%s)"
            % (len(found), files, c["estimated"], c["out-of-order"], c["ahead"], ", no-proof %d" % none if none else ""))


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
    a2.add_argument("--claims", action="store_true", help="also name a claim that carries no proof (LANE-CLAIM-EVIDENCE-1)")
    a = ap.parse_args(argv)
    if a.cmd == "add":
        print(add(a.log, " ".join(a.words)))
        return 0
    if a.cmd == "lint":
        if a.tolerance_min < 0:
            print("usage: --tolerance-min must be >= 0", file=sys.stderr)
            return 2
        found, bad = lint_files(a.logs, a.tolerance_min, a.claims)
        if a.json:
            print(json.dumps({"findings": found, "unreadable": bad}, indent=1))
        else:
            for f in found:
                print("%s:%d: %s — %s" % (f["file"], f["line"], f["kind"], f["stamp"]))
            for p in bad:
                print("unreadable: %s" % p)
            print(summary(found, len(a.logs) - len(bad)))
            for p in [p for p in a.logs if a.claims and p not in bad]:
                with open(p, encoding="utf-8", errors="replace") as f:
                    if not any(read_stamp(_as_bullet(raw)) for raw in f):
                        print("%s: 0 stamped lines read" % p)
        if bad:
            return 2
        return 1 if found else 0
    ap.print_usage(sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
