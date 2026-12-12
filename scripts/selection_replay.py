#!/usr/bin/env python3
"""[ORCH-SELECTION-REPLAY-LITE-1] an ORCH patch that changes the gate's test selection is replayed, selection only.

Authors backlog 1498 ORCH-SELECTION-REPLAY-1 (retro 12-04→12-11 §6 fix 5 / §13 GUARDS-CLOSE; L-727; Roadmap v2-126
§4DD Inc 4 AC-GC-4; George 2026-12-11 "agree with recom"; RA-3: only adds a check). 1053 (two-hop) and the literal
read grew clinical-mp's unit related set by +1811 files (1275: related 1969/2755) and three clinical gates timed out
(2.0 h) before 1283 capped it. Nothing measured the new selection before it merged.

What it does (called by prefire.py --enqueue for a meta-fire brief; the CLI below for a lane's dry run):
  1. the patch(es) the brief names are applied to a `git archive` of the orchestrator's merge target (tmp dir);
  2. the selection code is compared at both sides: every top-level name orchestrator.py's `_unit_scope` and
     `_sit_related_files` reach (the gate's two related-set deciders, followed through the module), and every
     config/repos.yaml clinical-mp key that code reads by name. Nothing differs ⇒ not applicable, said;
  3. else the last three merged clinical-mp routes are read from their orchestrator logs (`FINAL STATUS: passed` and
     the `🔀 Merged <branch> → main (<base> → <head>)` line), a `git clone --shared --no-checkout` of clinical-mp is
     checked out at each merge head, and the related sets the merge target's code and the patched code pick for that
     route's diff are counted — each side in its own python process importing its own orchestrator.py. NO test runs:
     the suite is the tracked test files (git ls-files), the same list for both sides;
  4. a route whose unit or SIT related set more than doubles (judged against at least FLOOR files) or grows by more
     than CAP files (the literal-expansion cap's number) refuses the brief, one line per route and leg.
A replay that cannot run refuses (fails closed). Read-only on every live checkout: the clinical-mp clone shares its
objects, the orchestrator side is an archive; the tmp dir is removed. Off: PREFIRE_SELECTION_REPLAY=off (prefire's).

CLI:  selection_replay.py judge <patch> [<patch> …]   exit 0 pass / not applicable, 1 refused, 2 cannot judge
      selection_replay.py count --side D --tree T --base B --head H   (internal: one side's counts, one JSON line)
"""
from __future__ import annotations

import ast
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path
from typing import NamedTuple, Optional

import yaml

RULE = "SELECTION-REPLAY"
OFF_ENV = "PREFIRE_SELECTION_REPLAY"
TARGET_REPO = "clinical-mp"
ROUTES = 3                      # the last three merged clinical-mp routes
FACTOR = 2                      # more than double ⇒ refused …
FLOOR = 5                       # … judged against at least 5 files (0 → 3 is no doubling worth a refusal)
CAP = 150                       # more than +150 files ⇒ refused (unit_related_literal_max_files' number)
ROOTS = ("_unit_scope", "_sit_related_files")
STOP = frozenset({"_unit_listing", "log", "log_file", "setup_logging"})   # the listing is replaced in the replay
WATCHED = ("orchestrator.py", "config/repos.yaml")
SIT_ROOT = "sit/"               # clinical-mp's SIT suite (vitest.sit.config.ts includes sit/integration/**)
SCAN_LOGS = 200                 # newest orchestrator logs read for merged routes
COUNT_TIMEOUT_S = 600
GIT_TIMEOUT_S = 300
_DIFF_GIT = re.compile(r'^diff --git a/(\S+) b/(\S+)$', re.MULTILINE)
_LOG_TS = re.compile(r'-(\d{8}-\d{6})\.log$')
_MERGED = re.compile(r'🔀 Merged (\S+) → \S+ \(([0-9a-f]{7,40}) → ([0-9a-f]{7,40})\)')
_RECORDED = re.compile(r'🎯 Unit gate: related (\d+)/(\d+) files')
HEAD = "SELECT ❌ %s — " % RULE
RECOVERY = ("Recovery: narrow the selection change until the last three clinical-mp routes keep their sets (L-727: "
            "1053 / 1275, +1811 files, three timed-out gates), or %s=off with the reason under the brief's George go "
            "line" % OFF_ENV)


class ReplayError(Exception):
    """The replay could not run — the brief is refused (fails closed)."""


class Route(NamedTuple):   # a NamedTuple: prefire loads this file by path, unregistered
    stem: str
    branch: str
    base: str
    head: str
    log: str
    recorded: Optional[str] = None


