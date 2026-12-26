#!/usr/bin/env python3
# filename: scripts/tick_status.py
"""[TICK-STATUS-JSON-1] the tick's one queue read: `daemon_status` + `paused_reason` from `queue_daemon.py status
--json`, never the human line; exit non-zero on any pause.

Why (weekly retro 12-11→12-18 §6 fix 4 / §11 / §13 STATUS-TRUTH; L-855, history L-810; S7-CORE-88 Lane OR3; RA-3: a
new read-only check). The card says the tick reads `status --json` → `daemon_status` + `paused_reason`, never the human
line (§3 Queue mechanics); it is text and broke three times: 12-14 01:06 a restart's resume refused at
max-consecutive:100 went unread (paused 01:06–01:25), 12-18 09:02 the max-consecutive:100 pause was misread at the
09:13 tick (twice in one session), and the 06:02 SAFETY-red pause sat unseen to 06:5x (2.3 h, retro §6 fix 4).

  python3 scripts/tick_status.py [--json] [--orch DIR] [--timeout S]
    exit 0  RUNNING      daemon_status running and its recorded pid alive
    exit 1  PAUSED       daemon_status paused — any paused_reason; the line names it (an owner-only stop goes to
                         George first and alone, card rule #6)
    exit 2  NOT RUNNING  stopped, the recorded pid not alive, any other daemon_status — or NOT READ: the status
                         command failed, timed out or printed no JSON (never a pass)
  One line, always: `tick-status: <VERDICT> — daemon_status=… paused_reason=… pid=… (alive|DEAD|none) current=…`;
  `--json` prints {verdict, exit, daemon_status, paused_reason, pid, pid_alive, current} instead.

[LANE-HEARTBEAT-1] `--lanes <session dir>` prints one more line, scripts/lane_heartbeat.py's `lane-gap:` line (time since the
last lane ended, authorable count, silent lanes) and lets it raise its record-only owner alerts; the exit code stays the
queue's. Without --lanes nothing changes.

[DAEMON-STALE-CODE-1] (Kanban 2644) when the daemon runs older code than main, one more line says which files are "in force from
its next start"; [BOOT-STRANDED-ASSERT-1] (Kanban 2643) with --lanes, for 12 h after a restart of the laptop, one more line names
the lanes, processes and finishers that did not come back (scripts/after_restart.py). The exit code stays the queue's.

It runs exactly `python3 queue_daemon.py status --json` in the orchestrator folder (a sub-command always — never a bare
`queue_daemon.py`, which starts a daemon, L-856) and reads nothing else; it changes nothing.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Callable, Optional

ORCH_DEFAULT = Path.home() / "spectricom-orchestrator"
TIMEOUT_S = 120
EXIT_RUNNING, EXIT_PAUSED, EXIT_NOT_RUNNING = 0, 1, 2
STATUS_ARGS = ("queue_daemon.py", "status", "--json")


def pid_alive(pid) -> Optional[bool]:
    """True / False; None when there is no usable pid. A pid that exists but is not ours to signal is alive."""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return None
    if pid <= 0 or isinstance(pid, bool):
        return None
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def read_status(orch: Path, timeout: float = TIMEOUT_S, run: Callable = subprocess.run) -> tuple:
    """(the status dict, None) or (None, why it was not read)."""
    try:
        p = run([sys.executable, *STATUS_ARGS], cwd=str(orch), capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return None, f"`queue_daemon.py status --json` timed out after {int(timeout)} s"
    except OSError as e:
        return None, f"`queue_daemon.py status --json` did not run ({type(e).__name__}: {e})"
    out = p.stdout or ""
    if p.returncode != 0:
        return None, f"`queue_daemon.py status --json` exit {p.returncode}: {(p.stderr or out).strip()[:160]}"
    try:
        st = json.loads(out[out.index("{"):])
    except ValueError as e:
        return None, f"`queue_daemon.py status --json` printed no JSON ({type(e).__name__})"
    if not isinstance(st, dict):
        return None, "`queue_daemon.py status --json` printed JSON that is not an object"
    return st, None


def judge(st: Optional[dict], why: Optional[str] = None, alive: Callable = pid_alive) -> dict:
    """The verdict from the status dict alone: daemon_status, paused_reason, pid (+ whether alive), current batch."""
    if st is None:
        return {"verdict": "NOT READ", "exit": EXIT_NOT_RUNNING, "daemon_status": None, "paused_reason": None,
                "pid": None, "pid_alive": None, "current": None, "why": why or "the status was not read"}
    ds, reason, pid = st.get("daemon_status"), st.get("paused_reason"), st.get("pid")
    cb = st.get("current_batch")
    cur = (cb.get("file") if isinstance(cb, dict) else None) or None
    live = alive(pid) if pid is not None else None
    r = {"daemon_status": ds, "paused_reason": reason, "pid": pid, "pid_alive": live, "current": cur}
    if live is False:
        return {**r, "verdict": "NOT RUNNING", "exit": EXIT_NOT_RUNNING,
                "why": f"the recorded pid {pid} is not alive — no daemon runs whatever daemon_status says"}
    if ds == "paused":
        return {**r, "verdict": "PAUSED", "exit": EXIT_PAUSED, "why": f"paused: {reason or '(no reason recorded)'}"}
    if ds == "running" and live:
        return {**r, "verdict": "RUNNING", "exit": EXIT_RUNNING, "why": ""}
    return {**r, "verdict": "NOT RUNNING", "exit": EXIT_NOT_RUNNING,
            "why": f"daemon_status={ds!r}" + ("" if live else ", no live pid recorded")}


def line(v: dict) -> str:
    pid = v.get("pid")
    pa = {True: "alive", False: "DEAD", None: "none"}[v.get("pid_alive")] if pid is not None else "none"
    s = (f"tick-status: {v['verdict']} — daemon_status={v.get('daemon_status')} paused_reason={v.get('paused_reason')} "
         f"pid={pid if pid is not None else '-'} ({pa}) current={v.get('current') or '-'}")
    return s + (f" — {v['why']}" if v.get("why") and v["verdict"] != "PAUSED" else "")


def main(argv: Optional[list] = None, run: Callable = subprocess.run, alive: Callable = pid_alive,
         out=print) -> int:
    ap = argparse.ArgumentParser(prog="tick_status.py", description=__doc__.split("\n")[0])
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--orch", default=str(ORCH_DEFAULT))
    ap.add_argument("--timeout", type=float, default=TIMEOUT_S)
    ap.add_argument("--lanes", help="the session folder: also print the lane-gap line (LANE-HEARTBEAT-1)")
    try:
        a = ap.parse_args(argv)
    except SystemExit as e:
        return EXIT_NOT_RUNNING if e.code else 0
    st, why = read_status(Path(a.orch), a.timeout, run)
    v = judge(st, why, alive)
    lanes = None
    if a.lanes:                                          # [LANE-HEARTBEAT-1]
        if str(Path(__file__).resolve().parent) not in sys.path:
            sys.path.insert(0, str(Path(__file__).resolve().parent))
        import lane_heartbeat
        lanes = lane_heartbeat.tick_line(Path(a.lanes), Path(a.orch))
        import after_restart                             # [BOOT-STRANDED-ASSERT-1]
        cut = after_restart.tick_line(Path(a.lanes))
        lanes = "\n".join(x for x in (lanes, cut) if x)
        v = {**v, "lanes": lanes}
    code = ((st or {}).get("code_state") or {}).get("words") or ""     # [DAEMON-STALE-CODE-1]
    if code:
        v = {**v, "code": code}
    out(json.dumps(v, indent=2, default=str) if a.json else line(v))
    if code and not a.json:
        out(code)
    if lanes and not a.json:
        out(lanes)
    return v["exit"]


if __name__ == "__main__":
    sys.exit(main())
