#!/usr/bin/env python3
# filename: scripts/flake_census.py
"""[FLAKE-CENSUS-ARCHIVE-1] LESSONS L-819 / SESSION-BOOT rule #17 / D-S7CORE83-08: count a flaky test file from the
ARCHIVE, never from one night's logs.

Why: on 12-13/14 a lane read one night's route logs and called src/shell/__tests__/nav-overflow-1.test.tsx "single"
(laneA 23:0x, 03:43) while sit-archive/orchestrator-unit-log.json held 10 route sightings since 2026-11-11 and the
flake ledger, which keeps 14 days, held 3. Rule #17 ("the same flaky test seen twice → a bug row and a fix row now")
was being answered from the wrong record. This script is that census: read-only, every source the archive keeps.

  python3 scripts/flake_census.py [--repo R] [--file SUBSTR] [--since YYYY-MM-DD] [--since-fix] [--twice] [--json]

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

[GATE-ERROR-ARCHIVE-1] (S7-CORE-85 Lane ORCH2) the error text of a sighting. orchestrator.py appends, for every
newly-failing file of a route unit gate and of a full gate (nightly or on demand), one JSON line per failed test to
sit-archive/gate-failure-errors.jsonl: {at, repo, run, kind, trigger, file, test, outcome, class, first} — `run` the
census's own run id (route:<branch> · full-gate:<YYYYMMDD-HHMMSS>), `first` the test's first error line, `class`
error_class(first). error_records / append_errors below build and write them (ORCH_GATE_ERRORS=off: nothing written).
[FLAKE-CENSUS-SAME-ERROR-1] each TWICE-SEEN file (and a --file query) gets one `error:` line under its row: SAME ERROR
(every run with text has one class and shape), DIFFERENT ERRORS (two or more), one run's text, or none archived — so a
harness fix is evidenced by the error it stops, not by a count. A route run older than the jsonl is read from the unit
log's `confirm_errors` (its file's first line; the test is not named there).
[FLAKE-CENSUS-SINCE-FIX-1] --since-fix counts each file only from the commit that last changed it (its repo's
project_dir in config/repos.yaml, `git log -1` on the merge target) — rule #17 / D-S7CORE83-08's "since the file's
last fix commit"; a file whose commit cannot be read is counted over the whole archive and said.
[GATE-OVERLOAD-CENSUS-1] (S7-CORE-85 Lane ORCH3) a sighting from an OVERLOADED gate run — a route unit-log entry whose
`overload` says `overloaded` (or carries a re-gate's serial `rerun`), a full-gate log with a `🏋 overload: OVERLOADED`
line — is tagged, and any sighting of that run id is (the ledger's included). An OVERLOADED run does not count toward
TWICE-SEEN: its row says `(+N in OVERLOADED runs, not counted)` and `--json` adds `overloaded` to the row (only when N
> 0); `--include-overloaded` counts them as before.
[FLAKE-CENSUS-REGISTRY-FIX-1] (S7-CORE-89 Lane OC2; Lane FL 2026-12-19: small-fixes-15-draft-inputs listed TWICE-SEEN
though SCA_Bug_Registry says SCA-FLAKY-SMALL-FIXES-15-DRAFT-INPUTS-2 FIXED at `cbbd43e9`, a product commit after both
sightings): a flake's fix is often in product code, not in its test file, so "the file's last change" alone misses it.
With --since-fix, the newest SCA_Bug_Registry_v1-N (the Kanban dir, or --registry-dir) is read too: for each test file
of clinical-mp, the TOPMOST SCA-FLAKY-… row whose own text names the file, or whose ID spells the file's name
(`SCA-FLAKY-<file>-N`, the form the rows are minted in; bug_census.parse) — when that row is closed
and names a commit (`FIXED at <sha>`), and that commit is later than the file's last change, the census counts from
the commit instead; the `since:` line says "its Bug Registry fix <ID> <sha>". A topmost row that is open or routed
gives nothing (a newer -2 row OPEN wins over an older -1 FIXED). A commit git cannot read is skipped and said.
Measured on SCA_Bug_Registry v1-731 (whole archive, --since-fix): 5 TWICE-SEEN → 3 (ai-capacity-1-reuse FIXED at
`865f7eea` 12-11 08:22 after its last sighting 12-08; small-fixes-15-draft-inputs FIXED at `cbbd43e9` 12-14 16:53 after
12-14 15:35). FLAKE_CENSUS_REGISTRY=off: the registry is not read (today's counts).
"""
import argparse
import json
import os
import re
import subprocess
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
_OVERLOAD_LINE = "🏋 overload:"                   # == orchestrator.OVERLOAD_LINE (test-asserted)
_OVERLOADED = re.compile(r"🏋 overload: OVERLOADED\b")
_ANSI = re.compile(r"\x1b\[[0-9;]*m")
# [GATE-ERROR-ARCHIVE-1] the per-test error lines the gates append (orchestrator.py _gate_errors_note)
GATE_ERRORS = "gate-failure-errors.jsonl"
GATE_ERRORS_VAR = "ORCH_GATE_ERRORS"              # `off` ⇒ the gates append nothing
ERROR_LINE_CHARS = 200                            # == orchestrator._GATE_STDERR_LINE_CHARS (asserted in the test)
SHAPE_CHARS = 120
_CLASS = re.compile(r"^\s*([A-Za-z_][\w.]*(?:Error|Exception))\b")   # == gate_fingerprint._CLASS (test-asserted)
_TIMEOUT = re.compile(r"timed out|timeout", re.IGNORECASE)
_HEX = re.compile(r"\b(?=[0-9a-f]*[a-f])(?=[0-9a-f]*\d)[0-9a-f]{7,}\b")
_NUM = re.compile(r"\d+(?:\.\d+)?")
_WS = re.compile(r"\s+")
# [FLAKE-CENSUS-REGISTRY-FIX-1]
REGISTRY_VAR = "FLAKE_CENSUS_REGISTRY"            # `off` ⇒ the Bug Registry is not read
REGISTRY_FAMILY = "SCA_Bug_Registry"              # == bug_census.FAMILIES["sca"] (asserted in the test)
REGISTRY_REPO = "clinical-mp"                     # the repo whose test files SCA-FLAKY-… rows name
FLAKY_PREFIX = "SCA-FLAKY-"                       # == bug_census.FLAKY_PREFIX (asserted in the test)
_FIX_SHA = re.compile(r"\b(?:FIXED|CLOSED)\b\W{0,4}(?:(?:at|by|in)\s+)?\W{0,2}([0-9a-f]{7,40})\b")