# ── what the selection code is ───────────────────────────────────────────────────────────────────────────────────
def _top_level(mod: ast.Module) -> dict:
    """{name: [nodes]} — every top-level def, class and assignment by the names it binds."""
    out: dict = {}
    for node in mod.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            out.setdefault(node.name, []).append(node)
        elif isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            for t in (node.targets if isinstance(node, ast.Assign) else [node.target]):
                for n in ast.walk(t):
                    if isinstance(n, ast.Name):
                        out.setdefault(n.id, []).append(node)
    return out


def selection_closure(src: str) -> dict:
    """{name: ast dump} of ROOTS and every top-level name they reach (STOP names aside); a missing root dumps ''."""
    top = _top_level(ast.parse(src))
    seen: dict = {}
    todo = list(ROOTS)
    while todo:
        name = todo.pop()
        if name in seen or name in STOP:
            continue
        nodes = top.get(name, [])
        seen[name] = "\n".join(ast.dump(n) for n in nodes)
        for node in nodes:
            for n in ast.walk(node):
                if isinstance(n, ast.Name) and n.id in top and n.id not in seen:
                    todo.append(n.id)
    return seen


def _closure_strings(src: str) -> set:
    top = _top_level(ast.parse(src))
    names = selection_closure(src)
    return {n.value for name in names for node in top.get(name, []) for n in ast.walk(node)
            if isinstance(n, ast.Constant) and isinstance(n.value, str)}


def changed_selection(old_src: str, new_src: str, old_entry: dict, new_entry: dict) -> list:
    """The selection names and repos.yaml keys that differ between the two sides, sorted."""
    a, b = selection_closure(old_src), selection_closure(new_src)
    out = [n for n in sorted(set(a) | set(b)) if a.get(n) != b.get(n)]
    keys = (_closure_strings(old_src) | _closure_strings(new_src)) & (set(old_entry) | set(new_entry))
    out += ["repos.yaml %s.%s" % (TARGET_REPO, k) for k in sorted(keys) if old_entry.get(k) != new_entry.get(k)]
    return out


def growth_problem(old: int, new: int) -> Optional[str]:
    """Why `old` → `new` related files is refused, or None."""
    if new > FACTOR * max(old, FLOOR):
        return "more than doubles (> %d × max(%d, %d))" % (FACTOR, old, FLOOR)
    if new - old > CAP:
        return "+%d files > the %d-file cap" % (new - old, CAP)
    return None


# ── which routes ──────────────────────────────────────────────────────────────────────────────────────────────────
def merged_routes(log_dir: Path, scan: int = SCAN_LOGS) -> list:
    """The merged clinical-mp routes, newest first, from `orch-<stem>-<YYYYmmdd-HHMMSS>.log` files that say
    `FINAL STATUS: passed` and name their merge."""
    logs = sorted((p for p in Path(log_dir).glob("orch-*.log") if _LOG_TS.search(p.name)),
                  key=lambda p: _LOG_TS.search(p.name).group(1), reverse=True)
    out = []
    for p in logs[:scan]:
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        merges = _MERGED.findall(text)
        if "FINAL STATUS: passed" not in text or not merges:
            continue
        branch, base, head = merges[-1]
        rec = _RECORDED.findall(text)
        out.append(Route(stem=_LOG_TS.sub("", p.name)[len("orch-"):], branch=branch, base=base, head=head,
                         log=p.name, recorded=("%s/%s" % rec[-1]) if rec else None))
    return out


# ── the two trees ─────────────────────────────────────────────────────────────────────────────────────────────────
def _git(*args: str, cwd: Optional[Path] = None, check: bool = True) -> subprocess.CompletedProcess:
    r = subprocess.run(["git", *args], capture_output=True, cwd=str(cwd) if cwd else None, timeout=GIT_TIMEOUT_S)
    if check and r.returncode != 0:
        raise ReplayError("git %s exit %d: %s" % (" ".join(args[:4]), r.returncode,
                                                  r.stderr.decode("utf-8", "replace").strip()[-200:]))
    return r


def _archive(project: Path, ref: str, dest: Path) -> None:
    r = _git("-C", str(project), "archive", "--format=tar", ref)
    dest.mkdir(parents=True)
    with tarfile.open(fileobj=io.BytesIO(r.stdout)) as t:
        if hasattr(tarfile, "data_filter"):
            t.extractall(dest, filter="data")
        else:   # pragma: no cover — python < 3.12
            t.extractall(dest)


