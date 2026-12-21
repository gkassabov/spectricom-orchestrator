#!/usr/bin/env python3
"""ORCH-OPX-DENIALS-1 (Kanban 760; 622 slice 2 of 2; RM-OPS-04-F-01; C-OPX04) — the EOS §9 OPX-5 row from logs.

    python3 scripts/opx5.py --session <S7-CORE-N> --since <ISO time> [--until <ISO time>] [--orch-dir <dir>]

Prints one EOS_Protocol §9 row, every cell with its source:
    | OPX-5 | <session> | CFR … | escaped … | FAIL→merge … | policy violations … | sandbox/hook denials … |
A number this script cannot produce from a log is written `not measured — <reason>`, never 0 (EOS §9). This slice
measures cell 5 (denials) from logs/opx/denials.ndjson, which executor/hooks/kill_switch.sh and
executor/hooks/denial_log.py write; cells 1–4 say what they wait for. The Bash sandbox is not running (Kanban 392),
so cell 5 always says so. Times are UTC inside; `--since` / `--until` take ISO 8601 with an offset or Z; a time
without a zone is the box's local time, said on stderr ([OPX5-SINCE-LOCAL-1] below).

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

[OPX5-DECLARED-FIX-1] S7-CORE-87 (S7-CORE-86 EOS: "opx5.py read 0/14 — it does not see a fix route"; hand CFR 1/14):
MPR1 (eda5ce96) left a SIT red at main that a sweep found before any gate did; ORF1 fixed it as a brief headed
`## Red-on-main fix:` — no FINAL STATUS and no nightly named the red, so cell 1 missed it. A merged fire whose brief
(queue/done/<stem>.md, else queue/<stem>.md) carries `## Red-on-main fix:` or `## Fixes route:` in its header names its
culprit there: every 7–40 hex sha on its `## ` header lines is matched to the window's merged routes of the same repo
(their first-parent commits, and the branch commits a merge brought in); the latest such route merged before the fix
is a change failure "red on main (declared by <fix>) → <fix>". No brief, no such header, or no route matched: as before.
[OPX5-PREFIRE-REFUSALS-1] S7-CORE-87 (every OPX-5 row since S7-CORE-77: "prefire A12–A14 not measured"): prefire's
CLI appends one JSON line per refused run (`--enqueue` or a fire-time run) to logs/opx/prefire-refusals.ndjson
{at, brief, mode, classes}; cell 4 counts the window's refusals and the OPX-1 / OPX-2 / OPX-3 ones (A12–A14 before
ORCH-PREFIRE-RENAME-1) from it. No file: the cell says "not measured" exactly as before.
[OPX5-FINISHER-REDS-1] S7-CORE-87 (dream DR-2026-12-17-1: "No single session sees this count" — 26 finisher reds across
12 routes on 12-16): with `--stages <finish-stages.jsonl>` (main(): default ~/_eos/<session as s7coreNN>/
finish-stages.jsonl) cell 4 adds "finisher reds <n> across <m> route(s) (step <k> <n> …)" — each stage line `red at
step <k>` / `dry red at step <k>` in the window. No file: nothing added.
[OPX5-FIX-CAUSE-1] S7-CORE-89 Lane E4 (L-882; George 2026-12-19 11:11 ET "agree with all recs", D-S7CORE89-05): the
S7-CORE-88 row named 00psv4d for the red at clinical-mp 773f21a8 — RMV1's header carries 773f21a8 (the red gate's sha:
psv4d's merge), fc587e30 (MFT1's merge, on "red-main fix of MFT1 `fc587e30`") and the predecessor 773f21a, and the
latest matched route won; the fix's own measured cause (its `- **Cause:**` line: "MFT1 (`d4242f62`, merged
`fc587e30` …") was MFT1. A declared fix brief now names its culprit from its own cause first: (1) the shas after
"fix of" on a `## ` header line (`## Kanban: … (red-main fix of MFT1 `fc587e30`)`), then (2) the shas on the brief's
first Cause line (`- **Cause …:**`, `**Measured cause:**`, `Cause:`), each in the order written — the first one that
names a window route merged before the fix is the culprit. Only when neither names one: every header sha, the latest
route, as before. The cell's words are unchanged. OPX5_FIX_CAUSE=off: every header sha, the latest route, as before.
[OPX5-SINCE-LOCAL-1] S7-CORE-89 Lane E4 (the S7-CORE-89 EOS gather; D-S7CORE89-05): `--since 2026-12-18T23:17:00`
(meant ET) was read as UTC = 18:17 ET and the row said CFR 0/16 and "1 open: nightly 773f21a" (the S7-CORE-88 red)
where `--since 2026-12-18T23:17:00-05:00` says CFR 0/11 and no red. A `--since` / `--until` with no zone is now read as
the box's local time — the zone the route logs and the EOS are written in — and one stderr line says the reading
(stdout stays the one row). OPX5_SINCE_TZ=utc reads it as UTC, the old reading.
"""

