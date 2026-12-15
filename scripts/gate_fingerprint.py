#!/usr/bin/env python3
# filename: scripts/gate_fingerprint.py
"""[GATE-FAILURE-FINGERPRINT-1] HX-2: group gate failures by kind — step + file + error class — and alert only on a NEW
kind.

Why (claude/harness-engineering-x-post-review-2026-12-13.md HX-2; the failure fingerprints): a red gate is read one log
at a time, so a failure the archive has seen ten times and one it has never seen look the same in a tick, and a loud
known kind hides a quiet new one. The gate's own records already hold what a kind needs; this reads them, names each
failure's kind, and says NEW only the first time the archive shows it. Read-only: it writes nothing.

  python3 scripts/gate_fingerprint.py [--repo R] [--latest N] [--new-since YYYY-MM-DD] [--json]

Sources (the gate's own records, read-only; orchestrator.py writes them):
  unit  sit-archive/orchestrator-unit-log.json — every route unit gate. A failed run (`passed` false) gives one kind
        per file in its branch `failing_files`: file, and the class of that file's first `confirm_errors` line
        (`<Name>Error` / `<Name>Exception` as written, `Timeout` for a timed-out line, `Error` for `Error: …`, `other`
        for any other line, `unconfirmed` when the run kept no line for it). A run naming no file: file `-`, class =
        the gate's signal (timeout, comparison-unavailable, …).
  sit   sit-archive/orchestrator-sit-log.json — every SIT leg (route and full gate). A failed leg gives one kind per
        file its isolation pass confirmed or found contaminated, else per `FAIL <file>` line of its error excerpt, else
        file `-`; class = the leg's `error` word when it has one (timeout, sit-list-failed, …), else the first
        `<Name>Error` / `<Name>Exception` in the excerpt, `Timeout`, or `other` (one class for the leg's files).
A kind is (step, file, class) — the repo is shown, not keyed (file paths are repo-relative). A kind is NEW at the
earliest run (by timestamp) that shows it; every later run shows it SEEN, with its count. Each file also shows its flake
sightings from FCN1's census (scripts/flake_census.py collect + census: route flaky_files, the flake ledger, full-gate
logs), so a new kind on a known flake reads as one.
Default: the --latest N (5) failed runs, newest last. --new-since D: every kind first seen on or after D.
Exit: 0 printed and the newest failed run shows no new kind · 3 it shows a NEW kind (the alert) · 1 no source
readable · 2 usage.

In the gate: orchestrator.py's _log_unit_outcome / _log_sit_outcome call gate_note() right after they append a run; a
failed run with a new kind logs one 🆕 line per kind and pushes ONE record-only owner alert (owner_alert kind
`gate-new-kind`, keyed on the kinds, so a kind alerts once); a failed run whose kinds were all seen logs one line and
alerts nothing. It never changes a verdict. GATE_FINGERPRINT=off skips it (orchestrator.py).
"""
import argparse
import ast
import json
import re
import sys
from pathlib import Path
from typing import Optional

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent


