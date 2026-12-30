#!/usr/bin/env python3
# filename: scripts/heavy_leg.py
"""[LANE-HEAVY-LEG-GUARD-1] An author's heavy dry-run leg (vitest run / related, tsc, pytest) run the one safe way.

Three lessons, turned into code checks (SD-6):
  * EMPTY LIST (S7-CORE-64 Lane A, 2026-11-27): an empty test-file list made `vitest run $(cat list)` / `vitest related`
    run the WHOLE unit suite for 11 min beside a route. `--files-from LIST` with no file in it is refused, nothing runs;
    a vitest `run` / `related` command with no file operand is refused unless `--whole-suite` says that is meant.
  * ONE HEAVY JOB BESIDE A GATE (L-562, rule #31 (h); machine clear D-S7CORE54-78): a "is a gate running?" check made
    only before a leg let the leg run beside a gate that started after it. A leg runs only under heavy.lock — taken here
    (`--lock PATH`, or $HEAVY_LOCK), or proven held by an ancestor (`--lock-held`, read from /proc/locks) — so it is the
    single heavy job; and whenever a route is live (queue-state.json `current_batch` set, its executor phase included:
    its gate may start mid-leg) or the nightly full gate runs, a vitest leg's workers are capped to
    `--gate-workers` (default: see GATE WORKERS below). The state file notes a gate that starts while the leg runs.
  * PID ONLY (L-563, rule #27): a `pgrep -f` pattern kill took a lane's own shell. The leg runs in its own session; its
    pid / pgid go to `--state FILE` before it starts, and `heavy_leg.py stop --state FILE` ends that process group by its
    id only (TERM, then KILL after 5 s) — never by a pattern.

  * PRIORITY + HOLD (Kanban 1018 HEAVY-LOCK-PRIORITY-HOLD-1; rules (o), (n), D-S7CORE64-06; L-571, L-572): with the
    queue empty, heavy.lock goes first to a leg that refills it (`--priority refill`), shortest first (`--expect-min`);
    a normal or parked leg yields to every live refill waiter (waiters are files in `<lock>.waiters/`, one per leg,
    dead pids ignored). With work queued the wait is first come, first served, as before. A parked leg (`--priority
    parked`: a HOLD-* brief, a parked or go-pending row) refuses to start while the nightly full gate runs or inside its
    02:30–03:15 ET window — it waits for the nightly's report (exit 5). Lanes that take heavy.lock with a bare `flock`
    are not seen as waiters.

  * U-1 LEAN DRY RUN (HEAVY-LEG-REFUSE-RELATED-1; D-S7CORE70-04 U-1, George 2026-12-02 16:26 ET "u1 confirmed"; SD-6):
    on E1 the pre-READY dry run is tsc + the change's own new tests (RED at base, GREEN after) + eslint on changed
    files — no `vitest related` set and no suite-wide sweep; the route gate runs the related set once. A `vitest
    related` leg, and a `--whole-suite` vitest leg, are refused (exit 6, the rule id printed, nothing run, before any
    lock wait) unless `--gate-call route-gate|full-gate|nightly|on-demand-full-gate` marks the leg as a gate's own run.
    U1_ON_E1 is the one switch that lifts it when full rigour returns off E1. The orchestrator's own route gate,
    `full-gate` and nightly do not run through this script.

  * U-1 FILE CAP (HEAVY-LEG-U1-FILE-CAP-1; George 2026-12-10 15:12 ET, AUTHORING-RULES TIGHTENED; RA-3): a lane got
    past the `related` refusal by naming the related set by hand — a pre-READY `vitest run` of 434 files for 35 min
    (S7-CORE-79 Lane SIG). A vitest `run` leg whose distinct file operands (after --files-from) number more than
    U1_FILE_CAP (25) is refused the same way (exit 6, U1_CAP_RULE, the count and the cap printed, nothing run, before
    any lock wait); an allowed leg prints its count and the cap. The files a RULE #8 grant re-pins (they must run
    whole) are named with `--granted-files LIST` and are not counted. --gate-call passes; U1_ON_E1 off lifts it.
    Every U-1 refusal names where the rule is written (U1_WHERE) and the lean set to run instead (U1_LEAN)
    (HEAVY-LEG-U1-RULE-TEXT-1).

  * GATE WORKERS (HEAVY-LEG-GATE-WORKERS-1; W-1, D-S7CORE73-17, George 2026-12-05 18:34 ET "yes."; L-686): the cap
    beside a live route / gate is `heavy_leg.gate_workers` in config/repos.yaml (shipped 4, temporary) while
    MemAvailable (/proc/meminfo) is at or above `admission.min_mem_available_gib` (the route admission floor, shipped
    6 GiB); below that floor, with MemAvailable unreadable, or with no usable value in the config, it is GATE_WORKERS
    (2). Read at every leg's start — no restart. An explicit `--gate-workers N` above 2 meets the same floor. The
    state file records `gate_workers` and the line says why.
  * GATE WORKERS BY MEMORY (GATE-WORKERS-MEM-AWARE-1; Kanban 1458, C-1, George 2026-12-11 09:20 ET "aligned with all
    E1-6"): with `heavy_leg.gate_workers_high` (shipped 8) and `heavy_leg.gate_workers_high_gib` (shipped 10) set, a
    leg with no `--gate-workers` gets gate_workers_high while MemAvailable >= gate_workers_high_gib, gate_workers (4)
    at or above the admission floor (6 GiB), and 2 below. An explicit `--gate-workers N` is read as before. Delete
    the two keys to go back to 4 / 2; gate_workers 2 undoes both.

  * THE LINE (HEAVY-LEG-WAIT-OFF-LOCK-1, HEAVY-LEG-SAFETY-FIRST-1, HEAVY-LEG-WAITERS-CLEAR-1, HEAVY-LEG-LINE-SAID-1;
    S7-CORE-95 Lane OC 2026-12-23, L-931): see `wait_in_line`. A leg of a SAFETY brief goes first whatever is queued; the
    others in the order they came (queue empty: rank, as above). A leg that waits for a gate stays in line without holding
    heavy.lock; the gate is read once more under the lock before the leg starts. `heavy_leg.py line` says who holds the
    slot, since when, and who is next. HEAVY_LEG_LINE=off is the old wait.

Usage:
  heavy_leg.py line [--lock PATH]               (one line: who holds the slot, since when, who is next)
  heavy_leg.py run --state S [--lock PATH | --lock-held PATH] [--lock-wait SEC] [--files-from LIST] [--whole-suite]
                   [--gate-call route-gate|full-gate|nightly|on-demand-full-gate] [--granted-files LIST]
                   [--priority safety|refill|normal|parked] [--expect-min N] [--queue-dir DIR]
                   [--gate-workers N] [--config FILE] [--queue-state FILE] [--log FILE] -- CMD [ARG …]
                   ({files} in CMD = the list)
  heavy_leg.py stop --state S
  heavy_leg.py gate [--queue-state FILE]        (prints the daemon's phase; exit 0 idle, 1 route live / gating)
Exit: the command's own exit; 2 usage; 3 refused (empty list / whole suite not asked / --granted-files
      unreadable or empty); 4 heavy.lock not held / not taken;
      5 refused (a parked leg while the nightly full gate runs or in its window);
      6 refused (U-1: a `vitest related` or whole-suite vitest leg on E1 with no --gate-call, or a vitest `run` leg
        naming more than U1_FILE_CAP files not granted);
      7 refused (GATE-PHASE-MACHINE-CLEAR-1: the daemon is in a gate phase — policy refuse, or still after the wait);
      8 refused (HEAVY-LEG-NO-WIDE-GREP-1, rule -19: a recursive grep / rg over a repo root, ~/_eos, $HOME or `/`;
        LANE-WIDE-FIND-GUARD-1: a find from ~/_eos, $HOME or `/`);
      9 refused (NO-PATTERN-KILL-HOOK-1, rule #27: a pattern kill — pkill / killall, fuser -k, or pgrep|pidof|ps-and-grep + kill, in
        the command or in a shell script it starts, NO-KILL-BY-NAME-1 — judged by
        executor/hooks/long_wait.py's PATTERN-KILL-DENY-1; long_wait unloadable ⇒ refused; LANE_PATTERN_KILL=off lifts).
Reads queue-state.json, the route's orch log, config/repos.yaml and /proc/meminfo; never runs queue_daemon.py;
standard library only, plus PyYAML for the config (absent ⇒ the 2-worker fallback).
"""

import argparse
import fcntl
import json
import os
import re
import shlex
import signal
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ORCH_DIR = Path(__file__).resolve().parent.parent
QUEUE_STATE = ORCH_DIR / "queue-state.json"
GATE_WORKERS = 2            # the fallback cap: below the memory floor, MemAvailable unreadable, no usable config value
CONFIG = ORCH_DIR / "config" / "repos.yaml"            # heavy_leg.gate_workers + admission.min_mem_available_gib
MEMINFO = Path("/proc/meminfo")
DEFAULT_MIN_MEM_AVAILABLE_GIB = 6                       # admission.py's own default floor, restated (W-1)
KIB_PER_GIB = 1024 * 1024
STOP_GRACE_S = 5
WATCH_EVERY_S = 15
EXIT_USAGE, EXIT_REFUSED, EXIT_LOCK, EXIT_NIGHTLY = 2, 3, 4, 5
EXIT_U1 = 6
# [HEAVY-LEG-ORPHAN-WAIT-1] a leg whose starting shell is gone while it waits for heavy.lock never takes it (S7-CORE-83
# Lane B 2026-12-13: a killed dry-run script left two waiting legs that would have run in a deleted tree under the
# lock). Its parent pid is read at start and on every wake of the wait; reparented ⇒ the wait ends, exit 10, nothing
# run. HEAVY_LEG_ORPHAN=off keeps an orphan waiting (the old behaviour).
EXIT_ORPHAN = 10
ORPHAN_ENV = "HEAVY_LEG_ORPHAN"
ORPHAN_RULE = "HEAVY-LEG-ORPHAN-WAIT-1"


class LegOrphaned(Exception):
    """The shell that started this leg is gone while it waits for heavy.lock."""
U1_RULE = "D-S7CORE70-04 U-1"
U1_ON_E1 = True             # E1: synthetic data, no real patients; full rigour returns as one switch before real patients
GATE_CALLS = ("route-gate", "full-gate", "nightly", "on-demand-full-gate")   # a gate's own run (U-1 lets it through)
U1_FILE_CAP = 25            # U-1 FILE CAP: most files a pre-READY vitest `run` leg may name (granted re-pins not counted);
                            # off with U1_ON_E1, passed by --gate-call (HEAVY-LEG-U1-FILE-CAP-1)
U1_CAP_RULE = "D-S7CORE70-04 U-1 file cap"
U1_WHERE = ('George 2026-12-10 15:12 ET, AUTHORING-RULES TIGHTENED: no hand-built "neighbours", "related" or '
            '"measure" file lists pre-READY')          # where the rule is written (HEAVY-LEG-U1-RULE-TEXT-1)
