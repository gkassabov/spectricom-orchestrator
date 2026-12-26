#!/usr/bin/env python3
# filename: scripts/lane_bootstrap.py
"""[LANE-BOOTSTRAP-1] Set up an authoring lane's folder from templates — replaces the per-lane hand copy.

  python3 scripts/lane_bootstrap.py <session> <lane> <repo> [--stem STEM] [--rows N] [--kind python|node]
                                    [--root DIR] [--config C] [--heavy-lock PATH] [--no-copies] [--orch-dir D]

Why (S7-CORE-91 Lane OE; D-S7CORE90-03, George 2026-12-19 14:52 ET "yes"; L-899): every lane rebuilt the same scripts
by hand from the last lane's folder (lane-L2 copied lane-VS2, which copied lane-L1, …: log.sh, hleg.sh / legrun.sh,
setup.sh, leg.sh, patch.sh, rebase.sh, finish.sh, route.json) and re-read the rules to do it — fixed cost on every
bundle (one 3-brief bundle ≈ 630K lane tokens). This makes them in one call and prints the lane card.

  <session>  `s7core91` or `S7-CORE-91` → the folder <root>/s7core91 (root default ~/_eos)
  <lane>     `OE` or `lane-OE` → <session dir>/lane-OE; dry copies <session dir>/dry/oe and dry/oebase
  <repo>     a repo of config/repos.yaml (its project_dir and merge_target); kind node when the repo has a
             package.json, else python (--kind overrides) — it picks the leg.sh template
Writes into the lane folder, from scripts/lane_templates/: log.sh (lane log + session log, ET, "Lane <X> —"),
launch.sh, legrun.sh (the heavy-leg runner under heavy.lock + STOP / full gate / nightly / load waits), setup.sh (git-archive
copies of the merge target: work + pristine base), leg.sh (compile / red / green / pinset / pins), patch.sh, rebase.sh,
finish.sh (finish_route.py --dry, then --no-legs; a third full attempt refused), then route.json (the finisher's spec:
brief, draft, rows, patch, legs, pin_leg, stop marker, stage log, base) and lane-log.md's first line + one session-log
line. A file that exists is never overwritten (said: "kept"), so a re-run only fills what is missing. Unless
--no-copies, setup.sh runs once (the dry copies at the current merge target; base.txt). Last, the lane card
(scripts/lane_card.md) is printed.
Refusals (nothing written): a STOP marker in the session folder (exit 20); an unknown repo or a bad name (exit 2).
A setup.sh that fails is exit 1 after the scripts were written (said). Read-only on every repo: `git rev-parse` and
`git archive` of the merge target, and `git ls-files` (BOOTSTRAP-AGENTGATE-LEG-1), only.
[BOOTSTRAP-AGENTGATE-LEG-1] S7-CORE-91 Lane OE3b (Q-91-3, George 2026-12-20 21:02 ET; RA-3: only adds a leg and a
line): route.json had four legs on every repo, so on clinical-mp a lane wrote {LEG:agentgate} for prefire's DRYWHEN
run (`dry_required_runs_when`: agent-gate tests when a patch touches src/lib, src/daemon or server) with no such leg —
KB 12-20 21:46 and SIM6 14:40 (rows minted, step 7 refused), then SIM7 / SIM8 added it by hand. Now each DRYWHEN run
of the repo becomes a leg named from the run (`agent-gate tests (…)` → `agentgate`): `leg.sh pins <the tracked test
files matching its pattern>` (`git ls-files`, read-only), before pinset; a run with no matching file is a ⚠ line and
no leg. After route.json is written or kept, one line per DRYWHEN run says whether the leg set covers it (⚠ when not).
A repo with no `dry_required_runs_when` keeps the four legs, nothing said.
[FINISH-SHORT-PATH-1] S7-CORE-94 (D-S7CORE93-02): route.json asks for the short pre-queue path (`"pre_queue": "short"`);
scripts/pre_queue.py grants it to every route it can read (D-S7CORE98-09: no older test before the queue, on any route).
"""
import argparse
import json
import os
import re
import stat
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional

