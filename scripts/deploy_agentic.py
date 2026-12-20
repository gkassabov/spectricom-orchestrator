#!/usr/bin/env python3
"""[DEPLOY-AGENTIC-SCRIPT-1] Deploy the DEV agentic daemon (spectricom-agentic-daemon, Dr K's / the dev stack's daemon)
at a clinical-mp sha: a detached worktree <trees_dir>/dev-<sha>, its .env and node_modules linked and verified BEFORE
the launcher is repointed, restart by unit name, wait for `active` and a quiet settle, and put the previous launcher
pin back at once if the daemon does not come up.

Productises ~/_eos/s7core45/deploy-agentic.sh (D-S7CORE36-04). Measured S7-CORE-91 (2026-12-20 05:42-06:41 ET): the
pilot refresh had built its own daemon tree at ~/sca-agentic/c94588ce (pilot_refresh.py: no .env, node_modules -> the
pilot tree's); the shell script reused that dir because it existed, repointed the launcher, and the dev daemon
crash-looped ~1 h on ".env: No such file". This script never reuses a dir it did not make: its trees are named dev-<sha>
(pilot_refresh never makes a dev- dir), an existing dev-<sha> must be a worktree at that very sha, and a dir that
carries pilot_refresh's daemon-tree marker or is the pilot daemon's tree is refused.

Never: the pilot units (spectricom-pilot-*), the pilot's p2-daemon.sh, the queue daemon, the live checkout's working
tree (a worktree is added beside it; .env / node_modules are links, never copied, never printed).

Commands (exit 0 ok · 1 failed and the restore failed too — needs a human · 2 usage · 3 not active, previous pin
restored · 4 a guard stopped it before the launcher was touched · 5 another deploy holds the lock):
  deploy SHA [--dry-run] [--force]   SHA full or short; --force restarts even when the launcher already names it
  status [--json]                    read-only: the launcher's pin, the unit's state, how far the pin is behind main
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
from datetime import datetime
from pathlib import Path
from typing import Optional

ORCH_DIR = Path(__file__).resolve().parent.parent
HOME = Path.home()

DEFAULTS = {
    "repo": "~/spectricom-clinical-mp",
    "trees_dir": "~/sca-agentic",
    "launcher": "~/bin/spectricom-agentic-daemon.sh",
    "unit": "spectricom-agentic-daemon",
    "pilot_daemon_script": "~/_eos/s7core68/pilot/p2-daemon.sh",
    "wait_s": 60,       # up to 60 s for `active` after the restart
    "settle_s": 15,     # then still active with no automatic restart (the unit's RestartSec is 10)
    "poll_s": 2,
}
PREFIX = "dev-"
PILOT_TREE_MARKER = ".pilot-refresh-daemon-tree"   # pilot_refresh.py writes it into every daemon tree it builds
CD_RE = re.compile(r"^cd (\S+)[ \t]*$", re.M)
SHA_RE = re.compile(r"[0-9a-f]{40}")
SHORT_RE = re.compile(r"[0-9a-f]{7,40}")
EXIT_OK, EXIT_FAIL, EXIT_USAGE, EXIT_RESTORED, EXIT_STOP, EXIT_LOCKED = 0, 1, 2, 3, 4, 5


def config(overrides: Optional[dict] = None) -> dict:
    """DEFAULTS, then ORCH_DIR/config/deploy-agentic.json if present, then overrides; `~` expanded in paths."""
    cfg = dict(DEFAULTS)
    f = ORCH_DIR / "config" / "deploy-agentic.json"
    if f.is_file():
        cfg.update(json.loads(f.read_text(encoding="utf-8")))
    cfg.update(overrides or {})
    for k, v in list(cfg.items()):
        if isinstance(v, str) and v.startswith("~/"):
            cfg[k] = str(HOME / v[2:])
    return cfg


class Host:
    """Everything that leaves the process (git, systemctl, journalctl, sleep, clock) — faked in tests."""

    def run(self, argv, cwd=None, env=None, timeout=None, stdout=None) -> subprocess.CompletedProcess:
        return subprocess.run(argv, cwd=cwd, env=env, timeout=timeout, text=True,
                              stdout=stdout or subprocess.PIPE, stderr=subprocess.STDOUT)

    def sleep(self, s: float) -> None:
        time.sleep(s)

    def now(self) -> datetime:
        return datetime.now()


def say(msg: str) -> None:
    print(f"deploy-agentic: {msg}", flush=True)


def state_path() -> Path:
    return ORCH_DIR / "state" / "deploy-agentic.json"


# ── read-only helpers (also used by pilot_refresh.py's post-switch report, PILOT-REFRESH-AGENTIC-CHAIN-1) ──────

def cd_path(script: Path) -> Optional[Path]:
    """The directory a launcher script `cd`s into (its first `cd <path>` line), or None."""
    try:
        m = CD_RE.search(Path(script).read_text(encoding="utf-8"))
    except OSError:
        return None
    return Path(m.group(1)) if m else None


def resolve_sha(repo: str, ref: str, host) -> Optional[str]:
    if not SHORT_RE.fullmatch(ref or ""):
        return None
    r = host.run(["git", "-C", str(repo), "rev-parse", "--verify", f"{ref}^{{commit}}"])
    s = (r.stdout or "").strip()
    return s if r.returncode == 0 and SHA_RE.fullmatch(s) else None


def pin_sha_of(pin: Optional[Path]) -> Optional[str]:
    """The sha a launcher pin names: <trees_dir>/dev-<sha> or the legacy <trees_dir>/<sha> (short or full)."""
    if pin is None:
        return None
    name = pin.name[len(PREFIX):] if pin.name.startswith(PREFIX) else pin.name
    return name if SHORT_RE.fullmatch(name) else None


def pin_drift(repo: str, launcher: str, host) -> dict:
    """Read-only: the launcher's pin and how many clinical-mp main commits it lacks. Never raises for a missing file
    or a failed git read — `behind` is None and `words` says why."""
    pin = cd_path(Path(launcher))
    out = {"pin_dir": str(pin) if pin else None, "pin_sha": None, "main_sha": None, "behind": None}
    if pin is None:
        out["words"] = f"the launcher {launcher} names no `cd <tree>` line — pin unreadable"
        return out
    short = pin_sha_of(pin)
    full = resolve_sha(repo, short, host) if short else None
    r = host.run(["git", "-C", str(repo), "rev-parse", "--verify", "main^{commit}"])
    s = (r.stdout or "").strip()
    main = s if r.returncode == 0 and SHA_RE.fullmatch(s) else None
    out.update(pin_sha=full, main_sha=main)
    if not full or not main:
        out["words"] = (f"dev agentic daemon pin {pin.name} — "
                        f"{'its sha' if not full else 'clinical-mp main'} unreadable, drift unknown")
        return out
    r = host.run(["git", "-C", str(repo), "rev-list", "--count", f"{full}..{main}"])
    n = (r.stdout or "").strip()
    if r.returncode != 0 or not n.isdigit():
        out["words"] = f"dev agentic daemon pin {full[:8]} — rev-list failed, drift unknown"
        return out
    out["behind"] = int(n)
    if out["behind"] == 0:
        out["words"] = f"dev agentic daemon pin {full[:8]} is at clinical-mp main {main[:8]} (0 behind)"
    else:
        out["words"] = (f"dev agentic daemon pin {full[:8]} is {n} commit(s) behind clinical-mp main {main[:8]} — "
                        f"redeploy: python3 scripts/deploy_agentic.py deploy {main[:8]}")
    return out


def tree_problem(cfg: dict, d: Path, sha: str, host) -> Optional[str]:
    """None when <d> may be used as the dev daemon's tree for <sha>; else why not (nothing is changed)."""
    if not d.name.startswith(PREFIX):
        return f"{d.name} is not a {PREFIX}<sha> tree — deploy_agentic only uses its own {PREFIX} trees"
    pilot = cd_path(Path(cfg["pilot_daemon_script"]))
    if pilot is not None and pilot.resolve() == d.resolve():
        return f"{d} is the pilot daemon's tree (p2-daemon.sh) — never the dev daemon's"
    if (d / PILOT_TREE_MARKER).exists():
        return f"{d} carries {PILOT_TREE_MARKER} — a pilot_refresh daemon tree, not a dev worktree"
    if d.exists():
        r = host.run(["git", "-C", str(d), "rev-parse", "HEAD"])
        head = (r.stdout or "").strip()
        if r.returncode != 0 or head != sha:
            return (f"{d} exists but is not a worktree at {sha[:8]} (HEAD {head[:8] or 'unreadable'}) — "
                    f"move it aside; it is never reused")
    return None