import argparse
import json
import os
import re
import statistics
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOG_REL = Path("logs") / "opx" / "denials.ndjson"
REFUSALS_REL = Path("logs") / "opx" / "prefire-refusals.ndjson"      # [OPX5-PREFIRE-REFUSALS-1] prefire writes it
OPX_CLASSES = ("OPX-1", "OPX-2", "OPX-3")                            # A12–A14 before ORCH-PREFIRE-RENAME-1
DECLARED = re.compile(r"^##[ \t]+(?:Red-on-main fix|Fixes route)[ \t]*:", re.M)   # [OPX5-DECLARED-FIX-1]
HEADER_LINE = re.compile(r"^##[ \t]+[^\n]*$", re.M)
HEX = re.compile(r"(?<![0-9a-f])[0-9a-f]{7,40}(?![0-9a-f])")
FIX_OF = re.compile(r"\bfix of\b([^\n]*)", re.I)                     # [OPX5-FIX-CAUSE-1] on a `## ` header line
CAUSE_LINE = re.compile(r"^[ \t]*(?:[-*][ \t]+)?(?:\*\*)?(?:Measured[ \t]+)?Cause\b[^\n]*$", re.M | re.I)
FIX_CAUSE_VAR = "OPX5_FIX_CAUSE"
SINCE_TZ_VAR = "OPX5_SINCE_TZ"                                       # [OPX5-SINCE-LOCAL-1]
STAGE_RED = re.compile(r"\bred at step (\d+)")                       # [OPX5-FINISHER-REDS-1]
HEADER_CHARS = 6000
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


def refusal_part(orch_dir: Path, since: datetime, until: datetime) -> str:
    """[OPX5-PREFIRE-REFUSALS-1] 'prefire refusals <n> (OPX-1/-2/-3 lines <k>: …; other lines …)' from the refusal
    log, or '' when there is no log (the cell then says not measured, as before)."""
    f = orch_dir / REFUSALS_REL
    if not f.exists():
        return ""
    n, classes = 0, {}
    for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            entry = json.loads(line)
            if not since <= utc(entry["at"]) <= until:
                continue
            got = entry.get("classes") or {}
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
        n += 1
        for c, k in (got.items() if isinstance(got, dict) else []):
            try:
                classes[str(c)] = classes.get(str(c), 0) + int(k)
            except (TypeError, ValueError):
                continue
    opx = sum(classes.get(c, 0) for c in OPX_CLASSES)
    opx_by = ", ".join(f"{c} {classes[c]}" for c in OPX_CLASSES if classes.get(c))
    other = ", ".join(f"{c} {k}" for c, k in sorted(classes.items(), key=lambda kv: (-kv[1], kv[0]))
                      if c not in OPX_CLASSES)
    return (f"prefire refusals {n} (OPX-1/-2/-3 lines {opx}{': ' + opx_by if opx_by else ''}"
            f"{'; other lines: ' + other if other else ''}; {REFUSALS_REL})")


def finisher_part(stages, since: datetime, until: datetime, log_tz=None) -> str:
    """[OPX5-FINISHER-REDS-1] 'finisher reds <n> across <m> route(s) (step <k> <n>, …; <file>)', or '' with no file."""
    if stages is None:
        return ""
    f = Path(stages)
    try:
        lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    n, briefs, steps = 0, set(), {}
    for line in lines:
        try:
            entry = json.loads(line)
            at = _local(str(entry["at"]), log_tz)
            m = STAGE_RED.search(str(entry.get("stage") or ""))
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
        if not m or not since <= at <= until:
            continue
        n += 1
        briefs.add(str(entry.get("brief") or "?"))
        steps[m.group(1)] = steps.get(m.group(1), 0) + 1
    by = ", ".join(f"step {k} {v}" for k, v in sorted(steps.items(), key=lambda kv: int(kv[0])))
    return f"finisher reds {n} across {len(briefs)} route(s) ({by + '; ' if by else ''}{f})"


