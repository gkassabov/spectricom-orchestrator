#!/usr/bin/env python3
"""ORCH-OPX-DENIALS-1 (Kanban 760; 622 slice 2 of 2; RM-OPS-04-F-01; C-OPX04) — the EOS §9 OPX-5 row from logs.

    python3 scripts/opx5.py --session <S7-CORE-N> --since <ISO time> [--until <ISO time>] [--orch-dir <dir>]

Prints one EOS_Protocol §9 row, every cell with its source:
    | OPX-5 | <session> | CFR … | escaped … | FAIL→merge … | policy violations … | sandbox/hook denials … |
A number this script cannot produce from a log is written `not measured — <reason>`, never 0 (EOS §9). This slice
measures cell 5 (denials) from logs/opx/denials.ndjson, which executor/hooks/kill_switch.sh and
executor/hooks/denial_log.py write; cells 1–4 say what they wait for. The Bash sandbox is not running (Kanban 392),
so cell 5 always says so. Times are UTC; `--since` / `--until` take ISO 8601 (a time without a zone is UTC).

[OPX5-CELLS-1-3] (Kanban 1379; retro S7-CORE-77 P6; reproduces the S7-CORE-77 hand count, Retrospective §OPX-5
footnote) Cells 1 and 3 from the route logs and git, seeded from ~/_eos/s7core77/laneEOSC/fires.py.
  · A fire = one logs/<repo>/orch-*.log whose `Started:` is in the window: its last `FINAL STATUS:` word and that
    line's time (the verdict), `Finished:`. It is merged when it passed and `git log --first-parent <merge_target>`
    (config/repos.yaml project_dir / merge_target) holds commits between its start and its finish (+ slack) that
    name it: `fix: <stem> `, the stem, its upper-case name (ORCH-GLUE-BUNDLE-1) or its row token opening a
    parenthesis. Merged at = the fire's `Finished:` (the daemon merges, then finishes).
  · Red episodes — what made main red:
      red on main: a fire's FINAL STATUS says `merge-base <sha> run of … — red there too: <files>`; the culprit is the
        merged route one of whose commits is <sha>; first seen = the earliest such verdict.
      nightly: a logs/<repo>/full-gate-*.log line `🌙 full-gate <repo> @ <sha> (main): NEW FAILURES … confirmed
        failing alone: <files>`; the culprits are the merged routes its fix's commit messages name.
    The fix of an episode = the first merged route of that repo finishing after it whose diff touches a red file.
  · Cell 1 CFR <n>/<m>: m merged routes; n of them a culprit of a red episode or reverted by a later first-parent
    `Revert` commit naming them. Split by repo.
  · Cell 3 FAIL→merge median / max (H:MM:SS): one case per route key (stem without the row token's leading zeros
    or trailing `r` re-fire marks) with a `failed` or `blocked` verdict in the window — first such verdict → the
    key's first merge; and one per red episode — first seen → its fix. No merge by --until = open (listed).
The `Started:` / `Finished:` / log-line clocks carry no zone: they are the box's local time (datetime.now()).
Cell 2 (escaped defects) stays `not measured` — the Bug Registry is canon, outside these logs.
"""

import argparse
import json
import re
import statistics
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOG_REL = Path("logs") / "opx" / "denials.ndjson"
REPOS_REL = Path("config") / "repos.yaml"
SANDBOX = "sandbox: not running (392)"
NOT_MEASURED = {
    "escaped": "not measured — the Bug Registry is canon, outside the orchestrator's logs",
    "policy": "not measured — prefire A12–A14 refusals are not logged to a file this script reads",
}
LOG_NAME = re.compile(r"^orch-(?P<stem>.+)-(?P<at>\d{8}-\d{6})\.log$")
FINAL = re.compile(r"^(?:(\d\d:\d\d:\d\d) )?.*?FINAL STATUS: ([A-Za-z_-]+)(.*)$", re.M)
RED_THERE = re.compile(r"merge-base ([0-9a-f]{7,40}) run of \d+ file\(s\)[^—]*— red there too: (.*?); green there")
NIGHTLY = re.compile(r"^(\d\d:\d\d:\d\d) .*?🌙 full-gate \S+ @ ([0-9a-f]{7,40}) \(\S+\): NEW FAILURES(.*)$", re.M)
ALONE = re.compile(r"confirmed failing alone: ([^)|;]+)")
NOT_PASSED = ("failed", "blocked")
MERGE_SLACK = timedelta(minutes=2)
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