import yaml

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
TEMPLATES = HERE / "lane_templates"
CARD = HERE / "lane_card.md"
REPOS_CONFIG = ROOT / "config" / "repos.yaml"
ROOT_DEFAULT = Path(os.path.expanduser("~/_eos"))
HEAVY_LOCK_DEFAULT = os.environ.get("HEAVY_LOCK") or os.path.expanduser("~/_eos/s7core59/heavy.lock")
EXIT_OK, EXIT_SETUP, EXIT_USAGE, EXIT_STOP = 0, 1, 2, 20
SCRIPTS = ("log.sh", "launch.sh", "legrun.sh", "setup.sh", "leg.sh", "patch.sh", "rebase.sh", "finish.sh")
_PLACEHOLDER = re.compile(r"@@[A-Z_]+@@")
_SESSION = re.compile(r"^[a-z][a-z0-9]*$")
_LANE = re.compile(r"^[A-Za-z0-9]{1,12}$")
_STEM = re.compile(r"^[a-z0-9][a-z0-9-]*$")
DRYWHEN_KEY = "dry_required_runs_when"          # [BOOTSTRAP-AGENTGATE-LEG-1] == prefire.DRYWHEN_KEY (test-asserted)
# a test file, as prefire's PIN judge and finish_route's run_leg read one (== finish_route._TEST_FILE, test-asserted)
_TEST_FILE = re.compile(r"(?:^|/)(?:test_[^/]*\.py|[^/]*_test\.py|[^/]*\.(?:test|spec)\.[cm]?[jt]sx?)$")


def session_name(s: str) -> str:
    """`S7-CORE-91` / `s7core91` → `s7core91`."""
    return re.sub(r"[^a-z0-9]", "", s.lower())


def lane_name(s: str) -> str:
    """`lane-OE` / `OE` → `OE`."""
    return re.sub(r"^lane-", "", s)


def repo_entry(config: Path, repo: str) -> Optional[dict]:
    try:
        repos = (yaml.safe_load(Path(config).read_text(encoding="utf-8")) or {}).get("repos") or {}
    except (OSError, yaml.YAMLError):
        return None
    r = repos.get(repo)
    return r if isinstance(r, dict) and r.get("project_dir") else None


def values(session: str, lane: str, repo: str, entry: dict, root: Path, kind: str, heavy_lock: str,
           stem: Optional[str], orch_dir: Path = ROOT) -> dict:
    sdir = Path(root) / session
    ldir = sdir / f"lane-{lane}"
    low = lane.lower()
    slug = stem or f"{low}-bundle-1"
    return {"SESSION": session, "SESSION_DIR": str(sdir), "LANE_ID": f"lane{lane}", "LANE_NAME": f"Lane {lane}",
            "LANE_DIR": str(ldir), "DRY": str(sdir / "dry" / low), "BASE_DRY": str(sdir / "dry" / f"{low}base"),
            "REPO": repo, "PROJECT_DIR": str(entry["project_dir"]), "TARGET": str(entry.get("merge_target") or "main"),
            "ORCH_DIR": str(orch_dir), "HEAVY_LOCK": heavy_lock, "PATCH": str(sdir / "patches" / f"{slug}.patch"),
            "KIND": kind, "STEM": slug}


def fill(text: str, v: dict) -> str:
    """Every @@NAME@@ replaced; a name with no value is an error (KeyError) — never a half-filled script."""
    return _PLACEHOLDER.sub(lambda m: v[m.group(0).strip("@")], text)


def template_for(name: str, kind: str) -> Path:
    return TEMPLATES / (f"leg-{kind}.sh.tmpl" if name == "leg.sh" else f"{name}.tmpl")


def drywhen_leg_name(run_name: str) -> str:
    """[BOOTSTRAP-AGENTGATE-LEG-1] a DRYWHEN run's leg name: `agent-gate tests (agent-write-gate-1)` → `agentgate`."""
    head = re.split(r"\s*\(", run_name.strip(), maxsplit=1)[0]
    head = re.sub(r"\s+tests?$", "", head, flags=re.IGNORECASE)
    return re.sub(r"[^a-z0-9]", "", head.lower())