U1_LEAN = ("tsc (+ tsc -p server) + the change's own new tests (RED at base, GREEN after) + eslint on changed files "
           "(+ no-clinical-literals / the scan files the change adds an entry to)")
QUEUE_DIR = ORCH_DIR / "queue"
PRIORITIES = ("safety", "refill", "normal", "parked")  # rank order: a lower index takes heavy.lock first (rule (o))
POLL_S = 0.5
ET = ZoneInfo("America/New_York")
NIGHTLY_WINDOW = ((2, 30), (3, 15))                     # ET, the 02:30 nightly full gate's window (rule (n); SB rule #14)
GATE_START = "Pre-merge gate on"                      # orchestrator.py's gate opener, as waitclear.sh reads it
GATE_DONE = re.compile(r"FINAL STATUS|^Finished:|merge withheld|parked", re.MULTILINE)
# vitest options that take the next word as their value (so that word is not a file operand)
_VITEST_VALUE_OPTS = {"--config", "-c", "--project", "--maxWorkers", "--minWorkers", "--reporter", "--outputFile",
                      "--root", "-r", "--dir", "--pool", "--environment", "--shard", "--testNamePattern", "-t",
                      "--exclude", "--mode", "--testTimeout", "--hookTimeout", "--bail", "--retry", "--sequence.seed",
                      "--changed", "--coverage.reporter", "--inspect", "--inspect-brk", "--api"}
_MAXW = re.compile(r"^--max-?[wW]orkers(?:=(.*))?$")


def now() -> str:
    return datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")


# ── the daemon's phase ──────────────────────────────────────────────────────────────────────────────────────────────
SIDE_LANE_ENV = "HEAVY_LEG_SIDE_LANE"     # [HEAVY-LEG-SIDE-GATE-1] =off: the side lane's route is not read


# [STATE-FILE-OWNER-1] S7-CORE-96 Lane OQ: on 2026-12-23 a test run had overwritten queue-state.json; it said "no route live",
# and DA3's run started beside MP1's gate. A state whose pid is no living queue daemon says nothing about gates: the phase is
# 'unknown', and for a lane leg that is a wait like a gate's (gate_phase, gate_phase_wait_s), never a start.
STATE_OWNER_ENV = "HEAVY_LEG_STATE_OWNER"     # =off: the state is believed whoever wrote it, as before
NOT_OWNED = "not the living daemon's"


