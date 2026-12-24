#!/usr/bin/env python3
"""[DAEMON-RESTART-SCRIPT-1] dream DR-2026-12-14-5: rule #12's quiet-window queue-daemon restart as one repo script.

Replaces the session-made ~/_eos/s7core83/restart-daemon.sh / restart-daemon-2.sh. 2026-12-14 01:06:41 the session
script restarted the daemon, its bare `resume` was refused ("max-consecutive:100 still reached") and the queue sat
01:06 -> 01:25 with two briefs queued until a lane surfaced it (F13; boot card §3 "cap 100 => --reset-consecutive").

  python3 scripts/restart_daemon.py [--mode empty|pause] [--why TEXT] [--wait-max-s N] [--poll-s N] [--log FILE]
  python3 scripts/restart_daemon.py --plan          # read-only: print what it would do now, change nothing

1. Quiet window [DAEMON-RESTART-SCRIPT-1]. `empty` (default): wait until the daemon is running, the queue is empty and
   no batch (current or side) is live. `pause`: refuse when the daemon is already paused (not this script's pause to
   lift, rule #19), else `pause` and wait until no batch is live. Bounded (default 6 h): not quiet => this script's own
   pause is resumed and nothing is stopped (exit 1).
2. Stop the daemon by the pid its state records (never a pattern kill, rule #27), SIGTERM, up to 30 s; still alive =>
   abort, its own pause resumed (exit 1). Start it with the start script (ORCH_DAEMON_START or
   ~/bin/s7core14-start-daemon.sh) and wait for a new pid.
3. Resume. Only this restart's own pause is resumed, by its exact name: a `start:` pause, or (mode pause) its own
   `operator` pause. A George-only stop (owner_stop) or any other pause is left alone (rule #19) and alerted (5).
4. [DAEMON-RESTART-CAP-RESET-1] Read the status after the resume. Paused at the consecutive cap (a max-consecutive:
   pause, or this restart's pause with the count at the cap) => `resume --reset-consecutive --reason <pause>` (Gemma's
   own step: rule #6, D-S7CORE71-04 rule A), then read the status again. A pause the count already holds at the first
   read goes straight to the reset (a bare resume would be refused and pushed, CAP-STALL-REFUSED-1).
5. [DAEMON-RESTART-ALERT-1] One owner alert (owner_alert.push, kind restart-stall, keyed on the new pid) only when the
   queue is still not running — with status line 1 and the exact command for the pause. Running => no alert.
6. [RESTART-DEAD-PID-START-1] S7-CORE-85: 2026-12-15 a WSL reboot at 02:20 killed pid 431302; at 09:10 this script
   read the stale status (daemon_status=running, pid 431302 DEAD), said "no live daemon pid in the status (431302);
   nothing stopped" and exited 1 — no daemon ran and the 02:30 nightly had not run. Now a recorded pid that is not alive
   (or none recorded) means no daemon runs: nothing to wait for, pause or stop — the start script runs at once, then 3–5
   as for any restart. A daemon that ends while the script waits for the window is started the same way.
7. [RESTART-START-HOLD-KEEP-1] Only the start pause for queued work (`start:queue-non-empty`, queue_daemon
   START_PAUSED_REASON) is this restart's to lift. `start:dirty-tree:<repo>` / `start:route-branch:<repo>` are holds the
   daemon sets over a dead route's repo (exactly what a reboot mid-route leaves): never resumed here, alerted (5).
8. [RESTART-SYSTEMD-UNIT-1] S7-CORE-85 Lane ORCH4: the queue daemon's systemd user unit
   (spectricom-queue-daemon.service, ExecStart `/usr/bin/python3 -u /home/gkassa/spectricom-orchestrator/queue_daemon.py`)
   is enabled, while a hand-started daemon (`python3 -u queue_daemon.py`) runs; ~/bin/s7core14-start-daemon.sh looks
   for the pattern `python3 -u queue_daemon[.]py`, which the unit's command line does not match — a second daemon could start.
   Now: (a) a running daemon is the pid the status records when alive, else any process whose command line is a
   daemon run of queue_daemon.py in either shape (daemon_pids: python3 [-u …] [<dir>/]queue_daemon.py with no
   sub-command) — a live daemon the status does not name is never joined by a second one (exit 1, said);
   (b) the unit enabled (`systemctl --user is-enabled`): a daemon that is the unit's MainPID is restarted by
   `systemctl --user restart`; any other (hand-started) daemon is stopped by its pid as before and the unit is
   started with `systemctl --user start` — the hand-over; no daemon runs ⇒ `systemctl --user start`. ORCH_DAEMON_START
   set still wins (its script runs), and with the unit not enabled the start script runs as before.
   (c) `--running`: read-only, prints the running daemon(s) and the unit's state; exit 0 when one runs, 1 when none —
   the one check a start script makes (ORCH_RESTART_UNIT=off ignores the unit).
Exit 0 running after the restart; 1 not restarted (not quiet / stop failed / start failed); 3 restarted, not running
(alerted). Nothing here edits a brief, the queue or the Kanban.
"""
from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

