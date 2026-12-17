#!/usr/bin/env python3
# filename: scripts/live_git_guard.py
"""[LIVE-GIT-GUARD-1] LIVE-GIT-GUARD-1 · LIVE-GIT-GUARD-EXEMPT-1 · LIVE-GIT-GUARD-INSTALL-1 (bundle LGG1;
S7-CORE-87; D-S7CORE40-13 "git under a live route"; LESSONS L-830 code candidate; RA-3 — a check is added, none loosened).
The live checkout `~/spectricom-clinical-mp` is the firing route's working tree (card rule #14, rule B). Under a live
route only `log show ls-files rev-parse cat-file ls-remote`, a push of `refs/heads/main` and `worktree add --detach` may
run there; lanes ran `grep`, `diff`, `apply --check` and `ls-tree` in it four times on 2026-12-17, and `git fetch` before
(L-830). `bin/git` is a shim: once `install` links `~/bin/git` to it (`~/bin` is ahead of `/usr/bin` on the lanes' PATH
and on the daemon's, `config/repos.yaml` daemon_path), every git call aimed at the live checkout while a route marker
exists is judged here first (no marker: the shim runs git without starting python).

  check -- <git args…>   exit 0 = run it, exit 3 = refused (the shim exits 2 and git never runs). Judged in order:
      not the live checkout (the cwd, every -C, --git-dir / --work-tree, GIT_DIR / GIT_WORK_TREE, realpath'd) → run ·
      no live route (state/running-clinical-mp.json absent, or its pid dead) → run · on the allowed list → run ·
      an orchestrator tool is an ancestor (a python process running a script inside this repo — the daemon,
      orchestrator.py and the executor it starts, prefire.py, finish_route.py, kanban_write.py … — but not one running
      a caller's own command after a `--`, as the leg and lane runners do, nor this file) → run ·
      else refused, one stderr line naming the rule and the allowed list, and one JSON line
      in logs/live-git-guard.jsonl. A marker that does not read counts as a live route (fails closed).
      Allowed: log, show, ls-files, rev-parse, cat-file, ls-remote (D-S7CORE40-13); merge-base, rev-list, archive and
      `branch --show-current` (read-only; card rule #1 merge-base, the push rule's branch check, every lane's archive
      copy, qstat's rev-list); `worktree add --detach` without -b/-B; `push` of main only (main, refs/heads/main, either
      side of a main:main refspec), never forced, deleting, --all, --mirror or --tags; --version / help.
  install [--bin DIR]    link DIR/git (default ~/bin/git) to this repo's bin/git; refuses over any other file.
  uninstall [--bin DIR]  remove DIR/git only when it is that link.
  status [--bin DIR]     installed or not, the switch, the live route now, the log's line count.
  census [--since ISO]   refused / bypassed counts by command and the last five refusals (the dream pass reads it).

Kill switch (George's): LIVE_GIT_GUARD=off (any case) in the environment, or the file state/live-git-guard.off — the
call runs and a would-be refusal is logged as `bypassed`. A guard that fails (an exception, python missing) lets git
run: an added check never stops the pipeline by breaking (the shim treats any exit but 3 as run).
Test hooks: LIVE_GIT_GUARD_LIVE_DIR, _STATE_DIR, _LOG, _REAL_GIT (shim); LIVE_GIT_GUARD_NO_EXEMPT=1 only narrows
(no ancestor exemption). Standard library only (the shim runs it with `python3 -I`).
"""
import argparse
import json
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path
from typing import Iterable, NamedTuple, Optional

HERE = Path(__file__).resolve().parent
ORCH_DIR = HERE.parent
SHIM = ORCH_DIR / "bin" / "git"
LIVE_REPO = "clinical-mp"
LIVE_DIR_DEFAULT = "/home/gkassa/spectricom-clinical-mp"
OFF_ENV = "LIVE_GIT_GUARD"
NO_EXEMPT_ENV = "LIVE_GIT_GUARD_NO_EXEMPT"
OFF_FILE = "live-git-guard.off"
REFUSED_EXIT = 3
RULE = "D-S7CORE40-13"
LOG_MAX_BYTES = 1_000_000
ANCESTOR_DEPTH = 64
NOT_EXEMPT = frozenset({"scripts/live_git_guard.py"})