def _load_flake_census():
    """FCN1's scripts/flake_census.py, loaded by path (the orchestrator imports this module: sys.path stays as is)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("flake_census", HERE / "flake_census.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


flake_census = sys.modules.get("flake_census") or _load_flake_census()   # FCN1: a file's flake sightings (read-only)

UNIT_LOG = flake_census.UNIT_LOG                  # sit-archive/orchestrator-unit-log.json
SIT_LOG = "orchestrator-sit-log.json"             # orchestrator.py _log_sit_outcome
SOURCES = {"unit": UNIT_LOG, "sit": SIT_LOG}
EXIT_NEW = 3
ALERT_KIND = "gate-new-kind"                      # owner_alert.KINDS / RECORD_ONLY_KINDS
RULE = "GATE-FAILURE-FINGERPRINT-1"
_CLASS = re.compile(r"^\s*([A-Za-z_][\w.]*(?:Error|Exception))\b")
_CLASS_ANY = re.compile(r"\b([A-Z][A-Za-z]*(?:Error|Exception))\b")
_TIMEOUT = re.compile(r"timed out|timeout", re.IGNORECASE)
_SIT_FAIL = re.compile(r"^\s*(?:FAIL|×|✗)\s+(\S+\.test\.[cm]?[jt]sx?)\b", re.MULTILINE)
_ANSI = flake_census._ANSI


def _as_dict(v) -> dict:
    """A run's `branch` / `isolation` / `confirm_errors` field as a dict (written as an object; an older entry may hold
    its repr)."""
    if isinstance(v, dict):
        return v
    if isinstance(v, str) and v.strip().startswith("{"):
        try:
            got = ast.literal_eval(v)
            return got if isinstance(got, dict) else {}
        except (ValueError, SyntaxError):
            return {}
    return {}


def _failed(entry: dict) -> bool:
    p = entry.get("passed")
    return p is False or (isinstance(p, str) and p.strip().lower() == "false")


def error_class(lines) -> str:
    """The class of a failing file's first error line (see the module doc)."""
    if not lines:
        return "unconfirmed"
    first = _ANSI.sub("", str(lines[0])).strip()
    m = _CLASS.match(first)
    if m:
        return m.group(1).rsplit(".", 1)[-1]
    if _TIMEOUT.search(first):
        return "Timeout"
    if first.startswith("Error:") or first.startswith("Error "):
        return "Error"
    return "other"


def _repo(entry: dict) -> str:
    if entry.get("repo_name"):
        return str(entry["repo_name"])
    path = str(entry.get("repo") or "")
    if "/orch-full-gate" in path:
        return "full-gate"
    name = path.rstrip("/").rsplit("/", 1)[-1]
    return name[len("spectricom-"):] if name.startswith("spectricom-") else (name or "?")


def unit_kinds(entry: dict) -> list:
    """[(step, file, class)] of one unit-log run; [] for a passed one."""
    if not _failed(entry):
        return []
    files = sorted({str(f).strip() for f in (_as_dict(entry.get("branch")).get("failing_files") or ()) if str(f).strip()})
    if not files:
        return [("unit", "-", str(entry.get("signal") or "failed"))]
    errs = _as_dict(entry.get("confirm_errors"))
    return [("unit", f, error_class(errs.get(f))) for f in files]


def sit_kinds(entry: dict) -> list:
    """[(step, file, class)] of one SIT-log leg; [] for a passed one."""
    if not _failed(entry):
        return []
    iso = _as_dict(entry.get("isolation"))
    excerpt = _ANSI.sub("", str(entry.get("error_excerpt") or ""))
    files = sorted({str(f) for f in list(iso.get("confirmed") or ()) + list(iso.get("contaminated") or ()) if f})
    files = files or sorted(set(_SIT_FAIL.findall(excerpt))) or ["-"]
    word = str(entry.get("error") or "").strip()
    if word and word.lower() != "none":
        cls = word
    else:
        m = _CLASS_ANY.search(excerpt)
        cls = m.group(1) if m else ("Timeout" if _TIMEOUT.search(excerpt) else "other")
    return [("sit", f, cls) for f in files]


KINDS_OF = {"unit": unit_kinds, "sit": sit_kinds}


def _where(entry: dict, source: str) -> str:
    if source == "unit":
        return str(_as_dict(entry.get("branch")).get("ref") or "?")
    return str(entry.get("repo") or "?")


def runs_of(entries: list, source: str) -> list:
    """[{at, where, repo, source, kinds}] of every failed run in `entries` (one source), oldest first."""
    runs = []
    for e in entries:
        if not isinstance(e, dict):
            continue
        kinds = KINDS_OF[source](e)
        if kinds:
            runs.append({"at": str(e.get("timestamp") or ""), "where": _where(e, source), "repo": _repo(e),
                         "source": source, "kinds": kinds})
    runs.sort(key=lambda r: r["at"])
    return runs