def error_class(first) -> str:
    """The class of one first error line — gate_fingerprint.error_class([first]) (asserted in the test): a leading
    `XxxError` / `XxxException`, `Timeout`, `Error`, `other`; `unconfirmed` when there is no line."""
    if not first:
        return "unconfirmed"
    s = _ANSI.sub("", str(first)).strip()
    m = _CLASS.match(s)
    if m:
        return m.group(1).rsplit(".", 1)[-1]
    if _TIMEOUT.search(s):
        return "Timeout"
    if s.startswith("Error:") or s.startswith("Error "):
        return "Error"
    return "other"


def error_shape(first) -> str:
    """A first error line with what varies run to run made constant — hex ids → H, numbers → N, whitespace one space,
    ≤ SHAPE_CHARS. Two runs whose lines have one class and one shape failed with THE SAME ERROR."""
    s = _ANSI.sub("", str(first or "")).strip()
    return _WS.sub(" ", _NUM.sub("N", _HEX.sub("H", s)))[:SHAPE_CHARS]


def _test_file(test: str) -> str:
    """The file of a test id `file > suite > test` (vitest) or `file::test` (pytest)."""
    return test.split(" > ", 1)[0].split("::", 1)[0].strip()


def error_records(repo: str, run: str, at: str, kind: str, files: dict, failing_tests=(), test_errors=None,
                  flaky=(), trigger: str = "") -> list:
    """[GATE-ERROR-ARCHIVE-1] one record per failed test of each newly-failing file in `files` ({file: its first error
    lines}, the gate's confirm_errors): the test's own first error line (`test_errors`), else its file's first line,
    else None. A file none of whose failing tests is named is one record with test None. `outcome` is `flaky` for a
    file in `flaky` (it passed alone), else `failed`."""
    flaky, tests, test_errors = set(flaky or ()), tuple(failing_tests or ()), dict(test_errors or {})
    out = []
    for f in sorted(files or {}):
        lines = [str(x) for x in ((files or {}).get(f) or ()) if str(x).strip()]
        for t in (sorted(t for t in tests if _test_file(t) == f) or [None]):
            first = (test_errors.get(t) if t else None) or (lines[0] if lines else None)
            first = _ANSI.sub("", str(first)).strip()[:ERROR_LINE_CHARS] if first else None
            out.append({"at": at, "repo": repo, "run": run, "kind": kind, **({"trigger": trigger} if trigger else {}),
                        "file": f, "test": t, "outcome": "flaky" if f in flaky else "failed",
                        "class": error_class(first), "first": first})
    return out