DRY_SPELLS_REL = Path("state") / "queue-dry-spells.json"   # == queue_daemon QUEUE_DRY_SPELLS_NAME (test-asserted)
DRY_SLIP_MIN = 30


def dry_part(orch_dir: Path, since: datetime, until: datetime, log_tz=None) -> str:
    """[QUEUE-DRY-LINE-1] S7-CORE-85 Lane ORCH4 (dream DR-2026-12-15-3): queue-dry spells of more than DRY_SLIP_MIN
    minutes that ended in the window while the census found authorable work — each a Gemma slip (rule #11). A spell
    with no census answer is counted apart as not measured; no record file ⇒ '' (the policy cell as before, never 0)."""
    f = orch_dir / DRY_SPELLS_REL
    try:
        spells = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""                                   # no record yet: the cell is as before (said by its absence)
    slips, unmeasured, total = 0, 0, 0.0
    for s in spells if isinstance(spells, list) else []:
        try:
            end, mins = _local(str(s["end"]), log_tz), float(s["min"])
        except (KeyError, TypeError, ValueError):
            continue
        if not (since <= end <= until) or mins <= DRY_SLIP_MIN:
            continue
        if s.get("authorable") is None:
            unmeasured += 1
        elif s["authorable"] > 0:
            slips, total = slips + 1, total + mins
    return (f"queue dry > {DRY_SLIP_MIN} min with authorable work {slips} ({int(total)} min)"
            + (f" + {unmeasured} not measured (no census)" if unmeasured else "") + f" ({DRY_SPELLS_REL})")


def policy_cell(orch_dir: Path, since: datetime, until: datetime, log_tz=None) -> str:
    """[LANE-GREP-HOOK-1] (1380) Cell 4: the executor hook's rule -19 wide-grep denials (source wide-grep in the
    denial log) are counted; prefire A12–A14 refusals are still not logged — said, never 0."""
    log = orch_dir / LOG_REL
    dry = dry_part(orch_dir, since, until, log_tz)             # [QUEUE-DRY-LINE-1] the Gemma slip it counts
    dry = "; " + dry if dry else ""
    if not log.exists():
        return f"policy violations {NOT_MEASURED['policy']}" + dry
    n = 0
    for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            entry = json.loads(line)
            if entry.get("source") == "wide-grep" and since <= utc(entry["at"]) <= until:
                n += 1
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
    return (f"policy violations wide-grep denials {n} (rule -19; {LOG_REL} source wide-grep) + prefire A12–A14 "
            f"refusals not measured — not logged to a file this script reads" + dry)


# ── [OPX5-CELLS-1-3] (1379) route logs + git log --first-parent ──────────────────────────────────────────────────────
def _local(text: str, log_tz=None) -> datetime:
    """A log's zone-less time as UTC: LOG_TZ when given (tests), else the box's local zone."""
    t = datetime.fromisoformat(text)
    if t.tzinfo is None:
        t = t.replace(tzinfo=log_tz) if log_tz is not None else t.astimezone()
    return t.astimezone(timezone.utc)


def _clock(hms: str, near: datetime, log_tz=None):
    """A log line's HH:MM:SS as UTC: the latest such local time at or before NEAR's local time + 1 s (a log line is
    written before the log's `Finished:`)."""
    if not hms or near is None:
        return None
    tz = log_tz if log_tz is not None else near.astimezone().tzinfo
    loc = near.astimezone(tz)
    h, m, s = (int(x) for x in hms.split(":"))
    t = loc.replace(hour=h, minute=m, second=s, microsecond=0)
    if t > loc + timedelta(seconds=1):
        t -= timedelta(days=1)
    return t.astimezone(timezone.utc)


