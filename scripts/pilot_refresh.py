#!/usr/bin/env python3
"""[PILOT-REFRESH-1] Rebuild the SYNTHETIC pilot stack (:3006 app / :8116 BFF / its agentic daemon, Medplum Project
fac84705) to a clinical-mp sha in a NEW tree beside the old one, switch the three pilot units to it, health-check the
switch, and keep a one-command rollback to the build it replaced.

George 2026-12-07 14:37 ET on O-1: "o1 is too much, may be we can do this every other day or on demand". Productises
S7-CORE-76 Lane P's build-pilot.sh / switch-pilot.sh / final.sh (~/_eos/s7core76/laneP/), which rebuilt the pilot to
main ddc133ce by hand that morning.

What it touches, and nothing else:
  · a new tree  <trees_dir>/pilot-<sha>  (git archive of the sha — never the live checkout's working tree, never a
    worktree of it) with npm ci + vite build under the shared heavy.lock, and a daemon tree <daemon_trees_dir>/<sha>
    marked .pilot-refresh-daemon-tree — an existing <sha> dir it did not build, a git worktree, or the dir the DEV
    agentic daemon's launcher runs from is refused, never reused (DEPLOY-TREE-COLLISION-1; the dev daemon's trees are
    scripts/deploy_agentic.py's dev-<sha>);
  · the three pilot units spectricom-pilot-{bff,app,daemon} (the sha in their WorkingDirectory / p2-daemon.sh), each
    backed up first, restarted by unit name only.
Never: Dr K's stack (:3002 / :8112, Practitioner/824403cc), :3004 / :8114, spectricom-agentic-daemon, the queue
daemon, the live clinical-mp checkout, Vance. A unit whose exec lines name a forbidden port or id is refused.

Health check (the switch passes only if all hold): :3006/ 200 · :8116/bff/auth/me 401 · :3006/bff/auth/me 401 ·
:3006/build-info.json sha == the target sha · the pilot daemon's NEW log lines show a 'Cycle:' and no module /
resolve / syntax error. A failed check rolls back at once to the build it replaced (same health check, want = old).

Commands (exit 0 ok · 1 failed · 2 usage / precheck · 3 a guard said no · 4 another refresh holds the lock):
  plan     [--sha S] [--scheduled]        read-only: what a run would do, the guards, the live pilot's health
  run      [--sha S] [--scheduled] [--dry-run] [--force]   guards → build → switch → health (→ post-switch checks)
  build    --sha S                         build the trees only (nothing switched)
  switch   --sha S                         switch the units to a built tree (health check, auto-rollback)
  rollback                                 back to the build the last switch replaced
  health                                   the health check of the pilot as it stands (read-only)
  status   [--json]                        the pilot's build, last refresh and result in words
  precondition list|open NAME --why W [--owner O]|close NAME   owner preconditions (PILOT-REFRESH-OWNER-PRECOND-1):
                                           while one is open no refresh starts — scheduled or on demand
--scheduled = the daemon's every-other-day call: it also needs today's 02:30 nightly full gate PASS and the
cadence; its target is the sha that nightly passed. On demand the target is clinical-mp main (or --sha).
"""
import argparse
import fcntl
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import date, datetime
from pathlib import Path
from typing import Optional

ORCH_DIR = Path(__file__).resolve().parent.parent
HOME = Path.home()

DEFAULTS = {
    "repo": "~/spectricom-clinical-mp",
    "trees_dir": "~/scp-review",
    "daemon_trees_dir": "~/sca-agentic",
    "units_dir": "~/.config/systemd/user",
    "units": ["spectricom-pilot-bff", "spectricom-pilot-app", "spectricom-pilot-daemon"],
    "tree_units": ["spectricom-pilot-app", "spectricom-pilot-bff"],
    "daemon_unit": "spectricom-pilot-daemon",
    "daemon_script": "~/_eos/s7core68/pilot/p2-daemon.sh",
    "daemon_log": "~/_eos/s7core68/pilot/p2-daemon.log",
    "app_url": "http://localhost:3006",
    "bff_url": "http://localhost:8116",
    "heavy_lock": "~/_eos/s7core59/heavy.lock",
    "node_bin": "~/.nvm/versions/node/v22.22.1/bin",
    # a tester FREEZE of the pilot (Gemma 2026-12-07: ONLY the pilot's own marker — ~/scp-review/FREEZE protects Dr K's
    # :3002 review stack, which the refresh never touches)
    "freeze_markers": ["~/scp-review/FREEZE-PILOT"],
    "forbidden": [":3002", ":8112", "=3002", "=8112", ":3004", ":8114", "824403cc", "ab0def82", "Vance"],
    "unit_prefix": "spectricom-pilot-",
    "project": "fac84705-a345-4d61-91fb-4cea7cc4b2b5",
    "nightly_repo": "clinical-mp",
    "every_days": 2,
    "verify_wait_s": 90,
    "daemon_wait_s": 100,
    "history_keep": 20,
    # [DEPLOY-TREE-COLLISION-1] the DEV agentic daemon's launcher (scripts/deploy_agentic.py repoints it): read only —
    # a daemon tree it runs from is never the pilot's; [PILOT-REFRESH-AGENTIC-CHAIN-1] its pin's drift is reported
    "agentic_launcher": "~/bin/spectricom-agentic-daemon.sh",
}
DAEMON_TREE_MARKER = ".pilot-refresh-daemon-tree"   # written into every daemon tree build() makes
BAD_DAEMON_LINES = re.compile(r"Could not resolve|ERR_MODULE_NOT_FOUND|Cannot find module|SyntaxError")
SHA_RE = re.compile(r"[0-9a-f]{40}")
EXIT_OK, EXIT_FAIL, EXIT_USAGE, EXIT_GUARD, EXIT_LOCKED = 0, 1, 2, 3, 4


def config(overrides: Optional[dict] = None) -> dict:
    """DEFAULTS, then ORCH_DIR/config/pilot-refresh.json if present, then overrides; `~` expanded in paths."""
    cfg = dict(DEFAULTS)
    f = ORCH_DIR / "config" / "pilot-refresh.json"
    if f.is_file():
        cfg.update(json.loads(f.read_text(encoding="utf-8")))
    cfg.update(overrides or {})
    for k, v in list(cfg.items()):
        if isinstance(v, str) and v.startswith("~/"):
            cfg[k] = str(HOME / v[2:])
        elif isinstance(v, list):
            cfg[k] = [str(HOME / x[2:]) if isinstance(x, str) and x.startswith("~/") else x for x in v]
    return cfg