def append_errors(archive: Path, records: list) -> int:
    """[GATE-ERROR-ARCHIVE-1] append `records` to <archive>/gate-failure-errors.jsonl, one JSON line each; returns how
    many. ORCH_GATE_ERRORS=off, or no records → 0 and nothing written. Raises on an unwritable archive (the gate's
    caller logs it; a note, never a verdict)."""
    if not records or os.environ.get(GATE_ERRORS_VAR, "").strip().lower() == "off":
        return 0
    Path(archive).mkdir(parents=True, exist_ok=True)
    with open(Path(archive) / GATE_ERRORS, "a", encoding="utf-8") as fh:
        for r in records:
            fh.write(json.dumps(r, sort_keys=True, ensure_ascii=False) + "\n")
    return len(records)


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


def entry_overloaded(e: dict) -> bool:
    """[GATE-OVERLOAD-CENSUS-1] A unit-log entry from an OVERLOADED run: its `overload` judged it so, or it is a
    re-gate's serial re-run of one."""
    o = e.get("overload") if isinstance(e, dict) else None
    return isinstance(o, dict) and (o.get("overloaded") is True or isinstance(o.get("rerun"), dict))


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
        ovl = entry_overloaded(e)   # [GATE-OVERLOAD-CENSUS-1]
        for f in files:
            out.append({"repo": e.get("repo_name") or "?", "file": f, "run": run, "at": at, "kind": "route",
                        **({"overloaded": True} if ovl else {})})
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
            ovl = bool(_OVERLOADED.search(_ANSI.sub("", text)))   # [GATE-OVERLOAD-CENSUS-1]
            for line in text.splitlines():
                line = _ANSI.sub("", line)
                c, f = _CLEAN.search(line), _FAIL.search(line)
                files = (_split(c.group(2), c.group(1) == "extra failing test") if c
                         else _split(f.group(1), " > " in f.group(1)) if f else [])
                for x in files:
                    out.append({"repo": repo, "file": x, "run": f"full-gate:{m.group(1)}-{m.group(2)}", "at": at,
                                "kind": "full-gate", **({"overloaded": True} if ovl else {})})
    notes.append(f"full gate: {n_logs} log(s) read under {logs_dir}")
    return out, n_logs > 0


def census_runs(sightings: list, repo: str = "", file_sub: str = "", since: str = "") -> dict:
    """{repo: {file: {run id: its earliest sighting}}} — the runs census() counts (FLAKE-CENSUS-SAME-ERROR-1 reads
    their error text by run id)."""
    seen: dict = {}
    hot = {(s["repo"], s["run"]) for s in sightings if s.get("overloaded")}   # [GATE-OVERLOAD-CENSUS-1]
    for s in sightings:
        if (s["repo"], s["run"]) in hot and not s.get("overloaded"):
            s = {**s, "overloaded": True}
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
    return seen


def census(sightings: list, repo: str = "", file_sub: str = "", since: str = "",
           include_overloaded: bool = False) -> dict:
    """{repo: {file: {runs, routes, full_gates, first, last, twice}}} — one run counted once.
    [GATE-OVERLOAD-CENSUS-1] `twice` counts only runs that were not OVERLOADED (unless `include_overloaded`); a row
    with N > 0 such runs adds `overloaded: N` (`runs` stays every run)."""
    seen = census_runs(sightings, repo, file_sub, since)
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
                "twice": (len(runs) if include_overloaded else
                          sum(1 for x in runs.values() if not x.get("overloaded"))) >= FLAKE_REPEAT_AT,
            }
            hot = sum(1 for x in runs.values() if x.get("overloaded"))
            if hot:
                report[r][f]["overloaded"] = hot
    return report