def dc_part(dc_log, since: datetime, until: datetime) -> str:
    """[LANE-DC-DOLLAR-GUARD-1] S7-CORE-91 Lane OE4 (Measured: ~12 lanes of S7-CORE-91 self-reported a `$` / `$( )` /
    `$?` in a desktop-commander command despite the lane card's rule 1; scripts/dc_slip_census.py counts 83 of 1887
    start_process commands 12-19 17:45 → 12-21 08:40 ET across 21 lanes + gemma/other, but no report read it). With
    `dc_log` (main(): the
    desktop-commander tool-call log, `--dc-log`) the cell adds dc_slip_census's window count: 'DC slips <n> of <m>
    start_process (<lane> <k>, …; wide searches <w> (…); dc_slip_census)'. No log ⇒ '' (the cell as before, never 0)."""
    if not dc_log:
        return ""
    try:
        here = str(Path(__file__).resolve().parent)
        if here not in sys.path:
            sys.path.insert(0, here)
        import dc_slip_census as dc
        files = dc.log_files(str(dc_log), since, until)
        if not files:
            return ""
        rec = dc.census(files, since, until)
    except Exception as e:                                     # the census never breaks the row
        return f"DC slips not measured — {type(e).__name__}"
    lanes = ", ".join(f"{k} {v}" for k, v in rec["by_lane"].items())
    wl = ", ".join(f"{k} {v}" for k, v in (rec.get("wide_by_lane") or {}).items())
    wide = "" if rec.get("wide") is None else f"; wide searches {rec['wide']}" + (f" ({wl})" if wl else "")
    return (f"DC slips {rec['slips']} of {rec['start_process']} start_process ({lanes + '; ' if lanes else ''}rule 1 "
            f"$ / backtick{wide}; dc_slip_census)")


def policy_cell(orch_dir: Path, since: datetime, until: datetime, log_tz=None, stages=None, dc_log=None) -> str:
    """[LANE-GREP-HOOK-1] (1380) Cell 4: the executor hook's rule -19 wide-grep denials (source wide-grep in the
    denial log) are counted; prefire A12–A14 refusals are counted from the refusal log when it exists
    ([OPX5-PREFIRE-REFUSALS-1]), else said not measured, never 0; finisher reds when `stages` names a file; DC slips
    when `dc_log` names a desktop-commander log ([LANE-DC-DOLLAR-GUARD-1])."""
    log = orch_dir / LOG_REL
    dry = dry_part(orch_dir, since, until, log_tz)             # [QUEUE-DRY-LINE-1] the Gemma slip it counts
    dry = "; " + dry if dry else ""
    fin = finisher_part(stages, since, until, log_tz)          # [OPX5-FINISHER-REDS-1]
    dry += "; " + fin if fin else ""
    dcs = dc_part(dc_log, since, until)                        # [LANE-DC-DOLLAR-GUARD-1]
    dry += "; " + dcs if dcs else ""
    refused = refusal_part(orch_dir, since, until)             # [OPX5-PREFIRE-REFUSALS-1]
    if not log.exists():
        if refused:
            return f"policy violations wide-grep not measured — {LOG_REL} absent + {refused}" + dry
        return f"policy violations {NOT_MEASURED['policy']}" + dry
    n = 0
    for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            entry = json.loads(line)
            if entry.get("source") == "wide-grep" and since <= utc(entry["at"]) <= until:
                n += 1
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
    if refused:
        return f"policy violations wide-grep denials {n} (rule -19; {LOG_REL} source wide-grep) + {refused}" + dry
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


def brief_text(orch_dir: Path, stem: str) -> str:
    """[OPX5-FIX-CAUSE-1] the fired brief's text (queue/done, then queue), '' when there is none."""
    for d in (orch_dir / "queue" / "done", orch_dir / "queue"):
        try:
            return (d / f"{stem}.md").read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
    return ""


def brief_header(orch_dir: Path, stem: str) -> str:
    """[OPX5-DECLARED-FIX-1] the `## ` header lines in the first HEADER_CHARS of the fired brief (queue/done, then
    queue), '' when there is none."""
    return "\n".join(HEADER_LINE.findall(brief_text(orch_dir, stem)[:HEADER_CHARS]))


def cause_shas(text: str, head: str) -> list:
    """[OPX5-FIX-CAUSE-1] the fix brief's own cause, as sha lists in the order they are tried: the shas after "fix
    of" on its `## ` header lines, then the shas on its first Cause line — each list in the order written; empty
    lists dropped."""
    tiers = [[h for line in head.splitlines() for m in [FIX_OF.search(line)] if m for h in HEX.findall(m.group(1))]]
    m = CAUSE_LINE.search(text)
    tiers.append(HEX.findall(m.group(0)) if m else [])
    return [t for t in tiers if t]


def branch_commits(project_dir: str, sha: str) -> list:
    """The commits a merge commit brought in (`<sha>^1..<sha>`), [] when it is no merge or git cannot say."""
    try:
        r = subprocess.run(["git", "-C", str(project_dir), "rev-list", f"{sha}^1..{sha}"], capture_output=True,
                           text=True, timeout=GIT_TIMEOUT_S)
    except (OSError, subprocess.SubprocessError):
        return []
    return [l.strip() for l in r.stdout.splitlines() if l.strip()] if r.returncode == 0 else []