def read_runs(archive: Path, notes: list) -> list:
    """Every failed run of both sources, oldest first; a missing / unreadable source is said in `notes`."""
    runs = []
    for source, name in SOURCES.items():
        path = Path(archive) / name
        try:
            entries = json.loads(path.read_text())
            if not isinstance(entries, list):
                raise ValueError("not a list")
        except (OSError, ValueError) as e:
            notes.append("⚠ %s: %s unreadable or missing (%s) — not read" % (source, path, type(e).__name__))
            continue
        got = runs_of(entries, source)
        notes.append("%s: %d failed run(s) of %d read from %s" % (source, len(got), len(entries), name))
        runs += got
    runs.sort(key=lambda r: r["at"])
    return runs


def history(runs: list) -> dict:
    """{kind: {"first": at, "first_where": where, "runs": n, "repo": repo}} over `runs` (oldest first)."""
    seen: dict = {}
    for r in runs:
        for k in set(r["kinds"]):
            h = seen.get(k)
            if h is None:
                seen[k] = {"first": r["at"], "first_where": r["where"], "runs": 1, "repo": r["repo"]}
            else:
                h["runs"] += 1
    return seen


def flake_counts(archive: Path, logs_dir: Path, repos_yaml: Path) -> dict:
    """{file: flake runs} from FCN1's census (every repo); {} when no flake source is readable."""
    try:
        sightings, _, ok = flake_census.collect(Path(archive), Path(logs_dir), Path(repos_yaml))
    except Exception:          # noqa: BLE001 — the flake column is a hint; the fingerprints stand without it
        return {}
    out: dict = {}
    for files in (flake_census.census(sightings) if ok else {}).values():
        for f, s in files.items():
            out[f] = max(out.get(f, 0), s["runs"])
    return out


def judge(runs: list, latest: int = 5, repo: str = "", new_since: str = "") -> dict:
    """{"runs": [{at, where, repo, source, kinds: [{kind, new, runs, first}]}], "new_since": [...], "alert": bool}."""
    hist = history(runs)
    mine = [r for r in runs if not repo or r["repo"] == repo]
    shown = []
    for r in mine[-latest:] if latest > 0 else []:
        kinds = []
        for k in sorted(set(r["kinds"])):
            h = hist[k]
            kinds.append({"kind": list(k), "new": h["first"] == r["at"] and h["first_where"] == r["where"],
                          "runs": h["runs"], "first": h["first"]})
        shown.append({"at": r["at"], "where": r["where"], "repo": r["repo"], "source": r["source"], "kinds": kinds})
    fresh = []
    if new_since:
        fresh = [{"kind": list(k), "first": h["first"], "where": h["first_where"], "runs": h["runs"], "repo": h["repo"]}
                 for k, h in sorted(hist.items(), key=lambda kv: kv[1]["first"])
                 if h["first"][:10] >= new_since and (not repo or h["repo"] == repo)]
    alert = bool(shown) and any(k["new"] for k in shown[-1]["kinds"])
    return {"runs": shown, "new_since": fresh, "alert": alert, "failed_runs": len(mine), "kinds": len(hist)}


def _flake(f: str, flakes: dict) -> str:
    n = flakes.get(f, 0)
    return "  (flake census: %d run(s)%s)" % (n, ", TWICE-SEEN" if n >= flake_census.FLAKE_REPEAT_AT else "") if n else ""


def words(report: dict, notes: list, flakes: dict, new_since: str = "") -> list:
    out = ["GATE FINGERPRINTS — %d failed gate run(s), %d kind(s) (step · file · class) in the archive"
           % (report["failed_runs"], report["kinds"])]
    out += ["  %s" % n for n in notes]
    for r in report["runs"]:
        out.append("%s  %s  %s  (%s)" % (r["at"][:16], r["source"], r["where"], r["repo"]))
        for k in r["kinds"]:
            step, f, cls = k["kind"]
            if k["new"]:
                out.append("  🆕 NEW  %s · %s · %s%s" % (step, f, cls, _flake(f, flakes)))
            else:
                out.append("  · seen %dx since %s  %s · %s · %s%s" % (k["runs"], k["first"][:10], step, f, cls,
                                                                     _flake(f, flakes)))
    if new_since:
        out.append("kinds first seen since %s: %d" % (new_since, len(report["new_since"])))
        for k in report["new_since"]:
            out.append("  %s  %s · %s · %s  (%s, %s; %dx)%s" % ((k["first"][:16],) + tuple(k["kind"])
                                                                + (k["repo"], k["where"], k["runs"], _flake(k["kind"][1], flakes))))
    out.append("ALERT: the newest failed run shows a new kind" if report["alert"]
               else "no alert: the newest failed run shows only kinds the archive has seen")
    return out