def _clock_after(hms: str, start: datetime, log_tz=None):
    """A log line's HH:MM:SS as UTC: the first such local time at or after START's local time − 1 s (a line is
    written after the log's `Started:`)."""
    if not hms or start is None:
        return None
    tz = log_tz if log_tz is not None else start.astimezone().tzinfo
    loc = start.astimezone(tz)
    h, m, s = (int(x) for x in hms.split(":"))
    t = loc.replace(hour=h, minute=m, second=s, microsecond=0)
    if t < loc - timedelta(seconds=1):
        t += timedelta(days=1)
    return t.astimezone(timezone.utc)


def _token(stem: str) -> str:
    return stem.partition("-")[0]


def route_key(stem: str) -> str:
    """The route a fire belongs to: its row token without leading zeros or trailing `r` re-fire marks."""
    tok, _, rest = stem.partition("-")
    core = tok.rstrip("r").lstrip("0") or tok
    return f"{core}-{rest}" if rest else core


def names_route(subject: str, stem: str) -> bool:
    """A commit message (subject, or subject + body) names the fire STEM: `fix: <stem> `, the stem, its upper-case
    name or its row token (leading zeros dropped) opening a parenthesis."""
    if f"fix: {stem} " in subject + " " or re.search(r"(?<![\w-])%s(?!\w)" % re.escape(stem), subject):
        return True
    rest = stem.partition("-")[2]
    if rest and re.search(r"(?<![\w-])%s(?![\w-])" % re.escape(rest.upper()), subject):
        return True
    tok = _token(stem).lstrip("0")
    return bool(tok) and re.search(r"\(%s[,; )+]" % re.escape(tok), subject) is not None


def read_fires(orch_dir: Path, repo: str, since: datetime, until: datetime, log_tz=None) -> list:
    """Every fire of REPO whose Started is in [since, until]: dicts repo, stem, key, status, verdict_at, final,
    started, finished, log."""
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
        fs = FINAL.findall(txt)
        hms, status, rest = fs[-1] if fs else ("", "", "")
        stem = m.group("stem")
        verdict_at = _clock(hms, finished, log_tz) or finished
        out.append({"repo": repo, "stem": stem, "key": route_key(stem), "status": status.lower(), "final": rest,
                    "verdict_at": verdict_at, "started": started, "finished": finished, "log": p.name})
    return out


def read_nightlies(orch_dir: Path, repo: str, since: datetime, until: datetime, log_tz=None) -> list:
    """[(sha, at UTC, [failing files])] for every NEW FAILURES full gate of REPO in the window."""
    out = []
    base = orch_dir / "logs" / repo
    if not base.is_dir():
        return out
    for p in sorted(base.glob("full-gate-*.log")):
        try:
            txt = p.read_text(encoding="utf-8", errors="replace")
            st = re.search(r"^Started: (\S+)", txt, re.M)
            start = _local(st.group(1), log_tz) if st else None
        except (OSError, ValueError):
            continue
        for hms, sha, rest in NIGHTLY.findall(txt):
            at = _clock_after(hms, start, log_tz)
            alone = ALONE.search(rest)
            files = [f.strip() for f in alone.group(1).split(",") if f.strip()] if alone else []
            if at is not None and since <= at <= until and files:
                out.append((sha, at, files))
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


def changed_paths(project_dir: str, shas: list) -> set:
    """The paths the commits SHAS change (each against its first parent); empty when git cannot say."""
    out = set()
    for sha in shas:
        try:
            r = subprocess.run(["git", "-C", str(project_dir), "diff", "--name-only", "--no-renames", f"{sha}^1", sha],
                               capture_output=True, text=True, timeout=GIT_TIMEOUT_S)
        except (OSError, subprocess.SubprocessError):
            continue
        if r.returncode == 0:
            out |= {l.strip() for l in r.stdout.splitlines() if l.strip()}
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


