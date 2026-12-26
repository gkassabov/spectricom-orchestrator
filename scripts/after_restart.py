#!/usr/bin/env python3
# filename: scripts/after_restart.py
"""[BOOT-STRANDED-ASSERT-1] After a restart of the laptop: which lanes, processes and finishers did not come back?
(Kanban 2643; L-811, L-879, L-889, L-963; George 2026-12-25 20:31 ET Q98-44; S7-CORE-99 Lane OR101; RA-3: a read-only list.)
On 2026-12-24 a lane stood from 08:22 until George wrote at 08:36, since nobody had looked who came back.

  python3 scripts/after_restart.py [--root ~/_eos] [--sessions N | --session DIR …] [--json]

Reads the N newest session folders (default 3), each lane-*/ two levels deep, and compares with the time of this boot:
  lane      its last sign of life lies before the boot, by at most 90 minutes, and it had not ended: no word of DONE or READY in its
            last line, no HANDOVER.md, STATE.md, RESUME.md or ready.txt newer than its log, and a log with a stamped line of its own (a
            bundle's folder has none); or its lane.json still runs under another boot (scripts/lane_state.py)
  process   a record of a lane's own process (procs.json) or a test run's state file (*.state) that was at work or in line before
            the boot and is not alive
  finisher  finish-live/<brief>.lock still names its process, and that is gone: finish_route.py empties the file when it ends
One line each, then one line of sums. scripts/tick_status.py --lanes prints the sums for RECENT_H hours after a boot. It
starts, ends and writes nothing. scripts/tick_status.py reads this file, so neither the lanes' process tool nor the slot's runner is
imported here (the pin O1 of HEAVY-LEG-REFUSE-RELATED-1: no script of the orchestrator reaches the runner); what is restated of the
first (`_stat`, `_records`, `_states`, `_short`) is held equal to it by tests/test_who_and_what_runs_1.py AR4.
Exit 0 nothing stands · 1 something did not come back · 2 the time of the boot cannot be read.
"""
import argparse
import json
import re
import shlex
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lane_heartbeat  # noqa: E402  read_lanes
import lane_state  # noqa: E402  resumable

ROOT_DEFAULT = Path.home() / "_eos"
PROC_STAT = Path("/proc/stat")
PROCS = "procs.json"
RECENT_H = 12
# a lane writes a line every 15 minutes; a run writes its state file when it starts to wait and when it starts; a finisher once
ALIVE_MIN = {"lane": 90, "process": 6 * 60, "finisher": 24 * 60}
_RESTS = re.compile(r"\bREADY\b|\brc=0\b|\bHANDOVER\b|^bootstrap \(lane_bootstrap")      # its last word: it had nothing under way
AT_WORK = ("running", "waiting-lock", "waiting-gate", "running-soon")
KINDS = ("lane", "process", "finisher")


def boot_time(stat: Optional[Path] = None) -> Optional[datetime]:
    try:
        for line in (stat or PROC_STAT).read_text().splitlines():
            if line.startswith("btime "):
                return datetime.fromtimestamp(int(line.split()[1]))
    except (OSError, ValueError, IndexError):
        pass
    return None


def sessions(root: Path, n: int) -> list:
    """The n newest session folders: by the time of their lanes' folder entries, the folder's own at least."""
    out = []
    for d in root.glob("s*core*") if root.is_dir() else []:
        try:
            if d.is_dir():
                out.append((max([d.stat().st_mtime] + [x.stat().st_mtime for x in d.glob("lane-*")]), d))
        except OSError:
            continue
    return [d for _, d in sorted(out, reverse=True)[:n]]


def _stat(pid: int) -> Optional[list]:
    """/proc/<pid>/stat from the state on ([0] state, [19] start time), or None."""
    try:
        s = Path("/proc/%d/stat" % pid).read_text()
    except OSError:
        return None
    return s[s.rindex(")") + 2:].split()


def _alive(pid, ticks=None) -> bool:
    f = _stat(pid) if isinstance(pid, int) and pid > 1 else None
    return f is not None and f[0] not in ("Z", "X") and (ticks is None or f[19] == str(ticks))


