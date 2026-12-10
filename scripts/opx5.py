#!/usr/bin/env python3
"""ORCH-OPX-DENIALS-1 (Kanban 760; 622 slice 2 of 2; RM-OPS-04-F-01; C-OPX04) — the EOS §9 OPX-5 row from logs.

    python3 scripts/opx5.py --session <S7-CORE-N> --since <ISO time> [--until <ISO time>] [--orch-dir <dir>]

Prints one EOS_Protocol §9 row, every cell with its source:
    | OPX-5 | <session> | CFR … | escaped … | FAIL→merge … | policy violations … | sandbox/hook denials … |
A number this script cannot produce from a log is written `not measured — <reason>`, never 0 (EOS §9). This slice
measures cell 5 (denials) from logs/opx/denials.ndjson, which executor/hooks/kill_switch.sh and
executor/hooks/denial_log.py write; cells 1–4 say what they wait for. The Bash sandbox is not running (Kanban 392),
so cell 5 always says so. Times are UTC; `--since` / `--until` take ISO 8601 (a time without a zone is UTC).

[OPX5-CELLS-1-3] (Kanban 1379; retro S7-CORE-77 P6) Cells 1 and 3 are measured from the route logs, seeded from
~/_eos/s7core77/laneEOSC/fires.py: every logs/<repo>/orch-*.log whose `Started:` falls in the window is one fire —
its last `FINAL STATUS:` word (passed / failed / blocked / …), `Started:` and `Finished:`. A fire counts as merged
when it passed and a `git log --first-parent <merge_target>` commit of its repo (config/repos.yaml project_dir and
merge_target), committed at or after its start and by --until, names it: `fix: <stem> `, the stem, its upper-case
name (ORCH-GLUE-BUNDLE-1) or its row token as `(<token>,` / `(<token>;` / `(<token> ` / `(<token>)`.
  · Cell 1 CFR <n>/<m>: m merged routes; n of them reverted by a later first-parent commit (a `Revert` subject whose
    subject or body names the stem or the merge commit). Fix routes and nightly full-gate failures are not
    attributed — the cell says `not measured —` for them, never 0.
  · Cell 3 FAIL→merge median / max: a route key is its stem with the row token's leading zeros and trailing `r`
    re-fire marks dropped (00001298r-x-1 ≡ 1298-x-1). For each key with a `failed` fire in the window: first FAIL =
    the earliest such fire's `Finished:`; repaired = the key's first merge at or after it, up to --until (merged at
    = the merging fire's `Finished:`, the daemon merges and then finishes; the commit's time when it has none); else
    open (listed). `blocked` (environment) is not a FAIL (EOS §9 cell 3: the route's gate returned FAIL).
The `Started:` / `Finished:` lines carry no zone: they are the box's local time (the daemon's datetime.now()).
Cell 2 (escaped defects) stays `not measured` — the Bug Registry is canon, outside these logs.
"""

import argparse
import json
import re
import statistics
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOG_REL = Path("logs") / "opx" / "denials.ndjson"
REPOS_REL = Path("config") / "repos.yaml"
SANDBOX = "sandbox: not running (392)"
NOT_MEASURED = {
    "escaped": "not measured — the Bug Registry is canon, outside the orchestrator's logs",
    "policy": "not measured — prefire A12–A14 refusals are not logged to a file this script reads",
}
CFR_UNATTRIBUTED = ("fix routes and nightly full-gate failures not measured — no log this script reads ties them to "
                    "a merged route")
LOG_NAME = re.compile(r"^orch-(?P<stem>.+)-(?P<at>\d{8}-\d{6})\.log$")
GIT_TIMEOUT_S = 60
_SEP = "\x1f"
_REC = "\x1e"


def utc(text: str) -> datetime:
    t = datetime.fromisoformat(text.replace("Z", "+00:00"))
    return t.replace(tzinfo=timezone.utc) if t.tzinfo is None else t.astimezone(timezone.utc)


def denial_cell(orch_dir: Path, since: datetime, until: datetime) -> str:
    log = orch_dir / LOG_REL
    if not log.exists():
        return f"{SANDBOX} + hook denials not measured — {LOG_REL} absent (the denial logger has not run)"
    counts, bad = {"kill-hook": 0, "permissions.deny": 0}, 0
    for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            entry = json.loads(line)
            at = utc(entry["at"])
        except (ValueError, KeyError, TypeError):
            bad += 1
            continue
        if since <= at <= until and entry.get("source") in counts:
            counts[entry["source"]] += 1
    total = sum(counts.values())
    note = f"; {bad} unreadable line(s) skipped" if bad else ""
    return (f"{SANDBOX} + hook denials {total} (kill-hook {counts['kill-hook']}, permissions.deny "
            f"{counts['permissions.deny']}; {LOG_REL}{note})")


