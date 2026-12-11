#!/usr/bin/env python3
# filename: scripts/lane_state.py
"""RESTART-RESUME-1 (Kanban 1427) — an authoring lane's state file, and the list of lanes a restart cut.

Retro S7-CORE-78 fix 5 / What did not work 6 (George 2026-12-10 15:55 ET "G1-5 Aligned", G-1): on 12-09 server
restarts cut lanes four times (L2, VOICE, PP, ORCH2, TEN3, OBS); each was resumed only when someone messaged it — about
1 h of lane time — and Lane PP's prefire was cut mid-enqueue. A lane now keeps `<lane dir>/lane.json`; after a restart
`resumable` lists every lane still marked running whose boot id is not this boot's (or, with --stale-min, whose last
step is older than that), each with its last step and the line that resumes it. Gemma's tick reads it (exit 1 = lanes
to resume) and re-spawns those lanes; this script never starts, signals or kills anything.

  lane_state.py start     --dir D --lane NAME --task TEXT --resume TEXT   (writes D/lane.json, status running)
  lane_state.py step      --dir D --step TEXT [--resume TEXT]             (records the step it is on now)
  lane_state.py done      --dir D [--note TEXT]                           (status done: never listed again)
  lane_state.py resumable --root R [--stale-min N] [--json]               (exit 1 when a lane is to resume, 0 none)

`resumable` reads only R/*/lane.json and R/*/*/lane.json (one session folder, two levels; never a repo-wide or
_eos-wide walk, D-S7CORE76-19). A STOP marker R/STOP lists nothing (L-713). Usage errors exit 2.
"""
import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional

STATE_NAME = "lane.json"
STOP_NAME = "STOP"
BOOT_ID_FILE = Path("/proc/sys/kernel/random/boot_id")      # tests patch it
STEPS_KEPT = 50
RULING = "RESTART-RESUME-1, retro S7-CORE-78 fix 5, George 2026-12-10 15:55 ET G-1"


def boot_id() -> str:
    """This boot's id ('' when unreadable — then every running lane reads as cut by a restart, the safe side)."""
    try:
        return BOOT_ID_FILE.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _write(path: Path, data: dict) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _read(path: Path) -> Optional[dict]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def start(d: Path, lane: str, task: str, resume: str) -> dict:
    d.mkdir(parents=True, exist_ok=True)
    now = _now()
    data = {"lane": lane, "task": task, "resume": resume, "status": "running", "step": "started",
            "boot_id": boot_id(), "started_at": now, "updated_at": now, "steps": [[now, "started"]]}
    _write(d / STATE_NAME, data)
    return data


def step(d: Path, text: str, resume: Optional[str] = None) -> dict:
    data = _read(d / STATE_NAME)
    if data is None:
        raise FileNotFoundError(f"no readable {STATE_NAME} in {d} — run `start` first")
    now = _now()
    data.update(step=text, updated_at=now, boot_id=boot_id(), status="running")
    if resume:
        data["resume"] = resume
    data["steps"] = (list(data.get("steps") or []) + [[now, text]])[-STEPS_KEPT:]
    _write(d / STATE_NAME, data)
    return data


def done(d: Path, note: str = "") -> dict:
    data = _read(d / STATE_NAME)
    if data is None:
        raise FileNotFoundError(f"no readable {STATE_NAME} in {d}")
    now = _now()
    data.update(status="done", updated_at=now, step=note or "done")
    data["steps"] = (list(data.get("steps") or []) + [[now, note or "done"]])[-STEPS_KEPT:]
    _write(d / STATE_NAME, data)
    return data


def _age_min(stamp: str, now: datetime) -> Optional[float]:
    try:
        return (now - datetime.fromisoformat(stamp)).total_seconds() / 60
    except (TypeError, ValueError):
        return None


def resumable(root: Path, stale_min: float = 0, now: Optional[datetime] = None) -> dict:
    """{'stop': bool, 'boot_id': str, 'lanes': [...], 'unreadable': [paths]} — lanes still running that a restart cut
    (boot id differs) or, with stale_min > 0, whose last step is older than stale_min minutes."""
    now = now or datetime.now()
    out = {"stop": (root / STOP_NAME).exists(), "boot_id": boot_id(), "lanes": [], "unreadable": []}
    if out["stop"]:
        return out
    files = sorted(set(root.glob(f"*/{STATE_NAME}")) | set(root.glob(f"*/*/{STATE_NAME}"))) if root.is_dir() else []
    for f in files:
        data = _read(f)
        if data is None:
            out["unreadable"].append(str(f))
            continue
        if data.get("status") != "running":
            continue
        reasons = []
        if data.get("boot_id") != out["boot_id"]:
            reasons.append("restart")
        age = _age_min(data.get("updated_at"), now)
        if stale_min > 0 and (age is None or age > stale_min):
            reasons.append("stale %s min" % ("?" if age is None else int(age)))
        if reasons:
            out["lanes"].append({"lane": data.get("lane") or f.parent.name, "dir": str(f.parent),
                                 "why": reasons, "step": data.get("step"), "updated_at": data.get("updated_at"),
                                 "resume": data.get("resume") or ""})
    return out


def _print_resumable(r: dict) -> None:
    if r["stop"]:
        print(f"⛔ STOP marker present — no lane is listed for resume ({RULING})")
        return
    for u in r["unreadable"]:
        print(f"⚠ unreadable lane state {u} — not judged")
    if not r["lanes"]:
        print("✅ no lane to resume")
        return
    for x in r["lanes"]:
        print(f"↻ {x['lane']} ({x['dir']}) — {', '.join(x['why'])}; last step: {x['step']} at {x['updated_at']}; "
              f"resume: {x['resume']}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="lane_state.py", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd")
    s = sub.add_parser("start")
    s.add_argument("--dir", required=True)
    s.add_argument("--lane", required=True)
    s.add_argument("--task", required=True)
    s.add_argument("--resume", required=True)
    s = sub.add_parser("step")
    s.add_argument("--dir", required=True)
    s.add_argument("--step", required=True)
    s.add_argument("--resume")
    s = sub.add_parser("done")
    s.add_argument("--dir", required=True)
    s.add_argument("--note", default="")
    s = sub.add_parser("resumable")
    s.add_argument("--root", required=True)
    s.add_argument("--stale-min", type=float, default=0)
    s.add_argument("--json", action="store_true")
    try:
        a = ap.parse_args(argv)
    except SystemExit as e:
        return 2 if e.code else 0
    if not a.cmd:
        ap.print_usage()
        return 2
    try:
        if a.cmd == "start":
            if not (a.lane.strip() and a.resume.strip()):
                print("lane_state: --lane and --resume must not be empty", file=sys.stderr)
                return 2
            start(Path(a.dir), a.lane, a.task, a.resume)
            print(f"lane {a.lane}: running ({Path(a.dir) / STATE_NAME})")
            return 0
        if a.cmd == "step":
            step(Path(a.dir), a.step, a.resume)
            print(f"step recorded: {a.step}")
            return 0
        if a.cmd == "done":
            done(Path(a.dir), a.note)
            print("lane done")
            return 0
    except FileNotFoundError as e:
        print(f"lane_state: {e}", file=sys.stderr)
        return 2
    r = resumable(Path(a.root), a.stale_min)
    if a.json:
        print(json.dumps(r, ensure_ascii=False))
    else:
        _print_resumable(r)
    return 1 if r["lanes"] and not r["stop"] else 0


if __name__ == "__main__":
    sys.exit(main())
