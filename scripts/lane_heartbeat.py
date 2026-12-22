#!/usr/bin/env python3
# filename: scripts/lane_heartbeat.py
"""[LANE-HEARTBEAT-1] A silent authoring lane, and an empty lane slot while there is work to author, raise one alert each.

Why (dream DR-2026-12-20-5, George 2026-12-21 12:58 ET "all recs" E-3, D-S7CORE91-07; L-907, L-908): restarts stop lanes
without a word (four in two days, ~46 min lost on the worst), and a finished lane's slot waited for the next ~90-min tick
(7 gaps, ~485 min on 12-20). This is also the replacing check of the boot card #11 lane-chaining amendment.

  python3 scripts/lane_heartbeat.py --session-dir D [--silent-min 45] [--gap-min 15] [--slots 1] [--no-alert] [--json]

Reads one session folder: each D/lane-*/lane-log.md (its last clock-stamped line, scripts/lane_log.py's reader), its
lane.json (scripts/lane_state.py) and the times of the files in its legs/ and finish/ folders. A lane is
  ended    its last log line starts DONE / STOP / stand down (a "Lane X —" before it is allowed), or lane.json says done
  silent   not ended, and no log line and no leg / finish file for --silent-min minutes (a lane in a long leg is alive)
  stopped  the lane folder holds a file STOPPED ([LANE-STOPPED-MARK-1], S7-CORE-92 Lane OE6: George stopped lane-LG1 on
           purpose and every tick called it silent); its first line is the reason. It wins over the other states, is
           listed as "<lane> stopped: <reason>", and raises no alert — neither lane-silent nor a lane-gap counted from
           it. Remove the file when the lane is resumed. No file: nothing changes.
  running  the rest
Last sign of life older than 24 h: left out. Fewer running lanes than --slots ⇒ the slot is empty: the Kanban census
(kanban_census.py --json --no-merge-check) says how many rows can be authored or enqueued.
One line, always: `lane-gap: …`. Alerts (owner_alert.py kinds lane-silent, lane-gap — recorded for the tick, never a
desktop toast): one per silent lane, one per gap of --gap-min minutes or more with work waiting; the same event is never
pushed twice. A STOP marker in D: no gap alert. A census that cannot be read is said "not measured", never 0.
It starts, signals and changes nothing else. LANE_HEARTBEAT=off: nothing read, no alert, said.
Exit 0 nothing to do · 1 a silent lane or a gap with work waiting · 2 usage / no such folder.
"""
import argparse
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable, Optional

HERE = Path(__file__).resolve().parent
for p in (str(HERE), str(HERE.parent)):
    if p not in sys.path:
        sys.path.insert(0, p)
import lane_log  # noqa: E402
import owner_alert  # noqa: E402

OFF_VAR = "LANE_HEARTBEAT"
SILENT_MIN, GAP_MIN, SLOTS, MAX_AGE_H = 45.0, 15.0, 1, 24
CENSUS_TIMEOUT_S = 120
STOPPED = "STOPPED"                              # [LANE-STOPPED-MARK-1] the marker file in a lane folder
WORK = ("enqueue", "author")                     # kanban_census classes a lane can act on now
_ENDED = re.compile(r"^\W*(?:lane\s+[\w.-]+\W+)?(?:done|stop(?:ped)?|st(?:and(?:s|ing)?|ood) down)\b", re.IGNORECASE)


def off() -> bool:
    return os.environ.get(OFF_VAR, "").strip().lower() == "off"


def last_line(log: Path) -> tuple:
    """(time, words) of the last clock-stamped line with a date; (None, '') when there is none."""
    try:
        lines = log.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None, ""
    for text in reversed(lines):
        s = lane_log.read_stamp(text)
        if s and s[2] is not None and s[3]:
            at = datetime.fromisoformat(s[3]) + timedelta(minutes=s[2])
            return at, text.split(" — ", 1)[1] if " — " in text else ""
    return None, ""