def policy_cell(orch_dir: Path, since: datetime, until: datetime) -> str:
    """[LANE-GREP-HOOK-1] (1380) Cell 4: the executor hook's rule -19 wide-grep denials (source wide-grep in the
    denial log) are counted; prefire A12–A14 refusals are still not logged — said, never 0."""
    log = orch_dir / LOG_REL
    if not log.exists():
        return f"policy violations {NOT_MEASURED['policy']}"
    n = 0
    for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            entry = json.loads(line)
            if entry.get("source") == "wide-grep" and since <= utc(entry["at"]) <= until:
                n += 1
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
    return (f"policy violations wide-grep denials {n} (rule -19; {LOG_REL} source wide-grep) + prefire A12–A14 "
            f"refusals not measured — not logged to a file this script reads")


# ── [OPX5-CELLS-1-3] (1379) route logs + git log --first-parent ──────────────────────────────────────────────────────
def _local(text: str, log_tz=None) -> datetime:
    """A log's zone-less time as UTC: LOG_TZ when given (tests), else the box's local zone."""
    t = datetime.fromisoformat(text)
    if t.tzinfo is None:
        t = t.replace(tzinfo=log_tz) if log_tz is not None else t.astimezone()
    return t.astimezone(timezone.utc)


def _token(stem: str) -> str:
    return stem.partition("-")[0]


def route_key(stem: str) -> str:
    """The route a fire belongs to: its row token without leading zeros or trailing `r` re-fire marks."""
    tok, _, rest = stem.partition("-")
    core = tok.rstrip("r").lstrip("0") or tok
    return f"{core}-{rest}" if rest else core


def names_route(subject: str, stem: str) -> bool:
    """A first-parent commit subject names the fire STEM: `fix: <stem> `, the stem, its upper-case name or its row
    token (leading zeros dropped) opening a parenthesis."""
    if f"fix: {stem} " in subject + " " or re.search(r"(?<![\w-])%s(?!\w)" % re.escape(stem), subject):
        return True
    rest = stem.partition("-")[2]
    if rest and re.search(r"(?<![\w-])%s(?![\w-])" % re.escape(rest.upper()), subject):
        return True
    tok = _token(stem).lstrip("0")
    return bool(tok) and re.search(r"\(%s[,; )+]" % re.escape(tok), subject) is not None


def read_fires(orch_dir: Path, repo: str, since: datetime, until: datetime, log_tz=None) -> list:
    """Every fire of REPO whose Started is in [since, until]: dicts repo, stem, key, status, started, finished, log."""
    out = []
    base = orch_dir / "logs" / repo
    if not base.is_dir():
        return out
    for p in sorted(base.glob("orch-*.log")):
        m = LOG_NAME.match(p.name)
        if not m:
            continue
        try:
            txt = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        st = re.search(r"^Started: (\S+)", txt, re.M)
        try:
            started = _local(st.group(1), log_tz) if st else None
        except ValueError:
            started = None
        if started is None or not since <= started <= until:
            continue
        fi = re.search(r"^Finished: (\S+)", txt, re.M)
        try:
            finished = _local(fi.group(1), log_tz) if fi else None
        except ValueError:
            finished = None
        fs = re.findall(r"FINAL STATUS: ([A-Za-z_-]+)", txt)
        stem = m.group("stem")
        out.append({"repo": repo, "stem": stem, "key": route_key(stem), "status": fs[-1].lower() if fs else "",
                    "started": started, "finished": finished, "log": p.name})
    return out


def first_parent(project_dir: str, target: str, since: datetime):
    """[(sha, committed UTC, subject, body)] oldest first on TARGET's first-parent line from SINCE, or None when git
    cannot say."""
    try:
        r = subprocess.run(["git", "-C", str(project_dir), "log", "--first-parent", "--reverse",
                            f"--since={since.isoformat()}", f"--format=%H{_SEP}%cI{_SEP}%s{_SEP}%b{_REC}", target],
                           capture_output=True, text=True, timeout=GIT_TIMEOUT_S)
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode != 0:
        return None
    out = []
    for rec in r.stdout.split(_REC):
        parts = rec.strip("\n").split(_SEP)
        if len(parts) < 4:
            continue
        try:
            out.append((parts[0], utc(parts[1]), parts[2], parts[3]))
        except ValueError:
            continue
    return out


def load_repos(orch_dir: Path):
    """{log dir name: (project_dir, merge_target)} from config/repos.yaml, or the reason it cannot be read."""
    try:
        import yaml
        data = yaml.safe_load((orch_dir / REPOS_REL).read_text(encoding="utf-8")) or {}
    except ImportError:
        return "PyYAML is not importable"
    except Exception as e:  # unreadable or not YAML: the cells say why
        return f"{REPOS_REL} unreadable ({type(e).__name__})"
    repos = {}
    for name, r in ((data.get("repos") or {}) if isinstance(data, dict) else {}).items():
        if isinstance(r, dict) and r.get("project_dir"):
            repos[str(name)] = (str(r["project_dir"]), str(r.get("merge_target") or "main"))
    return repos