READ_ONLY = frozenset({"log", "show", "ls-files", "rev-parse", "cat-file", "ls-remote",
                       "merge-base", "rev-list", "archive", "version", "help"})
MAIN_REFS = frozenset({"main", "refs/heads/main"})
PUSH_OK_OPTS = frozenset({"-q", "--quiet", "-v", "--verbose", "--porcelain", "-n", "--dry-run", "--progress",
                          "--no-progress", "--atomic", "--no-verify"})
ALLOWED_TEXT = ("log, show, ls-files, rev-parse, cat-file, ls-remote, merge-base, rev-list, archive, "
                "branch --show-current, worktree add --detach, push of main")
# git's own options before the command; the value-taking ones consume the next word unless written with '='.
GLOBAL_WITH_VALUE = frozenset({"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env", "--super-prefix",
                               "--list-cmds", "--attr-source"})
GLOBAL_INFO = frozenset({"--version", "--help", "-h", "--html-path", "--man-path", "--info-path", "--exec-path"})


class Verdict(NamedTuple):
    run: bool
    verdict: str          # not-live · no-route · exempt · allowed · refused · bypassed
    why: str
    route: Optional[str] = None
    target: Optional[str] = None
    command: Optional[str] = None


def parse(argv: list) -> tuple:
    """(dirs, gitdirs, command, args): every -C in order, --git-dir / --work-tree values, the git command and its args."""
    dirs, gitdirs, i = [], [], 0
    while i < len(argv):
        a = argv[i]
        if a in GLOBAL_INFO:
            return dirs, gitdirs, "version", []
        if a in GLOBAL_WITH_VALUE:
            v = argv[i + 1] if i + 1 < len(argv) else ""
            if a == "-C":
                dirs.append(v)
            elif a in ("--git-dir", "--work-tree"):
                gitdirs.append(v)
            i += 2
            continue
        if a.startswith("--git-dir=") or a.startswith("--work-tree="):
            gitdirs.append(a.split("=", 1)[1])
        elif a.startswith("--exec-path="):
            pass
        elif not a.startswith("-"):
            return dirs, gitdirs, a, argv[i + 1:]
        i += 1
    return dirs, gitdirs, None, []


def _inside(path: str, live: str) -> bool:
    try:
        p = os.path.realpath(path)
    except (OSError, ValueError):
        return False
    return p == live or p.startswith(live + os.sep)


def target_of(argv: list, cwd: str, env: dict, live_dir: str) -> Optional[str]:
    """The live checkout path when this call is aimed at it, else None."""
    live = os.path.realpath(live_dir)
    dirs, gitdirs, _, _ = parse(argv)
    base = cwd
    for d in dirs:
        if d:
            base = os.path.join(base, d)
    cands = [base] + [os.path.join(base, g) for g in gitdirs]
    cands += [os.path.join(base, env[k]) for k in ("GIT_DIR", "GIT_WORK_TREE") if env.get(k)]
    for c in cands:
        if _inside(c, live):
            return c
    return None


def live_route(state_dir: Path) -> Optional[str]:
    """The route firing in the live checkout (its batch id), else None. An unreadable marker counts as live."""
    marker = Path(state_dir) / ("running-%s.json" % LIVE_REPO)
    if not marker.exists():
        return None
    try:
        d = json.loads(marker.read_text())
        pid = int(d["pid"])
    except (OSError, ValueError, KeyError, TypeError):
        return "unreadable %s" % marker.name
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return None
    except PermissionError:
        pass
    except OSError:
        return None
    return str(d.get("batch_id") or "pid %d" % pid)


def allowed(command: Optional[str], args: list) -> bool:
    if command is None or command in READ_ONLY:
        return True
    if command == "branch":
        return args == ["--show-current"]
    if command == "worktree":
        return bool(args) and args[0] == "add" and "--detach" in args[1:] and not ({"-b", "-B"} & set(args[1:]))
    if command == "push":
        pos = []
        for a in args:
            if a.startswith("-"):
                if a not in PUSH_OK_OPTS:
                    return False
            else:
                pos.append(a)
        if len(pos) < 2:
            return False
        for spec in pos[1:]:
            parts = spec.split(":")
            if spec.startswith("+") or len(parts) > 2 or any(p not in MAIN_REFS for p in parts):
                return False
        return True
    return False


