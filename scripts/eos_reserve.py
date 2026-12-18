#!/usr/bin/env python3
# filename: scripts/eos_reserve.py
"""[EOS-RESERVE-1] An EOS does not end with the queue short while the Kanban holds authorable work — read-only.

Why (S7-CORE-88 Lane OR2; weekly retro 12-11 → 12-18 fix 1, 24.0 idle h): the S7-CORE-84 EOS (12-14 20:10) and the
S7-CORE-86 EOS (12-16 21:38) ended with the queue drained or draining; it ran dry 21:42 → 10:15 and 22:15 → 09:39 with
no session. The card says keep >= 5 READY bundles (§3 Queue feed) and that an EOS runs with the queue running
(D-S7CORE79-02); both were text. This is the check the EOS runs before it says done.

  python3 scripts/eos_reserve.py [--min-ready 5] [--json] [--orch DIR] [--census-timeout 180]

Reads the live queue (queue/*.md — the brief firing now stays there until it ends, so it counts) and the Kanban census
(scripts/kanban_census.py --json --cache: rows of class `enqueue` — READY, brief not in the queue — and `author`).
  ok       N queued >= --min-ready, or no row is authorable or enqueueable      exit 0
  REFUSED  N queued < --min-ready while K rows are                              exit 1 — names them, enqueue rows
           first, then by tier (SAFETY > L > ORCH > PP > S > O) and row; at most SHOW_MAX
  census   unreadable / not run / timed out — never a pass                       exit 2
EOS_RESERVE=off: says so, exit 0. Nothing is written (the census's own --cache file aside).
"""
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Callable, Optional

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
RULE = "EOS-RESERVE-1 (§3 Queue feed >= 5 READY; D-S7CORE79-02; rule #11)"
OFF_VAR = "EOS_RESERVE"
MIN_READY = 5
SHOW_MAX = 8
CENSUS_TIMEOUT_S = 180
TIERS = ("SAFETY", "L", "ORCH", "PP", "S", "O")              # == kanban_census.TIERS (test-asserted)
AUTHORABLE = ("enqueue", "author")
EXIT_OK, EXIT_REFUSED, EXIT_UNREADABLE = 0, 1, 2


def off(env=None) -> bool:
    return "".join(str((os.environ if env is None else env).get(OFF_VAR, "")).split()).lower() == "off"


def queued(orch: Path) -> list:
    """The live queue's brief names, sorted (queue/*.md only — not held/, done/ or failed/)."""
    q = Path(orch) / "queue"
    return sorted(p.name for p in q.glob("*.md") if p.is_file()) if q.is_dir() else []


def run_census(orch: Path, timeout_s: float = CENSUS_TIMEOUT_S, runner: Optional[Callable] = None) -> dict:
    """{"rows": [...]} from kanban_census --json --cache, or {"why": <reason>} — never raises."""
    cmd = [sys.executable, str(Path(orch) / "scripts" / "kanban_census.py"), "--json", "--cache"]
    try:
        p = (runner or subprocess.run)(cmd, cwd=str(orch), capture_output=True, text=True, timeout=timeout_s)
    except (OSError, subprocess.SubprocessError) as e:
        return {"why": "census not run (%s)" % type(e).__name__}
    if p.returncode != 0:
        tail = " ".join(((p.stderr or "") + " " + (p.stdout or "")).split())[-160:]
        return {"why": "census exit %s: %s" % (p.returncode, tail)}
    try:
        got = json.loads(p.stdout or "")
        rows = got["rows"]
        if not isinstance(rows, list):
            raise TypeError("rows")
    except (ValueError, KeyError, TypeError) as e:
        return {"why": "census output unreadable (%s)" % type(e).__name__}
    return {"rows": rows, "board": got.get("board")}


def _rank(tier) -> int:
    return TIERS.index(tier) if tier in TIERS else len(TIERS)


def authorable(rows: list) -> list:
    """The enqueue and author rows: enqueue first, then by tier and row."""
    got = [r for r in rows if isinstance(r, dict) and r.get("cls") in AUTHORABLE]
    return sorted(got, key=lambda r: (AUTHORABLE.index(r["cls"]), _rank(r.get("tier")), int(r.get("row") or 0)))


def judge(n_queued: int, census: dict, min_ready: int = MIN_READY) -> tuple:
    """(exit code, last line, the authorable rows) — pure."""
    if "rows" not in census:
        return EXIT_UNREADABLE, ("EOS reserve: NOT MEASURED — %s; an EOS is not done on an unread census (%s)"
                                 % (census.get("why") or "no census", RULE)), []
    rows = authorable(census["rows"])
    if n_queued >= min_ready:
        return EXIT_OK, "EOS reserve: ok — %d brief(s) in the queue (>= %d); %d authorable on the Kanban" % (
            n_queued, min_ready, len(rows)), rows
    if not rows:
        return EXIT_OK, ("EOS reserve: ok — %d brief(s) in the queue (< %d) and 0 authorable or enqueueable on the "
                         "Kanban (check the Roadmap before saying nothing is left)" % (n_queued, min_ready)), rows
    named = "; ".join("%s row %s `%s` (%s tier)" % (r["cls"], r.get("row"), r.get("id"), r.get("tier") or "no")
                      for r in rows[:SHOW_MAX])
    more = " (+%d more: `python3 scripts/kanban_census.py`)" % (len(rows) - SHOW_MAX) if len(rows) > SHOW_MAX else ""
    return EXIT_REFUSED, ("EOS reserve: REFUSED — %d brief(s) in the queue (< %d) while %d row(s) are authorable or "
                          "enqueueable: %s%s — author and enqueue them before the EOS is done (%s; EOS_RESERVE=off "
                          "skips it)" % (n_queued, min_ready, len(rows), named, more, RULE)), rows


def main(argv: Optional[list] = None, runner: Optional[Callable] = None) -> int:
    ap = argparse.ArgumentParser(prog="eos_reserve.py", description="EOS-RESERVE-1: the queue reserve an EOS leaves")
    ap.add_argument("--min-ready", type=int, default=MIN_READY)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--orch", default=str(ROOT))
    ap.add_argument("--census-timeout", type=float, default=CENSUS_TIMEOUT_S)
    try:
        a = ap.parse_args(argv)
    except SystemExit:
        return EXIT_UNREADABLE
    if a.min_ready < 1 or a.census_timeout <= 0:
        print("eos_reserve: --min-ready must be >= 1 and --census-timeout > 0")
        return EXIT_UNREADABLE
    if off():
        print("EOS reserve off (%s=off) — not judged" % OFF_VAR)
        return EXIT_OK
    orch = Path(a.orch)
    q = queued(orch)
    census = run_census(orch, a.census_timeout, runner)
    code, line, rows = judge(len(q), census, a.min_ready)
    if a.json:
        print(json.dumps({"exit": code, "queued": q, "min_ready": a.min_ready,
                          "authorable": [{k: r.get(k) for k in ("row", "id", "tier", "repo", "cls")} for r in rows],
                          "why": census.get("why"), "line": line}, indent=1, ensure_ascii=False))
    else:
        print(line)
    return code


if __name__ == "__main__":
    sys.exit(main())