def _fix_for(merges: dict, repo: str, pdir: str, after: datetime, files: list, paths: dict):
    """The first merged route of REPO finishing after AFTER whose commits change one of FILES, or None."""
    for (r, stem), mg in sorted(merges.items(), key=lambda kv: kv[1]["at"]):
        if r != repo or mg["at"] <= after:
            continue
        if (r, stem) not in paths:
            paths[(r, stem)] = changed_paths(pdir, mg["shas"])
        if paths[(r, stem)] & set(files):
            return stem, mg
    return None


def measure(orch_dir: Path, since: datetime, until: datetime, log_tz=None) -> dict:
    """The window's fires, merges {(repo, stem): {fire, sha, shas, msgs, at}}, change failures {(repo, stem): why},
    red episodes and the unreadable repos; `reason` when nothing is measurable."""
    repos = load_repos(orch_dir)
    if isinstance(repos, str):
        return {"reason": repos}
    fires, merges, failures, episodes, unread, targets = [], {}, {}, [], [], []
    for repo, (pdir, target) in sorted(repos.items()):
        rf = read_fires(orch_dir, repo, since, until, log_tz)
        if not rf:
            continue
        fires += rf
        log = first_parent(pdir, target, min(f["started"] for f in rf) - timedelta(hours=1))
        if log is None:
            unread.append(repo)
            continue
        targets.append(f"{repo} {target}")
        log = [c for c in log if c[1] <= until]
        mine = {}
        for f in sorted(rf, key=lambda f: f["started"]):
            if f["status"] != "passed" or f["stem"] in mine:
                continue
            end = (f["finished"] or until) + MERGE_SLACK
            hits = [c for c in log if f["started"] <= c[1] <= end and names_route(c[2], f["stem"])]
            if hits:   # merged at: the fire's Finished (the daemon merges, then finishes); else the last commit's time
                mine[f["stem"]] = {"fire": f, "sha": hits[0][0], "shas": [c[0] for c in hits],
                                   "msgs": [c[2] + "\n" + c[3] for c in hits], "at": f["finished"] or hits[-1][1]}
        for stem, mg in mine.items():
            merges[(repo, stem)] = mg
            for _, at, subj, body in log:
                if at > mg["at"] and subj.startswith("Revert") and (
                        stem in subj + body or mg["sha"][:7] in body or names_route(subj, stem)):
                    failures.setdefault((repo, stem), "reverted")
        paths = {}
        reds = {}
        for f in rf:
            for base, files in RED_THERE.findall(f["final"]):
                fl = [x.strip() for x in files.split(",") if x.strip() and x.strip() != "none"]
                if fl and f["verdict_at"] is not None:
                    seen, old = reds.get(base, (f["verdict_at"], set()))
                    reds[base] = (min(seen, f["verdict_at"]), old | set(fl))
        for base, (seen, files) in sorted(reds.items(), key=lambda kv: kv[1][0]):
            culprit = next((s for s, mg in mine.items()
                            if any(x.startswith(base) or base.startswith(x[:len(base)]) for x in mg["shas"])), None)
            if culprit is None:
                continue                                 # red at a base no route of the window merged: not ours
            fix = _fix_for(merges, repo, pdir, seen, sorted(files), paths)
            failures.setdefault((repo, culprit), f"red on main → {fix[0] if fix else 'open'}")
            episodes.append({"repo": repo, "what": f"red on main at {base[:8]}", "seen": seen,
                             "fixed": fix[1]["at"] if fix else None})
        for sha, at, files in read_nightlies(orch_dir, repo, since, until, log_tz):
            fix = _fix_for(merges, repo, pdir, at, files, paths)
            if fix:
                for s, mg in mine.items():
                    if s != fix[0] and mg["at"] < at and any(names_route(msg, s) for msg in fix[1]["msgs"]):
                        failures.setdefault((repo, s), f"nightly {sha[:8]} → {fix[0]}")
            episodes.append({"repo": repo, "what": f"nightly {sha[:8]}", "seen": at,
                             "fixed": fix[1]["at"] if fix else None})
    if not fires:
        return {"reason": "no route log (logs/<repo>/orch-*.log) started in the window"}
    return {"fires": fires, "merges": merges, "failures": failures, "episodes": episodes, "unread": unread,
            "targets": targets}


