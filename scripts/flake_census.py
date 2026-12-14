#!/usr/bin/env python3
# filename: scripts/flake_census.py
"""[FLAKE-CENSUS-ARCHIVE-1] LESSONS L-819 / SESSION-BOOT rule #17 / D-S7CORE83-08: count a flaky test file from the
ARCHIVE, never from one night's logs.

Why: on 12-13/14 a lane read one night's route logs and called src/shell/__tests__/nav-overflow-1.test.tsx "single"
(laneA 23:0x, 03:43) while sit-archive/orchestrator-unit-log.json held 10 route sightings since 2026-11-11 and the
flake ledger, which keeps 14 days, held 3. Rule #17 ("the same flaky test seen twice → a bug row and a fix row now")
was being answered from the wrong record. This script is that census: read-only, every source the archive keeps.

  python3 scripts/flake_census.py [--repo R] [--file SUBSTR] [--since YYYY-MM-DD] [--twice] [--json]

Sources (each read-only; a missing one is said and skipped, an unreadable one is said and the counts are partial):
  routes     sit-archive/orchestrator-unit-log.json — every route unit gate, its `flaky_files` (route = branch.ref)
  ledger     sit-archive/flake-ledger.json — route sightings the gate noted (14-day window; read for the routes the
             unit log lost, e.g. an entry written before `flaky_files` existed)
  full gate  logs/<log_subdir>/full-gate-*.log — the nightly and on-demand full gates' `🛡 unit-confirm` lines
             (CLEAN "… (flaky): a, b" / by test "… (flaky): f > t; …" / FAIL "…; flaky: a, b"); a full gate never
             writes the unit log, so these are the only record of a nightly flake
A sighting is one run: a route counts once however often it was re-gated; a full gate counts once per start time
(its `-ondemand-` twin is the same run). TWICE-SEEN = two or more runs (FLAKE_REPEAT_AT, as the gate's ledger).
Exit: 0 the census printed (partial or not, said) · 1 no source readable · 2 usage.
"""
import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
FLAKE_REPEAT_AT = 2                              # == orchestrator.FLAKE_REPEAT_AT (asserted in the test)
UNIT_LOG = "orchestrator-unit-log.json"           # orchestrator.py: sit-archive/orchestrator-unit-log.json
LEDGER = "flake-ledger.json"                      # == orchestrator.FLAKE_LEDGER_FILE
FULL_GATE_GLOB = "full-gate-*.log"                # orchestrator.FULL_GATE_PREFIX + <ts>.log (and -ondemand-)
_FG_TS = re.compile(r"full-gate-(?:ondemand-)?(\d{8})-(\d{6})\.log$")
_CLEAN = re.compile(r"unit-confirm: CLEAN — every (newly-failing file|extra failing test) passed alone \(flaky\): (.+)$")
_FAIL = re.compile(r"unit-confirm: FAIL — .*?; flaky: (.+)$")
_ANSI = re.compile(r"\x1b\[[0-9;]*m")


def _file_of(item: str) -> str:
    """A flaky test id `file > describe > test` is counted on its file; a file is itself."""
    return item.split(" > ", 1)[0].strip()


def _split(blob: str, by_test: bool) -> list:
    blob = blob.strip()
    if not blob or blob == "(none)":
        return []
    parts = blob.split("; ") if by_test else blob.split(", ")
    return sorted({_file_of(p) for p in parts if p.strip()})


def log_subdirs(repos_yaml: Path) -> dict:
    """{repo name: log_subdir} from config/repos.yaml (log_subdir defaults to the name, as orchestrator.py reads it).
    Unreadable → {} (the full-gate source is then said to be skipped)."""
    try:
        import yaml
        data = yaml.safe_load(repos_yaml.read_text()) or {}
    except Exception:
        return {}
    repos = data.get("repos", data) if isinstance(data, dict) else {}
    return {n: ((r or {}).get("log_subdir") or n) for n, r in repos.items()} if isinstance(repos, dict) else {}


