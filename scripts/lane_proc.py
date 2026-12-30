#!/usr/bin/env python3
# filename: scripts/lane_proc.py
"""[LANE-GREP-REAPER-1] Kanban 1502 LANE-PROC-REAPER-1 (backlog 1490; retro 12-04 → 12-11 §13 MACHINE-CLEAR-2). L-753 /
L-786: a desktop-commander lane's grep over ~/_eos ran 4 h 19 m at 53 % CPU (load 31) during a fix gate, and nothing
recorded what the lane had started. A desktop-commander command shares ONE process group with the DC node server, so a
lane's processes are never stopped by the group they happen to be in — only by a group the lane started itself.

  lane_proc.py spawn --dir D [--log F] -- CMD…
      refuses first, nothing run: a pattern kill (exit 9, heavy_leg.pattern_kill_refusal) and a wide grep (exit 8,
      heavy_leg.wide_grep_refusal — heavy_leg's words). Else starts CMD in its own session (pgid = pid), stdin
      /dev/null, stdout + stderr to F (default D/procs/<n>.log), appends {pid, pgid, start_ticks, cmd, log, started,
      state: running} to D/procs.json (temp file + atomic replace), prints `spawned pid N pgid N log F`, exit 0 at once.
  lane_proc.py reap --dir D [--grace S]
      each running record in D/procs.json and each heavy_leg state file D/*.state, D/*/*.state: skipped, said, when the
      group is gone, the leader's start_ticks differ (pid reused), pgid <= 1, or the pgid is this process's own or an
      ancestor's (the DC server's group); else TERM to the group, KILL after the grace (5 s). heavy_leg legs are stopped
      through heavy_leg's own stop (one owner). One line per group; the record becomes `reaped` / `gone`.
  lane_proc.py reap-all --root R [--done-only]
      reaps every R/*/ and R/*/*/ dir holding procs.json or a *.state (lane_state.resumable's two-level walk; never
      wider, D-S7CORE76-19). --done-only: only dirs whose lane.json status is done (Gemma's tick); EOS runs it without.
  lane_proc.py wide [--stop] [--min-age-min M] [--grace S] [--pid N …]
      this user's grep / egrep / fgrep / rg / find processes (by /proc/<pid>/exe, else argv[0]) older than M min
      (default 10) that the existing readers judge wide — heavy_leg.wide_grep_refusal for grep / rg (cwd =
      /proc/<pid>/cwd), long_wait.wide_search for find; never this process or an ancestor. Lists `pid age cmd`;
      --stop sends TERM to THAT PID ONLY (never its group — it may be the DC server's), KILL after the grace.
  lane_proc.py kills <file | folder> …
      [PATTERN-KILL-REFUSE-1] (Kanban 2649) reads shell scripts (a folder: its *.sh) before one is started and names each pattern kill
      with its line, by the judge `spawn` asks. It runs, stops and changes nothing. Exit 0 none · 1 at least one · 2 unreadable.
  lane_proc.py refuse <script> …
      [NO-KILL-BY-NAME-1] (Kanban 2853) a script that a permission check refused is renamed `<name>.refused` on the spot, so it cannot
      run later. `spawn` and the slot runner do it by themselves for a script in which they found a kill by name. Only files under
      ~/_eos. Exit 0 every one renamed · 1 one was not.

Never a name or pattern kill: a process is chosen by its /proc identity after its argv is judged. LANE_REAPER=off (any
case) ⇒ reap / reap-all / wide say off and signal nothing. Exits: 0 done · 2 usage · 8 wide grep · 9 pattern kill.
Standard library + heavy_leg (beside this file).
"""
import argparse
import contextlib
import fcntl
import io
import json
import os
import shlex
import signal
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import heavy_leg  # noqa: E402  pattern_kill_refusal, wide_grep_refusal, cmd_stop, the long_wait loader

OFF_VAR = "LANE_REAPER"
PROCS = "procs.json"
GRACE_S = 5.0
WIDE_AGE_MIN = 10.0
SEARCHERS = ("grep", "egrep", "fgrep", "rg", "find")
CMD_CHARS = 120
EXIT_USAGE = 2
PROC = Path("/proc")


def say(line: str) -> None:
    print("lane_proc: %s" % line, flush=True)