def collect(archive: Path, logs_dir: Path, repos_yaml: Path) -> tuple:
    notes: list = []
    u, u_ok = read_unit_log(archive / UNIT_LOG, notes)
    led, l_ok = read_ledger(archive / LEDGER, notes)
    fg, f_ok = read_full_gates(logs_dir, log_subdirs(repos_yaml), notes)
    return u + led + fg, notes, (u_ok or l_ok or f_ok)


# ── [FLAKE-CENSUS-SAME-ERROR-1] same error, or a different one, run to run ──────────────────────────────────────────
def read_errors(archive: Path, notes: list) -> dict:
    """{(repo, run, file): [{"test", "class", "shape", "first"}]} — from gate-failure-errors.jsonl, then, for a
    (repo, run, file) the jsonl does not hold, the unit log's `confirm_errors` (route runs: the file's first error
    line, test None). Read-only; a bad jsonl line is skipped and counted; a missing / unreadable source is said."""
    out: dict = {}
    path = Path(archive) / GATE_ERRORS
    if path.exists():
        bad, n = 0, 0
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError as e:
            notes.append(f"⚠ errors: {path} unreadable ({type(e).__name__}) — no archived error lines read")
            text = ""
        for line in text.splitlines():
            if not line.strip():
                continue
            try:
                r = json.loads(line)
                key = (str(r["repo"]), str(r["run"]), str(r["file"]))
            except (ValueError, KeyError, TypeError):
                bad += 1
                continue
            n += 1
            first = r.get("first")
            out.setdefault(key, []).append({"test": r.get("test"), "class": error_class(first),
                                            "shape": error_shape(first) if first else "", "first": first})
        notes.append(f"errors: {n} archived error line(s) read from {GATE_ERRORS}"
                     + (f"; {bad} unreadable line(s) skipped" if bad else ""))
    else:
        notes.append(f"errors: {GATE_ERRORS} not written yet — route runs read from the unit log's confirm_errors only")
    try:
        entries = json.loads((Path(archive) / UNIT_LOG).read_text())
        entries = entries if isinstance(entries, list) else []
    except (OSError, ValueError):
        entries = []
    added = 0
    for e in entries:
        errs = e.get("confirm_errors") if isinstance(e, dict) else None
        ref = (e.get("branch") or {}).get("ref") if isinstance(e, dict) and isinstance(e.get("branch"), dict) else None
        if not isinstance(errs, dict) or not ref:
            continue
        for f, lines in errs.items():
            key = (str(e.get("repo_name") or "?"), f"route:{ref}", str(f))
            if key in out:
                continue
            first = next((str(x) for x in (lines or ()) if str(x).strip()), None)
            out[key] = [{"test": None, "class": error_class(first), "shape": error_shape(first) if first else "",
                         "first": first}]
            added += 1
    if added:
        notes.append(f"errors: {added} route file sighting(s) read from the unit log's confirm_errors")
    return out


def error_verdicts(runs_by_file: dict, errors: dict) -> dict:
    """{repo: {file: {"verdict", "runs", "with_text", "kinds": [{"class", "shape", "first", "runs", "tests"}]}}} over
    the runs census_runs() counted. verdict: `same` (≥ 2 runs with text, one class + shape) · `different` (≥ 2 kinds)
    · `one` (one run with text) · `none` (no run with text). A run with several failed tests adds each kind once."""
    out: dict = {}
    for repo, files in runs_by_file.items():
        for f, runs in files.items():
            kinds: dict = {}
            with_text = 0
            for run in runs:
                recs = [x for x in errors.get((repo, run, f), ()) if x.get("first")]
                if not recs:
                    continue
                with_text += 1
                for k in {(x["class"], x["shape"]) for x in recs}:
                    d = kinds.setdefault(k, {"class": k[0], "shape": k[1], "runs": 0, "tests": set(),
                                             "first": next(x["first"] for x in recs if (x["class"], x["shape"]) == k)})
                    d["runs"] += 1
                    d["tests"] |= {x["test"] for x in recs if x.get("test") and (x["class"], x["shape"]) == k}
            ks = sorted(kinds.values(), key=lambda d: (-d["runs"], d["class"], d["shape"]))
            verdict = ("none" if not with_text else "one" if with_text == 1 and len(ks) == 1
                       else "same" if len(ks) == 1 else "different")
            out.setdefault(repo, {})[f] = {"verdict": verdict, "runs": len(runs), "with_text": with_text,
                                           "kinds": [{**d, "tests": sorted(d["tests"])} for d in ks]}
    return out


