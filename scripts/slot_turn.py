#!/usr/bin/env python3
# filename: scripts/slot_turn.py
"""[TEST-TURN-BETWEEN-1] One full turn of the test slot between two builds, for a waiting safety repair (S7-CORE-97 Lane DA, TO1;
D-S7CORE97-14, George 2026-12-24 19:32 ET "e2 yes": may a waiting safety repair get one full test turn between builds; the queue
then continues).

Measured 2026-12-24: safety repair SF1 held the test slot from 17:06; at 19:35 that was 149.6 minutes for 20.7 minutes of test runs. A run
inside a turn does not start while a route is in its gate or the load is over 12, and the next route was fired 30 seconds after the last.

queue_daemon.QueueDaemon._test_turn_step asks `judge` before it fires. `read_slot` reads who holds the slot and who is next. It only reads:
nothing is fired, stopped, started, paused, written or cleared. The lanes' slot runner is neither imported nor started here, since no
script of the daemon may reach it (the pin O1 of HEAVY-LEG-REFUSE-RELATED-1); what is restated of it below (the lock's holders,
the files of the line, which brief is a safety brief) is held equal to it by tests/test_test_turn_1.py TT16.

[GATE-SLOT-TURN-1] (Kanban 2639; L-965; George 2026-12-25 20:31 ET Q98-44: builds and turns take the test slot in turn, so that
cleared repairs do not wait behind an endless row of builds; S7-CORE-99 Lane OR101). Measured 2026-12-24 00:00 to 2026-12-25 22:20 ET: a turn
wanted the slot and no test ran in it for 17.5 h, 13.1 h of them because a build was in its gate. Nearly every brief of those two days was a
P0 or P1 safety repair, and this file first held none of them back. D-S7CORE97-14 says ONE full test turn between two builds and names no
exception, so (main session 2026-12-26 00:07 ET):
  * a P1 build waits for that one turn like every other, within the same 30 min; only a P0 goes first (`urgent`).
  * before a brief that is no safety repair any cleared bundle's turn counts, not only a safety repair's. Safety repairs still go first.

The record (`test_turn` in queue-state.json, the daemon's own):
  due      a route has ended ("at"); no turn was given since
  waiting  the queue waits for ONE turn, named by its process and state file
  spent    the turn was given, or there was no time left; nothing waits before another route has ended
The time runs from the route's end, on the clock, whatever happens in between: a pause, a restart or a nightly gate adds none.
"""

import json
import os
import re
from datetime import datetime
from pathlib import Path

SAFETY_BRIEF = re.compile(r"0{7}(?!0)")          # queue_daemon.SAFETY_TIER: exactly seven leading zeros
LINE_SILENT_S = 60                  # a run in line touches its file every 10 s; one silent for a minute holds nobody back
# Longest green turn by its test runs alone: RX (0000000rx), 2026-12-24 13:08, 20 runs, 23.7 min (next: MP1 16.8, TW1 14.3); a run that
# waited for a gate looks again after 60 to 90 s, up to 4 min of a turn. So 30 min.
CAP_S = 30 * 60
# stuck.sh (s7core96/lane-SLOT2) has no time in it; it looks whether the holder waits for its own lock, which `own_lock` does. The longest
# single test run of the same turns is 8.9 min (TW1), so a turn that wrote nothing for 15 min runs nothing.
SILENT_S = 15 * 60
START_S = 120                       # a run that is next takes a free slot within seconds (it looks every 0.5 to 15 s)
WRITES = (".log", ".out", ".state", ".sum")
PRIORITY = re.compile(r"\bP([0-3])\b")
P0_FIRST = re.compile(r"[\s*`_]*P0\b")
BUG_ROWS = re.compile(r"^##\s*Bug rows\s*:(.*)$", re.MULTILINE | re.IGNORECASE)


def urgent(brief: Path, trigger=None) -> bool:
    """Does this queued brief go before a turn that waits? Only a P0: its '## Micro-fire trigger:' (`trigger`: prefire's reading of that line)
    begins with P0, or its '## Bug rows:' line names one. A P1 waits for the one turn (D-S7CORE97-14). A brief that cannot be read goes
    first: nothing is held on a guess."""
    try:
        named = trigger(brief) if trigger is not None else None
        text = brief.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return True
    return bool(named and P0_FIRST.match(str(named))) or any("0" in PRIORITY.findall(l) for l in BUG_ROWS.findall(text))


