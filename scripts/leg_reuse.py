#!/usr/bin/env python3
# filename: scripts/leg_reuse.py
"""[LEG-REUSE-1] A lane's leg that already passed on this very tree is not run a second time.

Why (S7-CORE-92 Lane OE7, measured 2026-12-21, lane-OE7/measured.md): lane HB1 ran four dry runs of one patch on one main
because of a flake already on main and a clock step — about 36 of its 50 leg minutes were files that had passed on the same tree
minutes before; its `calls` leg ran 46 files its `pinset` leg had just passed; SW1 and SIM14 ran their pin_leg files
again in the full finish. Nothing had changed between those runs.

legrun.sh calls it around each leg:
  plan    before the run. Exit 0 = run the command as given; 10 = every part passed before on this tree, nothing to run
          (<out>/<name>.log, .rc and a summary line are written); 11 = run the command in <out>/<name>.argv (NUL
          separated): the same command with only the files that have no green on this tree.
  record  after the run (--rc). A green run is added to the lane's store; a red never is. Exit 1 when part of the leg was
          reused and the tree changed while the rest ran (the two parts would speak of different trees).

What must be identical for a green to be used again — anything else runs:
  · the tree: main's sha (the dry copy's `main <sha>` commit), the patch's sha256 (`git diff --cached --binary HEAD`, as
    patch.sh cuts it), the git tree of the working files, and every ignored file (path, size, time);
  · the command without its test files, the folder, the environment (hashed, never written), the installed packages;
  · [LEG-ONCE-PER-TREE-1] each test file: a file that passed in one leg counts for another leg with the same command
    (pinset, calls, pin_leg), named in the line. LEG_REUSE_FILES=off asks for the identical file set.
Never reused: a red; a green older than 6 h; a leg on the live record store or a browser (SIT, Playwright); a run whose
"Test Files" total is not the number of files asked for (only the identical set may use it).
Said each time: one `· leg reuse: …` line on stdout, in the log and in summary.txt; finish_route.py copies it into the
brief's DRY RUN block (FINISH-REUSE-LINES-1). LEG_REUSE=off, or any error here, runs the leg as before, said.
The store is <out-dir>/../leg-reuse.jsonl (the lane folder): no lane reads another lane's.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

RUN, ALL, PART = 0, 10, 11
MAX_AGE_S = 6 * 3600
VAR, FILES_VAR = "LEG_REUSE", "LEG_REUSE_FILES"
SAID = "· leg reuse: "
_TEST_FILE = re.compile(r"(?:^|/)(?:test_[^/]*\.py|[^/]*_test\.py|[^/]*\.(?:test|spec)\.[cm]?[jt]sx?)$")
_LIVE = re.compile(r"(?:^|[/.])sit(?:[/.]|$)|playwright", re.IGNORECASE)
_ANSI = re.compile(r"\x1b\[[0-9;]*m")
_FILES_LINE = re.compile(r"^ *Test Files .*\((\d+)\) *$", re.MULTILINE)
_COUNT_LINE = re.compile(r"\d+ (?:passed|failed|skipped)")
# per-process names: they differ between two identical runs and no test reads them
ENV_SKIP = {"PWD", "OLDPWD", "SHLVL", "_", "TERM", "COLUMNS", "LINES", "WSL_INTEROP", "WINDOWID", "SMALL", VAR,
            FILES_VAR}


def off(var: str) -> bool:
    return os.environ.get(var, "").strip().lower() == "off"


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _git(tree: Path, *args, env=None) -> bytes:
    r = subprocess.run(["git", "-C", str(tree), *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
    if r.returncode != 0:
        raise OSError("git %s exit %d in %s: %s" % (args[0], r.returncode, tree,
                                                    r.stderr.decode("utf-8", "replace").strip()[-160:]))
    return r.stdout


def env_key(environ) -> str:
    """One hash of the environment; the values are never written anywhere."""
    e = {k: v for k, v in environ.items() if k not in ENV_SKIP}
    e["PATH"] = ":".join(dict.fromkeys(e.get("PATH", "").split(":")))       # nvm.sh sourced twice repeats entries
    return _sha(json.dumps(sorted(e.items())).encode("utf-8", "surrogateescape"))


def tree_state(tree: Path, environ=None) -> dict:
    """What the leg would run on: main, patch, git tree, and one key over those + packages, ignored files, env."""
    head = _git(tree, "log", "-1", "--format=%H %s").decode("utf-8", "replace").strip()
    sha, _, subject = head.partition(" ")
    m = re.match(r"^main ([0-9a-f]{7,40})$", subject)
    with tempfile.TemporaryDirectory(prefix="leg-reuse-") as t:             # nothing is written into the copy's .git
        index = _git(tree, "rev-parse", "--git-path", "index").decode().strip()
        if (tree / index).is_file():
            shutil.copy2(tree / index, os.path.join(t, "index"))
        objects = _git(tree, "rev-parse", "--git-path", "objects").decode().strip()
        os.mkdir(os.path.join(t, "objects"))
        env = dict(os.environ, GIT_INDEX_FILE=os.path.join(t, "index"), GIT_OBJECT_DIRECTORY=os.path.join(t, "objects"),
                   GIT_ALTERNATE_OBJECT_DIRECTORIES=os.path.abspath(tree / objects))
        _git(tree, "add", "-A", env=env)
        files = _git(tree, "write-tree", env=env).decode().strip()
        patch = _sha(_git(tree, "diff", "--cached", "--binary", "HEAD", env=env))
    rest = []
    for rel in sorted(_git(tree, "ls-files", "-o", "-i", "--exclude-standard", "--directory", "-z").split(b"\0")):
        name = rel.decode("utf-8", "surrogateescape")
        if not name or "__pycache__" in name or name.endswith(".pyc"):
            continue
        p = tree / name.rstrip("/")
        if p.name == "node_modules":                                        # the packages: which, and its own lock copy
            lock = p / ".package-lock.json"
            rest.append((name, os.path.realpath(p), _sha(lock.read_bytes()) if lock.is_file() else ""))
        elif name.endswith("/") or not p.is_file():
            rest.append((name, "", ""))
        else:
            st = p.stat()
            rest.append((name, str(st.st_size), str(st.st_mtime_ns)))
    out = {"main": m.group(1) if m else sha, "patch": patch, "tree": files}
    out["key"] = _sha(json.dumps([out["main"], patch, files, os.path.realpath(tree), rest,
                                  env_key(environ if environ is not None else os.environ)]).encode())
    return out


def split_files(argv: list, tree: Path) -> tuple:
    """(the command without its test files, the test files once each, in order)."""
    cmd, files = [], []
    for a in argv:
        if _TEST_FILE.search(a) and (tree / a).is_file():
            if a not in files:
                files.append(a)
        else:
            cmd.append(a)
    return cmd, files


def live_store(argv: list) -> bool:
    return any(_LIVE.search(a) for a in argv)


def read_store(path: Path, now: float) -> list:
    """The greens still young enough; an unreadable line is no green."""
    out = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return out
    for line in lines:
        try:
            r = json.loads(line)
            if 0 <= now - float(r["ts"]) <= MAX_AGE_S and isinstance(r["files"], list) and r["key"] and r["cmd"]:
                out.append(r)
        except (ValueError, KeyError, TypeError):
            continue
    return out


def green_for(files: list, cmd: list, key: str, store: list, by_file: bool) -> dict:
    """{file: the record it passed in}; for a command with no test file {"": record}. Newest record first."""
    got = {}
    for r in reversed(store):
        if r["key"] != key or r["cmd"] != cmd:
            continue
        if set(r["files"]) == set(files):
            return {f: r for f in files} if files else {"": r}
        if by_file and files and r.get("counted"):
            for f in files:
                if f in r["files"]:
                    got.setdefault(f, r)
    return got


def sources(got: dict) -> str:
    """'pinapp3 22:20:41 (25), pinsrv1 22:17:18 (21)' — the runs the greens came from."""
    n, seen = {}, {}
    for r in got.values():
        k = "%s %s" % (r["name"], r["at"][11:19])
        n[k] = n.get(k, 0) + 1
        seen[k] = r["at"]
    return ", ".join("%s (%d)" % (k, n[k]) for k in sorted(n, key=lambda k: seen[k]))


def said_line(name: str, got: dict, total: int, st: dict) -> str:
    what = "the whole command" if "" in got else "%d of %d file(s)" % (len(got), total)
    return "%s`%s` %s passed before on this tree and not run again — from %s, main %s, patch %s, same command" % (
        SAID, name, what, sources(got), st["main"][:8], st["patch"][:8])


def result_line(got: dict, node: bool) -> str:
    """The line leg.sh reads last. Its own words say the files were reused, never that they ran now."""
    if "" in got:
        return "reused: %s" % (next(iter(got.values())).get("summary") or "exit 0")
    if node:
        return " Test Files  %d passed (%d) reused" % (len(got), len(got))
    return "reused: %d passed file(s) from earlier on this tree" % len(got)


def is_node(cmd: list) -> bool:
    return any("vitest" in a for a in cmd)


def log_since(log: Path, start: int) -> str:
    """This run's own part of the log (the leg runner appends to a log that is already there)."""
    try:
        with log.open("rb") as f:
            f.seek(start)
            return _ANSI.sub("", f.read().decode("utf-8", "replace"))
    except OSError:
        return ""