def _off() -> bool:
    return "".join(os.environ.get(OFF_VAR, "").split()).lower() == "off"


def _short(cmd) -> str:
    s = shlex.join(cmd) if isinstance(cmd, list) else str(cmd)
    return s if len(s) <= CMD_CHARS else s[:CMD_CHARS - 1] + "…"


# ── /proc ───────────────────────────────────────────────────────────────────────────────────────────────────────────
def _stat(pid: int):
    """/proc/<pid>/stat from field 3 (state) on, or None. [0] state, [1] ppid, [2] pgrp, [19] starttime (field 22)."""
    try:
        s = (PROC / str(int(pid)) / "stat").read_text()
    except (OSError, ValueError):
        return None
    return s[s.rindex(")") + 2:].split()


def start_ticks(pid: int):
    f = _stat(pid)
    return int(f[19]) if f else None


def _live(f) -> bool:
    return f is not None and f[0] not in ("Z", "X")


def pid_live(pid: int) -> bool:
    return _live(_stat(pid))


def group_alive(pgid: int) -> bool:
    """A process that is not a zombie is in group pgid (a zombie no one has reaped yet does not count)."""
    for p in PROC.iterdir():
        if p.name.isdigit():
            f = _stat(int(p.name))
            if _live(f) and f[2] == str(pgid):
                return True
    return False


def own_groups() -> set:
    """This process's group and every ancestor's (the /proc stat walk to pid 1) — a lane's DC server among them."""
    out = {os.getpgid(0)}
    for pid in heavy_leg._ancestors(os.getpid()):
        f = _stat(pid)
        if f:
            out.add(int(f[2]))
    return out


def judge_record(rec: dict, own: set, alive=group_alive, ticks=start_ticks) -> tuple:
    """('signal', '') | ('gone', '') | ('skip', why) for a recorded group. Pure given alive / ticks."""
    pgid, pid = rec.get("pgid"), rec.get("pid")
    if not isinstance(pgid, int) or isinstance(pgid, bool) or pgid <= 1:
        return "skip", "pgid %r is not a group this lane started (pgid <= 1 or none)" % (pgid,)
    if pgid in own:
        return "skip", "pgid %d is lane_proc's own or an ancestor's group (a DC server's group is never signalled)" % pgid
    if not alive(pgid):
        return "gone", ""
    want = rec.get("start_ticks")
    if isinstance(want, int) and isinstance(pid, int):
        have = ticks(pid)
        # the leader gone but the group alive: its members hold the pgid, so it cannot have been reused
        if have is not None and have != want:
            return "skip", "pid %d reused (start_ticks %d, recorded %d) — not the process this lane started" % (
                pid, have, want)
    return "signal", ""


def _end_group(pgid: int, grace: float) -> str:
    os.killpg(pgid, signal.SIGTERM)
    end = time.monotonic() + grace
    while group_alive(pgid) and time.monotonic() < end:
        time.sleep(0.1)
    if group_alive(pgid):
        try:
            os.killpg(pgid, signal.SIGKILL)
        except ProcessLookupError:
            return "TERM"
        return "TERM, then KILL"
    return "TERM"