def link_problems(cfg: dict, d: Path) -> list:
    """Every reason the tree cannot run the daemon. Checks existence only — .env is never opened."""
    out = []
    if not (d / ".env").is_file():
        out.append(f"{d}/.env missing or a broken link")
    if not (d / "node_modules").is_dir():
        out.append(f"{d}/node_modules missing or a broken link")
    if not (d / "src" / "daemon" / "agentic-daemon.ts").is_file():
        out.append(f"{d}/src/daemon/agentic-daemon.ts missing")
    return out


# ── systemd ─────────────────────────────────────────────────────────────────────────────────────────────────

def is_active(cfg: dict, host) -> str:
    r = host.run(["systemctl", "--user", "is-active", f"{cfg['unit']}.service"])
    return (r.stdout or "").strip() or "unknown"


def n_restarts(cfg: dict, host) -> Optional[int]:
    r = host.run(["systemctl", "--user", "show", "-p", "NRestarts", "--value", f"{cfg['unit']}.service"])
    s = (r.stdout or "").strip()
    return int(s) if s.isdigit() else None


def restart_and_wait(cfg: dict, host) -> tuple:
    """(ok, words). Restart the unit by name; ok = `active` within wait_s, then still `active` after settle_s with
    no automatic restart in between (a crash loop flips through `active` between RestartSec waits)."""
    r = host.run(["systemctl", "--user", "restart", f"{cfg['unit']}.service"])
    if r.returncode != 0:
        return False, f"restart exit {r.returncode}"
    waited, state = 0, "unknown"
    while True:
        state = is_active(cfg, host)
        if state == "active" or waited >= cfg["wait_s"]:
            break
        host.sleep(cfg["poll_s"])
        waited += cfg["poll_s"]
    if state != "active":
        return False, f"not active after {waited} s ({state})"
    n0 = n_restarts(cfg, host)
    host.sleep(cfg["settle_s"])
    state2, n1 = is_active(cfg, host), n_restarts(cfg, host)
    if state2 != "active" or (n0 is not None and n1 is not None and n1 > n0):
        return False, f"active at {waited} s, then {state2} after {cfg['settle_s']} s (NRestarts {n0} -> {n1})"
    return True, f"active at {waited} s, still active after {cfg['settle_s']} s (NRestarts {n0} -> {n1})"