def alive(pid: int) -> bool:
    """A process that works or waits: not gone, and not one that has ended and is only still listed."""
    try:
        stat = Path("/proc/%d/stat" % pid).read_text()
    except OSError:
        return False
    return stat[stat.rindex(")") + 2] not in "ZX"


def parents(pid: int) -> list:
    seen = []
    while pid > 1 and pid not in seen:
        seen.append(pid)
        try:
            stat = Path("/proc/%d/stat" % pid).read_text()
        except OSError:
            break
        pid = int(stat[stat.rindex(")") + 2:].split()[1])
    return seen[1:]


def lock_holders(lock: Path) -> list:
    """The pids that hold the lock. A holder that is gone while its child still has the lock is named by its old pid, or by none."""
    s = os.stat(lock)
    key = "%02x:%02x:%d" % (os.major(s.st_dev), os.minor(s.st_dev), s.st_ino)
    rows = [line.split() for line in Path("/proc/locks").read_text().splitlines()]
    return [int(f[4]) for f in rows if "->" not in f and len(f) >= 6 and f[1] == "FLOCK" and f[5] == key and f[4].isdigit()]


def in_line(lock: Path) -> tuple:
    """(the runs in line, the first one first, a file that cannot be read or ''): safety by arrival, then the others by arrival."""
    folder, out, unread = Path(str(lock) + ".waiters"), [], ""
    for name in sorted(os.listdir(folder)) if folder.exists() else []:
        if not name.endswith(".json"):
            continue
        try:
            w = json.loads((folder / name).read_text(encoding="utf-8"))
            w["pid"], silent = int(w["pid"]), datetime.now().timestamp() - (folder / name).stat().st_mtime
        except FileNotFoundError:                       # it left the line just now
            continue
        except (OSError, ValueError, KeyError, TypeError):
            unread = unread or name
            continue
        if alive(w["pid"]) and silent <= LINE_SILENT_S:
            out.append(w)
    return sorted(out, key=lambda w: (w.get("priority") != "safety", float(w.get("since") or 0), w["pid"])), unread