def read_unit_log(path: Path, notes: list) -> list:
    if not path.exists():
        notes.append(f"routes: {path} missing — not counted")
        return [], False
    try:
        entries = json.loads(path.read_text())
        if not isinstance(entries, list):
            raise ValueError("not a list")
    except Exception as e:
        notes.append(f"⚠ routes: {path} unreadable ({type(e).__name__}) — not counted; the census is PARTIAL")
        return [], False
    out = []
    for e in entries:
        if not isinstance(e, dict):
            continue
        files = e.get("flaky_files") or ()
        if not files:
            continue
        ref = (e.get("branch") or {}).get("ref") if isinstance(e.get("branch"), dict) else None
        at = str(e.get("timestamp") or "")
        run = f"route:{ref}" if ref else f"route:?@{at}"
        for f in files:
            out.append({"repo": e.get("repo_name") or "?", "file": f, "run": run, "at": at, "kind": "route"})
    notes.append(f"routes: {len(entries)} gate run(s) read from {path.name} (first {str(entries[0].get('timestamp', '?'))[:10] if entries and isinstance(entries[0], dict) else '?'})")
    return out, True


def read_ledger(path: Path, notes: list) -> list:
    if not path.exists():
        notes.append(f"ledger: {path} missing — not counted")
        return [], False
    try:
        data = json.loads(path.read_text())
        repos = data["repos"]
        if not isinstance(repos, dict):
            raise ValueError("no repos")
    except Exception as e:
        notes.append(f"⚠ ledger: {path} unreadable ({type(e).__name__}) — not counted; the census is PARTIAL")
        return [], False
    out = []
    for repo, files in repos.items():
        for f, seen in (files or {}).items():
            for s in seen or ():
                if isinstance(s, dict) and s.get("route"):
                    out.append({"repo": repo, "file": f, "run": f"route:{s['route']}", "at": str(s.get("at") or ""),
                                "kind": "route"})
    notes.append(f"ledger: {path.name} read (14-day window)")
    return out, True


def read_full_gates(logs_dir: Path, subdirs: dict, notes: list) -> list:
    if not subdirs:
        notes.append("⚠ full gate: config/repos.yaml unreadable — full-gate logs not counted; the census is PARTIAL")
        return [], False
    out, n_logs = [], 0
    for repo, sub in sorted(subdirs.items()):
        for log in sorted((logs_dir / sub).glob(FULL_GATE_GLOB)):
            m = _FG_TS.search(log.name)
            if not m:
                continue
            n_logs += 1
            at = datetime.strptime(m.group(1) + m.group(2), "%Y%m%d%H%M%S").isoformat()
            try:
                text = log.read_text(errors="replace")
            except Exception as e:
                notes.append(f"⚠ full gate: {log} unreadable ({type(e).__name__}) — not counted; PARTIAL")
                continue
            for line in text.splitlines():
                line = _ANSI.sub("", line)
                c, f = _CLEAN.search(line), _FAIL.search(line)
                files = (_split(c.group(2), c.group(1) == "extra failing test") if c
                         else _split(f.group(1), " > " in f.group(1)) if f else [])
                for x in files:
                    out.append({"repo": repo, "file": x, "run": f"full-gate:{m.group(1)}-{m.group(2)}", "at": at,
                                "kind": "full-gate"})
    notes.append(f"full gate: {n_logs} log(s) read under {logs_dir}")
    return out, n_logs > 0