def state_not_owned(queue_state: Path, st: dict) -> str:
    """Why this state is not the living daemon's, '' when it is. A test run's own state (ORCH_TEST_RUN = its pid) is its
    own; a file other than the live one that names no pid is read as before."""
    if os.environ.get(STATE_OWNER_ENV, "").strip().lower() == "off":
        return ""
    pid = st.get("pid")
    if pid is None:
        return "%s names no pid: %s" % (queue_state, NOT_OWNED) if Path(queue_state) == QUEUE_STATE else ""
    if str(pid) == os.environ.get("ORCH_TEST_RUN", "").strip():
        return ""
    import importlib.util
    spec = importlib.util.spec_from_file_location("_restart_daemon_owner", Path(__file__).resolve().parent / "restart_daemon.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return "" if mod.living_daemon(pid) else "%s was written by pid %s, %s" % (queue_state, pid, NOT_OWNED)


def holds(phase: str, detail: str) -> bool:
    """Does this phase hold a lane leg: a gate, or a state nobody can trust. An unreadable file holds nobody, as before."""
    return phase == "gate" or (phase == "unknown" and NOT_OWNED in detail)


def daemon_phase(queue_state: Path) -> tuple[str, str]:
    """(phase, detail): 'idle' | 'executor' (a route live, not yet in its gate) | 'gate' (a route in its pre-merge gate,
    or the nightly full gate) | 'unknown' (the state cannot be read — treated as live by the caller)."""
    try:
        st = json.loads(Path(queue_state).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return "unknown", "%s unreadable (%s)" % (queue_state, type(e).__name__)
    if not isinstance(st, dict):
        return "unknown", "%s is not a JSON object" % queue_state
    foreign = state_not_owned(queue_state, st)
    if foreign:
        return "unknown", foreign
    if st.get("full_gate_running"):
        return "gate", "nightly full gate running (%s)" % str(st.get("full_gate_running"))[:80]
    # [HEAVY-LEG-SIDE-GATE-1] (S7-CORE-83 Lane B 2026-12-13): the daemon's side lane (PARALLEL-ORCH-ROUTE-1,
    # queue-state `side_batch`) runs an orchestrator route — its full `pytest -q tests/` unit leg included — beside the
    # main one. Only `current_batch` was read, so a lane's 2000-test leg ran beside 00000mc3's gate, whose unit leg hit
    # its 900 s limit (BLOCKED(environment), queue stopped 15:47). Both batches are read; a gate in either is "gate".
    # HEAVY_LEG_SIDE_LANE=off reads `current_batch` alone, as before.
    batches = [("", st.get("current_batch"))]
    if os.environ.get(SIDE_LANE_ENV, "").strip().lower() != "off":
        batches.append(("side lane: ", st.get("side_batch")))
    live = [(tag, b) for tag, b in batches if isinstance(b, dict) and b.get("file")]
    if not live:
        return "idle", "no route live"
    phases = [_batch_phase(tag, b) for tag, b in live]
    gating = [p for p in phases if p[0] == "gate"]
    return gating[0] if gating else phases[0]


def _batch_phase(tag: str, b: dict) -> tuple[str, str]:
    """('gate' | 'executor', detail) for one live batch of the queue state, read from its route log."""
    log = b.get("log_file")
    try:
        text = Path(log).read_text(encoding="utf-8", errors="replace") if log else ""
    except OSError:
        text = ""
    if GATE_START in text and not GATE_DONE.search(text.split(GATE_START, 1)[1]):
        return "gate", "%s%s in its pre-merge gate" % (tag, b["file"])
    if GATE_START in text:
        return "executor", "%s%s past its gate verdict" % (tag, b["file"])
    return "executor", "%s%s live, executor phase (its gate may start during the leg)" % (tag, b["file"])


# ── what the command is ─────────────────────────────────────────────────────────────────────────────────────────────
def vitest_sub(cmd: list[str]):
    """Index of vitest's sub-command word (`run` / `related`) and the word, or (None, None) when CMD is not a vitest
    run. `vitest` bare (watch mode / run) counts as `run`."""
    for i, w in enumerate(cmd):
        if os.path.basename(w) == "vitest":
            nxt = cmd[i + 1] if i + 1 < len(cmd) else ""
            if nxt in ("run", "related"):
                return i + 1, nxt
            return i, "run"
    return None, None


def vitest_operands(cmd: list[str]) -> list[str]:
    """The file / filter operands after vitest's sub-command (option values skipped)."""
    k, _ = vitest_sub(cmd)
    if k is None:
        return []
    out, i, rest = [], 0, cmd[k + 1:]
    while i < len(rest):
        w = rest[i]
        if w == "--":
            out += rest[i + 1:]
            break
        if w.startswith("-"):
            if "=" not in w and w in _VITEST_VALUE_OPTS:
                i += 1
        else:
            out.append(w)
        i += 1
    return out


def cap_workers(cmd: list[str], n: int) -> tuple[list[str], str]:
    """A vitest command with its workers capped to n (an existing --maxWorkers above n lowered, none ⇒ added)."""
    k, _ = vitest_sub(cmd)
    if k is None:
        return cmd, ""
    out, i, said = list(cmd), 0, ""
    while i < len(out):
        m = _MAXW.match(out[i])
        if m:
            val = m.group(1) if m.group(1) is not None else (out[i + 1] if i + 1 < len(out) else "")
            try:
                cur = int(val)
            except ValueError:
                cur = None
            if cur is None or cur > n:
                if m.group(1) is not None:
                    out[i] = "--maxWorkers=%d" % n
                else:
                    out[i + 1] = str(n)
                said = "--maxWorkers %s→%d" % (val, n)
            else:
                said = "--maxWorkers %d kept (≤ %d)" % (cur, n)
            return out, said
        i += 1
    out.insert(k + 1, "--maxWorkers=%d" % n)
    return out, "--maxWorkers=%d added" % n


# ── W-1: how many workers beside a gate (HEAVY-LEG-GATE-WORKERS-1) ──────────────────────────────────────────────────
def _config(path) -> dict:
    """config/repos.yaml as a dict; {} when it is absent, unreadable, not YAML, or PyYAML is not installed."""
    try:
        import yaml
        cfg = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    except Exception:
        return {}
    return cfg if isinstance(cfg, dict) else {}


def _block(cfg: dict, name: str) -> dict:
    b = cfg.get(name)
    return b if isinstance(b, dict) else {}


def _whole(v):
    """A whole number >= 1 (bool and float are not), else None."""
    return v if isinstance(v, int) and not isinstance(v, bool) and v >= 1 else None


def mem_available_gib(meminfo=MEMINFO):
    """MemAvailable in GiB, or None when it cannot be read (admission.mem_available_gib's rule, restated)."""
    try:
        text = Path(meminfo).read_text()
    except OSError:
        return None
    m = re.search(r"^MemAvailable:\s+(\d+)\s*kB", text, re.M)
    return int(m.group(1)) / KIB_PER_GIB if m else None


def resolve_gate_workers(config_path=CONFIG, meminfo=MEMINFO, asked=None) -> tuple[int, str]:
    """(workers, why) for a vitest leg beside a live route / gate (W-1, D-S7CORE73-17). `asked` (--gate-workers) or
    else `heavy_leg.gate_workers`; a value above GATE_WORKERS is used only while MemAvailable >= the admission floor."""
    cfg = _config(config_path)
    want = _whole(asked) if asked is not None else _whole(_block(cfg, "heavy_leg").get("gate_workers"))
    if want is None:
        return GATE_WORKERS, "workers %d (no usable %s)" % (
            GATE_WORKERS, "--gate-workers" if asked is not None else "heavy_leg.gate_workers in %s" % config_path)
    src = "--gate-workers %d" % want if asked is not None else "heavy_leg.gate_workers %d" % want
    if want <= GATE_WORKERS:
        return want, "workers %d (%s)" % (want, src)
    floor = _block(cfg, "admission").get("min_mem_available_gib")
    if not (isinstance(floor, (int, float)) and not isinstance(floor, bool) and floor >= 0):
        floor = DEFAULT_MIN_MEM_AVAILABLE_GIB
    gib = mem_available_gib(meminfo)
    if gib is None:
        return GATE_WORKERS, "workers %d — MemAvailable unreadable in %s; %s not used" % (GATE_WORKERS, meminfo, src)
    if gib < floor:
        return GATE_WORKERS, "workers %d — MemAvailable %.1f GiB < %g GiB (admission.min_mem_available_gib); %s not " \
                             "used" % (GATE_WORKERS, gib, floor, src)
    if asked is None:                                  # [GATE-WORKERS-MEM-AWARE-1] the third tier, config only
        hl = _block(cfg, "heavy_leg")
        high, high_gib = _whole(hl.get("gate_workers_high")), hl.get("gate_workers_high_gib")
        if (high is not None and high > want and isinstance(high_gib, (int, float))
                and not isinstance(high_gib, bool) and high_gib >= floor and gib >= high_gib):
            return high, "workers %d (heavy_leg.gate_workers_high %d; MemAvailable %.1f GiB >= %g GiB " \
                         "heavy_leg.gate_workers_high_gib)" % (high, high, gib, high_gib)
    return want, "workers %d (%s; MemAvailable %.1f GiB >= %g GiB)" % (want, src, gib, floor)


def u1_refusal(cmd: list[str], whole_suite: bool, gate_call) -> str:
    """What U-1 refuses in CMD ('' when the leg may run): on E1, a vitest `related` leg or a whole-suite vitest leg
    that no --gate-call marks as a gate's own run (D-S7CORE70-04)."""
    if not U1_ON_E1 or gate_call:
        return ""
    k, sub = vitest_sub(cmd)
    if k is None:
        return ""
    if sub == "related":
        return "a pre-READY `vitest related` leg"
    if whole_suite:
        return "a whole-suite vitest leg (--whole-suite)"
    return ""


def u1_file_count(cmd: list[str], gate_call, granted):
    """(counted, granted_in_leg) for U-1 FILE CAP, or None when the cap does not apply (U1_ON_E1 off, a gate's own run,
    not a vitest `run` leg). counted = the leg's distinct file operands that no --granted-files line names; the files
    a RULE #8 grant re-pins run whole and are not counted (HEAVY-LEG-U1-FILE-CAP-1)."""
    if not U1_ON_E1 or gate_call:
        return None
    k, sub = vitest_sub(cmd)
    if k is None or sub != "run":
        return None
    ops = list(dict.fromkeys(vitest_operands(cmd)))
    g = {os.path.normpath(x) for x in granted or ()}            # `./src/a.test.ts` and `src/a.test.ts` are one file
    return ([f for f in ops if os.path.normpath(f) not in g], [f for f in ops if os.path.normpath(f) in g])


# ── WIDE GREP (HEAVY-LEG-NO-WIDE-GREP-1, Kanban 1311; SESSION-BOOT rule -19 (d), D-S7CORE76-19) ──────────────────────────
# A recursive grep (grep/egrep/fgrep -r/-R, rg) over a repo root, ~/_eos or $HOME walks node_modules, logs and worktrees
# beside a route. Refused (exit 8, nothing run, before any lock wait) unless every path it searches is narrower. A
# `bash|sh -c '…'` leg is read segment by segment (|, ;, &&, ||, &). No path operand = the working directory.
EXIT_WIDE_GREP = 8
WIDE_GREP_RULE = "SESSION-BOOT rule -19 (d) no repo-wide greps"
_GREP_VALUE_SHORT = set("efmABCdDX")                      # grep short options whose value may be the next word
_GREP_VALUE_LONG = {"--regexp", "--file", "--max-count", "--after-context", "--before-context", "--context",
                    "--include", "--exclude", "--exclude-dir", "--exclude-from", "--directories", "--devices", "--label",
                    "--binary-files", "--color", "--colour", "--group-separator"}
_RG_VALUE_OPTS = {"-e", "--regexp", "-f", "--file", "-g", "--glob", "--iglob", "-t", "--type", "-T", "--type-not",
                  "-m", "--max-count", "-A", "--after-context", "-B", "--before-context", "-C", "--context", "-j",
                  "--threads", "-M", "--max-columns", "--max-depth", "-d", "--max-filesize", "--type-add", "-E",
                  "--encoding", "-r", "--replace", "--sort", "--sortr", "--ignore-file", "--path-separator"}
_SHELL_OPS = {"|", "||", "&&", ";", "&", "|&"}


def _grep_paths(seg: list[str]):
    """The paths a recursive grep / rg segment searches (`[]` = the working directory), or None when the segment is
    not a recursive grep."""
    prog = os.path.basename(seg[0]) if seg else ""
    rg = prog == "rg"
    if not rg and prog not in ("grep", "egrep", "fgrep"):
        return None
    recursive, has_pattern_opt, pos, i = rg, False, [], 1
    while i < len(seg):
        w = seg[i]
        if w == "--":
            pos += seg[i + 1:]
            break
        if w.startswith("--"):
            name = w.split("=", 1)[0]
            recursive |= name in ("--recursive", "--dereference-recursive")
            has_pattern_opt |= name in ("--regexp", "--file")
            if "=" not in w and name in (_RG_VALUE_OPTS if rg else _GREP_VALUE_LONG):
                i += 1
        elif w.startswith("-") and len(w) > 1:
            if rg:
                has_pattern_opt |= w[:2] in ("-e", "-f")
                if w in _RG_VALUE_OPTS:
                    i += 1
            else:
                for j, c in enumerate(w[1:]):
                    recursive |= c in "rR"
                    has_pattern_opt |= c in "ef"
                    if c in _GREP_VALUE_SHORT:
                        if j == len(w) - 2:
                            i += 1                  # the value is the next word
                        break                       # the rest of this word is the value
        else:
            pos.append(w)
        i += 1
    if not recursive:
        return None
    return pos if has_pattern_opt else pos[1:]


def _segments(cmd: list[str]) -> list[list[str]]:
    """The simple commands of a leg: CMD itself, or each segment of a `bash|sh -c '…'` script."""
    if len(cmd) >= 3 and os.path.basename(cmd[0]) in ("bash", "sh") and cmd[1] == "-c":
        try:
            lex = shlex.shlex(cmd[2], posix=True, punctuation_chars=True)
            lex.whitespace_split = True
            words = list(lex)
        except ValueError:
            return [cmd]
        segs, cur = [], []
        for w in words:
            if w in _SHELL_OPS:
                segs.append(cur)
                cur = []
            else:
                cur.append(w)
        return [s for s in segs + [cur] if s]
    return [cmd]


# [LANE-WIDE-FIND-GUARD-1] S7-CORE-91 Lane OE4 (Lane SIM11 06:1x 12-21 ran a home-wide `find` at measure, rule #14 /
# -19 breach; RA-3: only adds refusals). The refusal also reads `find`: a find whose start path (none = the working
# directory) is $HOME, ~/_eos or `/` is refused the same way (a repo-root find stays allowed: it is the repo's own
# tree). `/` joins the wide set for grep / rg too. The executor hook already refuses all three
# (executor/hooks/long_wait.py wide_search); this is the lane legs' and lane_proc spawn's copy of that reading.
_FIND_OPTS_FLAG = {"-H", "-L", "-P"}
_FIND_STOP = {"(", ")", "!", ","}


def _find_paths(seg: list[str]):
    """The start paths of a `find` segment (`[]` = the working directory), or None when the segment is not a find."""
    if not seg or os.path.basename(seg[0]) != "find":
        return None
    out, i = [], 1
    while i < len(seg) and (seg[i] in _FIND_OPTS_FLAG or seg[i].startswith("-O") or seg[i] == "-D"):
        i += 2 if seg[i] == "-D" else 1
    while i < len(seg) and not seg[i].startswith("-") and seg[i] not in _FIND_STOP:
        out.append(seg[i])
        i += 1
    return out


def wide_grep_refusal(cmd: list[str], cwd: Path, home: Path, _depth: int = 0) -> str:
    """What rule -19 refuses in CMD ('' when the leg may run): a recursive grep / rg whose searched path (none = `cwd`)
    is $HOME, ~/_eos, `/` or a repo root (a directory holding `.git`); a `find` whose start path (none = `cwd`) is
    $HOME, ~/_eos or `/` ([LANE-WIDE-FIND-GUARD-1]). A segment that is itself `bash|sh -c '…'` is read the same way
    (two levels: SIM11's 12-21 find was `bash -c 'ls …; find /home/gkassa …'` inside a bash -c)."""
    wide = {home.resolve(), (home / "_eos").resolve(), Path("/")}

    def where(raw: str, base: Path) -> Path:
        raw = str(home) + raw[1:] if raw == "~" or raw.startswith("~/") else raw
        p = Path(raw.replace("${HOME}", str(home)).replace("$HOME", str(home)))
        return (p if p.is_absolute() else base / p).resolve()

    for seg in _segments(cmd):
        if seg[0] == "cd" and len(seg) == 2:            # `cd DIR && grep -rn …` searches DIR
            cwd = where(seg[1], cwd)
            continue
        if (_depth < 2 and seg is not cmd and len(seg) >= 3 and os.path.basename(seg[0]) in ("bash", "sh")
                and seg[1] == "-c"):                    # [LANE-WIDE-FIND-GUARD-1] a nested `bash -c '…'`
            why = wide_grep_refusal(seg, cwd, home, _depth + 1)
            if why:
                return why
            continue
        found = _find_paths(seg)
        if found is not None:                           # [LANE-WIDE-FIND-GUARD-1]
            for raw in found or ["."]:
                p = where(raw, cwd)
                if p in wide:
                    return "`%s` searches %s" % (" ".join(seg)[:120], p)
            continue
        paths = _grep_paths(seg)
        if paths is None:
            continue
        for raw in paths or ["."]:
            p = where(raw, cwd)
            if p in wide or (p / ".git").exists():
                return "`%s` searches %s%s" % (" ".join(seg)[:120], p, " (a repo root)" if p not in wide else "")
    return ""


# ── NO PATTERN KILL (NO-PATTERN-KILL-HOOK-1, Kanban 1503 LEG-PATTERN-KILL-DENY-1; rule #27; L-679, L-722) ──────────────
# `pkill -f` / `kill $(pgrep -f …)` in a lane's own shell killed its own command twice in 30 days. A leg that is a
# pattern kill is refused (exit 9, nothing run, before any lock wait) by the executor hook's own judge —
# executor/hooks/long_wait.py PATTERN-KILL-DENY-1, loaded by path as long_wait loads this file; no second parser.
# long_wait cannot be loaded or judging crashes ⇒ refused (fails closed). LANE_PATTERN_KILL=off (any case) ⇒ not
# judged. lane_proc.py spawn uses the same function.
EXIT_PATTERN_KILL = 9
PATTERN_KILL_RULE = "rule #27, NO-PATTERN-KILL-HOOK-1"
PATTERN_KILL_OFF_VAR = "LANE_PATTERN_KILL"
LONG_WAIT = ORCH_DIR / "executor" / "hooks" / "long_wait.py"
_KILL_LINE = "🛡 pattern kill:"


def load_long_wait(path=None):
    """A private instance of executor/hooks/long_wait.py, loaded by path (never the hook's own sys.modules entry), so
    a caller may set its switches without touching anyone else's."""
    import importlib.util
    p = Path(path or LONG_WAIT)
    spec = importlib.util.spec_from_file_location("_heavy_leg_long_wait", str(p))
    if spec is None or spec.loader is None:
        raise ImportError("no loader for %s" % p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# [NO-KILL-BY-NAME-1] S7-CORE-102 (Kanban 2853; DR-2026-12-26-5; George 2026-12-30 10:47 ET "all recs", D-S7CORE101-10). What that
# judge let through, now refused at the lanes' gate as well (this runner and lane_proc.py spawn; the executor's own hook is as it was):
#  · `fuser -k`: whoever holds a port or a file dies, whatever it is;
#  · a kill fed by a search for a name: `ps … | grep x | xargs kill`, `kill $(ps … | awk '/x/ …')`, a variable or a loop that takes
#    its pids from such a search. `ps -p <pid> | grep …` looks at one known process and is no search; `kill <pid>` stays allowed;
#  · the same words behind setsid, nohup, nice and their like;
#  · all of it in the shell scripts the command starts (bash F, . F, F itself), and in those these start, SCRIPT_DEPTH deep. Here only a
#    kill that is fed by the search counts: every lane's legrun.sh, which leg.sh starts, looks with pgrep whether the full test runs and
#    ends its own watcher by its pid (measured 2026-12-30: 76 of 903 scripts), and that is what the rule asks for. The older judge
#    follows scripts named by a plain path only and refuses pgrep beside any kill in them; that stands as it is. New is a path that holds
#    a variable, as every lane writes it (bash $W/legrun.sh).
# The script that holds the kill is then renamed `<name>.refused` on the spot when it lies under ~/_eos, so it cannot run later; for a
# script some other permission check refused, `lane_proc.py refuse <script>` does the same. The same switch: LANE_PATTERN_KILL=off.
NAME_KILL_WRAPPERS = ("setsid", "nohup", "nice", "ionice", "stdbuf", "exec", "command", "time", "env", "sudo", "timeout")
NAME_SEARCHERS = ("grep", "egrep", "fgrep", "rg", "awk", "gawk", "mawk", "sed")
SHELLS = ("bash", "sh", "dash", "zsh", "ksh")
PS_ONE = ("-p", "--pid", "-q", "--ppid", "-g", "-s", "--sid")            # ps that is told whom to show searches no name
SCRIPT_DEPTH, SCRIPT_MAX = 3, 1_000_000
REFUSED_SUFFIX = ".refused"
_FED_VAR = re.compile(r"(?:^|[\s;(])(?:(\w+)=[\"']?(?:\$\(|`)|for\s+(\w+)\s+in\s+(?:\$\(|`))([^\n]*)|([^\n]*)\|\s*while\s+(?:IFS=\S*\s+)?read\s+(?:-r\s+)?(\w+)")
_ASSIGNED = re.compile(r"(?:^|;|&&)[ \t]*(?:export[ \t]+)?(\w+)=([\"']?)([^\s\"'`();|&]*)\2(?=[ \t]*(?:$|;|&&|#))", re.MULTILINE)


def _unwrapped(words: list) -> list:
    """The command behind setsid, nohup, timeout and their like."""
    w = list(words)
    while w and os.path.basename(w[0]) in NAME_KILL_WRAPPERS:
        head, w = os.path.basename(w[0]), w[1:]
        while w and (w[0].startswith("-") or re.match(r"\w+=", w[0]) or (head in ("nice", "ionice") and w[0].isdigit())):
            w = w[1:]
        if head == "timeout" and w:
            w = w[1:]
    return w


def _name_search(cmds: list) -> bool:
    if any(os.path.basename(w[0]) in ("pgrep", "pidof") for w in cmds):
        return True
    ps = [w for w in cmds if os.path.basename(w[0]) == "ps" and not any(a.startswith(PS_ONE) for a in w[1:])]
    return bool(ps) and any(os.path.basename(w[0]) in NAME_SEARCHERS for w in cmds)


def _kill_operands(w: list):
    """What a kill is aimed at; None for `kill -l`."""
    if "-l" in w or "-L" in w:
        return None
    out, skip = [], False
    for a in w[1:]:
        if skip or a.startswith("-"):
            skip = a in ("-s", "-n")
            continue
        out.append(a)
    return out


def _bodies(lw, nf, text: str, depth: int = 0) -> list:
    """`text`, and the body of every `bash -c '…'` in it."""
    out = [text]
    try:
        cmds = lw._command_words(nf, nf.split_commands(text), 0)
    except nf.Unreadable:
        return out                                                 # read roughly: a body cannot be told from its words
    for w in filter(None, map(_unwrapped, cmds)) if depth < SCRIPT_DEPTH else []:
        at = next((i for i, a in enumerate(w[1:], 1) if re.fullmatch(r"-[a-z]*c[a-z]*", a)), None) if os.path.basename(w[0]) in SHELLS else None
        if at is not None and len(w) > at + 1:
            out += _bodies(lw, nf, w[at + 1], depth + 1)
    return out


def _name_kill(lw, nf, text: str) -> str:
    """The words of the first kill by name in `text` that long_wait's judge does not know, else ''."""
    return next((k for k in (_name_kill_in(lw, nf, t) for t in _bodies(lw, nf, text)) if k), "")


def _name_kill_in(lw, nf, text: str) -> str:
    def words(t):
        try:
            got = lw._command_words(nf, nf.split_commands(t), 0)
        except nf.Unreadable:
            got = lw._fallback_words(nf, t)
        return [u for u in map(_unwrapped, got) if u]
    every = words(text)
    for w in every:
        name = os.path.basename(w[0])
        if name in lw.PATTERN_KILLERS or (name == "fuser" and any(
                a == "--kill" or re.fullmatch(r"-[a-zA-Z]*k[a-zA-Z]*", a) for a in w[1:])):
            return lw._short(w)
    if not any(os.path.basename(w[0]) == "kill" for w in every):
        return ""
    fed = set()
    for m in _FED_VAR.finditer(text):
        if _name_search(words((m.group(3) or m.group(4) or "").rstrip(")`\"' ;"))):
            fed.add(m.group(1) or m.group(2) or m.group(5))
    for line in re.sub(r"(\\|\|)[ \t]*\n", r"\1 ", text).replace("\\ ", " ").split("\n") + [text if "\n" not in text else ""]:
        if "kill" not in line:
            continue
        cmds = words(line)
        search = _name_search(cmds)
        for w in cmds:
            aim = _kill_operands(w) if os.path.basename(w[0]) == "kill" else None
            if aim is None:
                continue
            if (search and (not aim or any("$(" in a or "`" in a for a in aim))) or any(
                    re.search(r"\$\{?%s\b" % re.escape(v), a) for v in fed for a in aim):
                return lw._short(["a search for a name", "…"] + w)
    return ""


def _scripts_started(lw, nf, text: str, cwd: Path) -> list:
    """The shell scripts `text` starts that can be found: `bash F`, `. F`, `source F`, F itself."""
    known = {"HOME": os.environ.get("HOME") or str(Path.home())}
    for m in _ASSIGNED.finditer(text):
        known.setdefault(m.group(1), m.group(3))
    try:
        cmds = lw._command_words(nf, nf.split_commands(text), 0)
    except nf.Unreadable:
        cmds = lw._fallback_words(nf, text)
    out = []
    for w in filter(None, map(_unwrapped, cmds)):
        name, aim = os.path.basename(w[0]), None
        if name in SHELLS:
            opts = [a for a in w[1:] if a.startswith("-")]
            if not any(re.fullmatch(r"-[a-z]*[cn][a-z]*", a) for a in opts):         # a -c body is read as text; -n runs nothing
                aim = next((a for a in w[1:] if not a.startswith("-")), None)
        elif name in (".", "source"):
            aim = w[1] if len(w) > 1 else None
        elif "/" in w[0]:
            aim = w[0]
        if not aim:
            continue
        for _ in range(4):
            aim = re.sub(r"\$\{?(\w+)\}?", lambda m: known.get(m.group(1), m.group(0)), aim)
        p = Path(cwd) / os.path.expanduser(aim)
        try:
            if "$" in aim or not p.is_file() or p.stat().st_size > SCRIPT_MAX:
                continue
            if name not in SHELLS + (".", "source"):
                with open(p, "rb") as f:
                    head = f.readline(200)
                if not re.match(rb"#!.*\b(?:ba|da|z|k)?sh\b", head):
                    continue
        except OSError:
            continue
        out.append(p)
    return out


def _script_kill(lw, nf, text: str, cwd: Path, depth: int = 0, seen=None) -> tuple:
    """(line, script) of the first kill by name in a script `text` starts, else ("", None)."""
    seen = set() if seen is None else seen
    for p in [p for t in _bodies(lw, nf, text) for p in _scripts_started(lw, nf, t, cwd)] if depth < SCRIPT_DEPTH else []:
        if p.resolve() in seen:
            continue
        seen.add(p.resolve())
        body = p.read_text(encoding="utf-8", errors="replace")
        more = _name_kill(lw, nf, body) if "kill" in body or "fuser" in body else ""
        if more:
            at = next((n for n, l in enumerate(body.splitlines(), 1) if ("kill" in l or "fuser" in l) and not l.lstrip().startswith("#")
                       and _name_kill(lw, nf, l.strip())), None)
            return "%s [in %s%s]" % (lw.MSG_KILL % more, p, ":%d" % at if at else ""), p
        deeper = _script_kill(lw, nf, body, cwd, depth + 1, seen)
        if deeper[0]:
            return deeper
    return "", None


def refuse_script(path, why: str = "") -> str:
    """[NO-KILL-BY-NAME-1] a refused script is renamed `<name>.refused`, so that it cannot run later; what was done, in words.
    Only a file of the lanes (under ~/_eos): anything else is left as it is, said."""
    p = Path(path)
    try:
        home = Path(os.environ.get("HOME") or Path.home()).resolve() / "_eos"
        if p.is_symlink() or not p.is_file():
            return "%s is no file of its own: not renamed" % p
        if home not in p.resolve().parents:
            return "%s does not lie under ~/_eos: not renamed, it is not a lane's" % p
        if p.name.endswith(REFUSED_SUFFIX):
            return "%s is set aside already" % p
        to, n = p.with_name(p.name + REFUSED_SUFFIX), 1
        while to.exists():
            n += 1
            to = p.with_name("%s%s-%d" % (p.name, REFUSED_SUFFIX, n))
        os.rename(p, to)
        os.chmod(to, to.stat().st_mode & ~0o111)
        return "%s is now %s%s" % (p, to.name, " (%s)" % why[:200] if why else "")
    except OSError as e:
        return "%s could not be renamed (%s): do not run it" % (p, e.strerror)


def kill_judged(cmd: list[str], cwd=None) -> tuple:
    """(pattern_kill_refusal's line or '', the script that holds the kill or None)."""
    if "".join(os.environ.get(PATTERN_KILL_OFF_VAR, "").split()).lower() == "off":
        return "", None
    why, script = _pattern_kill_refusal(cmd, cwd), None
    try:
        lw = load_long_wait(LONG_WAIT)
        nf = lw._parser()
        lw._KILL_ON[0], lw._GREP["on"], lw.sleep_seconds = True, False, lambda args: 0.0
        text, here = shlex.join(cmd), Path(cwd or Path.cwd())
        more = _name_kill(lw, nf, text)
        line = lw.MSG_KILL % more if more else ""
        if not line:
            line, script = _script_kill(lw, nf, text, here)
    except Exception as e:
        return why or ("REFUSED — PATTERN KILL: the kill-by-name judge failed (%s) — the leg cannot be judged, so it is refused (fails closed; "
                "%s=off is the way out) (%s); nothing run" % (type(e).__name__, PATTERN_KILL_OFF_VAR, PATTERN_KILL_RULE)), None
    if why or not line:                                 # the older judge's words stand; it names no script
        return why, script
    return ("REFUSED — PATTERN KILL: %s (%s); stop a process by the pid / pgid you recorded (lane_proc.py reap); "
            "nothing run" % (line, PATTERN_KILL_RULE)), script


def pattern_kill_refusal(cmd: list[str], cwd=None) -> str:
    """The refusal line when CMD, or a script it starts, ends a process by its name, else '' (_pattern_kill_refusal, then
    [NO-KILL-BY-NAME-1])."""
    return kill_judged(cmd, cwd)[0]


def _pattern_kill_refusal(cmd: list[str], cwd=None) -> str:
    """The refusal line when CMD is a pattern kill (long_wait's walk: _parser → split_commands → _command_words →
    pattern_kill, _fallback_words when Unreadable; `bash -c '…'` bodies, eval and scripts fed to a shell through its
    judge_text, as the hook judges them), else ''."""
    if "".join(os.environ.get(PATTERN_KILL_OFF_VAR, "").split()).lower() == "off":
        return ""
    src = LONG_WAIT
    closed = ("REFUSED — PATTERN KILL: %%s — the leg cannot be judged, so it is refused (fails closed; %s=off is the way "
              "out) (%s); nothing run" % (PATTERN_KILL_OFF_VAR, PATTERN_KILL_RULE))
    try:
        lw = load_long_wait(src)
        nf = lw._parser()
    except Exception as e:
        return closed % ("executor/hooks/long_wait.py could not be loaded from %s (%s)" % (src, type(e).__name__))
    try:
        lw._KILL_ON[0] = True
        lw._GREP["on"] = False                          # this private instance judges pattern kills only: its wide-grep
        lw.sleep_seconds = lambda args: 0.0             # and long-wait halves are off (a sleep line would hide a kill)
        text = shlex.join(cmd)
        try:
            words = lw._command_words(nf, nf.split_commands(text), 0)
        except nf.Unreadable:
            words = lw._fallback_words(nf, text)
        line = lw.pattern_kill(words) or lw.judge_text(nf, text, str(cwd or Path.cwd()), 0)
    except Exception as e:
        return closed % ("long_wait's pattern-kill judge failed (%s)" % type(e).__name__)
    if not line or not str(line).startswith(_KILL_LINE):
        return ""
    return ("REFUSED — PATTERN KILL: %s (%s); stop a process by the pid / pgid you recorded (lane_proc.py reap); "
            "nothing run" % (line, PATTERN_KILL_RULE))


# ── heavy.lock ──────────────────────────────────────────────────────────────────────────────────────────────────────
def _ancestors(pid: int) -> list[int]:
    seen = []
    while pid > 1 and pid not in seen:
        seen.append(pid)
        try:
            stat = Path("/proc/%d/stat" % pid).read_text()
        except OSError:
            break
        pid = int(stat[stat.rindex(")") + 2:].split()[1])
    return seen


def lock_holders(lock: Path, proc_locks: Path = Path("/proc/locks")) -> list[int]:
    """The pids an flock on `lock` is recorded for (waiters left out); [] when it is free or cannot be read."""
    try:
        s = os.stat(lock)
        table = proc_locks.read_text()
    except OSError:
        return []
    key = "%02x:%02x:%d" % (os.major(s.st_dev), os.minor(s.st_dev), s.st_ino)
    rows = [line.split() for line in table.splitlines() if "->" not in line.split()]        # `->`: a waiter
    return [int(f[4]) for f in rows if len(f) >= 6 and f[1] == "FLOCK" and f[5] == key and f[4].isdigit()]


def lock_held_by_ancestor(lock: Path, proc_locks: Path = Path("/proc/locks"), pid: int = 0) -> bool:
    """True when an flock on `lock` is held by this process or one of its ancestors (`flock LOCK bash -c …`)."""
    return bool(set(lock_holders(lock, proc_locks)) & set(_ancestors(pid or os.getpid())))


# [SLOT-SELF-LOCK-1] (Kanban 2640; L-957, L-965; George 2026-12-25 20:31 ET Q98-44) a turn holds heavy.lock and one of its own
# runs asks for the lock again (`--lock` where `--lock-held` was meant): it waited for itself until --lock-wait was over. PD5's
# turn stood from 21:55 to 22:28 on 2026-12-23. The holder is then an ancestor of the run, which is what --lock-held asks for,
# read the same way from /proc/locks; so the run says it and goes on under that lock. Everything else (U-1, the nightly hold,
# the gate phase) is judged as for --lock-held. Two runs that one turn starts at once still go one after the other: each takes a
# second lock, `<lock>.own-<pid of the holder>`, waited for like the big one, handed to the leg like it and removed after the
# last; a run whose own ancestor holds that one goes on under it. HEAVY_LEG_SELF_LOCK=off: it waits, as before.
SELF_LOCK_ENV = "HEAVY_LEG_SELF_LOCK"


def own_holder(lock: Path, proc_locks: Path = Path("/proc/locks"), pid: int = 0) -> int:
    """The pid of this process's own ancestor that holds `lock`; 0 when none does, or when it is switched off."""
    if "".join(os.environ.get(SELF_LOCK_ENV, "").split()).lower() == "off":
        return 0
    up = _ancestors(pid or os.getpid())[1:]
    return next((p for p in lock_holders(lock, proc_locks) if p in up), 0)


def own_lock(lock: Path, holder: int) -> Path:
    return Path("%s.own-%d" % (lock, holder))


def take_own(path: Path, wait_s: float, wanted=None, wake_s: float = POLL_S):
    """take_lock on the turn's second lock: the fd, or None. The file is removed after the last run, so the lock counts only when it is
    still the file under that name."""
    end = time.monotonic() + max(wait_s, 0)
    while True:
        fd = take_lock(path, max(end - time.monotonic(), 0), wanted, wake_s)
        if fd is None:
            return None
        try:
            here = os.stat(path)
            if (here.st_dev, here.st_ino) == (os.fstat(fd).st_dev, os.fstat(fd).st_ino):
                return fd
        except FileNotFoundError:
            pass
        os.close(fd)


def drop_own(path: Path) -> None:
    """Remove the second lock's file when nobody holds it any more (a leg's leftover child may); else it stays."""
    try:
        fd = take_own(path, 0)
        if fd is not None:
            path.unlink(missing_ok=True)
            os.close(fd)
    except OSError:
        pass


def take_lock(lock: Path, wait_s: float, wanted=None, wake_s: float = POLL_S):
    """An open fd holding an exclusive flock on `lock`, or None when not taken within wait_s. A blocking wait (as
    `flock -w` waits), so a leg queues fairly beside the lanes' `flock` waiters instead of polling behind them.
    [HEAVY-LEG-ORPHAN-WAIT-1] `wanted` (a callable): the wait wakes every `wake_s` and raises LegOrphaned when it
    answers False; None keeps the one-shot timer."""
    fd = os.open(str(lock), os.O_RDWR | os.O_CREAT, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return fd
    except BlockingIOError:
        pass
    if wait_s <= 0:
        os.close(fd)
        return None
    armed = [True]
    deadline = time.monotonic() + wait_s

    def _expired(*_):
        if not armed[0]:
            return
        if wanted is None or time.monotonic() >= deadline:
            raise TimeoutError
        if not wanted():
            raise LegOrphaned()
    old = signal.signal(signal.SIGALRM, _expired)
    if wanted is None:
        signal.setitimer(signal.ITIMER_REAL, wait_s)
    else:
        signal.setitimer(signal.ITIMER_REAL, min(wait_s, wake_s), wake_s)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        armed[0] = False
        return fd
    except TimeoutError:
        os.close(fd)
        return None
    except LegOrphaned:
        os.close(fd)
        raise
    finally:
        armed[0] = False
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, old)


# ── priority waiters (Kanban 1018, rule (o)) ─────────────────────────────────────────────────────────────────────────
def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def waiters_dir(lock: Path) -> Path:
    return Path(str(lock) + ".waiters")


def read_waiters(lock: Path) -> list[dict]:
    """The live waiters for `lock` (a dead pid's file is dropped and removed). [HEAVY-LEG-WAITERS-CLEAR-1] A leg in the line
    touches its file while it waits: one silent for SILENT_S holds nobody back (stopped, or its pid is another process now),
    one silent for GONE_S is removed; a leg that wakes writes it again."""
    out = []
    d = waiters_dir(lock)
    for f in sorted(d.glob("*.json")) if d.is_dir() else []:
        try:
            w = json.loads(f.read_text(encoding="utf-8"))
            pid = int(w["pid"])
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if not _pid_alive(pid):
            try:
                f.unlink()
            except OSError:
                pass
            continue
        if w.get("line"):
            try:
                silent = time.time() - f.stat().st_mtime
                if silent > GONE_S:
                    f.unlink()
            except OSError:
                continue
            if silent > SILENT_S:
                continue
        out.append(w)
    return out


def rank(w: dict) -> tuple:
    """Who takes heavy.lock first: refill before normal before parked; within a priority the shortest expected leg
    (no hint = last), then the earliest waiter."""
    exp = w.get("expect_min")
    return (PRIORITIES.index(w.get("priority", "normal")), float(exp) if exp is not None else float("inf"),
            float(w.get("since", 0)), int(w.get("pid", 0)))


def my_turn(me: dict, waiters: list[dict]) -> bool:
    """True when no live waiter outranks `me` (rule (o): only applied while the queue is empty)."""
    return all(rank(me) <= rank(w) for w in waiters if int(w.get("pid", -1)) != int(me["pid"]))


def queue_empty(queue_dir: Path) -> bool:
    return not any(Path(queue_dir).glob("*.md"))


def take_lock_ranked(lock: Path, wait_s: float, me: dict, queue_dir: Path, poll_s: float = POLL_S, wanted=None):
    """heavy.lock by rank while the queue is empty, else first come first served (take_lock). The leg's waiter file
    is written for the whole wait (so a lower leg yields to it) and removed when the wait ends. `wanted`
    ([HEAVY-LEG-ORPHAN-WAIT-1]): asked on every poll and wake; False ⇒ LegOrphaned, the waiter file removed."""
    d = waiters_dir(lock)
    d.mkdir(parents=True, exist_ok=True)
    mine = d / ("%d.json" % me["pid"])
    mine.write_text(json.dumps(me), encoding="utf-8")
    try:
        end = time.monotonic() + max(wait_s, 0)
        while True:
            if wanted is not None and not wanted():
                raise LegOrphaned()
            if not queue_empty(queue_dir):
                return take_lock(lock, max(end - time.monotonic(), 0), wanted, poll_s)
            if my_turn(me, read_waiters(lock)):
                fd = take_lock(lock, 0)
                if fd is not None:
                    return fd
            if time.monotonic() >= end:
                return None
            time.sleep(min(poll_s, max(end - time.monotonic(), 0.01)))
    finally:
        try:
            mine.unlink()
        except OSError:
            pass


# ── the line (S7-CORE-95 Lane OC 2026-12-23; L-931) ──────────────────────────────────────────────────────────────────
# Measured 2026-12-23: safety repair DA2 waited from 10:57 as a refill leg. (1) With work queued the rank above is not read:
# each leg blocks on heavy.lock. (2) That was not even first come, first served: the orphan check wakes each wait every 0.5 s,
# the kernel puts a woken waiter at the end of its list, so the next holder was chance (11:55: a leg in line since 11:33 got
# it, DA2 did not). (3) From 11:48 to 11:55 the holder ran nothing: it had the lock and waited for a route's gate. (4) 16 of
# 22 waiter files were of dead legs, since they are cleared only while the queue is empty.
LINE_ENV = "HEAVY_LEG_LINE"                     # =off ⇒ take_lock_ranked and the gate wait under the lock, as before
BEAT_S, SILENT_S, GONE_S = 10, 60, 600
GATE_WAKE_S = 5                                 # how often a leg that waits for a gate wakes (orphan check, its file)
SAFETY_BRIEF = re.compile(r"0{7}(?!0)")         # queue_daemon.SAFETY_TIER, restated (test-asserted): exactly 7 leading zeros
HEAVY_LOCK_DEFAULT = Path.home() / "_eos" / "s7core59" / "heavy.lock"


def lane_brief(st_path: Path) -> str:
    """The brief of the lane a leg's state file is in: `brief` of the nearest route.json up to three folders above; else ''."""
    for d in list(Path(st_path).absolute().parents)[:3]:
        try:
            spec = json.loads((d / "route.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        return str(spec.get("brief") or "") if isinstance(spec, dict) else ""
    return ""


def line_priority(asked: str, st_path: Path) -> str:
    """[HEAVY-LEG-SAFETY-FIRST-1] `safety` for a leg of a SAFETY brief's lane, whatever it asked; a parked leg stays parked."""
    return "safety" if asked != "parked" and SAFETY_BRIEF.match(lane_brief(st_path)) else asked


def line_key(w: dict, empty: bool) -> tuple:
    """The order of the line: safety by arrival; then, queue empty, `rank`; else by arrival."""
    came = (float(w.get("since", 0)), int(w.get("pid", 0)))
    if w.get("priority") == "safety":
        return (0,) + came
    return (1,) + (rank(w) if empty else came)


def ahead(me: dict, waiters: list[dict], empty: bool, gate_on: bool = False) -> list[dict]:
    """The waiters before `me`. With work queued a waiter with no `line` mark (a leg of the older code) blocks in the kernel
    and is not counted. While a gate runs, a gate's own run (--gate-call) waits for no lane leg: those may not start."""
    return sorted((w for w in waiters if int(w.get("pid", -1)) != int(me["pid"]) and (empty or w.get("line"))
                   and not (gate_on and me.get("gate_call") and not w.get("gate_call"))
                   and line_key(w, empty) < line_key(me, empty)), key=lambda w: line_key(w, empty))


def _put_waiter(path: Path, me: dict) -> None:
    tmp = path.with_suffix(".tmp")                      # whole or not there: a half-written file would let others pass
    tmp.write_text(json.dumps(me), encoding="utf-8")
    os.replace(tmp, path)


def wait_in_line(a, lock: Path, me: dict, st_path: Path, st: dict, wanted=None):
    """(the fd that holds heavy.lock, None), or (None, exit code): nothing run, the reason said. The leg's waiter file stands
    for the whole wait. [HEAVY-LEG-WAIT-OFF-LOCK-1] While a gate runs a lane leg keeps its place and does not touch the lock;
    when it takes the lock it reads the gate once more, and gives the lock back when one has begun. So a leg starts under the
    same check as before: gate read under the lock, last thing before the start. Two clocks: --lock-wait for the time with no
    gate, heavy_leg.gate_phase_wait_s for the time in gates."""
    lane, queue_dir = not a.gate_call, Path(a.queue_dir)
    pol, gate_max, why = gate_phase_policy(a.config)
    d = waiters_dir(lock)
    d.mkdir(parents=True, exist_ok=True)
    mine = d / ("%d.json" % me["pid"])
    me = dict(me, line=1, **({"gate_call": a.gate_call} if a.gate_call else {}))
    _put_waiter(mine, me)
    used = {True: 0.0, False: 0.0}                      # seconds waited: in gates / not
    gate_on, detail, look_at, beat_at, said = False, "", 0.0, time.monotonic() + BEAT_S, False
    last = time.monotonic()
    try:
        while True:
            if wanted is not None and not wanted():
                raise LegOrphaned()
            t = time.monotonic()
            used[gate_on and lane] += t - last
            last = t
            if t >= beat_at:
                beat_at = t + BEAT_S
                try:
                    os.utime(mine)
                except OSError:
                    _put_waiter(mine, me)
            if t >= look_at:
                look_at = t + a.gate_poll
                phase, det = daemon_phase(Path(a.queue_state))
                shut = holds(phase, det)                # [STATE-FILE-OWNER-1]
                if lane and shut and pol == "refuse":
                    st["state"] = "refused"
                    say(st_path, st, "REFUSED — GATE PHASE: the daemon is in a gate (%s); a lane leg never runs beside a route "
                                     "or full gate (GATE-PHASE-MACHINE-CLEAR-1; %s); nothing run" % (det, why))
                    return None, EXIT_GATE_PHASE
                if lane and shut and not gate_on:
                    st["state"] = "waiting-gate"
                    say(st_path, st, "waiting — GATE PHASE: the daemon is in a gate (%s); a lane leg never runs beside a route "
                                     "or full gate (GATE-PHASE-MACHINE-CLEAR-1; %s); polling every %gs, in line, heavy.lock left "
                                     "free" % (det, why, a.gate_poll))
                elif lane and not shut and gate_on:
                    st["state"] = "waiting-lock"
                    say(st_path, st, "gate phase over after %ds (now %s: %s)" % (used[True], phase, det))
                gate_on, detail = shut, det
            if gate_on and lane:
                if used[True] >= gate_max:
                    st["state"] = "refused"
                    say(st_path, st, "REFUSED — GATE PHASE: still in a gate after %ds (%s); nothing run" % (gate_max, detail))
                    return None, EXIT_GATE_PHASE
                time.sleep(min(a.gate_poll, GATE_WAKE_S))
                continue
            before = ahead(me, read_waiters(lock), queue_empty(queue_dir), gate_on)
            if not before:
                fd = take_lock(lock, 0)
                if fd is not None:
                    if not lane or not holds(*daemon_phase(Path(a.queue_state))):
                        return fd, None
                    os.close(fd)                        # a gate began since the last look: back in line, the lock free
                    look_at = 0.0
                    continue
            if used[False] >= a.lock_wait:
                st["state"] = "refused"
                say(st_path, st, "REFUSED — %s not taken within %ds; nothing run" % (lock, a.lock_wait))
                return None, EXIT_LOCK
            if not said:
                said = True
                say(st_path, st, "in line, %d before this leg — %s" % (len(before), slot_line(lock, Path(a.queue_state), queue_dir)))
            time.sleep(min(a.poll, max(a.lock_wait - used[False], 0.01)))
    finally:
        try:
            mine.unlink()
        except OSError:
            pass


def _clock(epoch) -> str:
    at = datetime.fromtimestamp(float(epoch)).astimezone(ET)
    return at.strftime("%H:%M" if at.date() == datetime.now(ET).date() else "%m-%d %H:%M") + " ET"


def leg_name(state) -> str:
    """`DA2 all` for …/lane-DA2/all.state, `OD1 pins` for …/lane-OD1/legs/pins.state."""
    p = Path(str(state))
    lane = next((x.name[5:] for x in p.parents if x.name.startswith("lane-")), p.parent.name)
    return ("%s %s" % (lane, p.stem)).strip()


def _holder_said(pid: int) -> str:
    """One holder of the slot in words, from its own command line and the state file that names."""
    try:
        argv = Path("/proc/%d/cmdline" % pid).read_text(errors="replace").split("\0")
    except OSError:
        return "pid %d's leg (its runner has ended)" % pid
    if "--state" not in argv[:-1]:
        return "pid %d (%s)" % (pid, " ".join(argv).strip()[:60])
    state = argv[argv.index("--state") + 1]
    try:
        st = json.loads((Path(os.readlink("/proc/%d/cwd" % pid)) / state).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        st = {}
    words = {"running": "running", "waiting-gate": "only waiting for a gate"}.get(st.get("state"), str(st.get("state") or "?"))
    if st.get("priority") == "safety":
        words += ", safety"
    return "%s since %s (%s)" % (leg_name(state), _clock(st["lock_since"]) if st.get("lock_since") else "a time not recorded", words)


def slot_line(lock: Path, queue_state: Path, queue_dir: Path) -> str:
    """[HEAVY-LEG-LINE-SAID-1] Who holds the one test slot, since when, and who is next. One line; dead waiters' files are
    cleared by the read."""
    empty = queue_empty(queue_dir)
    line = sorted(read_waiters(lock), key=lambda w: line_key(w, empty))
    holders = lock_holders(lock)
    out = "test slot: %s" % (" and ".join(_holder_said(p) for p in holders) if holders else "free")
    if line:
        n = line[0]
        out += " · next: %s (%s, in line since %s) · %d in line" % (
            leg_name(n.get("state") or "?"), n.get("priority", "normal"), _clock(n.get("since", 0)), len(line))
    else:
        out += " · nobody in line"
    phase, detail = daemon_phase(queue_state)
    if phase != "gate" and holds(phase, detail):         # [STATE-FILE-OWNER-1]
        return out + " · no leg starts before the daemon has written its own state (%s)" % detail
    return out + (" · no leg starts before the gate ends (%s)" % detail if phase == "gate" else "")


def cmd_line(a) -> int:
    print(slot_line(Path(a.lock or os.environ.get("HEAVY_LOCK") or HEAVY_LOCK_DEFAULT), Path(a.queue_state), Path(a.queue_dir)))
    return 0


# ── the nightly hold (Kanban 1018, rule (n)) ─────────────────────────────────────────────────────────────────────────
def in_nightly_window(at: datetime) -> bool:
    t = at.astimezone(ET)
    (h0, m0), (h1, m1) = NIGHTLY_WINDOW
    return (h0, m0) <= (t.hour, t.minute) < (h1, m1)


# [NIGHTLY-WINDOW-LIVE-1] S7-CORE-92 Lane OE5 (dreams DR-2026-12-20-2 = DR-2026-12-21-5; George 2026-12-21 12:58 ET E-3,
# D-S7CORE91-07): the window is a clock, so lanes sat idle after the gate had ended (12-21: finished 03:44:58, legs held to
# 04:30). This SHORTENS a hold: the window reopens once the gate's own state file shows TODAY's nightly finished. Anything
# else — a full gate running, no file, an unreadable one, yesterday's, another trigger, no end time — keeps the clock.
NIGHTLY_LIVE_VAR = "NIGHTLY_WINDOW_LIVE"                # =off ⇒ the clock alone, as before
NIGHTLY_GATE_STATE = Path("state") / "full-gate-clinical-mp.json"      # beside queue-state.json


def _et(stamp) -> datetime:
    """An ISO time as ET; one without a zone is this machine's own clock (orchestrator.py writes it so)."""
    return datetime.fromisoformat(str(stamp)).astimezone(ET)


def nightly_done(queue_state: Path, at: datetime) -> tuple[bool, str]:
    """(today's nightly finished?, why). False on every doubt — the caller then keeps the clock."""
    if os.environ.get(NIGHTLY_LIVE_VAR, "").strip().lower() == "off":
        return False, "%s=off" % NIGHTLY_LIVE_VAR
    try:
        st = json.loads(Path(queue_state).read_text(encoding="utf-8"))
        gate = json.loads((Path(queue_state).parent / NIGHTLY_GATE_STATE).read_text(encoding="utf-8"))
        if not isinstance(st, dict) or not isinstance(gate, dict):
            return False, "a state file is not a JSON object"
        if st.get("full_gate_running"):
            return False, "a full gate is running"
        if gate.get("trigger") != "nightly" or not gate.get("started_at") or not gate.get("finished_at"):
            return False, "the last full gate on record is not a finished nightly"
        began, ended, now = _et(gate["started_at"]), _et(gate["finished_at"]), at.astimezone(ET)
    except (OSError, ValueError, TypeError) as e:
        return False, "state not read (%s)" % type(e).__name__
    if began.date() != now.date() or not began <= ended <= now:
        return False, "the last nightly on record is %s, not today's" % began.strftime("%Y-%m-%d %H:%M")
    return True, "today's nightly finished %s ET (%s)" % (ended.strftime("%H:%M"), gate.get("outcome") or "no outcome")


def cmd_nightly_done(a) -> int:
    done, why = nightly_done(Path(a.queue_state), datetime.fromisoformat(a.at) if a.at else datetime.now().astimezone())
    print("nightly %s: %s" % ("done" if done else "not done", why))
    return 0 if done else 1


def nightly_hold(queue_state: Path, at: datetime) -> str:
    """Why a parked leg may not start now ('' when it may): the nightly full gate is running, or it is its window and
    today's nightly has not finished."""
    try:
        st = json.loads(Path(queue_state).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        st = {}
    if isinstance(st, dict) and st.get("full_gate_running"):
        return "the nightly full gate is running (%s)" % str(st.get("full_gate_running"))[:80]
    if in_nightly_window(at) and not nightly_done(queue_state, at)[0]:
        return "it is the nightly full gate's 02:30–03:15 ET window (%s ET)" % at.astimezone(ET).strftime("%H:%M")
    return ""


# ── the gate-phase machine clear (GATE-PHASE-MACHINE-CLEAR-1) ─────────────────────────────────────────────────────
# S7-CORE-76 17:32: route 1271's BUILD gate timed out three times in a row (1201 s / 1200 s budget; a normal build is
# ~871 s) while lane legs ran beside it — heavy_leg admitted them as "single heavy job under heavy.lock" because the
# route gate never holds heavy.lock. A lane leg (no --gate-call) now never STARTS while the daemon is in a gate phase
# (a route's pre-merge gate, or a full gate — daemon_phase 'gate'): `heavy_leg.gate_phase` in config/repos.yaml says
# what it does — "wait" (default: poll until the phase ends, up to `heavy_leg.gate_phase_wait_s`, default 7200 s,
# then refuse) or "refuse" (exit 7 at once). A gate's own run (--gate-call) passes. The executor phase does not hold
# (its gate may start later — the watch line says so, as before).
EXIT_GATE_PHASE = 7
GATE_PHASE_POLICIES = ("wait", "refuse")
GATE_PHASE_WAIT_S = 7200
GATE_PHASE_POLL_S = 15


def gate_phase_policy(config_path=CONFIG) -> tuple[str, int, str]:
    """(policy, max wait s, why) from heavy_leg.gate_phase / gate_phase_wait_s; anything unusable ⇒ the defaults."""
    blk = _block(_config(config_path), "heavy_leg")
    pol = blk.get("gate_phase")
    pol = pol if pol in GATE_PHASE_POLICIES else "wait"
    wait = _whole(blk.get("gate_phase_wait_s")) or GATE_PHASE_WAIT_S
    return pol, wait, "heavy_leg.gate_phase %s, gate_phase_wait_s %d" % (pol, wait)


def gate_phase_hold(a, st_path: Path, st: dict):
    """None ⇒ the leg may start now; else the exit code (EXIT_GATE_PHASE, nothing run). Waits while it may."""
    if a.gate_call:
        return None
    phase, detail = daemon_phase(Path(a.queue_state))
    if not holds(phase, detail):
        return None
    pol, wait, why = gate_phase_policy(a.config)
    if pol == "refuse":
        st["state"] = "refused"
        say(st_path, st, "REFUSED — GATE PHASE: the daemon is in a gate (%s); a lane leg never runs beside a route or "
                         "full gate (GATE-PHASE-MACHINE-CLEAR-1; %s); nothing run" % (detail, why))
        return EXIT_GATE_PHASE
    st["state"] = "waiting-gate"
    say(st_path, st, "waiting — GATE PHASE: the daemon is in a gate (%s); a lane leg never runs beside a route or full "
                     "gate (GATE-PHASE-MACHINE-CLEAR-1; %s); polling every %gs" % (detail, why, a.gate_poll))
    t0 = time.monotonic()
    while True:
        if time.monotonic() - t0 >= wait:
            st["state"] = "refused"
            say(st_path, st, "REFUSED — GATE PHASE: still in a gate after %ds (%s); nothing run" % (wait, detail))
            return EXIT_GATE_PHASE
        time.sleep(a.gate_poll)
        phase, d2 = daemon_phase(Path(a.queue_state))
        if not holds(phase, d2):
            st["state"] = "running-soon"
            say(st_path, st, "gate phase over after %ds (now %s: %s) — starting" % (time.monotonic() - t0, phase, d2))
            return None
        detail = d2


# ── state file ──────────────────────────────────────────────────────────────────────────────────────────────────────
def write_state(path: Path, st: dict) -> None:
    tmp = Path(str(path) + ".tmp")
    tmp.write_text(json.dumps(st, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def say(st_path: Path, st: dict, line: str) -> None:
    st.setdefault("lines", []).append("%s %s" % (now(), line))
    write_state(st_path, st)
    print("heavy_leg: %s" % line, flush=True)


def read_list(p: Path) -> list[str]:
    return [ln.strip() for ln in Path(p).read_text(encoding="utf-8").splitlines() if ln.strip()]


def cmd_run(a) -> int:
    st_path = Path(a.state)
    cmd = list(a.cmd[1:] if a.cmd[:1] == ["--"] else a.cmd)
    if not cmd:
        print("heavy_leg: no command after --", file=sys.stderr)
        return EXIT_USAGE
    st = {"pid": None, "pgid": None, "cmd": cmd, "state": "refused", "started": None, "finished": None, "exit": None}
    if a.files_from:
        try:
            files = read_list(Path(a.files_from))
        except OSError as e:
            say(st_path, st, "REFUSED — --files-from %s cannot be read (%s); nothing run" % (a.files_from, e.strerror))
            return EXIT_REFUSED
        if not files:
            say(st_path, st, "REFUSED — EMPTY LIST: %s holds no test file; `vitest run` / `vitest related` with no file "
                             "runs the WHOLE suite (S7-CORE-64 Lane A, 11 min beside a route); nothing run"
                % a.files_from)
            return EXIT_REFUSED
        cmd = [x for w in cmd for x in (files if w == "{files}" else [w])] if "{files}" in cmd else cmd + files
    elif "{files}" in cmd:
        print("heavy_leg: {files} in the command needs --files-from", file=sys.stderr)
        return EXIT_USAGE
    k, sub = vitest_sub(cmd)
    if k is not None and not vitest_operands(cmd) and not a.whole_suite:
        say(st_path, st, "REFUSED — vitest %s names no file: it would run the WHOLE suite; pass the files (or "
                         "--files-from), or --whole-suite when the whole suite is meant; nothing run" % sub)
        return EXIT_REFUSED
    why = u1_refusal(cmd, a.whole_suite, a.gate_call)
    if why:
        say(st_path, st, "REFUSED — %s: %s on E1 duplicates the route gate's related run; the E1 dry run is tsc + the "
                         "change's own new tests (RED at base, GREEN after) + eslint on changed files, and the route "
                         "gate runs the related set once. Only a gate's own run passes --gate-call %s; rule: %s; "
                         "run instead: %s; nothing run" % (U1_RULE, why, "|".join(GATE_CALLS), U1_WHERE, U1_LEAN))
        return EXIT_U1
    granted = []
    if a.granted_files:                                 # [HEAVY-LEG-U1-FILE-CAP-1] the files a RULE #8 grant re-pins
        try:
            granted = read_list(Path(a.granted_files))
        except OSError as e:
            say(st_path, st, "REFUSED — --granted-files %s cannot be read (%s); nothing run"
                % (a.granted_files, e.strerror))
            return EXIT_REFUSED
        if not granted:
            say(st_path, st, "REFUSED — --granted-files %s names no file; nothing run" % a.granted_files)
            return EXIT_REFUSED
    count = u1_file_count(cmd, a.gate_call, granted)
    if count is not None:
        counted, kept = count
        st["u1_files"] = {"counted": len(counted), "cap": U1_FILE_CAP, "granted": len(kept)}
        if len(counted) > U1_FILE_CAP:
            say(st_path, st, "REFUSED — %s: a pre-READY vitest run leg names %d files, cap %d (U1_FILE_CAP; %d granted "
                             "re-pin file(s) from --granted-files not counted). A hand-built neighbour / related / "
                             "measure list is the related run under another name — the route gate runs it once (RA-5 "
                             "re-cuts a pin it finds); rule: %s; run instead: %s. A gate's own run passes --gate-call %s; "
                             "nothing run" % (U1_CAP_RULE, len(counted), U1_FILE_CAP, len(kept), U1_WHERE, U1_LEAN,
                                              "|".join(GATE_CALLS)))
            return EXIT_U1
        say(st_path, st, "U-1 file cap: %d file(s) counted, cap %d; %d granted re-pin file(s) run whole"
            % (len(counted), U1_FILE_CAP, len(kept)))
    why = wide_grep_refusal(cmd, Path.cwd(), Path(os.environ.get("HOME") or Path.home()))
    if why:                                             # [HEAVY-LEG-NO-WIDE-GREP-1] (1311) rule -19
        say(st_path, st, "REFUSED — %s: %s; name the narrower path the search needs (a folder or files under the repo, "
                         "never its root, ~/_eos or $HOME); nothing run" % (WIDE_GREP_RULE, why))
        return EXIT_WIDE_GREP
    why = pattern_kill_refusal(cmd, Path.cwd())
    if why:                                             # [NO-PATTERN-KILL-HOOK-1] (1503) rule #27
        say(st_path, st, why)
        script = kill_judged(cmd, Path.cwd())[1]
        if script is not None:                          # [NO-KILL-BY-NAME-1] (2853) it cannot run later either
            say(st_path, st, refuse_script(script, "a kill by name"))
        return EXIT_PATTERN_KILL
    if a.gate_call:
        st["gate_call"] = a.gate_call
    if a.priority == "parked":
        at = datetime.fromisoformat(a.at) if a.at else datetime.now().astimezone()
        why = nightly_hold(Path(a.queue_state), at)
        if why:
            say(st_path, st, "REFUSED — PARKED LEG HELD: %s; a leg for parked or held work (a HOLD-* brief, a parked or "
                             "go-pending row) waits for the nightly's report (rule (n)); nothing run" % why)
            return EXIT_NIGHTLY
    lock_fd, in_line = None, "".join(os.environ.get(LINE_ENV, "").split()).lower() != "off"
    if a.lock_held:
        if not lock_held_by_ancestor(Path(a.lock_held)):
            say(st_path, st, "REFUSED — --lock-held %s: no flock on it is held by this process or an ancestor; "
                             "a heavy leg runs only as the single heavy job under heavy.lock (rule #31 (h))"
                % a.lock_held)
            return EXIT_LOCK
        st["lock"] = "%s (held by an ancestor)" % a.lock_held
    else:
        lock = a.lock or os.environ.get("HEAVY_LOCK")
        if not lock:
            print("heavy_leg: name heavy.lock: --lock PATH, --lock-held PATH or $HEAVY_LOCK", file=sys.stderr)
            return EXIT_USAGE
    mine = 0 if a.lock_held else own_holder(Path(lock))
    if mine:                                            # [SLOT-SELF-LOCK-1]
        st["lock"] = "%s (held by this turn itself, pid %d)" % (lock, mine)
        say(st_path, st, "%s is held by this turn itself (pid %d, an ancestor of this run): no wait for its own lock, it goes on "
                         "under it as with --lock-held (SLOT-SELF-LOCK-1)" % (lock, mine))
        second = own_lock(Path(lock), mine)
        if not lock_held_by_ancestor(second):
            parent = os.getppid()
            off = "".join(os.environ.get(ORPHAN_ENV, "").split()).lower() == "off"
            try:
                lock_fd = take_own(second, a.lock_wait, None if off else (lambda: os.getppid() == parent), a.poll)
            except LegOrphaned:
                st["state"] = "refused"
                say(st_path, st, "REFUSED — %s: the shell that started this leg (pid %d) is gone while it waited for another run of its "
                                 "own turn; nothing run" % (ORPHAN_RULE, parent))
                return EXIT_ORPHAN
            if lock_fd is None:
                st["state"] = "refused"
                say(st_path, st, "REFUSED — %s not taken within %ds; nothing run (another run of the same turn has it)" % (second, a.lock_wait))
                return EXIT_LOCK
    elif not a.lock_held:
        st["state"] = "waiting-lock"
        st["priority"] = line_priority(a.priority, st_path) if in_line else a.priority
        say(st_path, st, "waiting for %s (up to %ds; priority %s%s)" % (
            lock, a.lock_wait, st["priority"], ", ~%g min" % a.expect_min if a.expect_min is not None else ""))
        me = {"pid": os.getpid(), "priority": st["priority"], "expect_min": a.expect_min, "since": time.time(),
              "state": str(Path(st_path).absolute())}
        parent = os.getppid()
        off = "".join(os.environ.get(ORPHAN_ENV, "").split()).lower() == "off"
        wanted = None if off else (lambda: os.getppid() == parent)
        try:
            if in_line:
                lock_fd, refused = wait_in_line(a, Path(lock), me, st_path, st, wanted)
                if refused is not None:
                    return refused
            else:
                lock_fd = take_lock_ranked(Path(lock), a.lock_wait, me, Path(a.queue_dir), a.poll, wanted)
        except LegOrphaned:
            st["state"] = "refused"
            say(st_path, st, "REFUSED — %s: the shell that started this leg (pid %d) is gone while it waited for %s "
                             "(parent now pid %d); a leg nobody waits for never takes the lock; nothing run "
                             "(%s=off keeps an orphan waiting)" % (ORPHAN_RULE, parent, lock, os.getppid(), ORPHAN_ENV))
            return EXIT_ORPHAN
        if lock_fd is None:
            st["state"] = "refused"
            say(st_path, st, "REFUSED — %s not taken within %ds; nothing run" % (lock, a.lock_wait))
            return EXIT_LOCK
        st["lock"], st["lock_since"] = "%s (taken)" % lock, time.time()
    try:
        if lock_fd is None or mine or not in_line:      # wait_in_line has read the gate under the lock
            held = gate_phase_hold(a, st_path, st)      # [GATE-PHASE-MACHINE-CLEAR-1]
            if held is not None:
                return held
        phase, detail = daemon_phase(Path(a.queue_state))
        st["phase_at_start"] = "%s: %s" % (phase, detail)
        if phase != "idle":
            n, why_n = resolve_gate_workers(a.config, a.meminfo, a.gate_workers)
            cmd, how = cap_workers(cmd, n)
            if how:
                st["gate_workers"] = n
            say(st_path, st, "route live or gating (%s) — single heavy job under heavy.lock%s"
                % (st["phase_at_start"], "; %s — %s" % (how, why_n) if how else ""))
        st["cmd"] = cmd
        out = open(a.log, "ab") if a.log else None
        try:
            # the leg inherits the lock's fd: heavy.lock stays held while any of its group lives
            p = subprocess.Popen(cmd, start_new_session=True, stdout=out or None, stderr=subprocess.STDOUT if out else None,
                                 pass_fds=(lock_fd,) if lock_fd is not None else ())
        except OSError as e:
            st["state"] = "failed-to-start"
            say(st_path, st, "could not start %s (%s)" % (cmd[0], e.strerror))
            return 127
        st.update(pid=p.pid, pgid=os.getpgid(p.pid), state="running", started=now())
        say(st_path, st, "started pid %d pgid %d: %s" % (p.pid, st["pgid"], " ".join(cmd)[:300]))
        stop = threading.Event()

        def watch():
            seen = phase
            while not stop.wait(a.watch_every):
                ph, det = daemon_phase(Path(a.queue_state))
                if ph == "gate" and seen != "gate":
                    say(st_path, st, "gate started while the leg runs (%s)" % det)
                seen = ph
        t = threading.Thread(target=watch, daemon=True)
        t.start()
        rc = p.wait()
        stop.set()
        if out:
            out.close()
        st.update(state="done", exit=rc, finished=now())
        say(st_path, st, "exit %d" % rc)
        return rc
    finally:
        if lock_fd is not None:
            os.close(lock_fd)
            if mine:
                drop_own(own_lock(Path(lock), mine))


def _alive(pgid: int) -> bool:
    try:
        os.killpg(pgid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def cmd_stop(a) -> int:
    st_path = Path(a.state)
    try:
        st = json.loads(st_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        print("heavy_leg: state %s cannot be read (%s) — nothing stopped" % (st_path, type(e).__name__), file=sys.stderr)
        return EXIT_USAGE
    pgid, pid = st.get("pgid"), st.get("pid")
    if not isinstance(pgid, int) or pgid <= 1 or st.get("state") != "running":
        print("heavy_leg: %s records no running leg (state %s) — nothing stopped" % (st_path, st.get("state")))
        return 0
    if pgid == os.getpgid(0):
        print("heavy_leg: pgid %d is this shell's own group — refused" % pgid, file=sys.stderr)
        return EXIT_USAGE
    if not _alive(pgid):
        say(st_path, st, "stop: pgid %d already gone" % pgid)
        st["state"] = "gone"
        write_state(st_path, st)
        return 0
    os.killpg(pgid, signal.SIGTERM)
    end = time.monotonic() + STOP_GRACE_S
    while _alive(pgid) and time.monotonic() < end:
        time.sleep(0.1)
    killed = _alive(pgid)
    if killed:
        os.killpg(pgid, signal.SIGKILL)
    st["state"], st["finished"] = "stopped", now()      # [HEAVY-LEG-STOP-TIME-1] a reader can tell when it ended
    say(st_path, st, "stopped pgid %d (pid %s) by id — TERM%s" % (pgid, pid, ", then KILL" if killed else ""))
    return 0


def cmd_gate(a) -> int:
    phase, detail = daemon_phase(Path(a.queue_state))
    print("%s: %s" % (phase, detail))
    return 0 if phase == "idle" else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="heavy_leg.py", description=__doc__.split("\n\n")[0])
    sp = ap.add_subparsers(dest="verb", required=True)
    r = sp.add_parser("run")
    r.add_argument("--state", required=True)
    g = r.add_mutually_exclusive_group()
    g.add_argument("--lock")
    g.add_argument("--lock-held")
    r.add_argument("--lock-wait", type=float, default=7200)
    r.add_argument("--files-from")
    r.add_argument("--whole-suite", action="store_true")
    r.add_argument("--gate-call", choices=GATE_CALLS, default=None)   # U-1: a gate's own related / whole-suite run
    r.add_argument("--granted-files")                  # U-1 file cap: the files a RULE #8 grant re-pins (run whole)
    r.add_argument("--gate-workers", type=int, default=None)   # None ⇒ heavy_leg.gate_workers above the memory floor
    r.add_argument("--config", default=str(CONFIG))
    r.add_argument("--meminfo", default=str(MEMINFO), help=argparse.SUPPRESS)   # tests: the MemAvailable source
    r.add_argument("--queue-state", default=str(QUEUE_STATE))
    r.add_argument("--log")
    r.add_argument("--watch-every", type=float, default=WATCH_EVERY_S)
    r.add_argument("--priority", choices=PRIORITIES, default="normal")
    r.add_argument("--expect-min", type=float, default=None)
    r.add_argument("--queue-dir", default=str(QUEUE_DIR))
    r.add_argument("--poll", type=float, default=POLL_S)
    r.add_argument("--gate-poll", type=float, default=GATE_PHASE_POLL_S)   # GATE-PHASE-MACHINE-CLEAR-1
    r.add_argument("--at", default=None, help=argparse.SUPPRESS)   # tests: the clock the nightly hold reads (ISO)
    r.add_argument("cmd", nargs=argparse.REMAINDER)
    s = sp.add_parser("stop")
    s.add_argument("--state", required=True)
    q = sp.add_parser("gate")
    q.add_argument("--queue-state", default=str(QUEUE_STATE))
    w = sp.add_parser("line")                          # [HEAVY-LEG-LINE-SAID-1]
    w.add_argument("--lock")
    w.add_argument("--queue-state", default=str(QUEUE_STATE))
    w.add_argument("--queue-dir", default=str(QUEUE_DIR))
    n = sp.add_parser("nightly-done")                  # [NIGHTLY-WINDOW-LIVE-1] exit 0 ⇒ today's nightly finished
    n.add_argument("--queue-state", default=str(QUEUE_STATE))
    n.add_argument("--at", default=None, help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    return {"run": cmd_run, "stop": cmd_stop, "gate": cmd_gate, "line": cmd_line,
            "nightly-done": cmd_nightly_done}[a.verb](a)


if __name__ == "__main__":
    sys.exit(main())