def gate_note(source: str, entries: list) -> Optional[dict]:
    """The in-gate read (orchestrator.py, right after a run is appended to `entries`, the whole log of `source`):
    None when the newest entry passed; else {"new": [kinds first seen here], "lines": [log lines], "alert": text,
    "key": the owner-alert key}. Flake counts come from the same log's flaky_files through flake_census.census."""
    if not entries or not isinstance(entries[-1], dict):
        return None
    last = entries[-1]
    mine = KINDS_OF[source](last)
    if not mine:
        return None
    prior: dict = {}
    for r in runs_of(entries[:-1], source):
        for k in set(r["kinds"]):
            prior[k] = prior.get(k, 0) + 1
    flakes: dict = {}
    if source == "unit":
        sightings = [{"repo": _repo(e), "file": f, "run": "route:%s" % _where(e, "unit"), "at": str(e.get("timestamp") or ""),
                      "kind": "route"} for e in entries if isinstance(e, dict)
                     for f in (e.get("flaky_files") if isinstance(e.get("flaky_files"), list) else ())]
        for files in flake_census.census(sightings).values():
            for f, s in files.items():
                flakes[f] = max(flakes.get(f, 0), s["runs"])
    where = _where(last, source)
    new = [k for k in mine if k not in prior]
    lines = []
    for k in mine:
        step, f, cls = k
        if k in prior:
            lines.append("· gate fingerprint: %s · %s · %s — seen in %d earlier failed run(s)%s"
                         % (step, f, cls, prior[k], _flake(f, flakes)))
        else:
            lines.append("🆕 %s: NEW failure kind %s · %s · %s — the archive has not seen it before%s"
                         % (RULE, step, f, cls, _flake(f, flakes)))
    if not new:
        lines.append("· gate fingerprint: every kind of this %s failure was seen before — no alert" % source)
    alert = ("%s failure at %s (%s): %d new kind(s) — %s. Seen before: %d. Read: python3 scripts/gate_fingerprint.py "
             "--latest 1" % (source, where, _repo(last), len(new), "; ".join("%s · %s · %s" % k for k in new),
                             len(mine) - len(new)))
    key = "%s:%s" % (ALERT_KIND, "|".join("%s·%s·%s" % k for k in sorted(new)))
    return {"new": new, "lines": lines, "alert": alert, "key": key}


def main(argv=None, archive: Path = ROOT / "sit-archive", logs_dir: Path = ROOT / "logs",
         repos_yaml: Path = ROOT / "config" / "repos.yaml") -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--repo", default="")
    ap.add_argument("--latest", type=int, default=5)
    ap.add_argument("--new-since", default="")
    ap.add_argument("--json", action="store_true")
    try:
        a = ap.parse_args(argv)
    except SystemExit:
        return 2
    if a.new_since and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", a.new_since):
        print("--new-since wants YYYY-MM-DD", file=sys.stderr)
        return 2
    notes: list = []
    runs = read_runs(Path(archive), notes)
    if not any(n.split(":", 1)[0] in SOURCES and not n.startswith("⚠") for n in notes):
        print("gate fingerprints: no gate record readable under %s (%s)" % (archive, "; ".join(notes)), file=sys.stderr)
        return 1
    report = judge(runs, a.latest, a.repo, a.new_since)
    if a.json:
        print(json.dumps(report, indent=1))
    else:
        print("\n".join(words(report, notes, flake_counts(archive, logs_dir, repos_yaml), a.new_since)))
    return EXIT_NEW if report["alert"] else 0


if __name__ == "__main__":
    sys.exit(main())