ROOT = Path(__file__).resolve().parent.parent
RULE = "DAEMON-RESTART-SCRIPT-1 (dream DR-2026-12-14-5; rule #12, rule #6 / D-S7CORE71-04 rule A)"
START_VAR = "ORCH_DAEMON_START"
START_DEFAULT = Path.home() / "bin" / "s7core14-start-daemon.sh"
WAIT_MAX_S, POLL_S, STOP_WAIT_S, START_WAIT_S = 6 * 3600, 15, 30, 60
UNIT = "spectricom-queue-daemon.service"    # [RESTART-SYSTEMD-UNIT-1] the systemd user unit (systemd/ in this repo)
UNIT_VAR = "ORCH_RESTART_UNIT"              # `off` ⇒ the unit is ignored (start script, SIGTERM as before)
START_QUEUED = "start:queue-non-empty"   # queue_daemon.START_PAUSED_REASON — the one start pause a restart lifts
EXIT_RUNNING, EXIT_NOT_RESTARTED, EXIT_STALLED = 0, 1, 3


class Io:
    """Everything that touches the world, injectable for tests: the daemon CLI, signals, the start script, the alert."""

    def __init__(self, orch_dir: Path = ROOT):
        self.orch_dir = Path(orch_dir)

    def cli(self, *args: str) -> tuple[int, str]:
        p = subprocess.run([sys.executable, "queue_daemon.py", *args], cwd=self.orch_dir, capture_output=True,
                           text=True, timeout=300)
        return p.returncode, (p.stdout or "") + (p.stderr or "")

    def status(self) -> dict:
        rc, out = self.cli("status", "--json")
        try:
            return json.loads(out[out.index("{"):])
        except ValueError:
            return {}

    def status_line(self) -> str:
        return (self.cli("status")[1].splitlines() or [""])[0][:300]

    def alive(self, pid: int) -> bool:
        try:
            os.kill(pid, 0)
            return True
        except ProcessLookupError:
            return False
        except PermissionError:
            return True

    def term(self, pid: int) -> None:
        os.kill(pid, signal.SIGTERM)

    def start(self) -> tuple[int, str]:
        script = os.environ.get(START_VAR) or str(START_DEFAULT)
        p = subprocess.run(["bash", script], capture_output=True, text=True, timeout=120)
        return p.returncode, (p.stdout or "") + (p.stderr or "")

    def daemon_pids(self) -> list:
        """[RESTART-SYSTEMD-UNIT-1] live daemon-run pids, either command-line shape."""
        return scan_daemon_pids()

    def unit_state(self) -> tuple:
        """[RESTART-SYSTEMD-UNIT-1] (enabled, MainPID or None) of the user unit; (False, None) when it cannot be read
        or ORCH_RESTART_UNIT=off."""
        if os.environ.get(UNIT_VAR, "").strip().lower() == "off":
            return False, None
        try:
            en = subprocess.run(["systemctl", "--user", "is-enabled", UNIT], capture_output=True, text=True,
                                timeout=30)
            if (en.stdout or "").strip() != "enabled":
                return False, None
            sh = subprocess.run(["systemctl", "--user", "show", "-p", "MainPID", "--value", UNIT],
                                capture_output=True, text=True, timeout=30)
            pid = int((sh.stdout or "0").strip() or 0)
            return True, (pid if pid > 0 else None)
        except (OSError, ValueError, subprocess.SubprocessError):
            return False, None

    def systemctl(self, verb: str) -> tuple[int, str]:
        p = subprocess.run(["systemctl", "--user", verb, UNIT], capture_output=True, text=True, timeout=120)
        return p.returncode, (p.stdout or "") + (p.stderr or "") or f"systemctl --user {verb} {UNIT}"

    def push(self, text: str, key: str) -> str:
        try:
            sys.path.insert(0, str(self.orch_dir))
            import owner_alert
            return owner_alert.push("restart-stall", text, key=key, orch_dir=self.orch_dir)
        except Exception as e:                 # never takes the restart down
            return f"owner alert failed ({e})"

    def sleep(self, s: float) -> None:
        time.sleep(s)

    def now(self) -> float:
        return time.monotonic()