def last_count(text: str) -> str:
    hits = [l.strip().strip("=").strip() for l in text.splitlines() if _COUNT_LINE.search(l)]
    return hits[-1][:160] if hits else ""


def append(path: Path, text: str) -> None:
    with path.open("a", encoding="utf-8") as f:
        f.write(text + "\n")


def plan(out: Path, name: str, tree: Path, argv: list, say=print) -> int:
    for left in (out / (name + ".plan.json"), out / (name + ".argv")):
        if left.exists():
            left.unlink()
    if off(VAR):
        say("%s%s=off — `%s` runs in full, said" % (SAID, VAR, name))
        return RUN
    if live_store(argv):
        return RUN                                                          # the live store is not in the key
    st = tree_state(tree)
    cmd, files = split_files(argv, tree)
    got = green_for(files, cmd, st["key"], read_store(out.parent / "leg-reuse.jsonl", time.time()), not off(FILES_VAR))
    todo = [f for f in files if f not in got]
    if got and todo:
        drop = set(got)
        (out / (name + ".argv")).write_bytes(b"\0".join(a.encode("utf-8", "surrogateescape") for a in argv
                                                       if a not in drop) + b"\0")
    line = said_line(name, got, len(files), st) if got else ""
    log = out / (name + ".log")
    rec = {"state": st, "cmd": cmd, "files": todo, "line": line, "node": is_node(cmd), "reused": sorted(got),
           "log_from": log.stat().st_size if log.is_file() else 0,
           "result": result_line(got, is_node(cmd)) if got else ""}
    (out / (name + ".plan.json")).write_text(json.dumps(rec) + "\n", encoding="utf-8")
    if not got:
        return RUN
    if todo:
        return PART
    say(line)
    append(log, "%s\n%s" % (line, rec["result"]))
    (out / (name + ".rc")).write_text("0\n", encoding="utf-8")
    append(out / "summary.txt", "== %s reused %s\n   %s" % (name, datetime.now().strftime("%H:%M:%S"), line))
    return ALL