def state_dir() -> Path:
    return ORCH_DIR / "state"


def state_path() -> Path:
    return state_dir() / "pilot-refresh.json"


def running_path() -> Path:
    return state_dir() / "pilot-refresh-running.json"


def work_dir() -> Path:
    return state_dir() / "pilot-refresh"


# ── owner preconditions (PILOT-REFRESH-OWNER-PRECOND-1, L-821) ──────────────────────────────────────────────
# The 12-14 03:45 scheduled refresh ran ahead of two owner steps (the pilot backfill check, practice-agents-on),
# failed T1 at booking and rolled back unseen. An open precondition is a named owner step the next build needs:
# while one is open, blockers() refuses every refresh. Opened and closed by hand; nothing opens or closes one itself.

def preconditions_path() -> Path:
    return state_dir() / "pilot-owner-preconditions.json"


def open_preconditions() -> tuple:
    """(items, problem): the open owner preconditions, and a reason when the file exists but cannot be read
    (fail closed — an unreadable file is a blocker, never "none open")."""
    p = preconditions_path()
    if not p.exists():
        return [], None
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        items = d.get("open") if isinstance(d, dict) else None
        if not isinstance(items, list) or not all(isinstance(i, dict) and i.get("name") for i in items):
            raise ValueError("no 'open' list of named items")
        return items, None
    except (OSError, ValueError) as e:
        return [], f"owner preconditions file {p.name} unreadable ({e}) — fix or remove it"


def precondition_words(item: dict) -> str:
    return (f"owner precondition open: {item['name']} — {item.get('why') or '?'} (owner {item.get('owner') or '?'}, "
            f"since {item.get('since') or '?'}); close it with `pilot_refresh.py precondition close {item['name']}`")