def is_daemon_cmdline(argv: list) -> bool:
    """[RESTART-SYSTEMD-UNIT-1] a queue-daemon RUN in either shape: `python3 -u queue_daemon.py` (hand-started) or
    `/usr/bin/python3 -u /home/…/spectricom-orchestrator/queue_daemon.py` (the unit; `/usr/bin/env -u …` execs it).
    A CLI call (`queue_daemon.py status`, `enqueue …`) has a sub-command and is not a daemon; flags (`--start-running`)
    are allowed."""
    if not argv or not Path(argv[0]).name.startswith("python"):
        return False
    rest = list(argv[1:])
    while rest and rest[0].startswith("-") and Path(rest[0]).name != "queue_daemon.py":
        rest.pop(0)
    if not rest or Path(rest[0]).name != "queue_daemon.py":
        return False
    return all(a.startswith("-") for a in rest[1:])


def living_daemon(pid, proc: Path = Path("/proc")) -> bool:
    """[STATE-FILE-OWNER-1] is `pid` a living queue daemon: a daemon run (is_daemon_cmdline), or the dashboard, which runs
    the daemon's loop in a thread. A dead pid and any other program (a test run) are not."""
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        return False
    try:
        argv = [a for a in (proc / str(pid) / "cmdline").read_bytes().decode("utf-8", "replace").split("\0") if a]
    except OSError:
        return False
    return is_daemon_cmdline(argv) or any(Path(a).name == "orch-dashboard.py" for a in argv[:4])


def scan_daemon_pids(proc: Path = Path("/proc")) -> list:
    """[RESTART-SYSTEMD-UNIT-1] every live pid whose /proc/<pid>/cmdline is a daemon run (is_daemon_cmdline)."""
    out = []
    for d in proc.iterdir() if proc.is_dir() else []:
        if not d.name.isdigit():
            continue
        try:
            argv = [a for a in (d / "cmdline").read_bytes().decode("utf-8", "replace").split("\0") if a]
        except OSError:
            continue
        if is_daemon_cmdline(argv):
            out.append(int(d.name))
    return sorted(out)


def owner_only(reason: str) -> bool:
    """A pause only George lifts (queue_daemon.owner_stop): never resumed here."""
    try:
        sys.path.insert(0, str(ROOT))
        import queue_daemon
        return bool(queue_daemon.owner_stop(reason))
    except Exception:
        return True                            # cannot tell => treat it as George's (fails closed: no resume)


def lift_command(reason: str, orch_dir: Path) -> str:
    try:
        sys.path.insert(0, str(ROOT))
        import queue_daemon
        return queue_daemon.resume_command(reason)
    except Exception:
        return f"cd {orch_dir} && python3 queue_daemon.py status"


def at_cap(st: dict) -> bool:
    """Paused and held by the consecutive count: a max-consecutive: pause, or a count at the cap (CAP-STALL-STATUS-1)."""
    if st.get("daemon_status") != "paused":
        return False
    reason = str(st.get("paused_reason") or "")
    if reason.startswith("max-consecutive:"):
        return True
    try:
        return int(st.get("consecutive_count") or 0) >= int((st.get("config") or {}).get("max_consecutive"))
    except (TypeError, ValueError):
        return False