def record(out: Path, name: str, tree: Path, rc: int, say=print) -> int:
    p = out / (name + ".plan.json")
    if off(VAR) or not p.is_file():
        return 0
    rec = json.loads(p.read_text(encoding="utf-8"))
    log = out / (name + ".log")
    now = tree_state(tree)
    same = now["key"] == rec["state"]["key"]
    text = log_since(log, rec["log_from"])
    ran = last_count(text)
    if rec["reused"]:
        if not same:
            say("%s`%s` — the tree changed while the leg ran; its reused part speaks of the tree before: the leg is "
                "red, run it again" % (SAID, name))
            return 1
        say(rec["line"])
        result = rec["result"]
        if not rec["node"]:
            result = "%s; run now: %s" % (result, ran or "exit %d" % rc)
        append(log, "%s\n%s" % (rec["line"], result))
        append(out / "summary.txt", "   %s" % rec["line"])
    if rc != 0 or not same:
        return 0                                                            # a red is never a green for later
    counted = True
    if rec["node"]:
        n = _FILES_LINE.findall(text)
        counted = bool(n) and int(n[0]) == len(rec["files"])
    append(out.parent / "leg-reuse.jsonl", json.dumps(
        {"ts": time.time(), "at": datetime.now().isoformat(timespec="seconds"), "name": name, "key": now["key"],
         "main": now["main"], "patch": now["patch"], "tree": now["tree"], "cmd": rec["cmd"], "files": rec["files"],
         "counted": counted, "summary": ran}))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("action", choices=("plan", "record"))
    ap.add_argument("--out", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--dir", required=True)
    ap.add_argument("--rc", type=int, default=0)
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = []
    if "--" in argv:
        i = argv.index("--")
        argv, cmd = argv[:i], argv[i + 1:]
    a = ap.parse_args(argv)
    out, tree = Path(a.out), Path(a.dir)
    try:
        if a.action == "record":
            return record(out, a.name, tree, a.rc)
        return plan(out, a.name, tree, cmd)
    except (OSError, ValueError, KeyError) as e:
        print("%s`%s` %s not done (%s)" % (SAID, a.name, a.action, e))
        if a.action == "record":
            try:                                                            # a part-reused leg never passes unjudged
                return 1 if json.loads((out / (a.name + ".plan.json")).read_text(encoding="utf-8"))["reused"] else 0
            except (OSError, ValueError, KeyError):
                return 0
        for left in (out / (a.name + ".plan.json"), out / (a.name + ".argv")):
            if left.exists():
                left.unlink()
        return RUN


if __name__ == "__main__":
    sys.exit(main())
