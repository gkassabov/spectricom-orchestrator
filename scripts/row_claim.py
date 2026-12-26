#!/usr/bin/env python3
# filename: scripts/row_claim.py
"""[ROW-CLAIM-LOCK-1] One Kanban or bug row is given to one lane. (Kanban 2647; L-937, L-950; George 2026-12-25 20:31 ET Q98-44;
S7-CORE-99 Lane OR101; RA-3.) HT2 was given to LHR when SA2 had written it; rows 60, 61 and 63 went to two lanes at once.

  row_claim.py claim <lane dir> <row> [<row> …] [--for <bundle folder> …]
                                                  writes <lane dir>/ROWS; refused, nothing written, when another lane claims one
  row_claim.py free  <lane dir> [<row> …]         takes the rows (or all) off this lane's own list
  row_claim.py who   <session dir> <row> […]      says which lane claims each

A lane claims a row by its ROWS file (one line a row: `2634` or `2634 for lane-OR1`), or by a brief of its own whose `## Kanban:`
line names it (brief.draft.md). It is no OTHER lane's claim, so nothing is refused:
  the bundle folder  a seat writes and a folder of its own finishes: the claim names that folder (`--for lane-OR1`)
  a newer cut        lane-RT1 claimed it and lane-RT1R (R, T, with a number) goes on with it
  a stopped lane     its folder holds STOPPED: it claims nothing any more
  a successor        its HANDOVER.md is as new as its ROWS or newer: said, not refused (`claim` takes the row over)
Looked at: every lane-*/ of the lane's own session folder and of the session folders beside it that
changed in the last DAYS days. One flock on <root>/row-claims.lock is held from the look to the write, so two calls at the same
moment cannot both have a row. finish_route.py asks `other` for the rows of `--rows` before it runs a leg.
A row is a number (Kanban), or B<number> (the bug list). Exit 0 done · 1 another lane claims a row · 2 usage or unreadable.
"""
import argparse
import fcntl
import os
import re
import sys
import time
from pathlib import Path

NAME, LOCK, DAYS = "ROWS", "row-claims.lock", 4
ROW = re.compile(r"^(?:B?\d{1,5})$")
_LINE = re.compile(r"^(B?\d{1,5})(?:\s+for\s+(\S.*))?$")
_CUT = r"(?:[RrTt]\d*)+"                      # lane-RT1R, lane-WT1T: a newer cut of lane-RT1, lane-WT1
_KANBAN = re.compile(r"^##\s*Kanban:(.*)$", re.MULTILINE)


def rows_in(d: Path) -> dict:
    """{row: where it is claimed} for one lane folder; nothing for one that was stopped."""
    out = {}
    if (d / "STOPPED").exists():
        return out
    out.update({r: NAME for r in claimed_for(d)})
    try:
        m = _KANBAN.search((d / "brief.draft.md").read_text(encoding="utf-8", errors="replace")[:6000])
    except OSError:
        return out
    root = str(Path(__file__).resolve().parent.parent)
    if root not in sys.path:
        sys.path.insert(0, root)
    import prefire  # noqa: E402 — the one reader of a `## Kanban:` line
    for r in prefire.kanban_line_rows(m.group(1)) if m else []:
        out.setdefault(r, "its brief")
    return out


def claimed_for(d: Path) -> dict:
    """{row: [the bundle folders it is claimed for]} of the lane's ROWS file."""
    try:
        text = (d / NAME).read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return {}
    return {m.group(1): (m.group(2) or "").split() for m in map(_LINE.match, map(str.strip, text.splitlines())) if m}


def same_work(d: Path, lane: Path, row: str) -> bool:
    """Is the claim of `d` on this row the work of `lane`: its bundle folder, or an older cut of it? The bundle folder's newer cut too."""
    names = [d.name, *claimed_for(d).get(row, [])] if d.parent == lane.parent or claimed_for(d).get(row) else []
    return any(re.fullmatch(re.escape(n) + "(?:%s)?" % _CUT, lane.name) for n in names)


def handed_over(d: Path) -> bool:
    try:
        return (d / "HANDOVER.md").stat().st_mtime >= (d / NAME).stat().st_mtime
    except OSError:
        return False