def drywhen_runs(entry: dict) -> list:
    """[BOOTSTRAP-AGENTGATE-LEG-1] the repo's `dry_required_runs_when` (what prefire's DRYWHEN demands), [] if none."""
    runs = entry.get(DRYWHEN_KEY)
    return runs if isinstance(runs, list) else []


def drywhen_legs(entry: dict, lane_dir: str, listing: list) -> tuple:
    """[BOOTSTRAP-AGENTGATE-LEG-1] (legs, lines): one `leg.sh pins <files>` leg per DRYWHEN run, on the tracked test
    files matching its pattern (`listing`: the repo's `git ls-files`); a run with no such file, or malformed, is a ⚠
    line and no leg."""
    legs, lines = [], []
    for r in drywhen_runs(entry):
        name = r.get("name") if isinstance(r, dict) else None
        try:
            pat = re.compile(r["pattern"], re.IGNORECASE)
            leg = drywhen_leg_name(name)
            if not leg:
                raise ValueError("no leg name")
        except (TypeError, KeyError, ValueError, re.error) as e:
            lines.append(f"⚠ repos.yaml {DRYWHEN_KEY} entry {r!r} unreadable ({e}) — no leg made; add it by hand")
            continue
        files = sorted(f for f in listing if _TEST_FILE.search(f) and pat.search(f))
        if not files:
            lines.append(f"⚠ prefire's DRYWHEN `{name}` (/{r['pattern']}/) matches no tracked test file — no leg "
                         f"made; add a `{leg}` leg to route.json by hand")
            continue
        legs.append({"name": leg, "cmd": f"bash {lane_dir}/leg.sh pins {' '.join(files)}", "timeout_s": 7200})
    return legs, lines


def leg_set_lines(spec: dict, entry: dict, repo: str) -> list:
    """[BOOTSTRAP-AGENTGATE-LEG-1] the route.json leg set against what prefire demands of the repo: one line per
    DRYWHEN run — covered by its leg, or ⚠ missing (a kept route.json is read as it is)."""
    have = {l.get("name") for l in spec.get("legs") or [] if isinstance(l, dict)}
    out = []
    for r in drywhen_runs(entry):
        if not isinstance(r, dict) or not r.get("name"):
            continue
        leg = drywhen_leg_name(r["name"])
        paths = ", ".join(r.get("paths") or [])
        if leg in have:
            out.append(f"· legs vs prefire: DRYWHEN `{r['name']}` ({repo}, a patch under {paths}) → leg `{leg}`; "
                       f"write its DRY RUN line with {{LEG:{leg}}}")
        else:
            out.append(f"⚠ legs vs prefire: route.json has no leg `{leg}` for DRYWHEN `{r['name']}` ({repo}, a patch "
                       f"under {paths}) — add it before any finish, or the finisher refuses {{LEG:{leg}}}")
    return out


def route_spec(v: dict, rows: int, base: str, extra_legs: tuple = ()) -> dict:
    """The finisher's spec (scripts/finish_route.py) for this lane; the lane fills brief.draft.md and row-N.txt.
    `extra_legs` (BOOTSTRAP-AGENTGATE-LEG-1: the repo's DRYWHEN legs) go before pinset."""
    w, d = v["LANE_DIR"], v["DRY"]
    legs = [{"name": "compile", "cmd": f"bash {w}/leg.sh compile", "timeout_s": 7200},
            {"name": "red", "cmd": f"bash {w}/leg.sh red", "expect": "fail", "timeout_s": 7200},
            {"name": "green", "cmd": f"bash {w}/leg.sh green", "timeout_s": 7200},
            *[dict(l) for l in extra_legs],
            {"name": "pinset", "cmd": f"bash {w}/leg.sh pinset", "timeout_s": 7200}]
    pin = {"cmd": f"bash -c 'bash {w}/leg.sh pins {{FILES}}'", "cwd": d}
    spec = {"brief": f"{v['STEM']}.md", "draft": f"{w}/brief.draft.md",
            "rows": [f"{w}/row-{i}.txt" for i in range(1, rows + 1)], "patch": v["PATCH"],
            "briefs_dir": f"{v['SESSION_DIR']}/briefs", "by": f"{v['SESSION']} {v['LANE_NAME']} (lane_bootstrap.py)",
            "lane": f"lane-{v['LANE_ID'][4:]}", "work": f"{w}/finish", "orch_dir": v["ORCH_DIR"],
            "stop_markers": [f"{v['SESSION_DIR']}/STOP"], "stage_log": f"{v['SESSION_DIR']}/finish-stages.jsonl",
            "base": base, "preview": True, "pre_queue": "short", "max_wait_s": 3600, "legs": legs,
            "ran": f"{w}/pinset.txt", "ran_leg": "pinset", "pin_leg": pin}
    if v["KIND"] == "node":
        spec["run_leg"] = dict(pin, timeout_s=7200)
    return spec