def journal_tail(cfg: dict, host, n: int = 12) -> list:
    r = host.run(["journalctl", "--user", "-u", f"{cfg['unit']}.service", "--since", "-2 min", "--no-pager",
                  "-n", str(n)])
    return (r.stdout or "").splitlines()[-n:] if r.returncode == 0 else []


# ── deploy ──────────────────────────────────────────────────────────────────────────────────────────────────

def record(host, entry: dict) -> None:
    p = state_path()
    try:
        st = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}
    except (OSError, ValueError):
        st = {}
    entry = {"at": host.now().isoformat(timespec="seconds"), **entry}
    st["last"] = entry
    st["history"] = ([entry] + list(st.get("history") or []))[:20]
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, indent=2), encoding="utf-8")
    os.replace(tmp, p)


def deploy(cfg: dict, host, ref: str, dry_run: bool = False, force: bool = False) -> int:
    if cfg["unit"].startswith("spectricom-pilot-"):
        say(f"unit {cfg['unit']} is a pilot unit — this script deploys the dev daemon only")
        return EXIT_USAGE
    repo, launcher = Path(cfg["repo"]), Path(cfg["launcher"])
    sha = resolve_sha(str(repo), ref, host)
    if not sha:
        say(f"{ref!r} is not a commit in {repo}")
        return EXIT_USAGE
    d = Path(cfg["trees_dir"]) / f"{PREFIX}{sha}"
    prev = cd_path(launcher)
    if prev is None:
        say(f"STOP: the launcher {launcher} has no `cd <tree>` line — nothing changed")
        return EXIT_STOP
    why = tree_problem(cfg, d, sha, host)
    if why:
        say(f"STOP: {why} — launcher not repointed")
        record(host, {"to": sha, "from": str(prev), "outcome": "STOPPED", "detail": why})
        return EXIT_STOP
    if prev == d and not force:
        say(f"the launcher already runs {d.name} ({is_active(cfg, host)}) — nothing to do (--force restarts it)")
        return EXIT_OK
    if dry_run:
        say(f"would deploy {sha[:8]}: tree {d} ({'reused' if d.exists() else 'git worktree add --detach'}); "
            f"links .env + node_modules -> {repo}; verify them; repoint {launcher} {prev.name} -> {d.name} "
            f"(backup {launcher.name}.{prev.name}); restart {cfg['unit']}; wait <= {cfg['wait_s']} s for active + "
            f"{cfg['settle_s']} s settle; restore {prev.name} if not active")
        return EXIT_OK
    if not d.exists():
        r = host.run(["git", "-C", str(repo), "worktree", "add", "--detach", str(d), sha])
        if r.returncode != 0 or not d.is_dir():
            say(f"STOP: git worktree add failed (exit {r.returncode}) — launcher not repointed")
            record(host, {"to": sha, "from": str(prev), "outcome": "STOPPED", "detail": "worktree add failed"})
            return EXIT_STOP
        say(f"tree {d} (detached worktree at {sha[:8]})")
    for name in (".env", "node_modules"):
        link = d / name
        if not link.exists() and not link.is_symlink():
            os.symlink(repo / name, link)
            say(f"link {name} -> {repo / name}")
    problems = link_problems(cfg, d)
    if problems:
        for p in problems:
            say(f"STOP: {p}")
        say("launcher not repointed; the running daemon is untouched")
        record(host, {"to": sha, "from": str(prev), "outcome": "STOPPED", "detail": "; ".join(problems)})
        return EXIT_STOP
    backup = launcher.with_name(f"{launcher.name}.{prev.name}")
    shutil.copy2(launcher, backup)
    text = launcher.read_text(encoding="utf-8")
    launcher.write_text(CD_RE.sub(lambda m: f"cd {d}", text, count=1), encoding="utf-8")
    say(f"launcher {prev.name} -> {d.name} (backup {backup.name}); restarting {cfg['unit']}")
    ok, words = restart_and_wait(cfg, host)
    if ok:
        for ln in journal_tail(cfg, host):
            say(f"journal: {ln[:200]}")
        say(f"PASS — {cfg['unit']} runs {d.name}: {words}; previous pin {prev.name} (backup {backup.name})")
        record(host, {"to": sha, "from": str(prev), "tree": str(d), "backup": str(backup), "outcome": "PASS",
                      "detail": words})
        return EXIT_OK
    say(f"FAIL — {words}; restoring the previous pin {prev.name}")
    for ln in journal_tail(cfg, host):
        say(f"journal: {ln[:200]}")
    shutil.copy2(backup, launcher)
    rok, rwords = restart_and_wait(cfg, host)
    outcome = "RESTORED" if rok else "RESTORE FAILED"
    say(f"{outcome} — {cfg['unit']} on {prev.name}: {rwords}" + ("" if rok else " — needs a human"))
    record(host, {"to": sha, "from": str(prev), "tree": str(d), "backup": str(backup), "outcome": outcome,
                  "detail": f"{words}; restore: {rwords}"})
    return EXIT_RESTORED if rok else EXIT_FAIL