def _apply(dest: Path, patch_texts: list, tmp: Path) -> list:
    """Apply each patch at `dest` in order; one already in (it reverses cleanly) is skipped, said."""
    said = []
    for i, text in enumerate(patch_texts):
        p = tmp / ("patch-%d.patch" % i)
        p.write_text(text if text.endswith("\n") else text + "\n", encoding="utf-8")
        if _git("apply", "--check", str(p), cwd=dest, check=False).returncode == 0:
            _git("apply", str(p), cwd=dest)
        elif _git("apply", "-R", "--check", str(p), cwd=dest, check=False).returncode == 0:
            said.append("patch %d already on the merge target" % (i + 1))
        else:
            raise ReplayError("patch %d does not apply at the merge target (enqueue it once the route it depends on "
                              "has merged)" % (i + 1))
    return said


def _clinical_entry(side: Path) -> dict:
    try:
        repos = (yaml.safe_load((side / "config" / "repos.yaml").read_text(encoding="utf-8")) or {}).get("repos")
    except (OSError, yaml.YAMLError):
        return {}
    entry = repos.get(TARGET_REPO) if isinstance(repos, dict) else None
    return entry if isinstance(entry, dict) else {}


def _run_count(side: Path, tree: Path, base: str, head: str) -> dict:
    cmd = [sys.executable, str(Path(__file__).resolve()), "count", "--side", str(side), "--tree", str(tree),
           "--base", base, "--head", head]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, cwd=str(side), timeout=COUNT_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        raise ReplayError("the %s side's count took over %d s" % (side.name, COUNT_TIMEOUT_S))
    last = (r.stdout or "").strip().splitlines()[-1:] or [""]
    try:
        got = json.loads(last[0])
    except ValueError:
        got = None
    if r.returncode != 0 or not isinstance(got, dict) or "unit" not in got:
        raise ReplayError("the %s side's selection code did not count (exit %d: %s)"
                          % (side.name, r.returncode, ((r.stderr or r.stdout or "").strip()[-300:]) or "no output"))
    return got


def judge(patch_texts: list, orch_project: Path, merge_target: str, clinical_project: Path, log_dir: Path,
          routes: int = ROUTES) -> tuple:
    """(problems, said). problems are 'SELECT ❌ SELECTION-REPLAY — …' lines; said is the pass line (None on a
    refusal)."""
    touched = {m[1] for t in patch_texts for m in _DIFF_GIT.findall(t)} | {
        m[0] for t in patch_texts for m in _DIFF_GIT.findall(t)}
    if not touched & set(WATCHED):
        return [], "— not applicable: the patch touches neither %s" % " nor ".join(WATCHED)
    tmp = Path(tempfile.mkdtemp(prefix="selection-replay-"))
    try:
        old, new = tmp / "old", tmp / "new"
        _archive(Path(orch_project), merge_target, old)
        shutil.copytree(old, new, symlinks=True)
        notes = _apply(new, patch_texts, tmp)
        try:
            changed = changed_selection((old / "orchestrator.py").read_text(encoding="utf-8"),
                                        (new / "orchestrator.py").read_text(encoding="utf-8"),
                                        _clinical_entry(old), _clinical_entry(new))
        except (OSError, SyntaxError) as e:
            raise ReplayError("orchestrator.py does not read at both sides (%s: %s)" % (type(e).__name__, e))
        if not changed:
            return [], ("— not applicable: the patch changes no selection code (%d name(s) %s reach, compared at %s "
                        "and patched%s)" % (len(selection_closure((new / "orchestrator.py").read_text())),
                                            " / ".join(ROOTS), merge_target, "; " + "; ".join(notes) if notes else ""))
        found = merged_routes(Path(log_dir))
        cm = tmp / "cm"
        _git("clone", "-q", "--shared", "--no-checkout", str(clinical_project), str(cm))
        rows, skipped = [], []
        for r in found:
            if len(rows) >= routes:
                break
            if any(_git("-C", str(cm), "cat-file", "-e", sha + "^{commit}", check=False).returncode
                   for sha in (r.base, r.head)):
                skipped.append(r.stem)
                continue
            _git("-C", str(cm), "checkout", "-q", "-f", "--detach", r.head)
            rows.append((r, _run_count(old, cm, r.base, r.head), _run_count(new, cm, r.base, r.head)))
        if not rows:
            raise ReplayError("no merged %s route to replay in %s (%d log(s) named a merge; %d not in the repo)"
                              % (TARGET_REPO, log_dir, len(found), len(skipped)))
    except ReplayError as e:
        return [HEAD + "the replay could not run: %s — refused (fails closed). %s" % (e, RECOVERY)], None
    except (OSError, subprocess.SubprocessError) as e:
        return [HEAD + "the replay could not run (%s: %s) — refused (fails closed). %s"
                % (type(e).__name__, e, RECOVERY)], None
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    what = ", ".join(changed[:4]) + (" (+%d more)" % (len(changed) - 4) if len(changed) > 4 else "")
    problems, parts = [], []
    for r, a, b in rows:
        parts.append("%s unit %d→%d sit %d→%d" % (r.stem, a["unit"], b["unit"], a["sit"], b["sit"]))
        for leg in ("unit", "sit"):
            why = growth_problem(a[leg], b[leg])
            if why:
                problems.append(HEAD + "%s (merged %s): the %s related set goes %d → %d files under this patch's "
                                "selection code — %s (changed: %s). %s"
                                % (r.stem, r.head[:8], leg, a[leg], b[leg], why, what, RECOVERY))
    if problems:
        return problems, None
    return [], ("✅ %s — selection code changed (%s); the last %d merged %s route(s) replayed, selection only, no test "
                "run: %s%s" % (RULE, what, len(rows), TARGET_REPO, "; ".join(parts),
                               "; skipped (not in the repo): " + ", ".join(skipped) if skipped else ""))