def _lane(state: str) -> tuple:
    """(the lane's folder, its brief) of a run's state file; the folder is the nearest one with a route.json, else the file's own, and ''."""
    p = Path(state)
    for d in list(p.parents)[:3]:
        try:
            spec = json.loads((d / "route.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        return d, Path(str(spec.get("brief") or "")).name if isinstance(spec, dict) else ""
    return p.parent, ""


def _last_write(state: Path, folder: Path):
    """When the turn last wrote: the newest log, state or result file of its lane (its folder, legs*/ and finish*/); None: nothing read."""
    newest = None
    dirs = [state.parent, folder]
    try:
        dirs += [d for d in folder.iterdir() if d.is_dir() and d.name.startswith(("legs", "finish"))]
    except OSError:
        pass
    for d in dict.fromkeys(dirs):
        try:
            for f in os.scandir(d):
                if f.name.endswith(WRITES) or f.name == "summary.txt":
                    t = f.stat().st_mtime
                    newest = t if newest is None or t > newest else newest
        except OSError:
            continue
    return newest


def _named(pid: int, state: str, facts: dict) -> dict:
    folder, brief = _lane(state)
    turn = bool(brief) and facts.get("priority") != "parked" and not facts.get("gate_call")
    return {"pid": pid, "state": state, "bundle": re.sub(r"\.md$", "", brief) or _lane(state)[0].name,
            "safety": bool(SAFETY_BRIEF.match(brief)) and turn, "turn": turn}


def _holder(pid: int, waiters: list) -> dict:
    """One holder of the slot. A process that is gone, or one without a state file, has no name: it is nobody's turn."""
    out = {"pid": pid, "alive": alive(pid), "safety": False, "turn": False, "state": "", "bundle": "pid %d" % pid, "last": None}
    out["own_lock"] = any(pid in parents(w["pid"]) for w in waiters)
    try:
        argv = Path("/proc/%d/cmdline" % pid).read_text(errors="replace").split("\0")
        state = str((Path(os.readlink("/proc/%d/cwd" % pid)) / argv[argv.index("--state") + 1]).absolute())
    except (OSError, ValueError, IndexError):
        return out
    try:
        facts = json.loads(Path(state).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        facts = {}
    out.update(_named(pid, state, facts if isinstance(facts, dict) else {}))
    out["last"] = _last_write(Path(state), _lane(state)[0])
    return out


def read_slot(lock: Path) -> dict:
    """{"holders": […], "line": […], "unread": a file of the line that cannot be read}. The line is read first: a run leaves it only after
    it has the lock, so one that starts at this moment is seen in one of the two. A slot that cannot be read raises."""
    os.stat(lock)
    waiters, unread = in_line(lock)
    return {"holders": [_holder(p, waiters) for p in lock_holders(lock)],
            "line": [_named(w["pid"], str(w.get("state") or "?"), w) for w in waiters], "unread": unread}


def _epoch(iso) -> float:
    return datetime.fromisoformat(str(iso)).timestamp()


def _iso(t: float) -> str:
    return datetime.fromtimestamp(t).isoformat(timespec="seconds")


def _stuck(h: dict, since: float, now: float) -> str:
    """Why this holder will not get on, '' when it may. Silence counts from the route's end: before it the turn may have waited for the gate."""
    if not h["alive"]:
        return "its process is gone"
    if h["own_lock"]:
        return "it waits for its own lock"
    if h["last"] is not None and now - max(h["last"], since) > SILENT_S:
        return "it has written nothing for %d min" % ((now - max(h["last"], since)) // 60)
    return ""


def spent(rec: dict, why: str, now: float) -> dict:
    return {**rec, "state": "spent", "why": why, "ended": _iso(now)}


def words(rec: dict) -> str:
    return "waits for the test turn of %s, since %s (goes on at %s at the latest)" % (
        rec["bundle"], str(rec["since"])[11:16], str(rec["until"])[11:16])


def whose_turn(slot: dict, any_bundle: bool = False):
    """The run whose turn it is: a safety bundle that holds the slot or is next in its line; with `any_bundle` ([GATE-SLOT-TURN-1]) else
    any bundle's. None: nobody's (an empty line, a tester's single run, a parked run, a gate's own run)."""
    holders, line = slot["holders"], slot["line"]
    for key in ("safety", "turn") if any_bundle else ("safety",):
        hit = next((h for h in holders if h.get(key) and h["alive"]), None) or (line[0] if line and line[0].get(key) else None)
        if hit:
            return hit
    return None


def judge(rec: dict, slot: dict, now: float, any_bundle: bool = False) -> tuple:
    """(the record as it is now, what the queue waits for or None). A record that cannot be read raises: the caller goes on without a wait."""
    if rec.get("state") not in ("due", "waiting"):
        return rec, None
    end = _epoch(rec["at"])
    if not -5 <= now - end < CAP_S:
        return spent(rec, "the time after the last route's end is over (%d min)" % (CAP_S // 60), now), None
    holders, line = slot["holders"], slot["line"]
    if rec["state"] == "due":
        turn = whose_turn(slot, any_bundle)
        if turn is None and slot.get("unread"):
            return spent(rec, "the test slot: %s in its line cannot be read" % slot["unread"], now), None
        if turn is None:
            return rec, None
        rec = {**rec, "state": "waiting", "bundle": turn["bundle"], "pid": turn["pid"], "turn": turn["state"], "since": _iso(now),
               "until": _iso(end + CAP_S), "began": False, "free_since": None}
    holder = next((h for h in holders if h["pid"] == rec["pid"]), None)
    if holder is not None:                              # its pid holds the slot; a process that is gone has no state to compare
        if holder["alive"] and holder["state"] != rec["turn"]:
            return spent(rec, "the turn has ended", now), None
        why = _stuck(holder, end, now)
        rec = {**rec, "began": True, "free_since": None}
        return (spent(rec, "the turn does not get on: " + why, now), None) if why else (rec, words(rec))
    if rec["began"] or not any(w["pid"] == rec["pid"] and w["state"] == rec["turn"] for w in line):
        return spent(rec, "the turn has ended" if rec["began"] else "the run left the line", now), None
    if holders:                                         # next in line, another run is before it
        why = _stuck(holders[0], end, now)
        return (spent(rec, "the run before it does not get on: " + why, now), None) if why else ({**rec, "free_since": None}, words(rec))
    free = rec["free_since"] if isinstance(rec.get("free_since"), (int, float)) else now
    if now - free > START_S:
        return spent(rec, "the slot is free and the run does not start", now), None
    return {**rec, "free_since": free}, words(rec)