def _kind_said(d: dict, width: int = SHAPE_CHARS) -> str:
    """`<shape>` when the shape starts with its class, else `<class>: <shape>` (a Timeout's line starts `Error:`)."""
    s = d["shape"][:width]
    return s if s.startswith(d["class"]) else f"{d['class']}: {s}"


def error_line(v: dict) -> str:
    """The one `error:` line under a file's row."""
    n, t = v["runs"], v["with_text"]
    if v["verdict"] == "none":
        return f"error: no error text archived (0 of {n} runs)"
    k = v["kinds"]
    if v["verdict"] in ("same", "one"):
        head = "SAME ERROR" if v["verdict"] == "same" else "one run's error"
        return f"error: {head} in {t} of {n} runs — {_kind_said(k[0])}"
    return (f"error: DIFFERENT ERRORS in {t} of {n} runs — {len(k)} kinds: "
            + " · ".join(f"×{d['runs']} \"{_kind_said(d, 60)}\"" for d in k[:4])
            + (f" · +{len(k) - 4} more" if len(k) > 4 else ""))


# ── [FLAKE-CENSUS-SINCE-FIX-1] count from the file's last change ────────────────────────────────────────────────────
def repo_dirs(repos_yaml: Path) -> dict:
    """{repo name: (project_dir, merge_target)} from config/repos.yaml; {} when unreadable."""
    try:
        import yaml
        data = yaml.safe_load(Path(repos_yaml).read_text()) or {}
    except Exception:
        return {}
    repos = data.get("repos", data) if isinstance(data, dict) else {}
    if not isinstance(repos, dict):
        return {}
    return {n: (str(r["project_dir"]), str(r.get("merge_target") or "main"))
            for n, r in repos.items() if isinstance(r, dict) and r.get("project_dir")}