def stopped_mark(d: Path) -> tuple:
    """(when, reason) of the lane's STOPPED file; (None, '') when there is none."""
    p = d / STOPPED
    try:
        at = datetime.fromtimestamp(p.stat().st_mtime)
    except OSError:
        return None, ""
    try:
        words = [l.strip() for l in p.read_text(encoding="utf-8", errors="replace").splitlines() if l.strip()]
    except OSError:
        words = []
    return at, words[0][:160] if words else "no reason written"


def _lane_json(d: Path) -> dict:
    try:
        got = json.loads((d / "lane.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return got if isinstance(got, dict) else {}


def _file_times(d: Path) -> list:
    out = []
    for sub in ("legs", "finish"):
        try:
            with os.scandir(d / sub) as it:
                out += [datetime.fromtimestamp(e.stat().st_mtime) for e in it if e.is_file()]
        except OSError:
            continue
    return out


def read_lanes(session: Path, now: datetime, silent_min: float = SILENT_MIN) -> list:
    """[{lane, state, life, ended_at, words}] of the session's lanes with a sign of life in the last MAX_AGE_H hours."""
    out = []
    for d in sorted(session.glob("lane-*")):
        said, words = last_line(d / "lane-log.md")
        js = _lane_json(d)
        times = [t for t in [said, *_file_times(d)] if t]
        try:
            times.append(datetime.fromisoformat(js["updated_at"]).replace(tzinfo=None))
        except (KeyError, TypeError, ValueError):
            pass
        mark, reason = stopped_mark(d)                                   # [LANE-STOPPED-MARK-1]
        if mark:
            if now - mark <= timedelta(hours=MAX_AGE_H):
                out.append({"lane": d.name, "state": "stopped", "life": mark, "words": reason,
                            "quiet_min": max(0, int((now - mark).total_seconds() / 60))})
            continue
        if not times or now - max(times) > timedelta(hours=MAX_AGE_H):
            continue
        ended = js.get("status") == "done" or bool(_ENDED.match(words))
        life = said if ended and said else max(times)
        quiet = (now - life).total_seconds() / 60
        state = "ended" if ended else "silent" if quiet >= silent_min else "running"
        out.append({"lane": d.name, "state": state, "life": life, "quiet_min": max(0, int(quiet)), "words": words})
    return out


def authorable(orch: Path, run: Callable = subprocess.run) -> tuple:
    """(rows a lane can author or enqueue now, None) or (None, why it was not measured)."""
    try:
        p = run([sys.executable, str(HERE / "kanban_census.py"), "--json", "--no-merge-check",
                 "--queue-dir", str(orch / "queue")], cwd=str(orch), capture_output=True, text=True,
                timeout=CENSUS_TIMEOUT_S)
        if p.returncode != 0:
            return None, "census exit %d" % p.returncode
        return sum(r.get("cls") in WORK for r in json.loads(p.stdout)["rows"]), None
    except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.TimeoutExpired) as e:
        return None, "census not run (%s)" % type(e).__name__


def beat(session: Path, orch: Path, now: Optional[datetime] = None, silent_min: float = SILENT_MIN,
         gap_min: float = GAP_MIN, slots: int = SLOTS, census: Callable = authorable) -> dict:
    now = now or datetime.now()
    lanes = read_lanes(session, now, silent_min)
    running = [l for l in lanes if l["state"] == "running"]
    silent = [l for l in lanes if l["state"] == "silent"]
    r = {"session": session.name, "running": [l["lane"] for l in running], "slots": slots, "last": None,
         "gap_min": None, "authorable": None, "why": None, "stop": (session / "STOP").exists(), "alerts": []}
    for l in silent:
        r["alerts"].append(("lane-silent", "%s %s has been silent %d min (no log line, leg or finish file); last line: %s"
                            % (session.name, l["lane"], l["quiet_min"], l["words"][:160] or "none"),
                            "lane-silent:%s:%s:%s" % (session.name, l["lane"], l["life"].isoformat(timespec="minutes"))))
    over = [l for l in lanes if l["state"] != "running"]
    if len(running) < slots:
        r["authorable"], r["why"] = census(orch)
        if over:
            last = max(over, key=lambda l: l["life"])
            r["last"], r["gap_min"] = last["lane"], last["quiet_min"]
            r["last_stopped"] = last["state"] == "stopped"
            if r["gap_min"] >= gap_min and r["authorable"] and not r["stop"] and not r["last_stopped"]:
                r["alerts"].append(("lane-gap", "%s: lane slot empty %d min since %s, %d row(s) to author or enqueue — "
                                    "launch the next lane or log why not (rule #11)"
                                    % (session.name, r["gap_min"], last["lane"], r["authorable"]),
                                    "lane-gap:%s:%s:%s" % (session.name, last["lane"],
                                                           last["life"].isoformat(timespec="minutes"))))
    r["silent"] = [(l["lane"], l["quiet_min"]) for l in silent]
    r["stopped"] = [(l["lane"], l["words"]) for l in lanes if l["state"] == "stopped"]
    return r


def line(r: dict) -> str:
    n = len(r["running"])
    s = "lane-gap: %d of %d lane(s) running%s" % (n, r["slots"], " (%s)" % ", ".join(r["running"]) if n else "")
    if n < r["slots"]:
        s += " · %s" % ("%d min since %s %s" % (r["gap_min"], r["last"], "was stopped" if r.get("last_stopped")
                                                else "ended or went silent") if r["last"] else "no lane in the last %d h" % MAX_AGE_H)
        s += " · authorable %s" % (r["authorable"] if r["authorable"] is not None else "not measured (%s)" % r["why"])
    if r["silent"]:
        s += " · silent: %s" % ", ".join("%s %d min" % x for x in r["silent"])
    s += "".join(" · %s stopped: %s" % x for x in r.get("stopped") or [])
    return s + (" · STOP marker present" if r["stop"] else "")


def tick_line(session: Path, orch: Path, alert: bool = True, **kw) -> str:
    """The tick's one line, its alerts pushed. Never raises: a failure is said, the tick goes on."""
    if off():
        return "lane-gap: off (%s=off), said" % OFF_VAR
    try:
        if not session.is_dir():
            return "lane-gap: not measured (no folder %s)" % session
        r = beat(session, orch, **kw)
        said = [owner_alert.push(kind, text, key=key, orch_dir=orch) for kind, text, key in r["alerts"]] if alert else []
        return line(r) + "".join(" · %s" % s for s in said)
    except Exception as e:
        return "lane-gap: not measured (%s: %s)" % (type(e).__name__, str(e)[:120])


def main(argv: Optional[list] = None) -> int:
    ap = argparse.ArgumentParser(prog="lane_heartbeat.py", description=__doc__.split("\n")[0])
    ap.add_argument("--session-dir", required=True)
    ap.add_argument("--silent-min", type=float, default=SILENT_MIN)
    ap.add_argument("--gap-min", type=float, default=GAP_MIN)
    ap.add_argument("--slots", type=int, default=SLOTS)
    ap.add_argument("--orch", default=str(HERE.parent))
    ap.add_argument("--no-alert", action="store_true")
    ap.add_argument("--json", action="store_true")
    try:
        a = ap.parse_args(argv)
    except SystemExit as e:
        return 2 if e.code else 0
    if off():
        print("lane-gap: off (%s=off), said" % OFF_VAR)
        return 0
    session = Path(a.session_dir).expanduser()
    if not session.is_dir():
        print("✗ no session folder %s" % session, file=sys.stderr)
        return 2
    r = beat(session, Path(a.orch), silent_min=a.silent_min, gap_min=a.gap_min, slots=a.slots)
    print(json.dumps(r, indent=1) if a.json else line(r))
    if not a.no_alert:
        for kind, text, key in r["alerts"]:
            print(owner_alert.push(kind, text, key=key, orch_dir=Path(a.orch)), file=sys.stderr)
    return 1 if r["alerts"] else 0


if __name__ == "__main__":
    sys.exit(main())