def census(sightings: list, repo: str = "", file_sub: str = "", since: str = "") -> dict:
    """{repo: {file: {runs, routes, full_gates, first, last, twice}}} — one run counted once."""
    seen: dict = {}
    for s in sightings:
        if repo and s["repo"] != repo:
            continue
        if file_sub and file_sub not in s["file"]:
            continue
        if since and s["at"][:10] < since:
            continue
        runs = seen.setdefault(s["repo"], {}).setdefault(s["file"], {})
        prev = runs.get(s["run"])
        if prev is None or (s["at"] and (not prev["at"] or s["at"] < prev["at"])):
            runs[s["run"]] = s
    report: dict = {}
    for r, files in seen.items():
        for f, runs in files.items():
            ats = sorted(x["at"] for x in runs.values() if x["at"])
            report.setdefault(r, {})[f] = {
                "runs": len(runs),
                "routes": sum(1 for x in runs.values() if x["kind"] == "route"),
                "full_gates": sum(1 for x in runs.values() if x["kind"] == "full-gate"),
                "first": ats[0][:10] if ats else "?",
                "last": ats[-1][:10] if ats else "?",
                "twice": len(runs) >= FLAKE_REPEAT_AT,
            }
    return report


def collect(archive: Path, logs_dir: Path, repos_yaml: Path) -> tuple:
    notes: list = []
    u, u_ok = read_unit_log(archive / UNIT_LOG, notes)
    led, l_ok = read_ledger(archive / LEDGER, notes)
    fg, f_ok = read_full_gates(logs_dir, log_subdirs(repos_yaml), notes)
    return u + led + fg, notes, (u_ok or l_ok or f_ok)


def words(report: dict, notes: list, file_sub: str = "", twice_only: bool = False) -> list:
    lines = [f"FLAKE CENSUS — from the archive (rule #17: {FLAKE_REPEAT_AT}+ runs = TWICE-SEEN → bug row + fix row)"]
    lines += [f"  {n}" for n in notes]
    if file_sub and not any(report.values()):
        lines.append(f"  {file_sub}: seen 0 times in the archive")
        return lines
    for r in sorted(report):
        rows = sorted(report[r].items(), key=lambda kv: (-kv[1]["runs"], kv[0]))
        rows = [(f, s) for f, s in rows if s["twice"] or not twice_only]
        if not rows:
            continue
        lines.append(f"  {r}:")
        for f, s in rows:
            tag = "  TWICE-SEEN" if s["twice"] else ""
            lines.append(f"    {s['runs']:>3}  routes {s['routes']} · full gates {s['full_gates']} · first {s['first']} · "
                         f"last {s['last']}  {f}{tag}")
    n_twice = sum(1 for r in report.values() for s in r.values() if s["twice"])
    lines.append(f"  total: {sum(len(r) for r in report.values())} file(s), {n_twice} TWICE-SEEN")
    return lines


def main(argv=None, archive: Path = ROOT / "sit-archive", logs_dir: Path = ROOT / "logs",
         repos_yaml: Path = ROOT / "config" / "repos.yaml", out=sys.stdout) -> int:
    ap = argparse.ArgumentParser(prog="flake_census.py", description=__doc__.splitlines()[0])
    ap.add_argument("--repo", default="")
    ap.add_argument("--file", default="", help="substring of a test file path; 0 sightings is said")
    ap.add_argument("--since", default="", help="YYYY-MM-DD; default: the whole archive")
    ap.add_argument("--twice", action="store_true", help="only TWICE-SEEN files")
    ap.add_argument("--json", action="store_true")
    try:
        a = ap.parse_args(argv)
    except SystemExit as e:
        return 2 if e.code else 0
    if a.since and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", a.since):
        print(f"--since {a.since!r}: want YYYY-MM-DD", file=out)
        return 2
    sightings, notes, readable = collect(archive, logs_dir, repos_yaml)
    report = census(sightings, a.repo, a.file, a.since)
    if a.json:
        print(json.dumps({"notes": notes, "repeat_at": FLAKE_REPEAT_AT, "report": report}, indent=1, sort_keys=True),
              file=out)
    else:
        print("\n".join(words(report, notes, a.file, a.twice)), file=out)
    return 0 if readable else 1


if __name__ == "__main__":
    sys.exit(main())
