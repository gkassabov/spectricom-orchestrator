#!/usr/bin/env python3
# filename: scripts/lane_deps.py
"""[LANE-DEPS-BUILD-1] [LANE-DEPS-LOCKDIFF-1] S7-CORE-87 Lane AXE (RA-3: a path and a check added; nothing loosened).

Why: a route that adds an npm package carries `## Dependency change: <pkg>@<exact version> (dev|prod) — George go "…"`
(prefire DEPCHANGE, ORCH-NPM-FROZEN-1; the executor's npm hook then allows exactly that one install). The executor
side works (000635, zod@4.3.6). The AUTHOR side did not: a lane's dry tree links the live checkout's node_modules
(rule #14: never install there; L-92), and neither the finisher nor the leg runner had a dependency step, so no lane could run
tsc or the new tests of a route whose package is not installed yet (Kanban 1889, the member-portal axe SIT, parked
12-17 21:3x). This is the one governed way for a lane to give its dry tree its own dependency tree.

  python3 scripts/lane_deps.py build  <tree> --brief <brief.md>    # the tree's own node_modules, approved deps added
  python3 scripts/lane_deps.py verify <tree> --brief <brief.md>    # what finish_route step 1 runs (cheap, no install)
  python3 scripts/lane_deps.py check  <base dir> <new dir> --brief <brief.md>   # the lock-diff check alone

build, in this order; the first red restores the tree's package.json / package-lock.json and exits 1:
  1 the brief's good `## Dependency change:` entries, read by prefire.dependency_changes (the one owner of the
    grammar); a DEPCHANGE refusal or no entry at all is a red.
  2 the tree: its realpath sits under an allowed root (default ~/_eos; LANE_DEPS_ROOTS) and is not, and is not inside,
    a repo checkout config/repos.yaml names (project_dir) — never the live checkout. It holds package.json and
    package-lock.json. node_modules is a link (removed — the link only, never its target), absent, or a tree this
    tool built (its record present); any other real node_modules is a red (never deleted).
  3 for each entry: `npm install <pkg>@<version> --save-exact [-D] --package-lock-only --ignore-scripts --no-audit
    --no-fund` — the executor's own allowed install plus lock-only.
  4 the lock-diff check (lock_problems): package.json changes only the approved names, in their block (dev →
    devDependencies, prod → dependencies), at the exact version; nothing else in it changes. package-lock.json keeps
    its lockfileVersion; no existing package entry is removed or changed (the root entry may change only by the
    approved names; an approved package's own entry may change); every added entry is resolved from
    https://registry.npmjs.org/ with a sha512 integrity, and none is a link.
  5 `npm ci --ignore-scripts --no-audit --no-fund` (npm_config_ignore_scripts=true) in the tree.
  6 each approved package is installed at its version (node_modules/<pkg>/package.json).
  7 the record `node_modules/.lane-deps/record.json` (entries, base and built sha256s, added lock entries) and the
    base files beside it; a re-run starts again from those base files (idempotent).
verify: the record matches the brief's entries, the tree's package.json / package-lock.json still hash to what build
wrote, the lock-diff check passes against the recorded base, node_modules is a real folder, every approved package is
installed at its version.
Kill switch (George's): LANE_DEPS=off (any case) or the file state/lane-deps.off — every command prints one line and
exits 3, nothing done. Exit 0 ok, 1 a red (each problem one 'LANE-DEPS ❌' line), 2 usage, 3 off.
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Optional

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OFF_VAR = "LANE_DEPS"
OFF_FILE = ROOT / "state" / "lane-deps.off"
ROOTS_VAR = "LANE_DEPS_ROOTS"                      # ':'-separated allowed roots; default ~/_eos
REPOS_YAML = ROOT / "config" / "repos.yaml"
REGISTRY = "https://registry.npmjs.org/"
RECORD_DIR = Path("node_modules") / ".lane-deps"
MANIFESTS = ("package.json", "package-lock.json")
NPM_FLAGS = ["--ignore-scripts", "--no-audit", "--no-fund"]
NPM_TIMEOUT_S = 1800
EXIT_OK, EXIT_RED, EXIT_USAGE, EXIT_OFF = 0, 1, 2, 3


class Red(Exception):
    """One or more problems: the command stops."""

    def __init__(self, problems):
        self.problems = [problems] if isinstance(problems, str) else list(problems)
        super().__init__("; ".join(self.problems))


def is_off() -> bool:
    return os.environ.get(OFF_VAR, "").strip().lower() == "off" or Path(OFF_FILE).exists()


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# -- the brief -----------------------------------------------------------------------------------------------------
def brief_entries(brief: Path) -> list:
    """The brief's good Dependency change entries [{pkg, version, kind}], through prefire (the grammar's one owner)."""
    sys.path.insert(0, str(ROOT))
    import prefire  # noqa: E402
    if not brief.is_file():
        raise Red("the brief %s is not a readable file" % brief)
    good, problems = prefire.dependency_changes(brief)
    if problems:
        raise Red(problems)
    if not good:
        raise Red("the brief %s carries no '## Dependency change:' line — a dependency enters only by a George-approved "
                  "exact line (OC-3, D-S7CORE51-18)" % brief.name)
    return good


# -- the tree ------------------------------------------------------------------------------------------------------
def allowed_roots() -> list:
    raw = os.environ.get(ROOTS_VAR, "").strip()
    roots = [r for r in raw.split(":") if r.strip()] if raw else [str(Path.home() / "_eos")]
    return [Path(os.path.realpath(os.path.expanduser(r))) for r in roots]


def repo_checkouts(repos_yaml: Optional[Path] = None) -> list:
    """Every `project_dir` config/repos.yaml names (realpath'd); [] when unreadable."""
    repos_yaml = Path(repos_yaml or REPOS_YAML)
    try:
        import yaml
        repos = (yaml.safe_load(repos_yaml.read_text(encoding="utf-8")) or {}).get("repos") or {}
    except Exception:       # noqa: BLE001 — an unreadable config names no checkout; the root rule still holds
        return []
    out = []
    for r in repos.values() if isinstance(repos, dict) else []:
        if isinstance(r, dict) and r.get("project_dir"):
            out.append(Path(os.path.realpath(os.path.expanduser(str(r["project_dir"])))))
    return out


def _under(p: Path, root: Path) -> bool:
    return p == root or root in p.parents


def tree_problems(tree: Path, repos_yaml: Optional[Path] = None) -> list:
    """Why `tree` may not get its own dependency tree here; [] when it may."""
    real = Path(os.path.realpath(tree))
    if not real.is_dir():
        return ["the tree %s is not a folder" % tree]
    if not any(_under(real, r) for r in allowed_roots()):
        return ["the tree %s is not under an allowed root (%s) — lane dry trees only"
                % (real, ", ".join(str(r) for r in allowed_roots()))]
    for c in repo_checkouts(repos_yaml):
        if _under(real, c):
            return ["the tree %s is (inside) the repo checkout %s — never install there (rule #14, L-92)" % (real, c)]
    probs = ["the tree has no %s" % m for m in MANIFESTS if not (real / m).is_file()]
    nm = real / "node_modules"
    if nm.exists() and not nm.is_symlink() and not (real / RECORD_DIR / "record.json").is_file():
        probs.append("the tree's node_modules is a real folder this tool did not build — remove or rename it yourself "
                     "(it is never deleted here)")
    return probs


# -- the lock-diff check -------------------------------------------------------------------------------------------
_BLOCK = {"dev": "devDependencies", "prod": "dependencies"}


def lock_problems(base_pkg: dict, new_pkg: dict, base_lock: dict, new_lock: dict, entries: list) -> tuple:
    """(problems, added lock entry keys). [] problems: package.json and the lockfile changed only by the approved
    entries, every added package from the registry with a sha512 integrity."""
    probs: list = []
    names = {e["pkg"]: e for e in entries}
    for key in sorted(set(base_pkg) | set(new_pkg)):
        if key in _BLOCK.values():
            continue
        if base_pkg.get(key) != new_pkg.get(key):
            probs.append("package.json '%s' changed — only the approved dependencies may change" % key)
    for kind, block in _BLOCK.items():
        b, n = base_pkg.get(block) or {}, new_pkg.get(block) or {}
        for name in sorted(set(b) | set(n)):
            if b.get(name) == n.get(name):
                continue
            e = names.get(name)
            if not e or e["kind"] != kind:
                probs.append("package.json %s '%s' %s → %s is not an approved change" % (block, name, b.get(name),
                                                                                        n.get(name)))
            elif n.get(name) != e["version"]:
                probs.append("package.json %s '%s' is %s, not the exact approved %s" % (block, name, n.get(name),
                                                                                       e["version"]))
    for e in entries:
        if (new_pkg.get(_BLOCK[e["kind"]]) or {}).get(e["pkg"]) != e["version"]:
            probs.append("package.json %s lacks '%s': '%s'" % (_BLOCK[e["kind"]], e["pkg"], e["version"]))
    if base_lock.get("lockfileVersion") != new_lock.get("lockfileVersion"):
        probs.append("package-lock.json lockfileVersion %s → %s" % (base_lock.get("lockfileVersion"),
                                                                    new_lock.get("lockfileVersion")))
    bp, np_ = base_lock.get("packages") or {}, new_lock.get("packages") or {}
    own = {"node_modules/" + n for n in names}
    for k in sorted(bp):
        if k not in np_:
            probs.append("package-lock.json entry '%s' removed" % k)
        elif bp[k] != np_[k] and k not in own:
            if k == "":
                rb = {x: y for x, y in bp[k].items() if x not in _BLOCK.values()}
                rn = {x: y for x, y in np_[k].items() if x not in _BLOCK.values()}
                if rb != rn:
                    probs.append("package-lock.json root entry changed beyond its dependency lists")
                for block in _BLOCK.values():
                    ob, nb = bp[k].get(block) or {}, np_[k].get(block) or {}
                    for name in sorted(set(ob) | set(nb)):
                        if ob.get(name) != nb.get(name) and name not in names:
                            probs.append("package-lock.json root %s '%s' changed — not approved" % (block, name))
            else:
                probs.append("package-lock.json entry '%s' changed (%s → %s)" % (k, bp[k].get("version"),
                                                                               np_[k].get("version")))
    added = sorted(k for k in np_ if k not in bp)
    for k in added:
        v = np_[k] if isinstance(np_[k], dict) else {}
        if v.get("link"):
            probs.append("package-lock.json added entry '%s' is a link" % k)
        elif not str(v.get("resolved", "")).startswith(REGISTRY):
            probs.append("package-lock.json added entry '%s' is not resolved from %s (%s)" % (k, REGISTRY,
                                                                                            v.get("resolved")))
        elif not str(v.get("integrity", "")).startswith("sha512-"):
            probs.append("package-lock.json added entry '%s' has no sha512 integrity" % k)
    return probs, added


def _load(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise Red("%s unreadable as JSON (%s)" % (path, e))


def check_dirs(base: Path, new: Path, entries: list) -> tuple:
    return lock_problems(_load(base / "package.json"), _load(new / "package.json"),
                         _load(base / "package-lock.json"), _load(new / "package-lock.json"), entries)


# -- npm -----------------------------------------------------------------------------------------------------------
def npm(args: list, cwd: Path) -> tuple:
    exe = shutil.which("npm")
    if not exe:
        return 127, "npm not on PATH"
    env = dict(os.environ, npm_config_ignore_scripts="true")
    try:
        p = subprocess.run([exe, *args], cwd=str(cwd), capture_output=True, text=True, timeout=NPM_TIMEOUT_S, env=env)
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except subprocess.TimeoutExpired:
        return 124, "npm %s timed out after %d s" % (args[0] if args else "", NPM_TIMEOUT_S)


def install_args(e: dict) -> list:
    return ["install", "%s@%s" % (e["pkg"], e["version"]), "--save-exact"] + (["-D"] if e["kind"] == "dev" else []) \
        + ["--package-lock-only"] + NPM_FLAGS


def installed_problems(tree: Path, entries: list) -> list:
    probs = []
    nm = tree / "node_modules"
    if nm.is_symlink() or not nm.is_dir():
        return ["the tree's node_modules is %s, not its own folder" % ("a link" if nm.is_symlink() else "missing")]
    for e in entries:
        try:
            have = json.loads((nm / e["pkg"] / "package.json").read_text(encoding="utf-8")).get("version")
        except (OSError, ValueError):
            have = None
        if have != e["version"]:
            probs.append("node_modules/%s is %s, not %s" % (e["pkg"], have or "missing", e["version"]))
    return probs


# -- commands ------------------------------------------------------------------------------------------------------
def build(tree: Path, brief: Path, say=print, repos_yaml: Optional[Path] = None) -> int:
    entries = brief_entries(brief)
    probs = tree_problems(tree, repos_yaml)
    if probs:
        raise Red(probs)
    tree = Path(os.path.realpath(tree))
    rec_dir = tree / RECORD_DIR
    stash = tree.parent / (".lane-deps-base-%s" % tree.name)        # outside the tree: never in a lane's patch
    if stash.exists():
        shutil.rmtree(stash)
    stash.mkdir()
    for m in MANIFESTS:                                             # a re-run starts from the recorded base
        src = rec_dir / "base" / m if (rec_dir / "base" / m).is_file() else tree / m
        shutil.copy2(src, stash / m)
    nm = tree / "node_modules"
    link = os.readlink(nm) if nm.is_symlink() else None
    try:
        for m in MANIFESTS:
            shutil.copy2(stash / m, tree / m)
        for e in entries:
            rc, out = npm(install_args(e), tree)
            if rc != 0:
                raise Red("`npm %s` exit %d: %s" % (" ".join(install_args(e)), rc, out.strip()[-300:]))
        probs, added = check_dirs(stash, tree, entries)
        if probs:
            raise Red(probs)
        if link is not None:
            nm.unlink()                                             # the link only, never its target
            say("· node_modules was a link to %s — removed (its target untouched)" % link)
        rc, out = npm(["ci"] + NPM_FLAGS, tree)
        if rc != 0:
            raise Red("`npm ci` exit %d: %s" % (rc, out.strip()[-300:]))
        probs = installed_problems(tree, entries)
        if probs:
            raise Red(probs)
    except Red:
        for m in MANIFESTS:
            shutil.copy2(stash / m, tree / m)
        shutil.rmtree(stash, ignore_errors=True)
        if link is not None and not nm.is_symlink():               # put the lane's link back as it was
            if nm.is_dir():
                shutil.rmtree(nm)                                   # what a failed `npm ci` left in the tree
            os.symlink(link, nm)
        raise
    (rec_dir / "base").mkdir(parents=True, exist_ok=True)
    for m in MANIFESTS:
        shutil.copy2(stash / m, rec_dir / "base" / m)
    shutil.rmtree(stash, ignore_errors=True)
    record = {"entries": entries, "base": {m: sha256(rec_dir / "base" / m) for m in MANIFESTS},
              "built": {m: sha256(tree / m) for m in MANIFESTS}, "added": added, "brief": str(brief)}
    (rec_dir / "record.json").write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")
    say("LANE-DEPS ✅ built %s: %s · package-lock.json +%d entries (%s) · record %s"
        % (tree, ", ".join("%s@%s (%s)" % (e["pkg"], e["version"], e["kind"]) for e in entries), len(added),
           ", ".join(added[:8]) + (" …" if len(added) > 8 else ""), rec_dir / "record.json"))
    return EXIT_OK


def verify(tree: Path, brief: Path, say=print) -> int:
    entries = brief_entries(brief)
    tree = Path(os.path.realpath(tree))
    rec_dir = tree / RECORD_DIR
    rec = _load(rec_dir / "record.json") if (rec_dir / "record.json").is_file() else None
    if rec is None:
        raise Red("no record %s — run `lane_deps.py build %s --brief <brief>` first" % (rec_dir / "record.json", tree))
    probs = []
    key = lambda es: sorted((e["pkg"], e["version"], e["kind"]) for e in es)  # noqa: E731
    if key(rec.get("entries") or []) != key(entries):
        probs.append("the tree was built for %s; the brief approves %s — build again"
                     % (key(rec.get("entries") or []), key(entries)))
    for m in MANIFESTS:
        if not (tree / m).is_file() or sha256(tree / m) != (rec.get("built") or {}).get(m):
            probs.append("%s changed since the build — build again (the patch must carry what npm wrote)" % m)
    if not probs:
        lp, _ = check_dirs(rec_dir / "base", tree, entries)
        probs += lp
    probs += installed_problems(tree, entries)
    if probs:
        raise Red(probs)
    say("LANE-DEPS ✅ verified %s: %s installed in its own node_modules; lock diff approved (+%d entries)"
        % (tree, ", ".join("%s@%s" % (e["pkg"], e["version"]) for e in entries), len(rec.get("added") or [])))
    return EXIT_OK


def check(base: Path, new: Path, brief: Path, say=print) -> int:
    entries = brief_entries(brief)
    probs, added = check_dirs(base, new, entries)
    if probs:
        raise Red(probs)
    say("LANE-DEPS ✅ lock diff approved: +%d entries (%s)" % (len(added), ", ".join(added[:8])))
    return EXIT_OK


def main(argv=None, say=print) -> int:
    ap = argparse.ArgumentParser(prog="lane_deps.py")
    sub = ap.add_subparsers(dest="cmd")
    for name in ("build", "verify"):
        p = sub.add_parser(name)
        p.add_argument("tree")
        p.add_argument("--brief", required=True)
    p = sub.add_parser("check")
    p.add_argument("base")
    p.add_argument("new")
    p.add_argument("--brief", required=True)
    try:
        a = ap.parse_args(argv)
    except SystemExit:
        return EXIT_USAGE
    if not a.cmd:
        ap.print_usage()
        return EXIT_USAGE
    if is_off():
        say("LANE-DEPS off (%s=off or %s) — nothing done" % (OFF_VAR, OFF_FILE))
        return EXIT_OFF
    try:
        if a.cmd == "build":
            return build(Path(a.tree).expanduser(), Path(a.brief).expanduser(), say)
        if a.cmd == "verify":
            return verify(Path(a.tree).expanduser(), Path(a.brief).expanduser(), say)
        return check(Path(a.base).expanduser(), Path(a.new).expanduser(), Path(a.brief).expanduser(), say)
    except Red as e:
        for p in e.problems:
            say("LANE-DEPS ❌ %s" % p)
        return EXIT_RED


if __name__ == "__main__":
    sys.exit(main())