def read_json(p: Path) -> dict:
    try:
        d = json.loads(Path(p).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def write_json(p: Path, d: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(d, indent=2, default=str), encoding="utf-8")
    os.replace(tmp, p)


def pid_alive(pid) -> bool:
    try:
        os.kill(int(pid), 0)
        return True
    except PermissionError:
        return True
    except (ProcessLookupError, TypeError, ValueError, OverflowError):
        return False


class Host:
    """Every effect outside the python process goes through here, so tests replace it whole."""

    def run(self, argv, cwd=None, env=None, timeout=None, stdout=None) -> subprocess.CompletedProcess:
        return subprocess.run(argv, cwd=cwd, env=env, timeout=timeout, text=True,
                              stdout=stdout if stdout is not None else subprocess.PIPE, stderr=subprocess.STDOUT)

    def http_code(self, url: str) -> str:
        try:
            with urllib.request.urlopen(urllib.request.Request(url), timeout=5) as r:
                return str(r.status)
        except urllib.error.HTTPError as e:
            return str(e.code)
        except Exception:
            return "000"

    def http_json(self, url: str) -> dict:
        try:
            with urllib.request.urlopen(urllib.request.Request(url), timeout=5) as r:
                d = json.loads(r.read().decode("utf-8", "replace"))
                return d if isinstance(d, dict) else {}
        except Exception:
            return {}

    def sleep(self, s: float) -> None:
        time.sleep(s)

    def now(self) -> datetime:
        return datetime.now()


class Log:
    def __init__(self, host: Host, sink=None):
        self.host, self.lines, self.sink = host, [], sink

    def __call__(self, msg: str) -> None:
        line = f"{self.host.now():%Y-%m-%d %H:%M:%S} {msg}"
        self.lines.append(line)
        print(line, flush=True)
        if self.sink:
            with open(self.sink, "a", encoding="utf-8") as f:
                f.write(line + "\n")


# ── what the pilot runs now ─────────────────────────────────────────────────────────────────────────────────

def unit_file(cfg: dict, unit: str) -> Path:
    return Path(cfg["units_dir"]) / f"{unit}.service"


def current_sha(cfg: dict) -> Optional[str]:
    """The sha in the app unit's WorkingDirectory (<trees_dir>/pilot-<sha>), or None."""
    try:
        text = unit_file(cfg, cfg["tree_units"][0]).read_text(encoding="utf-8")
    except OSError:
        return None
    m = re.search(r"^WorkingDirectory=.*/pilot-([0-9a-f]{40})\s*$", text, re.M)
    return m.group(1) if m else None


def tree_of(cfg: dict, sha: str) -> Path:
    return Path(cfg["trees_dir"]) / f"pilot-{sha}"


def daemon_tree_of(cfg: dict, sha: str) -> Path:
    return Path(cfg["daemon_trees_dir"]) / sha


def built_sha(tree: Path) -> Optional[str]:
    return read_json(tree / "dist" / "build-info.json").get("sha")


def _launcher_pin(cfg: dict) -> Optional[Path]:
    """The dir the dev agentic daemon's launcher `cd`s into, or None (no launcher, no cd line)."""
    try:
        text = Path(cfg.get("agentic_launcher") or "/nonexistent").read_text(encoding="utf-8")
    except OSError:
        return None
    m = re.search(r"^cd (\S+)[ \t]*$", text, re.M)
    return Path(m.group(1)) if m else None


def daemon_tree_problem(cfg: dict, sha: str) -> Optional[str]:
    """[DEPLOY-TREE-COLLISION-1] None when <daemon_trees_dir>/<sha> is absent or pilot-refresh's own daemon tree; else
    why it is not. Own = it carries DAEMON_TREE_MARKER, or (a tree built before the marker) its node_modules is the
    link build() makes to the pilot tree's. Never own: the dir the dev agentic daemon's launcher runs from, or a git
    worktree (deploy-agentic's). Measured S7-CORE-91 05:42 ET: the two shared ~/sca-agentic/<sha>."""
    a, d = daemon_tree_of(cfg, sha), tree_of(cfg, sha)
    if not a.exists() and not a.is_symlink():
        return None
    pin = _launcher_pin(cfg)
    if pin is not None and pin.resolve() == a.resolve():
        return f"{a} is the dev agentic daemon's tree ({Path(cfg['agentic_launcher']).name} runs from it)"
    if (a / ".git").exists():
        return f"{a} is a git worktree (deploy-agentic's), not a pilot-refresh daemon tree"
    if read_json(a / DAEMON_TREE_MARKER).get("sha") == sha:
        return None
    nm = a / "node_modules"
    if nm.is_symlink() and nm.resolve() == (d / "node_modules").resolve():
        return None
    return f"{a} exists but pilot-refresh did not build it (no {DAEMON_TREE_MARKER}) — refusing (move it aside)"


def unit_problems(cfg: dict) -> list:
    """Every reason the installed pilot units may not be switched: a unit outside the pilot prefix, or an exec /
    directory / environment line naming a forbidden port or id (Dr K's stack, :3004, Vance). Comments are skipped —
    the units' own comments say 'Never :3002/:8112'."""
    out = []
    files = [unit_file(cfg, u) for u in cfg["units"]] + [Path(cfg["daemon_script"])]
    for u in cfg["units"]:
        if not u.startswith(cfg["unit_prefix"]):
            out.append(f"unit {u} is not a pilot unit ({cfg['unit_prefix']}*) — refused")
    for f in files:
        try:
            lines = f.read_text(encoding="utf-8").splitlines()
        except OSError as e:
            out.append(f"{f} unreadable ({type(e).__name__})")
            continue
        for ln in lines:
            s = ln.strip()
            if not s or s.startswith("#"):
                continue
            for bad in cfg["forbidden"]:
                if bad in s:
                    out.append(f"{f.name}: a live line names {bad!r} — refused (never Dr K's stack, :3004, Vance)")
    return out


# ── guards ─────────────────────────────────────────────────────────────────────────────────────────────────

def stop_markers(orch_dir: Path = None) -> list:
    """TICK-STOP-MARKER-1's markers, read the same way: ORCH_DIR/STOP, then each ~/_eos/<session>/STOP."""
    orch_dir = orch_dir or ORCH_DIR
    found = []
    fixed = orch_dir / "STOP"
    if fixed.exists() or fixed.is_symlink():
        found.append(str(fixed))
    try:
        found += sorted(str(p) for p in (orch_dir.parent / "_eos").glob("*/STOP") if p.exists() or p.is_symlink())
    except OSError:
        pass
    return found


def nightly_verdict(cfg: dict, today: date) -> tuple:
    """(ok, sha, words): today's nightly full gate of cfg['nightly_repo'] PASSED, and the sha it passed."""
    f = state_dir() / f"full-gate-{cfg['nightly_repo']}.json"
    d = read_json(f)
    if not d:
        return False, None, f"no readable nightly result ({f.name})"
    started = str(d.get("started_at") or "")
    words = f"nightly {d.get('outcome') or '?'} {started[:16] or '?'} sha {str(d.get('sha') or '?')[:8]}"
    if d.get("trigger") != "nightly":
        return False, None, f"the last full gate was {d.get('trigger') or '?'}, not tonight's nightly ({words})"
    if started[:10] != today.isoformat():
        return False, None, f"no nightly full gate today ({words})"
    if d.get("outcome") != "PASS":
        return False, None, f"tonight's nightly is not PASS ({words}) — never refresh on a red or blocked nightly"
    if not SHA_RE.fullmatch(str(d.get("sha") or "")):
        return False, None, f"tonight's nightly names no full sha ({words})"
    return True, d["sha"], words


def blockers(cfg: dict, host: Host, scheduled: bool = False, me: Optional[int] = None) -> list:
    """Every reason a refresh may not start now. Empty ⇒ go."""
    out = []
    stops = stop_markers()
    if stops:
        out.append("STOP marker present (" + ", ".join(stops) + ") — standing down")
    for m in cfg["freeze_markers"]:
        if Path(m).exists():
            out.append(f"tester FREEZE marker {m} present — the pilot is frozen while the owner tests")
    items, problem = open_preconditions()
    if problem:
        out.append(problem)
    out += [precondition_words(i) for i in items]
    q = read_json(ORCH_DIR / "queue-state.json")
    if q.get("full_gate_running"):
        out.append(f"a full gate is running ({(q['full_gate_running'] or {}).get('repo', '?')})")
    else:
        r = host.run(["pgrep", "-f", "orchestrator.py full-gate"])
        pids = [p for p in (r.stdout or "").split() if p.isdigit() and int(p) != (me or os.getpid())]
        if r.returncode == 0 and pids:
            out.append(f"a full gate process is running (pid {', '.join(pids)})")
    cur = q.get("current_batch") or {}
    if cur.get("file"):
        out.append(f"a route is gating ({cur.get('file')})")
    lock = read_json(state_dir() / "running.json")
    if lock.get("pid") and pid_alive(lock["pid"]):
        out.append(f"a route fire holds the lock (pid {lock['pid']}, {lock.get('batch_id', '?')})")
    run = read_json(running_path())
    if run.get("pid") and int(run["pid"]) != (me or os.getpid()) and pid_alive(run["pid"]):
        out.append(f"a pilot refresh is already running (pid {run['pid']}, since {run.get('started_at', '?')})")
    if scheduled:
        ok, _, words = nightly_verdict(cfg, host.now().date())
        if not ok:
            out.append(words)
        last = read_json(state_path()).get("last_scheduled_day")
        if last:
            try:
                gap = (host.now().date() - date.fromisoformat(last)).days
            except ValueError:
                gap = None
            if gap is not None and gap < cfg["every_days"]:
                out.append(f"every {cfg['every_days']} days: the last scheduled refresh was {last} ({gap} day(s) ago)")
    return out


# ── build ──────────────────────────────────────────────────────────────────────────────────────────────────

def _env_value(path: Path, key: str) -> str:
    try:
        for ln in path.read_text(encoding="utf-8").splitlines():
            if ln.startswith(key + "="):
                return ln.split("=", 1)[1].strip().strip("'\"")
    except OSError:
        pass
    return ""


def _count_in_dist(dist: Path, needle: str) -> int:
    if not needle:
        return 0
    n = 0
    for p in dist.rglob("*"):
        if p.is_file():
            try:
                n += p.read_bytes().count(needle.encode())
            except OSError:
                pass
    return n


def node_env(cfg: dict, extra: Optional[dict] = None) -> dict:
    env = dict(os.environ)
    env["PATH"] = cfg["node_bin"] + os.pathsep + env.get("PATH", "")
    env.update(extra or {})
    return env


def build(cfg: dict, host: Host, sha: str, log: Log) -> tuple:
    """(ok, words). Builds <trees_dir>/pilot-<sha> and <daemon_trees_dir>/<sha>; switches nothing."""
    if not SHA_RE.fullmatch(sha or ""):
        return False, f"{sha!r} is not a full commit sha"
    cur = current_sha(cfg)
    if not cur:
        return False, "the pilot app unit names no pilot-<sha> tree — cannot copy its .env"
    old, d, a = tree_of(cfg, cur), tree_of(cfg, sha), daemon_tree_of(cfg, sha)
    marker = d / ".pilot-refresh-built"
    foreign = daemon_tree_problem(cfg, sha)          # [DEPLOY-TREE-COLLISION-1] before anything is built
    if foreign:
        log(f"build: daemon tree — {foreign}")
        return False, foreign
    if d.exists():
        if marker.exists() and built_sha(d) == sha and (a / "node_modules").exists():
            log(f"build: {d} already built at {sha[:8]} by pilot-refresh — reused")
            return True, "reused"
        return False, f"{d} exists but is not a finished pilot-refresh build — refusing to overwrite (move it aside)"
    r = host.run(["git", "-C", cfg["repo"], "rev-parse", "--verify", f"{sha}^{{commit}}"])
    if r.returncode != 0 or (r.stdout or "").strip() != sha:
        return False, f"{sha} is not a commit in {cfg['repo']}"
    log(f"build: tree {d} at {sha[:8]} (git archive; never the live checkout's working tree)")
    d.mkdir(parents=True)
    r = host.run(["bash", "-c", 'git -C "$0" archive "$1" | tar -x -C "$2"', cfg["repo"], sha, str(d)])
    if r.returncode != 0:
        return _failed_build(d, log, f"git archive failed (exit {r.returncode})")
    if not (old / ".env").is_file():
        return _failed_build(d, log, f"{old}/.env missing — the pilot's client ids come from it")
    shutil.copyfile(old / ".env", d / ".env")
    os.chmod(d / ".env", 0o600)
    if (d / ".env.production.local").exists():
        return _failed_build(d, log, "the archive carries .env.production.local — stop")
    log(f"build: .env copied from {old.name} (mode 600; no value printed); npm ci + vite build under {cfg['heavy_lock']}")
    script = 'cd "$0" && { nice -n 10 npm ci > npm-ci.log 2>&1 || exit 11; } && ' \
             '{ SCA_BUILD_SHA="$1" nice -n 10 npx vite build > build.log 2>&1 || exit 12; }'
    r = host.run(["flock", cfg["heavy_lock"], "bash", "-c", script, str(d), sha], env=node_env(cfg), timeout=3600)
    if r.returncode != 0:
        step = {11: "npm ci", 12: "vite build"}.get(r.returncode, "the build")
        return _failed_build(d, log, f"{step} failed (exit {r.returncode}; logs in {d}/npm-ci.log, build.log)")
    bi = built_sha(d)
    cid = _env_value(d / ".env", "VITE_MEDPLUM_CLIENT_ID")
    live_cid = _env_value(Path(cfg["repo"]) / ".env", "VITE_MEDPLUM_CLIENT_ID")
    n = _count_in_dist(d / "dist", cid)
    no = _count_in_dist(d / "dist", live_cid) if live_cid and live_cid != cid else 0
    log(f"build: dist build-info {str(bi)[:8]} (want {sha[:8]}) · pilot client id in dist {n} (want >0) · "
        f"live-checkout client id in dist {no} (want 0)")
    if bi != sha or n <= 0 or no != 0:
        return _failed_build(d, log, "dist checks failed")
    if not a.exists():
        a.mkdir(parents=True)
        r = host.run(["bash", "-c", 'git -C "$0" archive "$1" | tar -x -C "$2"', cfg["repo"], sha, str(a)])
        if r.returncode != 0:
            return _failed_build(d, log, f"daemon tree archive failed (exit {r.returncode})")
        os.symlink(d / "node_modules", a / "node_modules")
        (a / DAEMON_TREE_MARKER).write_text(json.dumps({"sha": sha, "built_by": "pilot_refresh.py",
                                                         "built_at": host.now().isoformat(timespec="seconds")}))
        (a / ".state").mkdir(exist_ok=True)
        for f in sorted((daemon_tree_of(cfg, cur) / ".state").glob("*.json")):
            shutil.copy2(f, a / ".state" / f.name)
        log(f"build: daemon tree {a} (node_modules -> the pilot tree's; .state carried from {cur[:8]}; no .env)")
    marker.write_text(json.dumps({"sha": sha, "built_at": host.now().isoformat(timespec="seconds")}))
    log(f"build: DONE {sha[:8]} (nothing switched)")
    return True, "built"


def _failed_build(d: Path, log: Log, why: str) -> tuple:
    aside = d.with_name(d.name + f".failed-{datetime.now():%Y%m%d-%H%M%S}")
    try:
        d.rename(aside)
        where = f"; the partial tree moved aside to {aside.name}"
    except OSError:
        where = ""
    log(f"build: FAILED — {why}{where}")
    return False, why


# ── switch / health / rollback ───────────────────────────────────────────────────────────────────────────

def _log_len(cfg: dict) -> int:
    try:
        with open(cfg["daemon_log"], "rb") as f:
            return sum(1 for _ in f)
    except OSError:
        return 0


def _new_daemon_lines(cfg: dict, offset: int) -> list:
    try:
        with open(cfg["daemon_log"], encoding="utf-8", errors="replace") as f:
            return f.read().splitlines()[offset:]
    except OSError:
        return []


def health(cfg: dict, host: Host, want: str, log: Log, daemon_offset: Optional[int] = None) -> tuple:
    """(ok, words). daemon_offset None ⇒ a read-only check of the pilot as it stands (the daemon's last 200 lines)."""
    app, bff = cfg["app_url"], cfg["bff_url"]
    deadline = cfg["verify_wait_s"]
    waited = 0
    while waited < deadline:
        if host.http_code(app + "/") == "200" and host.http_code(bff + "/bff/auth/me") == "401":
            break
        host.sleep(2)
        waited += 2
    a, b, c = host.http_code(app + "/"), host.http_code(bff + "/bff/auth/me"), host.http_code(app + "/bff/auth/me")
    bi = host.http_json(app + "/build-info.json").get("sha")
    ok = a == "200" and b == "401" and c == "401" and bi == want
    words = [f":3006 {a} (200)", f":8116/bff/auth/me {b} (401)", f":3006/bff/auth/me {c} (401)",
             f"build-info {str(bi)[:8]} (want {want[:8]})"]
    if daemon_offset is None:
        lines = _new_daemon_lines(cfg, max(0, _log_len(cfg) - 200))
    else:
        waited, lines = 0, []
        while waited < cfg["daemon_wait_s"]:
            lines = _new_daemon_lines(cfg, daemon_offset)
            if any("Cycle:" in ln for ln in lines):
                break
            host.sleep(2)
            waited += 2
    cycles = sum("Cycle:" in ln for ln in lines)
    bad = [ln for ln in lines if BAD_DAEMON_LINES.search(ln)]
    words.append(f"daemon {len(lines)} new line(s), 'Cycle:' {cycles} (>0), errors {len(bad)} (0)")
    ok = ok and cycles > 0 and not bad
    log("health: " + " · ".join(words) + (" → PASS" if ok else " → FAIL"))
    for ln in bad[:3]:
        log(f"health: daemon error line: {ln[:200]}")
    return ok, " · ".join(words)


def _restart(cfg: dict, host: Host, log: Log) -> None:
    host.run(["systemctl", "--user", "daemon-reload"])
    for u in cfg["units"]:   # bff, app, daemon — by unit name only, never a pattern
        r = host.run(["systemctl", "--user", "restart", f"{u}.service"])
        log(f"switch: restart {u} exit {r.returncode}")


def _edit(path: Path, old: str, new: str) -> int:
    text = path.read_text(encoding="utf-8")
    n = text.count(old)
    text = text.replace(old, new)
    text = re.sub(rf"\b(build|tree) {old[:8]}\b", lambda m: f"{m.group(1)} {new[:8]}", text)
    path.write_text(text, encoding="utf-8")
    return n


def switch_prechecks(cfg: dict, sha: str) -> list:
    out = []
    cur = current_sha(cfg)
    d, a = tree_of(cfg, sha), daemon_tree_of(cfg, sha)
    if not cur:
        out.append("the pilot app unit names no pilot-<sha> tree")
    elif cur == sha:
        out.append(f"the pilot already runs {sha[:8]}")
    if built_sha(d) != sha:
        out.append(f"no built dist at {sha[:8]} in {d}")
    if not (d / ".env").is_file():
        out.append(f"{d}/.env missing")
    if not (a / "src" / "daemon" / "agentic-daemon.ts").is_file() or not (a / "node_modules").exists():
        out.append(f"daemon tree {a} incomplete")
    foreign = daemon_tree_problem(cfg, sha)          # [DEPLOY-TREE-COLLISION-1]
    if foreign:
        out.append(f"daemon tree: {foreign}")
    if cur:
        for p in [unit_file(cfg, u) for u in cfg["tree_units"]] + [Path(cfg["daemon_script"])]:
            try:
                if cur not in p.read_text(encoding="utf-8"):
                    out.append(f"{p.name} does not name the running build {cur[:8]}")
            except OSError:
                out.append(f"{p} unreadable")
    return out + unit_problems(cfg)


def switch(cfg: dict, host: Host, sha: str, log: Log) -> tuple:
    """(ok, words). Back up the 3 units + p2-daemon.sh, point them at <sha>, restart, health-check; a failed check
    rolls back at once. The backup and the old sha are recorded first, so `rollback` works from any later state."""
    problems = switch_prechecks(cfg, sha)
    if problems:
        for p in problems:
            log(f"switch: precheck — {p}")
        return False, "prechecks failed: " + "; ".join(problems)
    cur = current_sha(cfg)
    bk = work_dir() / f"backup-{host.now():%Y%m%d-%H%M%S}"
    bk.mkdir(parents=True, exist_ok=True)
    os.chmod(bk, 0o700)
    files = [unit_file(cfg, u) for u in cfg["units"]] + [Path(cfg["daemon_script"])]
    for f in files:
        shutil.copy2(f, bk / f.name)
    st = read_json(state_path())
    st["switch"] = {"from": cur, "to": sha, "backup": str(bk), "files": [str(f) for f in files],
                    "at": host.now().isoformat(timespec="seconds")}
    write_json(state_path(), st)
    log(f"switch: {cur[:8]} → {sha[:8]}; backups in {bk}")
    for p in [unit_file(cfg, u) for u in cfg["tree_units"]] + [Path(cfg["daemon_script"])]:
        log(f"switch: {p.name}: {_edit(p, cur, sha)} line(s) now name {sha[:8]}")
    offset = _log_len(cfg)
    _restart(cfg, host, log)
    ok, words = health(cfg, host, sha, log, daemon_offset=offset)
    if ok:
        st = read_json(state_path())
        st["pilot_sha"], st["previous_sha"] = sha, cur
        write_json(state_path(), st)
        log(f"switch: PASS — the pilot runs {sha[:8]}; rollback: python3 scripts/pilot_refresh.py rollback")
        return True, words
    log(f"switch: FAIL — {words}; rolling back to {cur[:8]}")
    rok, rwords = rollback(cfg, host, log)
    return False, f"health check failed ({words}); rollback {'PASS' if rok else 'FAILED'} ({rwords})"


def rollback(cfg: dict, host: Host, log: Log) -> tuple:
    """(ok, words). Restore the files the last switch backed up, restart the 3 units, health-check want = old sha."""
    sw = read_json(state_path()).get("switch") or {}
    bk, old = Path(sw.get("backup") or "/nonexistent"), sw.get("from")
    if not old or not bk.is_dir():
        log("rollback: no recorded switch with a backup — nothing to roll back")
        return False, "no recorded switch"
    for f in sw.get("files") or []:
        src = bk / Path(f).name
        if not src.is_file():
            log(f"rollback: backup {src} missing — stop")
            return False, f"backup {src.name} missing"
    for f in sw["files"]:
        shutil.copy2(bk / Path(f).name, f)
    log(f"rollback: {len(sw['files'])} file(s) restored from {bk}; the pilot goes back to {old[:8]}")
    offset = _log_len(cfg)
    _restart(cfg, host, log)
    ok, words = health(cfg, host, old, log, daemon_offset=offset)
    st = read_json(state_path())
    if ok:
        st["pilot_sha"] = old
        st["switch"] = {**sw, "rolled_back_at": host.now().isoformat(timespec="seconds")}
    st["last_rollback"] = {"at": host.now().isoformat(timespec="seconds"), "to": old, "ok": ok, "health": words}
    write_json(state_path(), st)
    log(f"rollback: {'PASS' if ok else 'FAIL — the pilot needs a human'} ({words})")
    return ok, words


# ── post-switch checks: [PILOT-T1-JOURNEY-1] the scripted T1 journey on the refreshed pilot ──────────────────

def post_switch_checks(cfg: dict, host: Host, sha: str, args, log: Log) -> dict:
    """scripts/pilot_t1.py's journey at 1008 px on the build just switched to. Anything but PASS (FAIL, ERROR, an
    exception) makes `run` roll the pilot back to the build it replaced."""
    try:
        import pilot_t1
        return pilot_t1.run_journey(pilot_t1.t1_config(), cfg, sha, log, host=host)
    except Exception as e:
        log(f"run: T1 could not run — {type(e).__name__}: {str(e)[:200]}")
        return {"outcome": "ERROR", "summary": f"T1 ERROR ({type(e).__name__}: {str(e)[:120]})"}


# ── [ROLLBACK-CHECK-REPORT-ONLY-1] (L-746 second half; George 2026-12-09 19:18 ET "Yes to P1–P5") ──
# A T1 step that has never passed on a pilot run is a new check: it reports, it does not roll the pilot back, until it
# has been green once. 1280's steps 6–9 gated the rollback before they had ever run → 7 rollbacks in 9 h 35 m. "Green
# once" = a step PASS in any T1 report in the work dir (pilot_t1.run_journey writes t1-<stamp>.json for every run, the
# refresh's and a live probe's). Only the FIRST failing step is judged (the steps after it did not run). A FAIL with no
# per-step result, an ERROR, or a failing step that has been green rolls back as before.
REPORT_ONLY_ENV = "PILOT_T1_REPORT_ONLY"   # `off` ⇒ every T1 FAIL rolls back, as before


def green_steps() -> set:
    """The T1 step names that have passed at least once: a PASS in any t1-*.json report in the work dir."""
    out = set()
    for p in sorted(work_dir().glob("t1-*.json")):
        for s in (read_json(p).get("steps") or []):
            if isinstance(s, dict) and s.get("outcome") == "PASS" and s.get("name"):
                out.add(str(s["name"]))
    return out


def report_only_step(t1: dict) -> Optional[str]:
    """The first failing step's name when it has never been green (the FAIL reports, no rollback); else None."""
    if os.environ.get(REPORT_ONLY_ENV, "").strip().lower() == "off" or t1.get("outcome") != "FAIL":
        return None
    first = next((s for s in (t1.get("steps") or []) if isinstance(s, dict) and s.get("outcome") == "FAIL"), None)
    if not first or not first.get("name"):
        return None
    return None if str(first["name"]) in green_steps() else str(first["name"])


# ── run ────────────────────────────────────────────────────────────────────────────────────────────────────

def main_sha(cfg: dict, host: Host) -> Optional[str]:
    r = host.run(["git", "-C", cfg["repo"], "rev-parse", "--verify", "main^{commit}"])
    s = (r.stdout or "").strip()
    return s if r.returncode == 0 and SHA_RE.fullmatch(s) else None


def target_sha(cfg: dict, host: Host, args) -> tuple:
    """(sha or None, words)."""
    if getattr(args, "sha", None):
        return (args.sha, "as asked") if SHA_RE.fullmatch(args.sha) else (None, f"{args.sha!r} is not a full sha")
    if getattr(args, "scheduled", False):
        ok, sha, words = nightly_verdict(cfg, host.now().date())
        return (sha, f"the sha tonight's nightly passed ({words})") if ok else (None, words)
    sha = main_sha(cfg, host)
    return (sha, "clinical-mp main") if sha else (None, "clinical-mp main unreadable")


def record(host: Host, cfg: dict, entry: dict, scheduled: bool) -> None:
    st = read_json(state_path())
    entry = {"at": host.now().isoformat(timespec="seconds"), **entry}
    st["last"] = entry
    if scheduled and entry.get("outcome") in ("PASS", "ROLLED BACK", "ROLLBACK FAILED", "BUILD FAILED"):
        st["last_scheduled_day"] = host.now().date().isoformat()   # a scheduled attempt that built counts
    st["history"] = ([entry] + list(st.get("history") or []))[: cfg["history_keep"]]
    write_json(state_path(), st)


def agentic_chain(cfg: dict, host: Host, log: Log) -> dict:
    """[PILOT-REFRESH-AGENTIC-CHAIN-1] read-only, after a PASS: is the DEV agentic daemon's launcher pin behind
    clinical-mp main, and by how many commits (scripts/deploy_agentic.py pin_drift: the launcher's `cd` line, git
    rev-parse / rev-list in the repo). Never changes anything, never fails the run. Measured S7-CORE-91: after the
    05:42 ET pilot refresh to c94588ce the dev pin was 73c9ccdc; the redeploy was a by-hand step the report never named."""
    try:
        import deploy_agentic
        d = deploy_agentic.pin_drift(cfg["repo"], cfg["agentic_launcher"], host)
    except Exception as e:
        d = {"behind": None, "words": f"dev agentic daemon pin unreadable ({type(e).__name__})"}
    out = {k: d.get(k) for k in ("pin_dir", "pin_sha", "main_sha", "behind", "words")}
    log(f"run: agentic — {out['words']}")
    return out


def summary_line(entry: dict) -> str:
    t1 = entry.get("t1") or {}
    t1w = f" · T1 {t1.get('summary')}" if t1.get("summary") else ""
    return (f"PILOT-REFRESH {entry.get('outcome')} · {entry.get('trigger')} · target {str(entry.get('target') or '-')[:8]}"
            f" · pilot now {str(entry.get('pilot_sha') or '-')[:8]}{t1w} · {entry.get('detail', '')}").rstrip(" ·")


def cmd_plan(cfg: dict, host: Host, args, log: Log) -> int:
    scheduled = bool(getattr(args, "scheduled", False))
    cur = current_sha(cfg)
    sha, why = target_sha(cfg, host, args)
    log(f"plan: the pilot runs {str(cur)[:8]} · target {str(sha)[:8]} ({why}) · trigger "
        f"{'scheduled (every other day after a PASS nightly)' if scheduled else 'on demand'}")
    bl = blockers(cfg, host, scheduled=scheduled)
    for b in bl:
        log(f"plan: guard — {b}")
    for p in unit_problems(cfg):
        log(f"plan: unit — {p}")
    health(cfg, host, cur or "?", log)
    if not sha:
        return EXIT_USAGE
    if bl:
        return EXIT_GUARD
    if sha == cur and not getattr(args, "force", False):
        log("plan: would do nothing — the pilot already runs the target")
        return EXIT_OK
    d = tree_of(cfg, sha)
    log(f"plan: would build {d} (+ {daemon_tree_of(cfg, sha)}) under {cfg['heavy_lock']}"
        f"{' — reused, already built' if (d / '.pilot-refresh-built').exists() else ''}; back up + switch "
        f"{', '.join(cfg['units'])}; health check; run the post-switch checks; roll back to {str(cur)[:8]} on any FAIL")
    return EXIT_OK if not unit_problems(cfg) else EXIT_USAGE


def cmd_run(cfg: dict, host: Host, args, log: Log) -> int:
    if getattr(args, "dry_run", False):
        return cmd_plan(cfg, host, args, log)
    scheduled = bool(getattr(args, "scheduled", False))
    trigger = "scheduled" if scheduled else "on-demand"
    bl = blockers(cfg, host, scheduled=scheduled)
    if bl:
        for b in bl:
            log(f"run: guard — {b}")
        record(host, cfg, {"trigger": trigger, "outcome": "SKIPPED", "detail": bl[0],
                           "pilot_sha": current_sha(cfg)}, scheduled=False)
        return EXIT_GUARD
    sha, why = target_sha(cfg, host, args)
    cur = current_sha(cfg)
    if not sha:
        record(host, cfg, {"trigger": trigger, "outcome": "SKIPPED", "detail": why, "pilot_sha": cur}, False)
        return EXIT_USAGE
    base = {"trigger": trigger, "target": sha, "from": cur, "log": os.environ.get("PILOT_REFRESH_LOG")}
    up = unit_problems(cfg)
    if up:
        for p in up:
            log(f"run: unit — {p}")
        record(host, cfg, {**base, "outcome": "REFUSED", "pilot_sha": cur, "detail": up[0]}, False)
        return EXIT_USAGE
    if sha == cur and not getattr(args, "force", False):
        log(f"run: the pilot already runs {sha[:8]} — nothing to build")
        record(host, cfg, {**base, "outcome": "UP TO DATE", "pilot_sha": cur, "detail": "nothing to build"}, False)
        return EXIT_OK
    write_json(running_path(), {"pid": os.getpid(), "started_at": host.now().isoformat(timespec="seconds"),
                                "trigger": trigger, "target": sha, "phase": "build"})
    try:
        ok, words = build(cfg, host, sha, log)
        if not ok:
            record(host, cfg, {**base, "outcome": "BUILD FAILED", "pilot_sha": cur, "detail": words}, scheduled)
            return EXIT_FAIL
        if sha == cur:
            ok, words = True, "forced re-check of the running build"
        else:
            write_json(running_path(), {**read_json(running_path()), "phase": "switch"})
            ok, words = switch(cfg, host, sha, log)
            if not ok:
                if words.startswith("prechecks failed"):
                    outcome = "SWITCH REFUSED"      # nothing was switched; the pilot is as it was
                else:
                    outcome = "ROLLED BACK" if "rollback PASS" in words else "ROLLBACK FAILED"
                record(host, cfg, {**base, "outcome": outcome, "pilot_sha": current_sha(cfg),
                                   "detail": ("switch health check failed — " if outcome != "SWITCH REFUSED" else "")
                                   + words}, scheduled)
                return EXIT_FAIL
        write_json(running_path(), {**read_json(running_path()), "phase": "post-switch checks"})
        t1 = post_switch_checks(cfg, host, sha, args, log)
        new_step = report_only_step(t1)                                 # [ROLLBACK-CHECK-REPORT-ONLY-1]
        t1 = {k: t1.get(k) for k in ("outcome", "passed", "total", "summary", "report", "twin") if k in t1}  # a digest
        if new_step:
            entry = {**base, "outcome": "PASS", "pilot_sha": sha, "t1": t1, "health": words, "report_only": new_step,
                     "detail": f"switched {str(cur)[:8]} → {sha[:8]}; report-only: T1 step {new_step} FAIL has never "
                               f"been green, so no rollback until it passes once (ROLLBACK-CHECK-REPORT-ONLY-1)",
                     "agentic": agentic_chain(cfg, host, log)}
            record(host, cfg, entry, scheduled)
            log(f"run: post-switch checks FAIL on step {new_step}, which has never been green — report-only, "
                f"no rollback")
            log(summary_line(entry))
            return EXIT_OK
        if t1.get("outcome") in ("PASS", "NOT RUN"):
            entry = {**base, "outcome": "PASS", "pilot_sha": sha, "t1": t1, "health": words,
                     "detail": f"switched {str(cur)[:8]} → {sha[:8]}" if sha != cur else words,
                     "agentic": agentic_chain(cfg, host, log)}
            record(host, cfg, entry, scheduled)
            log(summary_line(entry))
            return EXIT_OK
        log(f"run: post-switch checks {t1.get('outcome')} — rolling back to {str(cur)[:8]}")
        rok, rwords = rollback(cfg, host, log) if sha != cur else (True, "nothing switched")
        entry = {**base, "outcome": "ROLLED BACK" if rok else "ROLLBACK FAILED", "pilot_sha": current_sha(cfg),
                 "t1": t1, "detail": f"T1 {t1.get('outcome')} on {sha[:8]}; rollback {'PASS' if rok else 'FAILED'} "
                                     f"({rwords})"}
        record(host, cfg, entry, scheduled)
        log(summary_line(entry))
        return EXIT_FAIL
    finally:
        try:
            running_path().unlink()
        except OSError:
            pass


def status_words(cfg: dict, host: Host) -> dict:
    st = read_json(state_path())
    run = read_json(running_path())
    last = st.get("last") or {}
    return {"pilot_sha": current_sha(cfg), "last": last, "last_scheduled_day": st.get("last_scheduled_day"),
            "running": run if run.get("pid") and pid_alive(run["pid"]) else None,
            "last_rollback": st.get("last_rollback"), "previous_sha": st.get("previous_sha"),
            "preconditions": open_preconditions()[0]}


def cmd_status(cfg: dict, host: Host, args, log: Log) -> int:
    s = status_words(cfg, host)
    if getattr(args, "json", False):
        print(json.dumps(s, indent=2, default=str))
        return EXIT_OK
    last = s["last"]
    print(f"pilot runs {str(s['pilot_sha'])[:8]}" + (f" · last refresh {last.get('at')} — {summary_line(last)}"
                                                    if last else " · never refreshed by pilot-refresh"))
    if s["running"]:
        print(f"refresh running now: pid {s['running']['pid']} since {s['running'].get('started_at')} "
              f"({s['running'].get('phase')})")
    for i in s["preconditions"]:
        print(precondition_words(i))
    return EXIT_OK


def cmd_precondition(cfg: dict, host: Host, args, log: Log) -> int:
    items, problem = open_preconditions()
    if args.action == "list":
        if problem:
            print(problem)
            return EXIT_FAIL
        for i in items:
            print(precondition_words(i))
        if not items:
            print("no owner precondition open")
        return EXIT_OK
    if problem:
        log(f"precondition: {problem} — nothing changed")
        return EXIT_FAIL
    if not args.name:
        log(f"precondition {args.action}: a NAME is required")
        return EXIT_USAGE
    names = [i["name"] for i in items]
    if args.action == "open":
        if not (args.why or "").strip():
            log("precondition open: --why is required (what the owner step is and why the build needs it)")
            return EXIT_USAGE
        item = {"name": args.name, "why": args.why.strip(), "owner": args.owner or "George",
                "since": host.now().isoformat(timespec="minutes")}
        items = [i for i in items if i["name"] != args.name] + [item]
        write_json(preconditions_path(), {"open": items})
        log(f"precondition opened: {args.name} — no refresh starts until it is closed")
        return EXIT_OK
    if args.name not in names:
        log(f"precondition close: {args.name} is not open (open: {', '.join(names) or 'none'})")
        return EXIT_USAGE
    write_json(preconditions_path(), {"open": [i for i in items if i["name"] != args.name]})
    log(f"precondition closed: {args.name}" + ("" if len(items) > 1 else " — none open now"))
    return EXIT_OK


def locked(fn):
    def wrapper(cfg, host, args, log):
        p = state_dir() / "pilot-refresh.lock"
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "w") as fh:
            try:
                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                log("another pilot-refresh holds state/pilot-refresh.lock — nothing done")
                return EXIT_LOCKED
            return fn(cfg, host, args, log)
    return wrapper