def _stamp(fmt: str) -> str:
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("America/New_York")).strftime(fmt)
    except Exception:                               # noqa: BLE001 — no tz database: the box's local time, said by %Z
        return datetime.now().astimezone().strftime(fmt)


def bootstrap(session: str, lane: str, repo: str, *, root: Path = ROOT_DEFAULT, config: Path = REPOS_CONFIG,
              kind: Optional[str] = None, heavy_lock: str = HEAVY_LOCK_DEFAULT, stem: Optional[str] = None,
              rows: int = 3, copies: bool = True, orch_dir: Path = ROOT, say=print) -> int:
    session, lane = session_name(session), lane_name(lane)
    if not _SESSION.match(session) or not _LANE.match(lane) or (stem and not _STEM.match(stem)) or not 1 <= rows <= 6:
        say(f"✗ bad name: session {session!r}, lane {lane!r}, stem {stem!r}, rows {rows} (rows 1–6)")
        return EXIT_USAGE
    entry = repo_entry(config, repo)
    if entry is None:
        say(f"✗ repo {repo!r} is not in {config} (repos: … project_dir)")
        return EXIT_USAGE
    sdir = Path(root) / session
    if (sdir / "STOP").exists():
        say(f"✗ STOP marker present ({sdir / 'STOP'}) — nothing written")
        return EXIT_STOP
    kind = kind or ("node" if (Path(entry["project_dir"]) / "package.json").exists() else "python")
    v = values(session, lane, repo, entry, Path(root), kind, heavy_lock, stem, Path(orch_dir))
    ldir = Path(v["LANE_DIR"])
    ldir.mkdir(parents=True, exist_ok=True)
    made, kept = [], []
    for name in SCRIPTS:
        dst = ldir / name
        if dst.exists():
            kept.append(name)
            continue
        dst.write_text(fill(template_for(name, kind).read_text(encoding="utf-8"), v), encoding="utf-8")
        dst.chmod(dst.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP)
        made.append(name)
    rc = EXIT_OK
    if copies:
        p = subprocess.run(["bash", str(ldir / "setup.sh")], capture_output=True, text=True)
        if p.returncode != 0:
            say(f"✗ setup.sh exit {p.returncode}: {(p.stderr or p.stdout).strip()[-300:]}")
            rc = EXIT_SETUP
        else:
            say(f"· dry copies at {v['TARGET']}: {v['DRY']} + {v['BASE_DRY']}")
    base = ""
    bt = ldir / "base.txt"
    if bt.exists():
        base = bt.read_text(encoding="utf-8").strip()
    else:
        try:
            base = subprocess.run(["git", "-C", v["PROJECT_DIR"], "rev-parse", v["TARGET"]], capture_output=True,
                                  text=True, timeout=60).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            base = ""
    rj = ldir / "route.json"
    notes = []
    if rj.exists():
        kept.append("route.json")
    else:
        listing = []                                            # [BOOTSTRAP-AGENTGATE-LEG-1] read-only ls-files
        if drywhen_runs(entry):
            try:
                listing = subprocess.run(["git", "-C", v["PROJECT_DIR"], "ls-files"], capture_output=True, text=True,
                                         timeout=60).stdout.split()
            except (OSError, subprocess.SubprocessError):
                listing = []
        extra, notes = drywhen_legs(entry, v["LANE_DIR"], listing)
        rj.write_text(json.dumps(route_spec(v, rows, base, tuple(extra)), indent=1) + "\n", encoding="utf-8")
        made.append("route.json")
    try:
        spec_now = json.loads(rj.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        spec_now = {}
    notes += leg_set_lines(spec_now, entry, repo)
    log = ldir / "lane-log.md"
    if not log.exists():
        log.write_text(f"- {_stamp('%Y-%m-%d %H:%M:%S %Z')} — bootstrap (lane_bootstrap.py): {repo} {kind}, "
                       f"base {base[:8] or '?'}, made {', '.join(made) or 'nothing'}\n", encoding="utf-8")
        made.append("lane-log.md")
        with open(sdir / "session-log.md", "a", encoding="utf-8") as f:
            f.write(f"- {_stamp('%H:%M')} ET {v['LANE_NAME']} — bootstrapped {ldir} ({repo}, {kind}, base "
                    f"{base[:8] or '?'})\n")
    say(f"lane {v['LANE_NAME']} → {ldir} · repo {repo} ({kind}) · base {base[:8] or '?'}")
    say(f"made: {', '.join(made) or 'nothing'}" + (f" · kept (exists): {', '.join(kept)}" if kept else ""))
    for line in notes:                                          # [BOOTSTRAP-AGENTGATE-LEG-1]
        say(line)
    say(f"next: fill NEW / SRC in leg.sh, write brief.draft.md + row-1..{rows}.txt, edit in {v['DRY']}, "
        f"bash patch.sh, bash finish.sh dry, then bash finish.sh full")
    try:
        card = CARD.read_text(encoding="utf-8")
        for p in card_missing(card, Path(orch_dir)):            # [LANE-CARD-PATHS-1] said before the card (it stays last)
            say(f"⚠ lane card names {p} — not found under {orch_dir} (nor a lane script)")
        say("\n" + card.rstrip())
    except OSError as e:
        say(f"⚠ lane card unreadable ({CARD}): {e}")
    return rc


_CARD_PATH = re.compile(r"(?<![\w./-])((?:[\w.-]+/)*[\w-]+\.(?:py|sh|md|ya?ml|json))(?![\w/-])")


def card_missing(card: str, orch_dir: Path) -> list:
    """[LANE-CARD-PATHS-1] every file the card names that does not exist: a path with a folder from the orchestrator
    root; a bare name at the orchestrator root, or as a lane script (SCRIPTS, route.json), or written elsewhere in the
    card with its folder (`finish_route.py` ↔ `scripts/finish_route.py`)."""
    names = sorted(set(_CARD_PATH.findall(card)))
    full = {n.rsplit("/", 1)[-1] for n in names if "/" in n and (Path(orch_dir) / n).exists()}
    out = []
    for n in names:
        if "/" in n:
            ok = (Path(orch_dir) / n).exists()
        else:
            ok = (Path(orch_dir) / n).exists() or n in SCRIPTS or n == "route.json" or n in full
        if not ok:
            out.append(n)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="lane_bootstrap.py", description=__doc__.split("\n")[0])
    ap.add_argument("session")
    ap.add_argument("lane")
    ap.add_argument("repo")
    ap.add_argument("--stem", help="route slug for the brief / patch names (default <lane>-bundle-1)")
    ap.add_argument("--rows", type=int, default=3)
    ap.add_argument("--kind", choices=("python", "node"))
    ap.add_argument("--root", default=str(ROOT_DEFAULT))
    ap.add_argument("--config", default=str(REPOS_CONFIG))
    ap.add_argument("--heavy-lock", default=HEAVY_LOCK_DEFAULT)
    ap.add_argument("--no-copies", action="store_true", help="write the scripts only; do not run setup.sh")
    ap.add_argument("--orch-dir", default=str(ROOT),
                    help="the orchestrator checkout the lane scripts call (its heavy-leg runner, queue daemon, finisher)")
    a = ap.parse_args(argv)
    return bootstrap(a.session, a.lane, a.repo, root=Path(a.root), config=Path(a.config), kind=a.kind,
                     heavy_lock=a.heavy_lock, stem=a.stem, rows=a.rows, copies=not a.no_copies,
                     orch_dir=Path(a.orch_dir))


if __name__ == "__main__":
    sys.exit(main())