def measure(orch_dir: Path, since: datetime, until: datetime, log_tz=None) -> dict:
    """The window's fires, merges {(repo, stem): {fire, sha, at}} and reverts; `reason` when nothing is measurable."""
    repos = load_repos(orch_dir)
    if isinstance(repos, str):
        return {"reason": repos}
    fires, merges, reverts, unread, targets = [], {}, set(), [], []
    for repo, (pdir, target) in sorted(repos.items()):
        rf = read_fires(orch_dir, repo, since, until, log_tz)
        if not rf:
            continue
        fires += rf
        log = first_parent(pdir, target, min(f["started"] for f in rf))
        if log is None:
            unread.append(repo)
            continue
        targets.append(f"{repo} {target}")
        log = [c for c in log if c[1] <= until]
        mine = {}
        for f in sorted(rf, key=lambda f: f["started"]):
            if f["status"] != "passed" or f["stem"] in mine:
                continue
            hit = next((c for c in log if c[1] >= f["started"] and names_route(c[2], f["stem"])), None)
            if hit:   # merged at: the fire's Finished (the daemon merges, then finishes); else the commit's time
                mine[f["stem"]] = {"fire": f, "sha": hit[0], "at": f["finished"] or hit[1]}
        for stem, mg in mine.items():
            merges[(repo, stem)] = mg
            for _, at, subj, body in log:
                if at > mg["at"] and subj.startswith("Revert") and (
                        stem in subj + body or mg["sha"][:7] in body or names_route(subj, stem)):
                    reverts.add((repo, stem))
    if not fires:
        return {"reason": "no route log (logs/<repo>/orch-*.log) started in the window"}
    return {"fires": fires, "merges": merges, "reverts": reverts, "unread": unread, "targets": targets}


def _src(m: dict) -> str:
    unread = f"; git unreadable for {', '.join(m['unread'])}" if m["unread"] else ""
    return (f"logs/<repo>/orch-*.log FINAL STATUS + git log --first-parent ({'; '.join(m['targets']) or 'none'})"
            f"{unread}")


def cfr_cell(m: dict) -> str:
    if "reason" in m:
        return f"CFR not measured — {m['reason']}"
    if not m["merges"]:
        return f"CFR not measured — no merged route in the window ({len(m['fires'])} fire(s); {_src(m)})"
    return f"CFR {len(m['reverts'])}/{len(m['merges'])} (reverted of merged; {CFR_UNATTRIBUTED}; {_src(m)})"


def _dur(seconds: float) -> str:
    mins = int(round(seconds / 60))
    return f"{mins // 60}h{mins % 60:02d}m"


def repair(m: dict, until: datetime) -> tuple:
    """([repair seconds], [open keys]) over the window's FAIL route keys."""
    first_fail = {}
    for f in m["fires"]:
        if f["status"] == "failed" and f["finished"] is not None:
            k = (f["repo"], f["key"])
            first_fail[k] = min(first_fail.get(k, f["finished"]), f["finished"])
    times, open_keys = [], []
    for (repo, key), at in sorted(first_fail.items()):
        fixes = sorted(x["at"] for (r, _), x in m["merges"].items()
                       if r == repo and x["fire"]["key"] == key and at <= x["at"] <= until)
        if fixes:
            times.append((fixes[0] - at).total_seconds())
        else:
            open_keys.append(key)
    return times, open_keys


def repair_cell(m: dict, until: datetime) -> str:
    if "reason" in m:
        return f"FAIL→merge not measured — {m['reason']}"
    times, open_keys = repair(m, until)
    if not times and not open_keys:
        return f"FAIL→merge none — no FAIL route among {len(m['fires'])} fire(s) ({_src(m)})"
    opened = f"{len(open_keys)} open: {', '.join(open_keys)}" if open_keys else "none open"
    if not times:
        return f"FAIL→merge not measured — no FAIL route merged yet ({opened}; {_src(m)})"
    return (f"FAIL→merge median {_dur(statistics.median(times))} / max {_dur(max(times))} ({len(times)} repaired, "
            f"{opened}; first FAIL Finished → merging fire Finished; {_src(m)})")


def row(session: str, orch_dir: Path, since: datetime, until: datetime, log_tz=None) -> str:
    m = measure(orch_dir, since, until, log_tz)
    cells = [
        "OPX-5",
        session,
        cfr_cell(m),
        f"escaped {NOT_MEASURED['escaped']}",
        repair_cell(m, until),
        policy_cell(orch_dir, since, until),
        f"sandbox/hook denials: {denial_cell(orch_dir, since, until)}",
    ]
    return "| " + " | ".join(c.replace("|", "/") for c in cells) + " |"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--session", required=True)
    ap.add_argument("--since", required=True)
    ap.add_argument("--until")
    ap.add_argument("--orch-dir", default=str(Path.home() / "spectricom-orchestrator"))
    a = ap.parse_args(argv)
    since = utc(a.since)
    until = utc(a.until) if a.until else datetime.now(timezone.utc)
    if until < since:
        print("opx5: --until is before --since", file=sys.stderr)
        return 2
    print(row(a.session, Path(a.orch_dir), since, until))
    return 0


if __name__ == "__main__":
    sys.exit(main())