def lanes(session: Path) -> list:
    """Every lane folder of this session and of the sessions beside it that changed in the last DAYS days."""
    out, old = [], time.time() - DAYS * 86400
    for s in sorted(session.parent.iterdir()):
        try:
            if s == session or (re.match(r"s\w*core\d+$", s.name) and s.stat().st_mtime > old):
                out += [d for d in sorted(s.glob("lane-*")) if d.is_dir() and d.stat().st_mtime > old]
        except OSError:
            continue
    return out


def other(lane: Path, rows: list) -> dict:
    """{row: "<session>/<lane> (<where>)"} for each row that a lane other than `lane` claims; `where` is ROWS (it refuses), "its brief" or
    "ROWS, handed over" (both are said only). A folder that cannot be read raises."""
    lane, out = Path(lane).resolve(), {}
    for d in lanes(lane.parent):
        if d.resolve() == lane:
            continue
        for r, where in rows_in(d).items():
            if r in rows and not same_work(d.resolve(), lane, r):
                text = "%s/%s (%s%s)" % (d.parent.name, d.name, where, ", handed over" if where == NAME and handed_over(d) else "")
                if r not in out or refuses(text) and not refuses(out[r]):
                    out[r] = text
    return out


def refuses(text: str) -> bool:
    return text.endswith("(%s)" % NAME)


class Held:
    def __init__(self, root: Path):
        self.fd = os.open(str(root / LOCK), os.O_RDWR | os.O_CREAT, 0o644)

    def __enter__(self):
        fcntl.flock(self.fd, fcntl.LOCK_EX)

    def __exit__(self, *_):
        os.close(self.fd)


def _write(lane: Path, rows: dict) -> None:
    tmp = lane / (NAME + ".tmp")
    tmp.write_text("".join("%s%s\n" % (r, " for " + " ".join(f) if f else "") for r, f in rows.items()), encoding="utf-8")
    os.replace(tmp, lane / NAME)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="row_claim.py", description=__doc__.split("\n")[0])
    ap.add_argument("verb", choices=("claim", "free", "who"))
    ap.add_argument("dir")
    ap.add_argument("rows", nargs="*")
    ap.add_argument("--for", dest="folders", action="append", default=[], help="the bundle folder that will finish these rows")
    a = ap.parse_args(argv)
    d, bad = Path(a.dir).resolve(), [r for r in a.rows if not ROW.match(r)]
    if not d.is_dir() or bad or (a.verb != "free" and not a.rows):
        print("row_claim: %s" % ("no row: %s" % ", ".join(bad) if bad else "no folder %s" % d if not d.is_dir() else "name the rows"))
        return 2
    try:
        if a.verb == "who":
            found = {}
            for l in lanes(d):
                for r, where in rows_in(l).items():
                    found.setdefault(r, []).append("%s/%s (%s)" % (l.parent.name, l.name, where))
            for r in a.rows:
                print("row %s: %s" % (r, " · ".join(found.get(r, [])) or "no lane"))
            return 0
        if not d.name.startswith("lane-"):
            print("row_claim: %s is no lane folder" % d)
            return 2
        with Held(d.parent.parent):
            mine = claimed_for(d)
            if a.verb == "free":
                _write(d, {r: f for r, f in mine.items() if a.rows and r not in a.rows})
                print("row_claim: %s freed %s" % (d.name, ", ".join(a.rows) or "all its rows"))
                return 0
            taken = other(d, a.rows)
            hard = {r: w for r, w in taken.items() if not w.endswith("handed over)")}
            if hard:
                print("row_claim: REFUSED, nothing written — " + " · ".join("row %s is with %s" % kv for kv in hard.items()))
                return 1
            for kv in taken.items():
                print("row_claim: row %s was with %s, taken over" % kv)
            folders = [Path(f).name for f in a.folders]
            _write(d, {**mine, **{r: list(dict.fromkeys(mine.get(r, []) + folders)) for r in a.rows}})
    except OSError as e:
        print("row_claim: not read (%s) — nothing written" % e)
        return 2
    print("row_claim: %s has %s" % (d.name, ", ".join(a.rows)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