# ── procs.json ──────────────────────────────────────────────────────────────────────────────────────────────────────
@contextlib.contextmanager
def _locked(d: Path):
    d.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(d / (PROCS + ".lock")), os.O_RDWR | os.O_CREAT, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def _read(d: Path) -> list:
    try:
        data = json.loads((d / PROCS).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [r for r in data if isinstance(r, dict)] if isinstance(data, list) else []


def _write(d: Path, recs: list) -> None:
    tmp = d / (PROCS + ".tmp")
    tmp.write_text(json.dumps(recs, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, d / PROCS)


# ── spawn ───────────────────────────────────────────────────────────────────────────────────────────────────────────
def cmd_spawn(a) -> int:
    cmd = list(a.cmd[1:] if a.cmd[:1] == ["--"] else a.cmd)
    if not cmd:
        print("lane_proc: no command after --", file=sys.stderr)
        return EXIT_USAGE
    why = heavy_leg.pattern_kill_refusal(cmd, Path.cwd())
    if why:
        say(why)
        script = heavy_leg.kill_judged(cmd, Path.cwd())[1]
        if script is not None:                                  # [NO-KILL-BY-NAME-1]
            say(heavy_leg.refuse_script(script, "a kill by name"))
        return heavy_leg.EXIT_PATTERN_KILL
    why = heavy_leg.wide_grep_refusal(cmd, Path.cwd(), Path(os.environ.get("HOME") or Path.home()))
    if why:
        say("REFUSED — %s: %s; name the narrower path the search needs (a folder or files under the repo, never its "
            "root, ~/_eos or $HOME); nothing run" % (heavy_leg.WIDE_GREP_RULE, why))
        return heavy_leg.EXIT_WIDE_GREP
    d = Path(a.dir)
    with _locked(d):
        recs = _read(d)
        log = Path(a.log) if a.log else d / "procs" / ("%d.log" % (len(recs) + 1))
        log.parent.mkdir(parents=True, exist_ok=True)
        try:
            with open(log, "ab") as out:
                p = subprocess.Popen(cmd, start_new_session=True, stdin=subprocess.DEVNULL, stdout=out,
                                     stderr=subprocess.STDOUT)
        except OSError as e:
            say("could not start %s (%s); nothing recorded" % (cmd[0], e.strerror))
            return 127
        try:
            pgid = os.getpgid(p.pid)
        except ProcessLookupError:
            pgid = p.pid
        rec = {"pid": p.pid, "pgid": pgid, "start_ticks": start_ticks(p.pid), "cmd": cmd, "log": str(log),
               "started": datetime.now().astimezone().isoformat(timespec="seconds"), "state": "running"}
        _write(d, recs + [rec])
    print("spawned pid %d pgid %d log %s" % (p.pid, pgid, log), flush=True)
    return 0


# ── reap ────────────────────────────────────────────────────────────────────────────────────────────────────────────
def _state_files(d: Path) -> list:
    return sorted(set(d.glob("*.state")) | set(d.glob("*/*.state")))


def _reap_state(f: Path, own: set, grace: float) -> None:
    """A heavy_leg leg, stopped through heavy_leg's own stop (cmd_stop: TERM, KILL after its own 5 s)."""
    try:
        st = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        say("%s — skipped: unreadable heavy_leg state" % f)
        return
    if not isinstance(st, dict) or st.get("state") != "running":
        return
    pgid, pid = st.get("pgid"), st.get("pid")
    head = "pgid %s (pid %s; %s)" % (pgid, pid, _short(st.get("cmd") or "?"))
    act, why = judge_record({"pgid": pgid, "pid": pid}, own)
    if act == "skip":
        say("%s — skipped: %s" % (head, why))
        return
    if act == "gone":
        say("%s — gone" % head)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = heavy_leg.cmd_stop(argparse.Namespace(state=str(f)))
    sys.stdout.write(buf.getvalue())
    sys.stdout.flush()
    if act == "gone":
        return
    if rc != 0:
        say("%s — skipped: heavy_leg stop exit %d" % (head, rc))
        return
    say("reaped %s — %s (heavy_leg stop)" % (head, "TERM, then KILL" if "then KILL" in buf.getvalue() else "TERM"))


def reap_dir(d: Path, grace: float, own: set, seen: set) -> None:
    pf = d / PROCS
    if pf.exists() and pf.resolve() not in seen:
        seen.add(pf.resolve())
        with _locked(d):
            recs = _read(d)
        done = {}
        for r in recs:
            if r.get("state") != "running":
                continue
            head = "pgid %s (pid %s; %s)" % (r.get("pgid"), r.get("pid"), _short(r.get("cmd") or "?"))
            act, why = judge_record(r, own)
            if act == "skip":
                say("%s — skipped: %s" % (head, why))
            elif act == "gone":
                say("%s — gone" % head)
                done[(r.get("pid"), r.get("start_ticks"))] = "gone"
            else:
                say("reaped %s — %s" % (head, _end_group(r["pgid"], grace)))
                done[(r.get("pid"), r.get("start_ticks"))] = "reaped"
        if done:
            with _locked(d):
                recs = _read(d)
                for r in recs:
                    k = (r.get("pid"), r.get("start_ticks"))
                    if r.get("state") == "running" and k in done:
                        r["state"] = done[k]
                        r["ended"] = datetime.now().astimezone().isoformat(timespec="seconds")
                _write(d, recs)
    for f in _state_files(d):
        if f.resolve() not in seen:
            seen.add(f.resolve())
            _reap_state(f, own, grace)


def cmd_reap(a) -> int:
    if _off():
        say("off (LANE_REAPER=off) — nothing signalled")
        return 0
    d = Path(a.dir)
    if not d.is_dir():
        print("lane_proc: no such lane dir %s" % d, file=sys.stderr)
        return EXIT_USAGE
    reap_dir(d, a.grace, own_groups(), set())
    return 0


def _done(d: Path) -> bool:
    try:
        return json.loads((d / "lane.json").read_text(encoding="utf-8")).get("status") == "done"
    except (OSError, ValueError, AttributeError):
        return False


def lane_dirs(root: Path) -> list:
    """R/*/ and R/*/*/ dirs holding procs.json or a *.state — two levels, never wider (D-S7CORE76-19)."""
    out = []
    for d in sorted(set(root.glob("*/")) | set(root.glob("*/*/"))):
        if d.is_dir() and ((d / PROCS).exists() or any(d.glob("*.state"))):
            out.append(d)
    return out


def cmd_reap_all(a) -> int:
    if _off():
        say("off (LANE_REAPER=off) — nothing signalled")
        return 0
    root = Path(a.root)
    if not root.is_dir():
        print("lane_proc: no such root %s" % root, file=sys.stderr)
        return EXIT_USAGE
    own, seen = own_groups(), set()
    for d in lane_dirs(root):
        if a.done_only and not _done(d):
            continue
        say("lane dir %s" % d)
        reap_dir(d, a.grace, own, seen)
    return 0


# ── wide ────────────────────────────────────────────────────────────────────────────────────────────────────────────
def wide_why(name: str, argv: list, cwd: Path, home: Path, lw=None) -> str:
    """Why a grep / rg / find argv is wide ('' when it is not), by the readers that exist."""
    argv = [name] + list(argv[1:])
    if name == "find":
        lw = lw or _finder(home)
        return lw.wide_search(argv, str(cwd)) or ""
    return heavy_leg.wide_grep_refusal(argv, Path(cwd), Path(home))


def _finder(home: Path):
    lw = heavy_leg.load_long_wait()
    lw._GREP["on"] = True
    lw._GREP["home"] = str(home)
    return lw


def _name(pid: int, argv: list) -> str:
    try:
        return os.path.basename(os.readlink(str(PROC / str(pid) / "exe")))
    except OSError:
        return os.path.basename(argv[0]) if argv else ""


def _argv(pid: int) -> list:
    try:
        raw = (PROC / str(pid) / "cmdline").read_bytes()
    except OSError:
        return []
    return [w.decode("utf-8", "replace") for w in raw.split(b"\0")][:-1] if raw else []


def _uptime_s() -> float:
    return float((PROC / "uptime").read_text().split()[0])


def cmd_wide(a) -> int:
    if _off():
        say("off (LANE_REAPER=off) — nothing signalled")
        return 0
    home = Path(os.environ.get("HOME") or Path.home())
    me = set(heavy_leg._ancestors(os.getpid())) | {os.getpid()}
    hz = os.sysconf("SC_CLK_TCK")
    pids = a.pid if a.pid else sorted(int(p.name) for p in PROC.iterdir() if p.name.isdigit())
    lw, found = None, 0
    for pid in pids:
        if pid in me or pid <= 1:
            continue
        try:
            if os.stat(str(PROC / str(pid))).st_uid != os.getuid():
                continue
        except OSError:
            continue
        f, argv = _stat(pid), _argv(pid)
        if not _live(f) or not argv:
            continue
        name = _name(pid, argv)
        if name not in SEARCHERS:
            continue
        age_min = (_uptime_s() - int(f[19]) / hz) / 60
        if age_min < a.min_age_min:
            continue
        try:
            cwd = Path(os.readlink(str(PROC / str(pid) / "cwd")))
        except OSError:
            say("pid %d %s — skipped: its cwd cannot be read, not judged" % (pid, _short(argv)))
            continue
        try:
            if name == "find" and lw is None:
                lw = _finder(home)
            why = wide_why(name, argv, cwd, home, lw)
        except Exception as e:                        # a reader that cannot be loaded never stops anything
            say("pid %d %s — skipped: not judged (%s)" % (pid, _short(argv), type(e).__name__))
            continue
        if not why:
            continue
        found += 1
        say("wide pid %d age %.0fm: %s — %s" % (pid, age_min, _short(argv), why))
        if a.stop:
            say("stopped pid %d — %s" % (pid, _end_pid(pid, int(f[19]), a.grace)))
    if not found:
        say("no wide grep / find%s" % (" among --pid %s" % " ".join(map(str, a.pid)) if a.pid else ""))
    return 0


def _end_pid(pid: int, ticks: int, grace: float) -> str:
    """TERM to this pid only (never its group), KILL after the grace — each only while it is still that process."""
    def same() -> bool:
        f = _stat(pid)
        return _live(f) and int(f[19]) == ticks
    if not same():
        return "gone"
    os.kill(pid, signal.SIGTERM)
    end = time.monotonic() + grace
    while same() and time.monotonic() < end:
        time.sleep(0.1)
    if same():
        os.kill(pid, signal.SIGKILL)
        return "TERM, then KILL"
    return "TERM"


# ── kills ───────────────────────────────────────────────────────────────────────────────────────────────────────────
def script_hits(path: Path) -> list:
    """[(line number or 0, refusal)] of one shell script: line by line, then as a whole when no single line shows it."""
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    judge = lambda t: heavy_leg.pattern_kill_refusal(["bash", "-c", t], cwd=Path(path).parent)   # noqa: E731
    lines = [(n, l) for n, l in enumerate(text.splitlines(), 1) if ("kill" in l or "fuser" in l) and not l.lstrip().startswith("#")]
    hits = [(n, w) for n, l in lines for w in [judge(l.strip())] if w and "🛡" in w]
    if not hits and lines:
        whole = judge(text)
        hits = [(0, whole)] if whole and "🛡" in whole else []
    return hits


def cmd_kills(a) -> int:
    files, bad, found = [], 0, 0
    for p in map(Path, a.paths):
        files += sorted(p.glob("*.sh")) if p.is_dir() else [p]
    for f in files:
        try:
            for n, why in script_hits(f):
                found += 1
                print("%s:%s: %s" % (f, n or "?", why[:260]))
        except OSError as e:
            bad += 1
            say("%s cannot be read (%s)" % (f, e.strerror))
    say("%d pattern kill(s) in %d script(s)" % (found, len(files)))
    return 2 if bad else 1 if found else 0


def cmd_refuse(a) -> int:
    left = 0
    for p in a.paths:
        said = heavy_leg.refuse_script(p, "refused by a permission check")
        left += " is now " not in said
        say(said)
    return 1 if left else 0


def _grace(v: str) -> float:
    x = float(v)
    if x < 0:
        raise argparse.ArgumentTypeError("must be >= 0")
    return x


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="lane_proc.py", description=__doc__.split("\n\n")[0])
    sp = ap.add_subparsers(dest="verb", required=True)
    s = sp.add_parser("spawn")
    s.add_argument("--dir", required=True)
    s.add_argument("--log")
    s.add_argument("cmd", nargs=argparse.REMAINDER)
    r = sp.add_parser("reap")
    r.add_argument("--dir", required=True)
    r.add_argument("--grace", type=_grace, default=GRACE_S)
    ra = sp.add_parser("reap-all")
    ra.add_argument("--root", required=True)
    ra.add_argument("--done-only", action="store_true")
    ra.add_argument("--grace", type=_grace, default=GRACE_S)
    w = sp.add_parser("wide")
    w.add_argument("--stop", action="store_true")
    w.add_argument("--min-age-min", type=_grace, default=WIDE_AGE_MIN)
    w.add_argument("--grace", type=_grace, default=GRACE_S)
    w.add_argument("--pid", type=int, nargs="+", action="extend", default=[])
    k = sp.add_parser("kills")
    k.add_argument("paths", nargs="+")
    x = sp.add_parser("refuse")
    x.add_argument("paths", nargs="+")
    a = ap.parse_args(argv)                          # a usage error exits 2 (argparse)
    return {"spawn": cmd_spawn, "reap": cmd_reap, "reap-all": cmd_reap_all, "wide": cmd_wide, "kills": cmd_kills,
            "refuse": cmd_refuse}[a.verb](a)


if __name__ == "__main__":
    sys.exit(main())