def git_last_change(project_dir: str, ref: str, file: str):
    """(sha, committed-at as a local naive ISO string) of the last commit on `ref` that changed `file`; None when
    git cannot say (no repo, no such file in history). Read-only: `git log` only."""
    try:
        r = subprocess.run(["git", "-C", project_dir, "log", "-1", "--format=%H %cI", ref, "--", file],
                           capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    parts = (r.stdout or "").split()
    if r.returncode != 0 or len(parts) != 2:
        return None
    try:
        at = datetime.fromisoformat(parts[1]).astimezone().replace(tzinfo=None).isoformat()
    except ValueError:
        return None
    return parts[0], at


def registry_off() -> bool:
    return os.environ.get(REGISTRY_VAR, "").strip().lower() == "off"


def stem_key(file: str) -> str:
    """[FLAKE-CENSUS-REGISTRY-FIX-1] a test file's name as SCA-FLAKY-<file>-N IDs spell it:
    `…/small-fixes-15-draft-inputs.test.tsx` → SMALL-FIXES-15-DRAFT-INPUTS (AdjustDoseModal.override → ADJUSTDOSEMODAL-OVERRIDE)."""
    name = re.sub(r"\.(?:test|spec)\.[cm]?[jt]sx?$", "", str(file).rsplit("/", 1)[-1])
    return re.sub(r"[^A-Z0-9]+", "-", name.upper()).strip("-")


def id_key(rid: str) -> str:
    """[FLAKE-CENSUS-REGISTRY-FIX-1] SCA-FLAKY-SMALL-FIXES-15-DRAFT-INPUTS-2 → SMALL-FIXES-15-DRAFT-INPUTS (one trailing
    -N dropped)."""
    return re.sub(r"-\d+$", "", re.sub(r"[^A-Z0-9]+", "-", rid[len(FLAKY_PREFIX):].upper()).strip("-"))


def registry_rows(text: str, files) -> dict:
    """[FLAKE-CENSUS-REGISTRY-FIX-1] {test file: (row id, sha)} from a SCA_Bug_Registry text, for each of `files`: the
    topmost SCA-FLAKY-… row (bug_census.parse) whose own text names the file, or whose ID spells the file's name
    (SCA-FLAKY-<file>-N; a row may name its file only by ID); an entry only when that row is closed and names a commit
    after FIXED / CLOSED. Read-only; bug_census is loaded only here."""
    if str(HERE) not in sys.path:
        sys.path.insert(0, str(HERE))
    import bug_census
    recs = [r for r in bug_census.parse(text).values() if r["id"].startswith(FLAKY_PREFIX) and r.get("state")]
    out = {}
    for f in sorted(set(files)):
        k = stem_key(f)
        cand = [r for r in recs if r.get("path") == f or id_key(r["id"]) == k]
        if not cand:
            continue
        r = min(cand, key=lambda x: x["line"])
        m = _FIX_SHA.search(r.get("text") or "")
        if r["cls"] == "closed" and m:
            out[f] = (r["id"], m.group(1))
    return out


def registry_fixes(registry_dir, repos_yaml: Path, notes: list, commit_at=None, files=()) -> dict:
    """[FLAKE-CENSUS-REGISTRY-FIX-1] {(REGISTRY_REPO, file): (sha, at, row id)} — registry_rows() of the newest
    SCA_Bug_Registry_v1-N in `registry_dir`, each commit's time read with git (`commit_at(project_dir, sha)`, default
    git_commit_at). {} when off, no registry, unreadable, or REGISTRY_REPO has no project_dir — each said."""
    if registry_off():
        notes.append(f"registry: {REGISTRY_VAR}=off — the Bug Registry is not read")
        return {}
    if not registry_dir:
        notes.append("registry: the config names no kanban_dir — files counted from their last change only")
        return {}
    found = []
    try:
        rx = re.compile(rf"^{REGISTRY_FAMILY}_v1-(\d+)\.md$")
        found = sorted((int(m.group(1)), p) for p in Path(registry_dir).glob(f"{REGISTRY_FAMILY}_v1-*.md")
                       for m in [rx.match(p.name)] if m)
    except (OSError, TypeError):
        found = []
    if not found:
        notes.append(f"registry: no {REGISTRY_FAMILY}_v1-*.md in {registry_dir} — files counted from their last change only")
        return {}
    reg = found[-1][1]
    try:
        rows = registry_rows(reg.read_text(encoding="utf-8"), files)
    except (OSError, UnicodeDecodeError) as e:
        notes.append(f"⚠ registry: {reg.name} unreadable ({type(e).__name__}) — files counted from their last change only")
        return {}
    d = repo_dirs(repos_yaml).get(REGISTRY_REPO)
    if not d:
        notes.append(f"registry: {REGISTRY_REPO} has no project_dir — {reg.name} not used")
        return {}
    commit_at = commit_at or git_commit_at
    out, unread = {}, 0
    for f, (rid, sha) in sorted(rows.items()):
        at = commit_at(d[0], sha)
        if at:
            out[(REGISTRY_REPO, f)] = (at[0], at[1], rid)
        else:
            unread += 1
    notes.append(f"registry: {reg.name} — {len(out)} test file(s) with a closed SCA-FLAKY row at a commit"
                 + (f"; {unread} commit(s) git cannot read — skipped" if unread else ""))
    return out


def git_commit_at(project_dir: str, sha: str):
    """[FLAKE-CENSUS-REGISTRY-FIX-1] (full sha, committed-at as a local naive ISO string) of `sha`; None when git
    cannot say. Read-only: `git log -1` only."""
    try:
        r = subprocess.run(["git", "-C", project_dir, "log", "-1", "--format=%H %cI", sha, "--"],
                           capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    parts = (r.stdout or "").split()
    if r.returncode != 0 or len(parts) != 2:
        return None
    try:
        at = datetime.fromisoformat(parts[1]).astimezone().replace(tzinfo=None).isoformat()
    except ValueError:
        return None
    return parts[0], at


def since_fix(sightings: list, repos_yaml: Path, notes: list, last_change=None, registry=None) -> tuple:
    """(the sightings after their file's last change, {(repo, file): (sha, at) or None}). A file whose change cannot
    be read keeps every sighting, and is said. `last_change` defaults to git_last_change (looked up per call).
    [FLAKE-CENSUS-REGISTRY-FIX-1] `registry` (registry_fixes) — a file's Bug Registry fix commit counts instead when it
    is later than the file's last change (or the change is unreadable); its (repo, file) key is added to
    `registry["used"]` (a set) when one is given."""
    last_change = last_change or git_last_change
    registry = registry if registry is not None else {}
    dirs, fixes, kept = repo_dirs(repos_yaml), {}, []
    for s in sightings:
        key = (s["repo"], s["file"])
        if key not in fixes:
            d = dirs.get(s["repo"])
            fixes[key] = last_change(d[0], d[1], s["file"]) if d else None
            rg = registry.get(key)
            if rg and (fixes[key] is None or rg[1] > fixes[key][1]):
                fixes[key] = (rg[0], rg[1])
                registry.setdefault("used", set()).add(key)
        fx = fixes[key]
        if fx is None or (s["at"] and s["at"] > fx[1]):
            kept.append(s)
    unknown = sorted({f"{r}:{f}" for (r, f), fx in fixes.items() if fx is None})
    notes.append(f"since-fix: {len(fixes) - len(unknown)} file(s) counted from their last change"
                 + (f"; {len(unknown)} with no readable last change — counted over the whole archive" if unknown
                    else "")
                 + (f"; {len(registry['used'])} of them from a later Bug Registry fix" if registry.get("used")
                    else ""))
    return kept, fixes


def words(report: dict, notes: list, file_sub: str = "", twice_only: bool = False, errors=None, fixes=None,
          registry=None) -> list:
    """The census in words. `errors` (error_verdicts) adds one `error:` line under each TWICE-SEEN row (every row of a
    --file query); `fixes` (since_fix) one `since:` line under each row. Neither line repeats the file path."""
    lines = [f"FLAKE CENSUS — from the archive (rule #17: {FLAKE_REPEAT_AT}+ runs = TWICE-SEEN → bug row + fix row)"]
    lines += [f"  {n}" for n in notes]
    if file_sub and not any(report.values()):
        lines.append(f"  {file_sub}: seen 0 times in the archive" + (" since its last change" if fixes is not None
                                                                     else ""))
        return lines
    for r in sorted(report):
        rows = sorted(report[r].items(), key=lambda kv: (-kv[1]["runs"], kv[0]))
        rows = [(f, s) for f, s in rows if s["twice"] or not twice_only]
        if not rows:
            continue
        lines.append(f"  {r}:")
        for f, s in rows:
            tag = "  TWICE-SEEN" if s["twice"] else ""
            hot = (f"  (+{s['overloaded']} in OVERLOADED runs, not counted)" if s.get("overloaded") and
                   not s.get("overloaded_counted") else "")   # [GATE-OVERLOAD-CENSUS-1]
            lines.append(f"    {s['runs']:>3}  routes {s['routes']} · full gates {s['full_gates']} · first {s['first']} · "
                         f"last {s['last']}  {f}{tag}{hot}")
            if fixes is not None:
                fx = fixes.get((r, f))
                rg = (registry or {}).get((r, f)) if (r, f) in (registry or {}).get("used", ()) else None
                lines.append(f"         since: its Bug Registry fix {rg[2]} {fx[0][:7]} {fx[1][:16]}" if fx and rg else
                             f"         since: its last change {fx[0][:7]} {fx[1][:16]}" if fx else
                             "         since: last change unreadable — counted over the whole archive")
            v = (errors or {}).get(r, {}).get(f)
            if v is not None and (s["twice"] or file_sub):
                lines.append(f"         {error_line(v).replace(f, '<this file>')}")
    n_twice = sum(1 for r in report.values() for s in r.values() if s["twice"])
    lines.append(f"  total: {sum(len(r) for r in report.values())} file(s), {n_twice} TWICE-SEEN")
    return lines


def default_registry_dir(repos_yaml: Path):
    """[FLAKE-CENSUS-REGISTRY-FIX-1] the `kanban_dir` that `repos_yaml` itself names (where the Bug Registry lives), or
    None — no built-in default, so a config without one reads no registry."""
    try:
        import yaml
        named = (yaml.safe_load(Path(repos_yaml).read_text()) or {}).get("kanban_dir")
        return Path(named) if named else None
    except Exception:
        return None


def main(argv=None, archive: Path = ROOT / "sit-archive", logs_dir: Path = ROOT / "logs",
         repos_yaml: Path = ROOT / "config" / "repos.yaml", out=sys.stdout) -> int:
    ap = argparse.ArgumentParser(prog="flake_census.py", description=__doc__.splitlines()[0])
    ap.add_argument("--repo", default="")
    ap.add_argument("--file", default="", help="substring of a test file path; 0 sightings is said")
    ap.add_argument("--since", default="", help="YYYY-MM-DD; default: the whole archive")
    ap.add_argument("--since-fix", action="store_true",
                    help="count each file only after the commit that last changed it (rule #17, D-S7CORE83-08)")
    ap.add_argument("--twice", action="store_true", help="only TWICE-SEEN files")
    ap.add_argument("--include-overloaded", action="store_true",
                    help="count sightings from OVERLOADED gate runs toward TWICE-SEEN, as before GATE-OVERLOAD-CENSUS-1")
    ap.add_argument("--registry-dir", default="",
                    help="with --since-fix: where SCA_Bug_Registry_v1-N.md is (default: the Kanban dir)")
    ap.add_argument("--json", action="store_true")
    try:
        a = ap.parse_args(argv)
    except SystemExit as e:
        return 2 if e.code else 0
    if a.since and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", a.since):
        print(f"--since {a.since!r}: want YYYY-MM-DD", file=out)
        return 2
    sightings, notes, readable = collect(archive, logs_dir, repos_yaml)
    fixes, registry = None, None
    if a.since_fix:   # [FLAKE-CENSUS-SINCE-FIX-1] only the files asked about are looked up
        sightings = [s for s in sightings if (not a.repo or s["repo"] == a.repo) and (not a.file or a.file in s["file"])]
        registry = registry_fixes(a.registry_dir or default_registry_dir(repos_yaml), repos_yaml, notes,  # REGISTRY-FIX-1
                                  files={s["file"] for s in sightings if s["repo"] == REGISTRY_REPO})
        sightings, fixes = since_fix(sightings, repos_yaml, notes, registry=registry)
    report = census(sightings, a.repo, a.file, a.since, include_overloaded=a.include_overloaded)
    n_hot = sum(1 for r in report.values() for s in r.values() if s.get("overloaded"))
    if n_hot:   # [GATE-OVERLOAD-CENSUS-1]
        notes.append(f"overloaded: {n_hot} file(s) seen in OVERLOADED gate runs — "
                     + ("counted (--include-overloaded)" if a.include_overloaded else "not counted toward TWICE-SEEN"))
        if a.include_overloaded:
            for r in report.values():
                for s in r.values():
                    if s.get("overloaded"):
                        s["overloaded_counted"] = True
    errors = error_verdicts(census_runs(sightings, a.repo, a.file, a.since), read_errors(archive, notes))  # SAME-ERROR-1
    if a.json:
        doc = {"notes": notes, "repeat_at": FLAKE_REPEAT_AT, "report": report, "errors": errors}
        if fixes is not None:
            doc["since_fix"] = {f"{r}:{f}": (list(fx) if fx else None) for (r, f), fx in sorted(fixes.items())}
            if registry and registry.get("used"):   # [FLAKE-CENSUS-REGISTRY-FIX-1]
                doc["registry_fix"] = {f"{r}:{f}": registry[(r, f)][2] for (r, f) in sorted(registry["used"])}
        print(json.dumps(doc, indent=1, sort_keys=True), file=out)
    else:
        print("\n".join(words(report, notes, a.file, a.twice, errors=errors, fixes=fixes, registry=registry)), file=out)
    return 0 if readable else 1


if __name__ == "__main__":
    sys.exit(main())