def parse(argv: list):
    p = argparse.ArgumentParser(prog="pilot_refresh.py", description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("plan", "run"):
        s = sub.add_parser(name)
        s.add_argument("--sha")
        s.add_argument("--scheduled", action="store_true")
        s.add_argument("--force", action="store_true")
        if name == "run":
            s.add_argument("--dry-run", action="store_true")
    for name in ("build", "switch"):
        sub.add_parser(name).add_argument("--sha", required=True)
    sub.add_parser("rollback")
    sub.add_parser("health")
    sub.add_parser("status").add_argument("--json", action="store_true")
    pc = sub.add_parser("precondition")
    pc.add_argument("action", choices=["list", "open", "close"])
    pc.add_argument("name", nargs="?")
    pc.add_argument("--why")
    pc.add_argument("--owner")
    return p.parse_args(argv)


def main(argv: list, host: Optional[Host] = None, cfg: Optional[dict] = None) -> int:
    try:
        args = parse(argv)
    except SystemExit as e:
        return EXIT_USAGE if e.code else EXIT_OK
    host = host or Host()
    cfg = cfg or config()
    log = Log(host, os.environ.get("PILOT_REFRESH_LOG"))
    if args.cmd == "plan":
        return cmd_plan(cfg, host, args, log)
    if args.cmd == "status":
        return cmd_status(cfg, host, args, log)
    if args.cmd == "precondition":
        return cmd_precondition(cfg, host, args, log)
    if args.cmd == "health":
        cur = current_sha(cfg)
        return EXIT_OK if cur and health(cfg, host, cur, log)[0] else EXIT_FAIL
    if args.cmd == "run":
        return (cmd_run if args.dry_run else locked(cmd_run))(cfg, host, args, log)
    if args.cmd == "build":
        return locked(lambda c, h, a, lg: EXIT_OK if build(c, h, a.sha, lg)[0] else EXIT_FAIL)(cfg, host, args, log)
    if args.cmd == "switch":
        def _sw(c, h, a, lg):
            bl = blockers(c, h)
            if bl:
                for b in bl:
                    lg(f"switch: guard — {b}")
                return EXIT_GUARD
            return EXIT_OK if switch(c, h, a.sha, lg)[0] else EXIT_FAIL
        return locked(_sw)(cfg, host, args, log)
    if args.cmd == "rollback":
        return locked(lambda c, h, a, lg: EXIT_OK if rollback(c, h, lg)[0] else EXIT_FAIL)(cfg, host, args, log)
    return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
