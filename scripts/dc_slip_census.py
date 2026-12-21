#!/usr/bin/env python3
# filename: scripts/dc_slip_census.py
"""[DC-SLIP-CENSUS-1] S7-CORE-88 Lane OR (retro 2026-12-18 §12b L-796 / L-862 DC-DOLLAR; dream DR-2026-12-18-5;
RA-3: a new read-only census, no gate changes).

Rule #27: a desktop-commander command never carries `$`, `$( )` or a backtick — the lane writes a script and runs it.
Slips were counted from lanes' own logs (dream 12-18: ~17 by 9 actors on 12-17); desktop-commander's own tool-call log
(`~/.claude-server-commander/claude_tool_call.log`, one line per call: `<UTC ISO> | <tool> | Arguments: <json>`) held
107 of 1,368 start_process commands with `$` or a backtick on 12-17 and 179 of 2,583 on 12-18 (UTC days, Lane OR
measure 17:00 ET). desktop-commander has no hook that refuses a character, so the number is read from its log.

  python3 scripts/dc_slip_census.py [--since ISO] [--until ISO] [--log PATH] [--max N] [--json] [--list K]

Reads start_process calls in [since, until) (an ISO time with no zone is local time; default since = 24 h ago) from
the log and every rotated `claude_tool_call_*.log` beside it, and counts each command carrying `$` or a backtick.
Each slip is put to a lane: the first `_eos/<session>/lane-<X>` in the command, else `gemma/other`. The kinds are
`$(`, `$var` (any other `$`) and backtick. No command text is ever printed (a command can hold a token): a listed slip
is its UTC time, lane and kinds. Last line:
  `DC slips <since> → <until>: N of M start_process commands carry $ or a backtick (lane-PT 3, gemma/other 2, …)`
Exit 0; with --max N, exit 1 when N slips > max; 2 usage / no log. --json prints the record instead.

[LANE-WIDE-FIND-GUARD-1] S7-CORE-91 Lane OE4 (Lane SIM11 12-21 05:33 ET: a home-wide `find` sent through desktop-commander,
which no hook sees): each start_process command is also read by the executor hook's own wide-search judge
(executor/hooks/long_wait.py judge_text, a private instance, its wide-grep half only; the working directory unknown —
only a path the command names, or one after a `cd` it names, counts): a recursive grep / rg or a `find` over $HOME,
~/_eos or `/`, through `bash -c '…'` bodies and scripts fed to a shell. The record gains `wide` (count),
`wide_by_lane`, `wide_list`; the last line gains ` · wide searches W (lane …)` when W > 0; a listed slip or wide search
is time, lane, kinds only. When the judge cannot be loaded, `wide` is None and nothing is added (never 0).
"""
import argparse
import glob
import json
import os
import re
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone

DEFAULT_LOG = os.path.expanduser("~/.claude-server-commander/claude_tool_call.log")
_LINE = re.compile(r"^(\d{4}-\d{2}-\d{2}T[\d:.]+Z?) \| (\S+)\s*\| Arguments: (.*)$")
_LANE = re.compile(r"_eos/[^/\s'\"]+/(lane-[A-Za-z0-9_.-]+)")
OTHER = "gemma/other"


def parse_when(text: str) -> datetime:
    """An ISO time as an aware UTC datetime; a time with no zone is local time."""
    t = datetime.fromisoformat(text.strip().replace("Z", "+00:00"))
    if t.tzinfo is None:
        t = t.astimezone()
    return t.astimezone(timezone.utc)


def kinds(cmd: str) -> list:
    """The rule #27 kinds a command carries: '$(', '$var', 'backtick' (in that order, each once)."""
    out = []
    if "$(" in cmd:
        out.append("$(")
    if re.search(r"\$(?!\()", cmd):
        out.append("$var")
    if "`" in cmd:
        out.append("backtick")
    return out


def lane_of(cmd: str) -> str:
    m = _LANE.search(cmd)
    return m.group(1) if m else OTHER


_ROTATED_DAY = re.compile(r"_(\d{4}-\d{2}-\d{2})_[\d-]+\.log$")


def log_files(path: str, since: datetime = None, until: datetime = None) -> list:
    """The log and its rotated siblings (`<stem>_*.log`), oldest name first, the live log last. A rotated file is
    named for the day it was rotated (its newest line); one rotated before `since`'s UTC day is skipped. With `until`
    ([LANE-DC-DOLLAR-GUARD-1]: opx5 reads a session window, and a month of logs is ~180 MB / ~27 s): the files after
    the first one rotated on a UTC day after `until`'s — the live log included — hold only later lines and are
    skipped."""
    stem, ext = os.path.splitext(path)
    rotated, done = [], False
    for f in sorted(glob.glob(glob.escape(stem) + "_*" + ext)):
        m = _ROTATED_DAY.search(f)
        if since is not None and m and m.group(1) < since.strftime("%Y-%m-%d"):
            continue
        if done:
            continue
        rotated.append(f)
        if until is not None and m and m.group(1) > until.strftime("%Y-%m-%d"):
            done = True
    return rotated + ([path] if os.path.isfile(path) and not done else [])


LONG_WAIT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "executor", "hooks",
                         "long_wait.py")
_WIDE_LINE = "🛡 wide grep:"


