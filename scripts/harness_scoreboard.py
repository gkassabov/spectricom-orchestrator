#!/usr/bin/env python3
"""[HARNESS-SCOREBOARD-1] HX-6 (harness-engineering review; George 2026-12-14 20:14 ET E-5, D-S7CORE84-06): our own
harness scoreboard — 10–20 past routes with pass/fail checks, one variable changed at a time (model, effort, CLAUDE.md
posture, worker cap), 3 attempts each; the winner on pass rate, then cost; rerun on every model change. With HX-10
(cost-weighted grading): a missed error weighs more than a false alarm, and an agent's critical-error list fails an
attempt outright. Read-only and model-free: this file builds the case library, the run plan and the score. The runner
that fires the executor for each planned attempt is NOT here (it makes model runs; local / synthetic only, a later row).

  harness_scoreboard.py cases [--repo R] [--last N] [--out F] [--json]
      [HARNESS-SCOREBOARD-CASES-1] the newest merged routes of repo R (default clinical-mp) from its orchestrator logs
      (`FINAL STATUS: passed` + `🔀 Merged <branch> → … (<base> → <head>)`, selection_replay.merged_routes, loaded by
      path), each with its base and head SHAs, its retired brief (queue/done/<stem>.md) and that brief's `#!queue`
      model / effort, and its checks: the test files the route added or modified (`git log --name-status base..head`,
      prefire.is_test_path). A route with no test file has no check and is skipped, said. Up to N cases (default 15).
  harness_scoreboard.py plan --cases F [--set k=v …] [--vary k=v1,v2 …] [--attempts 3] [--out F] [--json]
      [HARNESS-SCOREBOARD-PLAN-1] the baseline (model / effort from canon_assert's executor defaults, posture `repo`
      = the repo's own CLAUDE.md, workers `config` = as configured; --set changes it) and one variant per --vary value
      that differs from the baseline in exactly that one key; keys: model, effort, posture, workers. Each (case,
      variant, attempt) is one attempt spec: the case's base / head / brief / checks, the executor env
      (TONI_MODEL / TONI_EFFORT), the posture and worker cap. The result record a runner writes per attempt, one JSON
      line: {"attempt_id", "checks": {"passed": n, "failed": n}, "cost": number|null, "missed": [error ids],
      "false_alarms": n, "agent": name|null}.
  harness_scoreboard.py score --plan F --results F [--grading F] [--json]
      [HARNESS-SCOREBOARD-SCORE-1] per variant: attempts, passes (every check passed, at least one ran), pass rate,
      weighted error, cost; ranked: no critical miss first, then pass rate (higher), then weighted error (lower), then
      total cost (lower; unknown cost last). The winner is the top variant with no critical miss and every planned
      attempt recorded, else none, said. "RERUN DUE" when the plan's baseline model is not today's executor default
      (rerun on every model change).
      [GRADER-COST-WEIGHTS-1] HX-10: config/harness-grading.json `weights` {missed_error, false_alarm} — weighted error
      = missed_error × len(missed) + false_alarm × false_alarms; refused unless missed_error > false_alarm > 0.
      `critical_errors` {agent: [error ids]} — the per-agent hook: an attempt whose `missed` names one of its agent's
      critical errors fails outright (not a pass, whatever its checks) and its variant is marked CRITICAL and cannot
      win. Lists stay empty until each agent's HX-11 acceptance criteria (Dr K) name them.
Exit 0 done; 1 nothing to show (no case / no result); 2 usage or an unreadable / invalid input. Writes only --out.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parent.parent
REPOS_CONFIG = ROOT / "config" / "repos.yaml"
GRADING = ROOT / "config" / "harness-grading.json"
LOG_DIR = ROOT / "logs"
DONE_DIR = ROOT / "queue" / "done"
DEFAULT_REPO, DEFAULT_LAST, DEFAULT_ATTEMPTS = "clinical-mp", 15, 3
KEYS = ("model", "effort", "posture", "workers")
GIT_TIMEOUT_S = 120
_STATUS = re.compile(r"^([AMDRC])\d*\t(\S+)(?:\t(\S+))?$")


class Bad(Exception):
    """An unreadable or invalid input: exit 2, said."""


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _repo_entry(repo: str, config: Path) -> dict:
    import yaml
    try:
        data = yaml.safe_load(Path(config).read_text(encoding="utf-8")) or {}
    except (OSError, ValueError) as e:
        raise Bad("config %s unreadable (%s)" % (config, e))
    entry = (data.get("repos") or {}).get(repo)
    if not isinstance(entry, dict) or not entry.get("project_dir"):
        raise Bad("repo %r is not in %s" % (repo, config))
    return entry


def _is_test_path(path: str) -> bool:
    sys.path.insert(0, str(ROOT))
    import prefire  # the repo's own rule for a test file
    return prefire.is_test_path(path)


def _queue_header(path: Path) -> dict:
    sys.path.insert(0, str(ROOT))
    import canon_assert
    return canon_assert.queue_header(path)


def _git_log_files(project: Path, base: str, head: str) -> dict:
    """{path: last status letter} over base..head — `git log` only (rule: git under a live route)."""
    r = subprocess.run(["git", "-C", str(project), "log", "--name-status", "--format=", "--reverse",
                        "%s..%s" % (base, head)], capture_output=True, text=True, timeout=GIT_TIMEOUT_S)
    if r.returncode != 0:
        raise Bad("git log %s..%s in %s: %s" % (base, head, project, (r.stderr or "").strip()[-200:]))
    out: dict = {}
    for line in r.stdout.splitlines():
        m = _STATUS.match(line.strip())
        if not m:
            continue
        st, a, b = m.groups()
        if st in "RC" and b:
            if st == "R":
                out[a] = "D"
            out[b] = "A"
        else:
            out[a] = st
    return out


# ── cases ────────────────────────────────────────────────────────────────────────────────────────────────────────
def cases(repo: str = DEFAULT_REPO, last: int = DEFAULT_LAST, config: Path = REPOS_CONFIG, log_dir: Path = LOG_DIR,
          done_dir: Path = DONE_DIR, git_files=_git_log_files, is_test=_is_test_path) -> tuple:
    """([case], [skip line]) — newest first, at most `last` cases."""
    entry = _repo_entry(repo, config)
    project = Path(str(entry["project_dir"])).expanduser()
    sr = _load("selection_replay_hs", ROOT / "scripts" / "selection_replay.py")
    routes = sr.merged_routes(Path(log_dir) / str(entry.get("log_subdir") or repo))
    out, skipped, seen = [], [], set()
    for r in routes:
        if len(out) >= last:
            break
        if r.stem in seen:
            continue
        seen.add(r.stem)
        try:
            files = git_files(project, r.base, r.head)
        except Bad as e:
            skipped.append("%s: %s" % (r.stem, e))
            continue
        checks = sorted(p for p, st in files.items() if st in ("A", "M") and is_test(p))
        if not checks:
            skipped.append("%s: no test file added or modified — no check" % r.stem)
            continue
        brief = Path(done_dir) / ("%s.md" % r.stem)
        head = _queue_header(brief) if brief.is_file() else {}
        out.append({"case": r.stem, "repo": repo, "base": r.base, "head": r.head, "log": r.log,
                    "brief": str(brief) if brief.is_file() else None,
                    "recorded": {"model": head.get("model"), "effort": head.get("effort")}, "checks": checks})
    return out, skipped


# ── plan ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def _pairs(items: list, multi: bool) -> dict:
    out: dict = {}
    for it in items or []:
        if "=" not in it:
            raise Bad("%r is not key=value" % it)
        k, v = it.split("=", 1)
        k = k.strip()
        if k not in KEYS:
            raise Bad("unknown key %r — one of %s" % (k, ", ".join(KEYS)))
        vals = [x.strip() for x in v.split(",") if x.strip()] if multi else [v.strip()]
        if not vals:
            raise Bad("%s has no value" % k)
        out.setdefault(k, [])
        out[k] += [x for x in vals if x not in out[k]]
    return out


def baseline(sets: Optional[dict] = None) -> dict:
    sys.path.insert(0, str(ROOT))
    import canon_assert
    b = {"model": canon_assert.DEFAULT_EXECUTOR_MODEL, "effort": canon_assert.DEFAULT_EXECUTOR_EFFORT,
         "posture": "repo", "workers": "config"}
    for k, vals in (sets or {}).items():
        b[k] = vals[-1]
    return b


def variant_id(v: dict, base: dict) -> str:
    diff = [k for k in KEYS if v[k] != base[k]]
    return "baseline" if not diff else ",".join("%s=%s" % (k, v[k]) for k in diff)


def plan(case_list: list, base: dict, vary: dict, attempts: int = DEFAULT_ATTEMPTS) -> dict:
    if attempts < 1:
        raise Bad("--attempts must be at least 1")
    variants = [dict(base)]
    for k in KEYS:
        for val in vary.get(k, []):
            if val != base[k]:
                variants.append({**base, k: val})
    sys.path.insert(0, str(ROOT))
    import canon_assert
    env_key = canon_assert.EXECUTOR_ENV
    specs = []
    for c in case_list:
        for v in variants:
            vid = variant_id(v, base)
            for n in range(1, attempts + 1):
                specs.append({"attempt_id": "%s|%s|%d" % (c["case"], vid, n), "case": c["case"], "variant": vid,
                              "attempt": n, "repo": c.get("repo"), "base": c["base"], "head": c["head"],
                              "brief": c.get("brief"), "checks": c["checks"],
                              "env": {env_key["model"]: v["model"], env_key["effort"]: v["effort"]},
                              "posture": v["posture"], "workers": v["workers"]})
    return {"made_at": datetime.now().isoformat(timespec="seconds"), "baseline": base,
            "variants": [variant_id(v, base) for v in variants], "attempts_each": attempts,
            "cases": [c["case"] for c in case_list], "specs": specs}


# ── grading + score ──────────────────────────────────────────────────────────────────────────────────────────────
def grading(path: Path = GRADING) -> dict:
    """[GRADER-COST-WEIGHTS-1] weights + per-agent critical errors, validated (missed_error > false_alarm > 0)."""
    try:
        g = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise Bad("grading %s unreadable (%s)" % (path, e))
    w = g.get("weights") if isinstance(g, dict) else None
    try:
        missed, alarm = float(w["missed_error"]), float(w["false_alarm"])
    except (TypeError, KeyError, ValueError):
        raise Bad("grading %s: weights.missed_error and weights.false_alarm must be numbers" % path)
    if not missed > alarm > 0:
        raise Bad("grading %s: a missed error must weigh more than a false alarm (> 0): %g vs %g"
                  % (path, missed, alarm))
    crit = g.get("critical_errors")
    if not isinstance(crit, dict) or not all(isinstance(v, list) for v in crit.values()):
        raise Bad("grading %s: critical_errors must be {agent: [error ids]}" % path)
    return {"missed_error": missed, "false_alarm": alarm,
            "critical_errors": {str(k): [str(x) for x in v] for k, v in crit.items()}}


def critical_errors(agent: Optional[str], g: dict) -> list:
    """The per-agent hook: the error ids that fail an attempt of `agent` outright ([] for none / unknown)."""
    return list(g["critical_errors"].get(agent or "", []))


def judge_attempt(rec: dict, g: dict) -> dict:
    ch = rec.get("checks") or {}
    passed, failed = int(ch.get("passed") or 0), int(ch.get("failed") or 0)
    missed = [str(x) for x in rec.get("missed") or []]
    alarms = int(rec.get("false_alarms") or 0)
    crit = sorted(set(missed) & set(critical_errors(rec.get("agent"), g)))
    return {"pass": failed == 0 and passed > 0 and not crit, "critical": crit,
            "weighted_error": g["missed_error"] * len(missed) + g["false_alarm"] * alarms,
            "cost": rec.get("cost") if isinstance(rec.get("cost"), (int, float)) else None}


def score(plan_doc: dict, results: list, g: dict) -> dict:
    planned: dict = {}
    for s in plan_doc.get("specs") or []:
        planned.setdefault(s["variant"], set()).add(s["attempt_id"])
    by_id = {}
    for r in results:
        aid = r.get("attempt_id")
        if isinstance(aid, str) and "|" in aid:
            by_id[aid] = r
    rows = []
    for vid in plan_doc.get("variants") or []:
        ids = planned.get(vid, set())
        got = [by_id[a] for a in sorted(ids) if a in by_id]
        js = [judge_attempt(r, g) for r in got]
        costs = [j["cost"] for j in js]
        rows.append({"variant": vid, "planned": len(ids), "recorded": len(got),
                     "passes": sum(j["pass"] for j in js),
                     "pass_rate": (sum(j["pass"] for j in js) / len(got)) if got else 0.0,
                     "weighted_error": sum(j["weighted_error"] for j in js),
                     "cost": (sum(costs) if got and all(c is not None for c in costs) else None),
                     "critical": sorted({c for j in js for c in j["critical"]})})
    rows.sort(key=lambda r: (bool(r["critical"]), -r["pass_rate"], r["weighted_error"],
                             r["cost"] is None, r["cost"] or 0.0, r["variant"]))
    win = next((r["variant"] for r in rows if not r["critical"] and r["recorded"] and r["recorded"] == r["planned"]),
               None)
    sys.path.insert(0, str(ROOT))
    import canon_assert
    model = (plan_doc.get("baseline") or {}).get("model")
    rerun = None if model == canon_assert.DEFAULT_EXECUTOR_MODEL else (
        "RERUN DUE — the plan's baseline model %s is not today's executor default %s (rerun on every model change)"
        % (model, canon_assert.DEFAULT_EXECUTOR_MODEL))
    return {"rows": rows, "winner": win, "rerun": rerun,
            "weights": {"missed_error": g["missed_error"], "false_alarm": g["false_alarm"]}}


# ── CLI ──────────────────────────────────────────────────────────────────────────────────────────────────────────
def _read_json(path: str):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise Bad("%s unreadable (%s)" % (path, e))


def _read_jsonl(path: str) -> list:
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except OSError as e:
        raise Bad("%s unreadable (%s)" % (path, e))
    out = []
    for i, line in enumerate(lines, 1):
        if line.strip():
            try:
                out.append(json.loads(line))
            except ValueError:
                raise Bad("%s line %d is not JSON" % (path, i))
    return out


def _emit(doc, out: Optional[str], as_json: bool, text: str) -> None:
    if out:
        Path(out).write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
        text += "\nwritten: %s" % out
    print(json.dumps(doc, indent=1) if as_json else text)


def main(argv: Optional[list] = None) -> int:
    ap = argparse.ArgumentParser(prog="harness_scoreboard.py", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("cases")
    c.add_argument("--repo", default=DEFAULT_REPO)
    c.add_argument("--last", type=int, default=DEFAULT_LAST)
    p = sub.add_parser("plan")
    p.add_argument("--cases", required=True)
    p.add_argument("--set", action="append", default=[])
    p.add_argument("--vary", action="append", default=[])
    p.add_argument("--attempts", type=int, default=DEFAULT_ATTEMPTS)
    s = sub.add_parser("score")
    s.add_argument("--plan", required=True)
    s.add_argument("--results", required=True)
    s.add_argument("--grading", default=str(GRADING))
    for x in (c, p, s):
        x.add_argument("--out", default=None)
        x.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "cases":
            got, skipped = cases(a.repo, a.last, REPOS_CONFIG, LOG_DIR, DONE_DIR)
            doc = {"repo": a.repo, "made_at": datetime.now().isoformat(timespec="seconds"), "cases": got,
                   "skipped": skipped}
            text = "\n".join(["HARNESS SCOREBOARD — cases (%s, newest first): %d, skipped %d"
                              % (a.repo, len(got), len(skipped))]
                             + ["  %s  %s→%s  %d check(s)  recorded %s/%s" % (k["case"], k["base"][:8], k["head"][:8],
                                len(k["checks"]), k["recorded"]["model"], k["recorded"]["effort"]) for k in got]
                             + ["  skipped %s" % x for x in skipped])
            _emit(doc, a.out, a.json, text)
            return 0 if got else 1
        if a.cmd == "plan":
            cdoc = _read_json(a.cases)
            clist = cdoc.get("cases") if isinstance(cdoc, dict) else None
            if not clist:
                raise Bad("%s holds no case" % a.cases)
            doc = plan(clist, baseline(_pairs(a.set, False)), _pairs(a.vary, True), a.attempts)
            text = ("HARNESS SCOREBOARD — plan: %d case(s) × %d variant(s) × %d attempt(s) = %d attempts (no run here)\n"
                    "  baseline %s\n" % (len(doc["cases"]), len(doc["variants"]), a.attempts, len(doc["specs"]),
                                         json.dumps(doc["baseline"]))
                    + "\n".join("  variant %s" % v for v in doc["variants"]))
            _emit(doc, a.out, a.json, text)
            return 0
        doc = score(_read_json(a.plan), _read_jsonl(a.results), grading(Path(a.grading)))
        if not any(r["recorded"] for r in doc["rows"]):
            print("HARNESS SCOREBOARD — score: no result matches the plan's attempts")
            return 1
        text = "\n".join(["HARNESS SCOREBOARD — score (weights missed %g · false alarm %g)"
                          % (doc["weights"]["missed_error"], doc["weights"]["false_alarm"])]
                         + ["  %-40s %d/%d recorded · pass %d (%.0f%%) · weighted error %g · cost %s%s"
                            % (r["variant"], r["recorded"], r["planned"], r["passes"], 100 * r["pass_rate"],
                               r["weighted_error"], "unknown" if r["cost"] is None else "%g" % r["cost"],
                               " · CRITICAL %s" % ",".join(r["critical"]) if r["critical"] else "")
                            for r in doc["rows"]]
                         + ["  winner: %s" % (doc["winner"] or "none — no variant without a critical miss has every "
                                                              "planned attempt recorded")]
                         + ([doc["rerun"]] if doc["rerun"] else []))
        _emit(doc, a.out, a.json, text)
        return 0
    except Bad as e:
        print("✗ %s" % e, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
