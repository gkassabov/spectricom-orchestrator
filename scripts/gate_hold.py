#!/usr/bin/env python3
# filename: scripts/gate_hold.py
"""[LOCAL-MODEL-GATE-HOLD-1] Kanban 1501 MINIG-GATE-HOLD-1 (backlog 1489; rule #14; retro 12-04 → 12-11 §13
MACHINE-CLEAR-2). L-688 (2026-12-05): MiniG `listen_ingest` + ollama gemma3 at ~376 % CPU beside routes 1215 (×3) and
1205 (×4) — 3.7 h of gate time. A local-model run now asks the daemon's phase before it loads a model, through the ONE
gate reader, heavy_leg.daemon_phase (no second copy here).

  gate_hold.py wait --unit NAME [--max-s N] [--poll S] [--queue-state P] [--config P]
      phase 'gate' ⇒ `<NAME> waits — gate open: …`, poll (default 15 s) until it is not 'gate' ⇒ `gate over after Ns
      — <NAME> starts`, exit 0; still 'gate' after the max ⇒ `<NAME> skipped — still in a gate after Ns: …`, exit 1
      (systemd ExecCondition 1 = this run skipped, not failed; the next timer tick tries again). 'idle' / 'executor'
      ⇒ exit 0 at once. 'unknown' ⇒ exit 0, said: an unreadable daemon state never holds MiniG (fails OPEN).
      The max: --max-s, else heavy_leg.local_model_hold_wait_s in config/repos.yaml when a positive whole number,
      else 1500 s (under minig-exchange-answer's 30-min start timeout).
  gate_hold.py check [--unit NAME] [--queue-state P]
      one look: exit 0 clear (unknown included, said), exit 1 gate open — the call a local-model client makes before
      an ollama load.

GATE_HOLD=off (any case) ⇒ one `off` line, exit 0. Usage errors exit 2. Reads queue-state.json, the route log and the
config only; it never starts, stops or touches a unit or a process. systemd/minig-gate-hold.conf is its drop-in
(shipped, not installed). Standard library + heavy_leg (beside this file).
"""
import argparse
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import heavy_leg  # noqa: E402  the one gate reader (daemon_phase) and the config reader

RULE = "LOCAL-MODEL-GATE-HOLD-1, rule #14"
OFF_VAR = "GATE_HOLD"
DEFAULT_MAX_S = 1500
POLL_S = 15.0
CONFIG_KEY = "local_model_hold_wait_s"           # under heavy_leg: in config/repos.yaml (not shipped; default 1500)


def say(line: str) -> None:
    print("gate_hold: %s" % line, flush=True)


def max_wait_s(config_path) -> int:
    """heavy_leg.local_model_hold_wait_s when a positive whole number, else DEFAULT_MAX_S."""
    return heavy_leg._whole(heavy_leg._block(heavy_leg._config(config_path), "heavy_leg").get(CONFIG_KEY)) \
        or DEFAULT_MAX_S


def _waits(unit: str, detail: str) -> str:
    return "%s waits — gate open: %s (%s)" % (unit, detail, RULE)


def _unknown(detail: str) -> str:
    return "queue state unreadable (%s) — not held" % detail


def cmd_wait(a) -> int:
    phase, detail = heavy_leg.daemon_phase(Path(a.queue_state))
    if phase == "unknown":
        say(_unknown(detail))
        return 0
    if phase != "gate":
        return 0
    most = a.max_s if a.max_s is not None else max_wait_s(a.config)
    say(_waits(a.unit, detail))
    t0 = time.monotonic()
    while True:
        left = most - (time.monotonic() - t0)
        if left <= 0:
            say("%s skipped — still in a gate after %ds: %s" % (a.unit, most, detail))
            return 1
        time.sleep(min(a.poll, left))
        phase, d2 = heavy_leg.daemon_phase(Path(a.queue_state))
        if phase != "gate":
            say("gate over after %ds — %s starts" % (time.monotonic() - t0, a.unit))
            return 0
        detail = d2


def cmd_check(a) -> int:
    phase, detail = heavy_leg.daemon_phase(Path(a.queue_state))
    if phase == "gate":
        say(_waits(a.unit, detail))
        return 1
    if phase == "unknown":
        say(_unknown(detail))
    return 0


def _positive(v: str) -> float:
    x = float(v)
    if not x > 0:
        raise argparse.ArgumentTypeError("must be > 0")
    return x


def _whole_s(v: str) -> int:
    x = int(v)
    if x < 0:
        raise argparse.ArgumentTypeError("must be >= 0")
    return x


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="gate_hold.py", description=__doc__.split("\n\n")[0])
    sp = ap.add_subparsers(dest="verb", required=True)
    w = sp.add_parser("wait")
    w.add_argument("--unit", required=True)
    w.add_argument("--max-s", type=_whole_s, default=None)
    w.add_argument("--poll", type=_positive, default=POLL_S)
    w.add_argument("--queue-state", default=str(heavy_leg.QUEUE_STATE))
    w.add_argument("--config", default=str(heavy_leg.CONFIG))
    c = sp.add_parser("check")
    c.add_argument("--unit", default="a local-model call")
    c.add_argument("--queue-state", default=str(heavy_leg.QUEUE_STATE))
    a = ap.parse_args(argv)                          # a usage error exits 2 (argparse)
    if "".join(os.environ.get(OFF_VAR, "").split()).lower() == "off":
        say("off (GATE_HOLD=off) — not held")
        return 0
    return {"wait": cmd_wait, "check": cmd_check}[a.verb](a)


if __name__ == "__main__":
    sys.exit(main())