def _wide_judge(home=None, path=None):
    """[LANE-WIDE-FIND-GUARD-1] cmd -> True when the executor hook's own judge (executor/hooks/long_wait.py
    judge_text, a private instance loaded by path; only its wide-grep half on) says the command searches $HOME, ~/_eos
    or `/` — grep / rg / find, through `cd`, `bash -c '…'` bodies and scripts fed to a shell. desktop-commander's
    working directory is not logged, so a relative path counts only after a `cd` the command names. None when the
    judge cannot be loaded."""
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location("_dc_census_long_wait", path or LONG_WAIT)
        lw = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(lw)
        nf = lw._parser()
    except Exception:
        return None
    lw._GREP.update(on=True, home=str(home or os.path.expanduser("~")))
    lw._KILL_ON[0] = False                          # the wide-grep half only: a kill, a secret read or a long sleep
    lw._SECRET["on"] = False                        # line would hide a wide search behind it
    lw.sleep_seconds = lambda args: 0.0

    reader_gone = lw.MSG_GREP_READER.split("(")[0]

    def judge(cmd: str) -> bool:
        try:
            line = lw.judge_text(nf, cmd, None, 0) or ""
        except Exception:
            return False
        return line.startswith(_WIDE_LINE) and not line.startswith(reader_gone)
    return judge


def census(files: list, since: datetime, until: datetime, home=None) -> dict:
    total, slips, by_lane, by_kind = 0, [], Counter(), Counter()
    judge, wide, wide_by_lane = _wide_judge(home), [], Counter()
    for f in files:
        try:
            fh = open(f, encoding="utf-8", errors="replace")
        except OSError:
            continue
        with fh:
            for raw in fh:
                m = _LINE.match(raw.rstrip("\n"))
                if not m or m.group(2) != "start_process":
                    continue
                try:
                    at = parse_when(m.group(1))
                except ValueError:
                    continue
                if not (since <= at < until):
                    continue
                try:
                    cmd = json.loads(m.group(3)).get("command", "")
                except (ValueError, AttributeError):
                    continue
                if not isinstance(cmd, str):
                    continue
                total += 1
                if judge is not None and judge(cmd):          # [LANE-WIDE-FIND-GUARD-1]
                    wl = lane_of(cmd)
                    wide.append({"at": at.strftime("%Y-%m-%dT%H:%M:%SZ"), "lane": wl, "kinds": ["wide"]})
                    wide_by_lane[wl] += 1
                k = kinds(cmd)
                if k:
                    lane = lane_of(cmd)
                    slips.append({"at": at.strftime("%Y-%m-%dT%H:%M:%SZ"), "lane": lane, "kinds": k})
                    by_lane[lane] += 1
                    for x in k:
                        by_kind[x] += 1
    return {"since": since.strftime("%Y-%m-%dT%H:%M:%SZ"), "until": until.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "start_process": total, "slips": len(slips), "by_lane": dict(by_lane.most_common()),
            "by_kind": dict(by_kind), "list": slips,
            "wide": None if judge is None else len(wide), "wide_by_lane": dict(wide_by_lane.most_common()),
            "wide_list": wide}


def summary(rec: dict) -> str:
    lanes = ", ".join("%s %d" % kv for kv in rec["by_lane"].items())
    wl = ", ".join("%s %d" % kv for kv in (rec.get("wide_by_lane") or {}).items())
    return ("DC slips %s → %s: %d of %d start_process commands carry $ or a backtick%s"
            % (rec["since"], rec["until"], rec["slips"], rec["start_process"], " (%s)" % lanes if lanes else "")
            + (" · wide searches %d (%s)" % (rec["wide"], wl) if rec.get("wide") else ""))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--since", help="ISO time (no zone = local); default 24 h ago")
    ap.add_argument("--until", help="ISO time (no zone = local); default now")
    ap.add_argument("--log", default=DEFAULT_LOG, help="desktop-commander tool-call log (rotated siblings read too)")
    ap.add_argument("--max", type=int, help="exit 1 when the slips are more than this")
    ap.add_argument("--json", action="store_true", help="print the record as JSON")
    ap.add_argument("--list", type=int, default=10, help="slips listed (time, lane, kinds — never the command)")
    a = ap.parse_args(argv)
    now = datetime.now(timezone.utc)
    try:
        since = parse_when(a.since) if a.since else now - timedelta(hours=24)
        until = parse_when(a.until) if a.until else now
    except ValueError as e:
        print("usage: --since / --until must be ISO times (%s)" % e, file=sys.stderr)
        return 2
    files = log_files(os.path.expanduser(a.log), since, until)
    if not files:
        print("no desktop-commander log at %s" % a.log, file=sys.stderr)
        return 2
    rec = census(files, since, until)
    if a.json:
        print(json.dumps(rec, indent=1))
    else:
        for s in rec["list"][:max(0, a.list)]:
            print("  %s  %s  %s" % (s["at"], s["lane"], " ".join(s["kinds"])))
        if rec["slips"] > max(0, a.list):
            print("  (+%d more; --list N or --json shows them)" % (rec["slips"] - max(0, a.list)))
        print(summary(rec))
    return 1 if a.max is not None and rec["slips"] > a.max else 0


if __name__ == "__main__":
    sys.exit(main())