def busy(st: dict) -> bool:
    return bool(st.get("current_batch") or st.get("side_batch"))


def quiet(st: dict, mode: str) -> bool:
    if mode == "pause":
        return st.get("daemon_status") == "paused" and not busy(st)
    return st.get("daemon_status") == "running" and not st.get("queue") and not busy(st)


class Restart:
    def __init__(self, io: Io, mode: str = "empty", wait_max_s: float = WAIT_MAX_S, poll_s: float = POLL_S,
                 say: Callable[[str], None] = print):
        self.io, self.mode, self.wait_max_s, self.poll_s, self.say = io, mode, wait_max_s, poll_s, say
        self.paused_by_me = False

    def log(self, msg: str) -> None:
        self.say(f"{datetime.now():%H:%M:%S} {msg}")

    def _wait(self, ok: Callable[[dict], bool], limit: float) -> Optional[dict]:
        t0 = self.io.now()
        while True:
            st = self.io.status()
            if ok(st):
                return st
            if self.io.now() - t0 >= limit:
                return None
            self.io.sleep(self.poll_s)

    def _undo_pause(self, why: str) -> int:
        if self.paused_by_me:
            rc, out = self.io.cli("resume", "--reason", "operator")
            self.log(f"{why}; resumed this script's own pause (rc {rc}): {out.strip()[:200]}")
        else:
            self.log(f"{why}; nothing stopped")
        return EXIT_NOT_RESTARTED

    def _unit(self) -> tuple:
        """[RESTART-SYSTEMD-UNIT-1] (enabled, MainPID); an Io without unit_state ⇒ (False, None), today's behaviour."""
        f = getattr(self.io, "unit_state", None)
        return f() if f else (False, None)

    def _others(self, old) -> list:
        """[RESTART-SYSTEMD-UNIT-1] live daemon runs other than `old` (the status's pid)."""
        f = getattr(self.io, "daemon_pids", None)
        return [p for p in (f() if f else []) if p != old and self.io.alive(p)]

    def _start(self) -> tuple:
        """[RESTART-SYSTEMD-UNIT-1] ORCH_DAEMON_START wins; else the enabled unit is started; else the start script."""
        if not os.environ.get(START_VAR):
            enabled, _main = self._unit()
            if enabled:
                rc, out = self.io.systemctl("start")
                return rc, f"systemctl --user start {UNIT} (the hand-over to the unit): {out.strip()[:160]}"
        return self.io.start()

    def _live(self, pid) -> bool:
        """[RESTART-DEAD-PID-START-1] the recorded pid names a process that is alive."""
        return isinstance(pid, int) and not isinstance(pid, bool) and pid > 0 and self.io.alive(pid)

    def plan(self) -> int:
        rc = self._plan()
        st = self.io.status()                             # [RESTART-SYSTEMD-UNIT-1] the unit and other daemon runs
        enabled, main_pid = self._unit()
        others = self._others(st.get("pid"))
        self.log(f"unit {UNIT}: {'enabled, MainPID ' + str(main_pid) if enabled else 'not enabled'}; other daemon "
                 f"run(s) the status does not name: {', '.join(map(str, others)) or 'none'} (RESTART-SYSTEMD-UNIT-1)"
                 + (f"; would {'systemctl --user restart' if main_pid == st.get('pid') else 'hand the daemon to the unit (stop its pid, systemctl --user start)'}"
                    if enabled and self._live(st.get("pid")) else ""))
        return rc

    def _plan(self) -> int:
        st = self.io.status()
        if not self._live(st.get("pid")):
            self.log(f"PLAN ({RULE}) — read-only, nothing changed. Now: the status records pid {st.get('pid')!r}, "
                     f"not alive — no daemon runs; would start one at once (nothing to wait for or stop), then "
                     f"resume only {START_QUEUED}, read status")
            return 0
        self.log(f"PLAN ({RULE}) — read-only, nothing changed. Now: daemon_status={st.get('daemon_status')} "
                 f"paused_reason={st.get('paused_reason')} pid={st.get('pid')} queue={len(st.get('queue') or [])} "
                 f"batch={'live' if busy(st) else 'none'}; mode {self.mode}: "
                 + ("quiet now: would stop pid, start, resume, read status" if quiet(st, self.mode)
                    or (self.mode == "pause" and st.get("daemon_status") == "running")
                    else "not quiet: would wait (bounded) for the window"))
        return 0

    def running(self) -> int:
        """[RESTART-SYSTEMD-UNIT-1] --running: the status's pid first (when alive), then any other daemon run."""
        st = self.io.status()
        pid = st.get("pid")
        live = ([pid] if self._live(pid) else []) + self._others(pid)
        enabled, main_pid = self._unit()
        unit = f"{UNIT} {'enabled, MainPID ' + str(main_pid) if enabled else 'not enabled'}"
        if live:
            self.say(f"daemon running: {' '.join(map(str, live))} (status pid {pid!r}); {unit}")
            return 0
        self.say(f"no daemon running (status pid {pid!r} not alive); {unit}")
        return EXIT_NOT_RESTARTED

    def run(self) -> int:
        st = self.io.status()
        if not self._live(st.get("pid")):                 # [RESTART-DEAD-PID-START-1]
            others = self._others(st.get("pid"))         # [RESTART-SYSTEMD-UNIT-1]
            if others:
                self.log(f"the status records pid {st.get('pid')!r}, not alive, but daemon run(s) "
                         f"{', '.join(map(str, others))} are alive — never a second daemon; nothing started "
                         f"(read `python3 scripts/restart_daemon.py --running`)")
                return EXIT_NOT_RESTARTED
            self.log(f"no daemon runs: the status records pid {st.get('pid')!r}, not alive (a reboot or a crash) — "
                     f"nothing to wait for or stop; starting one")
            return self._start_and_resume(st.get("pid"))
        if self.mode == "pause":
            if st.get("daemon_status") == "paused":
                self.log(f"daemon already paused ({st.get('paused_reason')}) — not this script's pause to lift "
                         f"(rule #19); no restart")
                return EXIT_NOT_RESTARTED
            rc, out = self.io.cli("pause")
            self.paused_by_me = rc == 0
            self.log(f"pause rc {rc}: {out.strip()[:200]}")
            if rc != 0:
                return EXIT_NOT_RESTARTED
        st = self._wait(lambda s: quiet(s, self.mode), self.wait_max_s)
        if st is None:
            return self._undo_pause(f"not quiet after {int(self.wait_max_s)} s")
        old = st.get("pid")
        if not self._live(old):                           # [RESTART-DEAD-PID-START-1] it ended while we waited
            self.log(f"the daemon (pid {old!r}) is no longer alive — nothing to stop; starting one")
            return self._start_and_resume(old)
        enabled, main_pid = self._unit()                  # [RESTART-SYSTEMD-UNIT-1]
        if enabled and main_pid == old:
            rc, out = self.io.systemctl("restart")
            self.log(f"quiet ({self.mode}); pid {old} is {UNIT}'s MainPID — systemctl --user restart rc {rc}: "
                     f"{out.strip()[:160]}")
            if rc != 0:
                return self._undo_pause(f"systemctl --user restart {UNIT} exit {rc}")
            return self._start_and_resume(old, started=True)
        self.log(f"quiet ({self.mode}); stopping pid {old} (SIGTERM)")
        self.io.term(old)
        t0 = self.io.now()
        while self.io.alive(old) and self.io.now() - t0 < STOP_WAIT_S:
            self.io.sleep(1)
        if self.io.alive(old):
            return self._undo_pause(f"pid {old} still alive after {STOP_WAIT_S} s; abort")
        return self._start_and_resume(old)

    def _start_and_resume(self, old, started: bool = False) -> int:
        """2 (start) → 3–5: the start script, a new live pid, the resume this restart may make, the alert."""
        if not started:
            rc, out = self._start()                       # [RESTART-SYSTEMD-UNIT-1]
            self.log(f"start rc {rc}: {out.strip()[:200]}")
        st = self._wait(lambda s: isinstance(s.get("pid"), int) and s.get("pid") != old and self.io.alive(s["pid"])
                        and s.get("daemon_status") in ("running", "paused"), START_WAIT_S)
        if st is None:
            line = self.io.status_line()
            self.log(f"no new daemon within {START_WAIT_S} s: {line}")
            self.log(self.io.push(f"Queue daemon restart: pid {old} stopped, no new daemon within {START_WAIT_S} s. "
                                  f"Status: {line}. Start it: bash {os.environ.get(START_VAR) or START_DEFAULT}",
                                  key=f"restart-stall:start:{old}"))
            return EXIT_NOT_RESTARTED
        new = st["pid"]
        self.log(f"new daemon pid {new}: {st.get('daemon_status')} {st.get('paused_reason') or '-'}")
        st = self._resume(st)
        line = self.io.status_line()
        self.log(f"status: {line}")
        if st.get("daemon_status") == "running":
            return EXIT_RUNNING
        reason = str(st.get("paused_reason") or "-")
        self.log(self.io.push(f"Queue not running after the daemon restart (pid {old} -> {new}): "
                              f"{st.get('daemon_status')} {reason}. Status: {line}. "
                              f"Command: {lift_command(reason, self.io.orch_dir)}", key=f"restart-stall:{new}"))
        return EXIT_STALLED

    def _resume(self, st: dict) -> dict:
        """3 + 4: resume a pause this restart may lift; at the cap, the reset step; the status after."""
        if st.get("daemon_status") != "paused":
            return st
        reason = str(st.get("paused_reason") or "")
        if owner_only(reason):
            self.log(f"paused {reason}: a stop only George lifts — not resumed here")
            return st
        mine = reason == START_QUEUED or (self.paused_by_me and reason == "operator")
        if reason.startswith("start:") and not mine:      # [RESTART-START-HOLD-KEEP-1]
            self.log(f"paused {reason}: a hold the daemon set over a dead route's repo — read that repo first; "
                     f"not resumed here (rule #19)")
            return st
        if not mine and not reason.startswith("max-consecutive:"):
            self.log(f"paused {reason}: not this restart's pause (rule #19) — not resumed here")
            return st
        if not at_cap(st):
            rc, out = self.io.cli("resume", "--reason", reason)
            self.log(f"resume --reason {reason} rc {rc}: {out.strip()[:200]}")
            st = self.io.status()
            if st.get("daemon_status") != "paused" or not at_cap(st):
                return st
            reason = str(st.get("paused_reason") or "")
        rc, out = self.io.cli("resume", "--reset-consecutive", "--reason", reason)   # [DAEMON-RESTART-CAP-RESET-1]
        self.log(f"paused at the consecutive cap ({reason}): resume --reset-consecutive --reason {reason} rc {rc} "
                 f"(Gemma's step, rule #6 / D-S7CORE71-04 rule A): {out.strip()[:200]}")
        return self.io.status()