def status(cfg: dict, host, as_json: bool = False) -> int:
    drift = pin_drift(cfg["repo"], cfg["launcher"], host)
    drift["unit"] = cfg["unit"]
    drift["active"] = is_active(cfg, host)
    if as_json:
        print(json.dumps(drift, indent=2))
    else:
        print(f"{cfg['unit']} {drift['active']} · {drift['words']}")
    return EXIT_OK


def locked(fn):
    def wrapper(*a, **kw):
        p = ORCH_DIR / "state" / "deploy-agentic.lock"
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "w") as fh:
            try:
                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                say("another deploy holds state/deploy-agentic.lock — nothing done")
                return EXIT_LOCKED
            return fn(*a, **kw)
    return wrapper


def parse(argv: list):
    p = argparse.ArgumentParser(prog="deploy_agentic.py", description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("deploy")
    d.add_argument("sha")
    d.add_argument("--dry-run", action="store_true")
    d.add_argument("--force", action="store_true")
    sub.add_parser("status").add_argument("--json", action="store_true")
    return p.parse_args(argv)


def main(argv: list, host=None, cfg: Optional[dict] = None) -> int:
    try:
        args = parse(argv)
    except SystemExit as e:
        return EXIT_USAGE if e.code else EXIT_OK
    host = host or Host()
    cfg = cfg or config()
    if args.cmd == "status":
        return status(cfg, host, args.json)
    if args.dry_run:
        return deploy(cfg, host, args.sha, dry_run=True, force=args.force)
    return locked(deploy)(cfg, host, args.sha, dry_run=False, force=args.force)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