def declared_culprit(orch_dir: Path, pdir: str, fix: str, mine: dict, reach: dict):
    """[OPX5-DECLARED-FIX-1] the merged route a `## Red-on-main fix:` / `## Fixes route:` brief names, or None."""
    text = brief_text(orch_dir, fix)
    head = "\n".join(HEADER_LINE.findall(text[:HEADER_CHARS]))
    if not head or not DECLARED.search(head):
        return None
    cands = set(HEX.findall(head))
    tiers = [] if os.environ.get(FIX_CAUSE_VAR, "").strip().lower() == "off" else cause_shas(text, head)
    if not cands and not tiers:
        return None
    fix_at = mine[fix]["at"]
    before = []
    for s, mg in mine.items():
        if s == fix or mg["at"] >= fix_at:
            continue
        if s not in reach:
            reach[s] = set(mg["shas"]) | {c for sha in mg["shas"] for c in branch_commits(pdir, sha)}
        before.append(s)
    for tier in tiers:                                   # [OPX5-FIX-CAUSE-1] the fix's own cause, in the order written
        for c in tier:
            named = [s for s in before if any(full.startswith(c) for full in reach[s])]
            if named:
                return max(named, key=lambda s: mine[s]["at"])
    best = None
    for s in before:
        if any(full.startswith(c) for c in cands for full in reach[s]):
            if best is None or mine[s]["at"] > mine[best]["at"]:
                best = s
    return best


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
        reach = {}
        for stem in sorted(mine, key=lambda s: mine[s]["at"]):           # [OPX5-DECLARED-FIX-1]
            culprit = declared_culprit(orch_dir, pdir, stem, mine, reach)
            if culprit is not None:
                failures.setdefault((repo, culprit), f"red on main (declared by {stem}) → {stem}")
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


def row(session: str, orch_dir: Path, since: datetime, until: datetime, log_tz=None, stages=None, dc_log=None) -> str:
    m = measure(orch_dir, since, until, log_tz)
    cells = [
        "OPX-5",
        session,
        cfr_cell(m),
        f"escaped {NOT_MEASURED['escaped']}",
        repair_cell(m, until),
        policy_cell(orch_dir, since, until, log_tz, stages, dc_log),
        f"sandbox/hook denials: {denial_cell(orch_dir, since, until)}",
    ]
    return "| " + " | ".join(c.replace("|", "/") for c in cells) + " |"


def cli_time(text: str, flag: str) -> datetime:
    """[OPX5-SINCE-LOCAL-1] a CLI time as UTC: with an offset or Z as written; with no zone the box's local time, said
    on stderr (OPX5_SINCE_TZ=utc: UTC, the old reading, said too)."""
    t = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if t.tzinfo is not None:
        return t.astimezone(timezone.utc)
    if os.environ.get(SINCE_TZ_VAR, "").strip().lower() == "utc":
        print(f"opx5: {flag} {text} has no zone — read as UTC ({SINCE_TZ_VAR}=utc)", file=sys.stderr)
        return t.replace(tzinfo=timezone.utc)
    loc = t.astimezone()
    print(f"opx5: {flag} {text} has no zone — read as the box's local time {loc.isoformat()} (OPX5-SINCE-LOCAL-1; "
          f"write the offset to be explicit)", file=sys.stderr)
    return loc.astimezone(timezone.utc)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--session", required=True)
    ap.add_argument("--since", required=True)
    ap.add_argument("--until")
    ap.add_argument("--orch-dir", default=str(Path.home() / "spectricom-orchestrator"))
    ap.add_argument("--stages", help="the session's finish-stages.jsonl (default ~/_eos/<s7coreNN>/finish-stages.jsonl)")
    ap.add_argument("--dc-log", default=str(Path.home() / ".claude-server-commander" / "claude_tool_call.log"),
                    help="desktop-commander tool-call log for the DC slips count ('' = not read) [LANE-DC-DOLLAR-GUARD-1]")
    a = ap.parse_args(argv)
    since = cli_time(a.since, "--since")
    until = cli_time(a.until, "--until") if a.until else datetime.now(timezone.utc)
    if until < since:
        print("opx5: --until is before --since", file=sys.stderr)
        return 2
    stages = a.stages or str(Path.home() / "_eos" / re.sub(r"[^a-z0-9]", "", a.session.lower()) / "finish-stages.jsonl")
    print(row(a.session, Path(a.orch_dir), since, until, stages=stages, dc_log=a.dc_log or None))
    return 0


if __name__ == "__main__":
    sys.exit(main())