def main(argv: Optional[list] = None, io: Optional[Io] = None) -> int:
    ap = argparse.ArgumentParser(prog="restart_daemon.py", description=__doc__.split("\n\n")[0])
    ap.add_argument("--mode", choices=("empty", "pause"), default="empty")
    ap.add_argument("--why", default="")
    ap.add_argument("--wait-max-s", type=float, default=WAIT_MAX_S)
    ap.add_argument("--poll-s", type=float, default=POLL_S)
    ap.add_argument("--log", default=None, help="append one summary line to this file")
    ap.add_argument("--plan", action="store_true", help="read-only: print what it would do now")
    ap.add_argument("--running", action="store_true",
                    help="read-only: the running daemon(s) and the unit; exit 0 when one runs, 1 when none")
    a = ap.parse_args(argv)
    r = Restart(io or Io(), a.mode, a.wait_max_s, a.poll_s)
    if a.plan:
        return r.plan()
    if a.running:
        return r.running()
    rc = r.run()
    if a.log:
        with open(a.log, "a", encoding="utf-8") as fh:
            fh.write(f"- {datetime.now():%H:%M} ET restart_daemon.py ({a.mode}{'; ' + a.why if a.why else ''}): exit "
                     f"{rc} ({ {0: 'running', 1: 'not restarted', 3: 'restarted, not running — alerted'}.get(rc)}). "
                     f"{r.io.status_line()}\n")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