def _src(m: dict) -> str:
    unread = f"; git unreadable for {', '.join(m['unread'])}" if m["unread"] else ""
    return (f"logs/<repo>/orch-*.log + full-gate-*.log + git log --first-parent ({'; '.join(m['targets']) or 'none'})"
            f"{unread}")


def cfr_cell(m: dict) -> str:
    if "reason" in m:
        return f"CFR not measured — {m['reason']}"
    if not m["merges"]:
        return f"CFR not measured — no merged route in the window ({len(m['fires'])} fire(s); {_src(m)})"
    repos = sorted({r for r, _ in m["merges"]})
    split = " · ".join(f"{r} {sum(1 for k in m['failures'] if k[0] == r)}/{sum(1 for k in m['merges'] if k[0] == r)}"
                       for r in repos)
    why = ", ".join(f"{s} ({w})" for (_, s), w in sorted(m["failures"].items())) or "none"
    return f"CFR {len(m['failures'])}/{len(m['merges'])} ({split}; change failures: {why}; {_src(m)})"


def _hms(seconds: float) -> str:
    s = int(seconds + 0.5)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}"


def repair(m: dict, until: datetime) -> tuple:
    """([(case, seconds)], [open cases]) — one case per route key with a failed / blocked verdict, one per red
    episode."""
    first = {}
    for f in m["fires"]:
        if f["status"] in NOT_PASSED and f["verdict_at"] is not None:
            k = (f["repo"], f["key"])
            first[k] = min(first.get(k, f["verdict_at"]), f["verdict_at"])
    closed, opened = [], []
    for (repo, key), at in sorted(first.items()):
        fixes = sorted(x["at"] for (r, _), x in m["merges"].items()
                       if r == repo and x["fire"]["key"] == key and at <= x["at"] <= until)
        if fixes:
            closed.append((key, (fixes[0] - at).total_seconds()))
        else:
            opened.append(key)
    for e in m["episodes"]:
        if e["fixed"] is not None and e["fixed"] <= until:
            closed.append((e["what"], (e["fixed"] - e["seen"]).total_seconds()))
        else:
            opened.append(e["what"])
    return closed, opened


def repair_cell(m: dict, until: datetime) -> str:
    if "reason" in m:
        return f"FAIL→merge not measured — {m['reason']}"
    closed, opened = repair(m, until)
    if not closed and not opened:
        return f"FAIL→merge none — no FAIL or red episode among {len(m['fires'])} fire(s) ({_src(m)})"
    ops = f"{len(opened)} open: {', '.join(opened)}" if opened else "0 open"
    if not closed:
        return f"FAIL→merge not measured — nothing repaired yet ({ops}; {_src(m)})"
    secs = [s for _, s in closed]
    return (f"FAIL→merge median {_hms(statistics.median(secs))} / max {_hms(max(secs))} (n {len(closed)} closed; "
            f"{ops}; FAIL / blocked verdict or red first seen → the merging fire's Finished; {_src(m)})")


def row(session: str, orch_dir: Path, since: datetime, until: datetime, log_tz=None) -> str:
    m = measure(orch_dir, since, until, log_tz)
    cells = [
        "OPX-5",
        session,
        cfr_cell(m),
        f"escaped {NOT_MEASURED['escaped']}",
        repair_cell(m, until),
        policy_cell(orch_dir, since, until, log_tz),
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