# ── one side's counts (its own process: its own orchestrator.py) ─────────────────────────────────────────────────
def count(side: Path, tree: Path, base: str, head: str) -> dict:
    sys.path.insert(0, str(side))
    os.chdir(str(side))
    import orchestrator as o   # the side's own module
    o.set_active_repo(TARGET_REPO)
    tracked = _git("-C", str(tree), "ls-files", "-z").stdout.decode("utf-8", "replace").split("\0")
    tests = [p for p in tracked if p and o._UNIT_TEST_FILE_RE.search(p) and "node_modules/" not in p]
    unit_suite = [p for p in tests if not p.startswith(SIT_ROOT)]
    sit_suite = [p for p in tests if p.startswith(SIT_ROOT)]
    o._unit_listing = lambda repo_path, cmd: (list(unit_suite), None)   # the listing, without vitest
    paths = o.branch_changed_paths(tree, base, head)
    diff = o.BranchDiff(base=base, tip=head, paths=paths, error=None if paths is not None else "git diff failed")
    scope = o._unit_scope(tree, o.TEST_CMD, diff)
    unit = len(unit_suite) if scope.files is None else len(scope.files)
    sit_files, sit_how = o._sit_related_files(tree, o.SitPlan(files=list(sit_suite)), diff)
    sit = len(sit_suite) if sit_files is None else len(sit_files)
    return {"unit": unit, "unit_suite": len(unit_suite), "unit_how": str(scope.reason)[:300], "sit": sit,
            "sit_suite": len(sit_suite), "sit_how": str(sit_how)[:300], "changed": len(paths or ())}


def _repo_paths(config: Path) -> tuple:
    repos = (yaml.safe_load(config.read_text(encoding="utf-8")) or {}).get("repos") or {}
    orch, tgt = repos.get("orchestrator") or {}, repos.get(TARGET_REPO) or {}
    if not orch.get("project_dir") or not tgt.get("project_dir"):
        raise ReplayError("%s names no orchestrator / %s project_dir" % (config, TARGET_REPO))
    log_dir = Path(orch["project_dir"]) / "logs" / str(tgt.get("log_subdir") or TARGET_REPO)
    return Path(orch["project_dir"]), str(orch.get("merge_target") or "main"), Path(tgt["project_dir"]), log_dir


def main(argv: list) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="selection_replay.py")
    sub = ap.add_subparsers(dest="cmd", required=True)
    j = sub.add_parser("judge")
    j.add_argument("patch", nargs="+")
    j.add_argument("--config", default=str(Path(__file__).resolve().parents[1] / "config" / "repos.yaml"))
    c = sub.add_parser("count")
    for k in ("--side", "--tree", "--base", "--head"):
        c.add_argument(k, required=True)
    a = ap.parse_args(argv)
    if a.cmd == "count":
        print(json.dumps(count(Path(a.side), Path(a.tree), a.base, a.head)))
        return 0
    try:
        texts = [Path(os.path.expanduser(p)).read_text(encoding="utf-8") for p in a.patch]
        orch, target, clinical, log_dir = _repo_paths(Path(a.config))
    except (OSError, ReplayError, yaml.YAMLError) as e:
        print(HEAD + "cannot judge: %s" % e)
        return 2
    problems, said = judge(texts, orch, target, clinical, log_dir)
    for line in problems:
        print(line)
    if said:
        print(said)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