def orch_tool(cmdline: list, cwd: str, orch_dir: Path) -> Optional[str]:
    """The repo-relative script when `cmdline` is python running a script of this repo (not a NOT_EXEMPT one, and not
    one running a caller's own command after a `--` separator: a runner is not the tool the command came from)."""
    if not cmdline or not os.path.basename(cmdline[0]).startswith("python"):
        return None
    i = 1
    while i < len(cmdline):
        a = cmdline[i]
        if a in ("-m", "-c"):
            return None
        if a in ("-X", "-W"):
            i += 2
            continue
        if a.startswith("-"):
            i += 1
            continue
        break
    if i >= len(cmdline):
        return None
    try:
        script = os.path.realpath(os.path.join(cwd or "/", cmdline[i]))
        root = os.path.realpath(str(orch_dir))
    except (OSError, ValueError):
        return None
    if not script.startswith(root + os.sep):
        return None
    rel = os.path.relpath(script, root).replace(os.sep, "/")
    if rel in NOT_EXEMPT or "--" in cmdline[i + 1:]:
        return None
    return rel


def ancestors(pid: Optional[int] = None) -> Iterable:
    """(argv, cwd) of each ancestor process, parent first (Linux /proc)."""
    pid = os.getppid() if pid is None else pid
    seen = 0
    while pid > 1 and seen < ANCESTOR_DEPTH:
        seen += 1
        try:
            argv = [a for a in Path("/proc/%d/cmdline" % pid).read_bytes().decode("utf-8", "replace").split("\0") if a]
            try:
                cwd = os.readlink("/proc/%d/cwd" % pid)
            except OSError:
                cwd = "/"
            stat = Path("/proc/%d/stat" % pid).read_text()
            ppid = int(stat.rsplit(")", 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            return
        yield argv, cwd
        pid = ppid


def is_off(env: dict, state_dir: Path) -> Optional[str]:
    if str(env.get(OFF_ENV, "")).lower() == "off":
        return "%s=off" % OFF_ENV
    if (Path(state_dir) / OFF_FILE).exists():
        return "state/%s" % OFF_FILE
    return None


def decide(argv: list, cwd: str, env: dict, live_dir: str, state_dir: Path, orch_dir: Path,
           ancestry: Iterable) -> Verdict:
    target = target_of(argv, cwd, env, live_dir)
    _, _, command, args = parse(argv)
    if target is None:
        return Verdict(True, "not-live", "not the live checkout", command=command)
    route = live_route(state_dir)
    if route is None:
        return Verdict(True, "no-route", "no route is live", target=target, command=command)
    if allowed(command, args):
        return Verdict(True, "allowed", "on the allowed list", route, target, command)
    if str(env.get(NO_EXEMPT_ENV, "")) != "1":
        for cmdline, acwd in ancestry:
            tool = orch_tool(cmdline, acwd, orch_dir)
            if tool:
                return Verdict(True, "exempt", "orchestrator tool %s" % tool, route, target, command)
    off = is_off(env, state_dir)
    if off:
        return Verdict(True, "bypassed", "would be refused; switched off by %s" % off, route, target, command)
    return Verdict(False, "refused", "git %s under the live route" % (command or "?"), route, target, command)


def refusal_line(v: Verdict, argv: list) -> str:
    shown = " ".join(argv[:6]) + (" …" if len(argv) > 6 else "")
    return ("live-git-guard: refused `git %s` — %s is the firing route's tree (route %s; %s, card rule #14). "
            "Under a live route only: %s. Read from a `git archive` copy or a `worktree add --detach` tree instead."
            % (shown, v.target, v.route, RULE, ALLOWED_TEXT))


def log_path(env: dict) -> Path:
    return Path(env.get("LIVE_GIT_GUARD_LOG") or ORCH_DIR / "logs" / "live-git-guard.jsonl")


def record(path: Path, v: Verdict, argv: list, cwd: str) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists() and path.stat().st_size > LOG_MAX_BYTES:
            os.replace(path, str(path) + ".1")
        line = {"at": datetime.now().astimezone().isoformat(timespec="seconds"), "verdict": v.verdict,
                "command": v.command, "argv": argv[:20], "cwd": cwd, "route": v.route, "why": v.why}
        with open(path, "a") as f:
            f.write(json.dumps(line) + "\n")
    except OSError:
        pass


def state_dir_of(env: dict) -> Path:
    return Path(env.get("LIVE_GIT_GUARD_STATE_DIR") or ORCH_DIR / "state")


def cmd_check(argv: list, env: Optional[dict] = None, cwd: Optional[str] = None, ancestry=None) -> int:
    env = dict(os.environ) if env is None else env
    try:
        cwd = cwd or os.getcwd()
    except OSError:
        cwd = env.get("PWD", "/")
    v = decide(argv, cwd, env, env.get("LIVE_GIT_GUARD_LIVE_DIR") or LIVE_DIR_DEFAULT, state_dir_of(env), ORCH_DIR,
               ancestors() if ancestry is None else ancestry)
    if v.verdict in ("refused", "bypassed"):
        record(log_path(env), v, argv, cwd)
    if v.run:
        return 0
    print(refusal_line(v, argv), file=sys.stderr)
    return REFUSED_EXIT


def _bin(a) -> Path:
    return Path(a.bin).expanduser() if a.bin else Path.home() / "bin"


def _is_ours(p: Path) -> bool:
    return p.is_symlink() and os.path.realpath(str(p)) == os.path.realpath(str(SHIM))


def cmd_install(a) -> int:
    t = _bin(a) / "git"
    if _is_ours(t):
        print("live-git-guard: installed already — %s → %s" % (t, SHIM))
        return 0
    if t.exists() or t.is_symlink():
        print("live-git-guard: %s exists and is not the guard's shim — left as it is, not installed" % t)
        return 1
    t.parent.mkdir(parents=True, exist_ok=True)
    os.symlink(str(SHIM), str(t))
    print("live-git-guard: installed — %s → %s" % (t, SHIM))
    return 0


def cmd_uninstall(a) -> int:
    t = _bin(a) / "git"
    if not (t.exists() or t.is_symlink()):
        print("live-git-guard: not installed — %s absent" % t)
        return 0
    if not _is_ours(t):
        print("live-git-guard: %s is not the guard's shim — left as it is" % t)
        return 1
    t.unlink()
    print("live-git-guard: uninstalled — %s removed" % t)
    return 0


def cmd_status(a) -> int:
    env = dict(os.environ)
    t = _bin(a) / "git"
    sd = state_dir_of(env)
    lp = log_path(env)
    lines = sum(1 for _ in open(lp)) if lp.exists() else 0
    print("live-git-guard: %s · git on PATH %s · switch %s · live route %s · log %s (%d lines)" % (
        "installed (%s → %s)" % (t, SHIM) if _is_ours(t) else "not installed (%s)" % t,
        shutil.which("git") or "none", is_off(env, sd) or "on", live_route(sd) or "none", lp, lines))
    return 0


def cmd_census(a) -> int:
    lp = Path(a.log) if a.log else log_path(dict(os.environ))
    rows = []
    if lp.exists():
        for raw in lp.read_text().splitlines():
            try:
                r = json.loads(raw)
            except ValueError:
                continue
            if a.since and str(r.get("at", "")) < a.since:
                continue
            rows.append(r)
    counts = {}
    for r in rows:
        k = (r.get("verdict"), r.get("command"))
        counts[k] = counts.get(k, 0) + 1
    refused = [r for r in rows if r.get("verdict") == "refused"]
    print("live-git-guard census %s%s: refused %d · bypassed %d" % (
        lp, " since %s" % a.since if a.since else "", len(refused), sum(1 for r in rows if r.get("verdict") == "bypassed")))
    for (verdict, command), n in sorted(counts.items(), key=lambda kv: (-kv[1], str(kv[0]))):
        print("  %s git %s: %d" % (verdict, command, n))
    for r in refused[-5:]:
        print("  last: %s git %s (cwd %s, route %s)" % (r.get("at"), " ".join(r.get("argv", [])[:6]), r.get("cwd"),
                                                        r.get("route")))
    return 0


def main(argv: Optional[list] = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "check":
        rest = argv[1:]
        if rest and rest[0] == "--":
            rest = rest[1:]
        return cmd_check(rest)
    p = argparse.ArgumentParser(prog="live_git_guard.py", description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("install", "uninstall", "status"):
        s = sub.add_parser(name)
        s.add_argument("--bin", default=None)
    c = sub.add_parser("census")
    c.add_argument("--since", default=None)
    c.add_argument("--log", default=None)
    a = p.parse_args(argv)
    return {"install": cmd_install, "uninstall": cmd_uninstall, "status": cmd_status, "census": cmd_census}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