def _records(d: Path) -> list:
    """The processes the lane started and wrote down."""
    try:
        data = json.loads((d / PROCS).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [r for r in data if isinstance(r, dict)] if isinstance(data, list) else []


def _states(d: Path) -> list:
    return sorted(set(d.glob("*.state")) | set(d.glob("*/*.state")))


def _short(cmd) -> str:
    s = shlex.join(cmd) if isinstance(cmd, list) else str(cmd)
    return s if len(s) <= 120 else s[:119] + "…"


def _mtime(p: Path) -> Optional[datetime]:
    try:
        return datetime.fromtimestamp(p.stat().st_mtime)
    except OSError:
        return None


def _ended(d: Path) -> bool:
    """The lane wrote its last page after its last log line, or it is a bundle's folder with no line of its own."""
    log = _mtime(d / "lane-log.md")
    said, _ = lane_heartbeat.last_line(d / "lane-log.md")
    pages = [t for t in (_mtime(d / n) for n in ("HANDOVER.md", "STATE.md", "RESUME.md", "ready.txt")) if t]
    return said is None or bool(pages and log and max(pages) >= log - timedelta(minutes=2))


def scan(folders: list, boot: datetime) -> list:
    """[{kind, session, name, at, what}], oldest first; only what gave a sign of life in the ALIVE_MIN minutes before the boot."""
    out = []

    def add(kind, session, name, at, what):
        if at is None or boot - timedelta(minutes=ALIVE_MIN[kind]) <= at < boot:
            out.append({"kind": kind, "session": session.name, "name": name, "at": at.isoformat(timespec="minutes") if at else "?",
                        "what": what})
    for s in folders:
        seen = set()
        for l in lane_heartbeat.read_lanes(s, datetime.now()):                   # the last sign of life of each lane, as it is now
            if l["state"] in ("ended", "stopped") or l["life"] >= boot or _RESTS.search(l.get("words") or "") or _ended(s / l["lane"]):
                continue
            seen.add(l["lane"])
            add("lane", s, l["lane"], l["life"], (l.get("words") or "no line in its log")[:100])
        for r in lane_state.resumable(s)["lanes"]:
            if Path(r["dir"]).name not in seen:
                at = r.get("updated_at")
                try:
                    at = datetime.fromisoformat(str(at)).replace(tzinfo=None)
                except ValueError:
                    at = None
                add("lane", s, Path(r["dir"]).name, at, "lane.json: %s; resume: %s" % (r.get("step") or "?", r["resume"] or "?"))
        for d in sorted(x for x in s.glob("lane-*") if x.is_dir()):
            for r in _records(d):
                if r.get("state") == "running" and not _alive(r.get("pid"), r.get("start_ticks")):
                    try:
                        at = datetime.fromisoformat(str(r.get("started"))).replace(tzinfo=None)
                    except ValueError:
                        at = _mtime(d / PROCS)
                    add("process", s, d.name, at, "pid %s: %s" % (r.get("pid"), _short(r.get("cmd") or "?")))
            for f in _states(d):
                try:
                    st = json.loads(f.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                if isinstance(st, dict) and st.get("state") in AT_WORK and not _alive(st.get("pid")):
                    add("process", s, d.name, _mtime(f), "%s was %s" % (f.relative_to(d), st["state"]))
        for f in sorted((s / "finish-live").glob("*.lock")):
            try:
                held = json.loads(f.read_text(encoding="utf-8") or "{}")
            except (OSError, ValueError):
                continue
            if isinstance(held, dict) and held.get("pid") and not _alive(held["pid"]):
                add("finisher", s, f.name[:-len(".md.lock")] if f.name.endswith(".md.lock") else f.name, _mtime(f),
                    " ".join(str(a) for a in (held.get("argv") or [])[1:])[:100])
    return sorted(out, key=lambda e: (KINDS.index(e["kind"]), e["at"], e["name"]))


def words(found: list, boot: datetime) -> str:
    n = {k: sorted({e["name"] for e in found if e["kind"] == k}) for k in KINDS}
    head = "after-restart: boot %s ET" % boot.strftime("%m-%d %H:%M")
    if not found:
        return head + ", everything came back or had ended"
    return head + ", did not come back: " + " · ".join("%d %s%s (%s)" % (
        len(v), k, "s" if len(v) > 1 and k != "process" else "es" if len(v) > 1 else "", ", ".join(v[:4]) + (", …" if len(v) > 4 else ""))
        for k, v in n.items() if v)


def tick_line(session: Path, now: Optional[datetime] = None) -> str:
    """For tick_status.py: the sums within RECENT_H hours after a boot, only when something stands; else ''. Never raises."""
    try:
        boot, now = boot_time(), now or datetime.now()
        if boot is None or not timedelta(0) <= now - boot <= timedelta(hours=RECENT_H):
            return ""
        found = scan([Path(session)], boot)
        return words(found, boot) + " — scripts/after_restart.py" if found else ""
    except Exception as e:                       # noqa: BLE001 — a list that cannot be made is said, the tick goes on
        return "after-restart: not read (%s: %s)" % (type(e).__name__, e)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="after_restart.py", description=__doc__.split("\n")[0])
    ap.add_argument("--root", default=str(ROOT_DEFAULT))
    ap.add_argument("--sessions", type=int, default=3)
    ap.add_argument("--session", action="append", default=[])
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    boot = boot_time()
    if boot is None:
        print("after-restart: the time of this boot cannot be read")
        return 2
    folders = [Path(x) for x in a.session] or sessions(Path(a.root), a.sessions)
    found = scan(folders, boot)
    if a.json:
        print(json.dumps({"boot": boot.isoformat(), "sessions": [str(f) for f in folders], "found": found}, indent=1, ensure_ascii=False))
    else:
        for e in found:
            print("%-8s %s %s — last sign %s — %s" % (e["kind"], e["session"], e["name"], e["at"], e["what"]))
        print(words(found, boot))
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
