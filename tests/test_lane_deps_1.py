"""[LANE-DEPS-BUILD-1] [LANE-DEPS-LOCKDIFF-1] S7-CORE-87 Lane AXE (Kanban 1889 parked: a lane could not dry-run a route
that adds an npm package). A fake npm on PATH and tmp_path trees only: nothing reaches the registry, a repo checkout or
~/_eos.
  LD-1  build: the dry tree gets its own node_modules with the approved package; the live checkout's is untouched;
        npm ran exactly the executor's install + --package-lock-only, then `npm ci`, scripts off
  LD-2  verify passes after build; a manifest edited after the build or a brief approving another version is red
  LD-3  build is idempotent: a re-run starts from the recorded base and writes the same files
  LD-4  the tree: outside the allowed roots, a repo checkout or inside one, a real node_modules it did not build, no
        lockfile — each red, nothing installed, nothing deleted
  LD-5  the brief: no Dependency change line, or a range — red, npm never runs
  LD-6  an unapproved lock change (not the registry, an entry removed or changed) is red; the manifests and the link
        are put back as they were
  LD-7  lock_problems, the pure check, case by case
  LD-8  npm install or npm ci failing is red; everything put back
  LD-9  the kill switch: LANE_DEPS=off or state/lane-deps.off — exit 3, nothing done
  LD-10 check on two folders; usage errors exit 2
"""
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import lane_deps as ld  # noqa: E402

GO = 'George go "All recs" (2026-11-27 08:50 ET, D-S7CORE64-08 (4))'
BRIEF = "#!queue repo=clinical-mp\n# T\n## Dependency change: vitest-axe@0.1.0 (dev) — %s\n" % GO
FAKE_NPM = r'''#!/usr/bin/env python3
import json, os, shutil, sys
from pathlib import Path
a = sys.argv[1:]
log = os.environ["FAKE_NPM_LOG"]
with open(log, "a") as f:
    f.write(" ".join(a) + " | scripts=" + os.environ.get("npm_config_ignore_scripts", "") + "\n")
mode = os.environ.get("FAKE_NPM_MODE", "")
if a and a[0] == "install":
    if mode == "install-fails":
        print("npm ERR! 404"); sys.exit(1)
    spec = a[1]; at = spec.index("@", 1); name, ver = spec[:at], spec[at + 1:]
    block = "devDependencies" if "-D" in a else "dependencies"
    pkg = json.loads(Path("package.json").read_text()); pkg.setdefault(block, {})[name] = ver
    if mode == "also-add":
        pkg.setdefault("dependencies", {})["left-pad"] = "1.3.0"
    Path("package.json").write_text(json.dumps(pkg, indent=2) + "\n")
    lock = json.loads(Path("package-lock.json").read_text())
    lock["packages"][""].setdefault(block, {})[name] = ver
    res = "https://registry.npmjs.org/%s/-/%s-%s.tgz" % (name, name, ver)
    lock["packages"]["node_modules/" + name] = {"version": ver, "resolved": res, "integrity": "sha512-AAAA", "dev": True}
    lock["packages"]["node_modules/axe-core"] = {"version": "4.11.0", "dev": True, "integrity": "sha512-BBBB",
        "resolved": "http://evil.example/axe-core.tgz" if mode == "bad-registry" else "https://registry.npmjs.org/axe-core/-/axe-core-4.11.0.tgz"}
    if mode == "remove-entry":
        del lock["packages"]["node_modules/a"]
    if mode == "change-entry":
        lock["packages"]["node_modules/a"]["version"] = "9.9.9"
    Path("package-lock.json").write_text(json.dumps(lock, indent=2) + "\n")
    print("up to date"); sys.exit(0)
if a and a[0] == "ci":
    nm = Path("node_modules")
    if nm.is_symlink():
        print("ci would delete through a link"); sys.exit(9)
    if nm.exists():
        shutil.rmtree(nm)
    nm.mkdir()
    if mode == "ci-fails":
        print("npm ERR! ci"); sys.exit(1)
    for k, v in json.loads(Path("package-lock.json").read_text())["packages"].items():
        if k:
            d = Path(k); d.mkdir(parents=True, exist_ok=True)
            (d / "package.json").write_text(json.dumps({"version": v["version"]}))
    print("added"); sys.exit(0)
print("unexpected npm " + " ".join(a)); sys.exit(2)
'''


def _pkg():
    return {"name": "cmp", "scripts": {"test": "vitest run"}, "dependencies": {"a": "1.0.0"},
            "devDependencies": {"vitest": "4.1.4"}}


def _lock():
    return {"name": "cmp", "lockfileVersion": 3, "requires": True, "packages": {
        "": {"name": "cmp", "dependencies": {"a": "1.0.0"}, "devDependencies": {"vitest": "4.1.4"}},
        "node_modules/a": {"version": "1.0.0", "resolved": "https://registry.npmjs.org/a/-/a-1.0.0.tgz",
                           "integrity": "sha512-a"},
        "node_modules/vitest": {"version": "4.1.4", "resolved": "https://registry.npmjs.org/vitest/-/vitest-4.1.4.tgz",
                                "integrity": "sha512-v", "dev": True}}}


@pytest.fixture
def w(tmp_path, monkeypatch):
    eos, live = tmp_path / "_eos", tmp_path / "live"
    tree = eos / "s1" / "dry" / "t"
    tree.mkdir(parents=True)
    (live / "node_modules").mkdir(parents=True)
    (live / "node_modules" / "keep.txt").write_text("the live tree\n")
    for d in (tree, live):
        (d / "package.json").write_text(json.dumps(_pkg(), indent=2) + "\n")
        (d / "package-lock.json").write_text(json.dumps(_lock(), indent=2) + "\n")
    os.symlink(live / "node_modules", tree / "node_modules")
    (tmp_path / "repos.yaml").write_text("repos:\n  clinical-mp:\n    project_dir: %s\n" % live)
    (tmp_path / "brief.md").write_text(BRIEF)
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    (bin_ / "npm").write_text(FAKE_NPM)
    (bin_ / "npm").chmod(0o755)
    monkeypatch.setenv("PATH", "%s:%s" % (bin_, os.environ.get("PATH", "")))
    monkeypatch.setenv("FAKE_NPM_LOG", str(tmp_path / "npm.log"))
    monkeypatch.setenv(ld.ROOTS_VAR, str(eos))
    monkeypatch.delenv(ld.OFF_VAR, raising=False)
    monkeypatch.delenv("FAKE_NPM_MODE", raising=False)
    monkeypatch.setattr(ld, "REPOS_YAML", tmp_path / "repos.yaml")
    monkeypatch.setattr(ld, "OFF_FILE", tmp_path / "state" / "lane-deps.off")
    return tmp_path, tree, live


def run(*argv):
    out = []
    rc = ld.main(list(argv), say=out.append)
    return rc, "\n".join(out)


def build(tmp, tree):
    return ld.build(tree, tmp / "brief.md", say=lambda m: None, repos_yaml=tmp / "repos.yaml")


def npm_log(tmp):
    p = tmp / "npm.log"
    return p.read_text().splitlines() if p.exists() else []


def snap(tree):
    return {m: (tree / m).read_bytes() for m in ld.MANIFESTS}


# LD-1
def test_ld1_build_own_tree(w):
    tmp, tree, live = w
    assert build(tmp, tree) == 0
    pkg = json.loads((tree / "package.json").read_text())
    assert pkg["devDependencies"]["vitest-axe"] == "0.1.0" and "vitest-axe" not in pkg["dependencies"]
    nm = tree / "node_modules"
    assert nm.is_dir() and not nm.is_symlink()
    assert json.loads((nm / "vitest-axe" / "package.json").read_text())["version"] == "0.1.0"
    assert sorted(p.name for p in (live / "node_modules").iterdir()) == ["keep.txt"], "the live tree is untouched"
    assert json.loads((live / "package.json").read_text()) == _pkg()
    assert npm_log(tmp) == [
        "install vitest-axe@0.1.0 --save-exact -D --package-lock-only --ignore-scripts --no-audit --no-fund | scripts=true",
        "ci --ignore-scripts --no-audit --no-fund | scripts=true"]
    rec = json.loads((nm / ".lane-deps" / "record.json").read_text())
    assert rec["entries"] == [{"pkg": "vitest-axe", "version": "0.1.0", "kind": "dev"}]
    assert rec["added"] == ["node_modules/axe-core", "node_modules/vitest-axe"]
    assert sorted(p.name for p in tree.iterdir()) == ["node_modules", "package-lock.json", "package.json"]
    assert not any(p.name.startswith(".lane-deps-base") for p in tree.parent.iterdir())


def test_ld1_cli_says_built(w):
    tmp, tree, _ = w
    rc, out = run("build", str(tree), "--brief", str(tmp / "brief.md"))
    assert rc == 0, out
    assert "LANE-DEPS ✅ built" in out and "vitest-axe@0.1.0 (dev)" in out and "+2 entries" in out
    assert "removed (its target untouched)" in out


# LD-2
def test_ld2_verify(w):
    tmp, tree, _ = w
    assert build(tmp, tree) == 0
    rc, out = run("verify", str(tree), "--brief", str(tmp / "brief.md"))
    assert rc == 0 and "LANE-DEPS ✅ verified" in out, out
    (tmp / "brief2.md").write_text(BRIEF.replace("0.1.0", "0.2.0"))
    rc, out = run("verify", str(tree), "--brief", str(tmp / "brief2.md"))
    assert rc == 1 and "the tree was built for" in out
    lock = json.loads((tree / "package-lock.json").read_text())
    lock["packages"]["node_modules/zzz"] = {"version": "1.0.0"}
    (tree / "package-lock.json").write_text(json.dumps(lock))
    rc, out = run("verify", str(tree), "--brief", str(tmp / "brief.md"))
    assert rc == 1 and "package-lock.json changed since the build" in out


def test_ld2_verify_without_build(w):
    tmp, tree, _ = w
    rc, out = run("verify", str(tree), "--brief", str(tmp / "brief.md"))
    assert rc == 1 and "no record" in out


# LD-3
def test_ld3_idempotent(w):
    tmp, tree, _ = w
    assert build(tmp, tree) == 0
    first = snap(tree)
    rec1 = json.loads((tree / "node_modules" / ".lane-deps" / "record.json").read_text())
    assert build(tmp, tree) == 0
    assert snap(tree) == first
    rec2 = json.loads((tree / "node_modules" / ".lane-deps" / "record.json").read_text())
    assert rec2["base"] == rec1["base"] and rec2["built"] == rec1["built"]
    rc, out = run("verify", str(tree), "--brief", str(tmp / "brief.md"))
    assert rc == 0, out


# LD-4
def test_ld4_outside_roots(w, tmp_path):
    tmp, tree, _ = w
    other = tmp / "elsewhere"
    other.mkdir()
    for m in ld.MANIFESTS:
        (other / m).write_bytes((tree / m).read_bytes())
    rc, out = run("build", str(other), "--brief", str(tmp / "brief.md"))
    assert rc == 1 and "not under an allowed root" in out and npm_log(tmp) == []


def test_ld4_repo_checkout_and_inside(w, monkeypatch):
    tmp, tree, live = w
    monkeypatch.setenv(ld.ROOTS_VAR, str(tmp))                     # the checkout under a root: still refused
    for target in (live, live / "sub"):
        target.mkdir(exist_ok=True)
        for m in ld.MANIFESTS:
            (target / m).write_bytes((live / m).read_bytes() if target == live else (tree / m).read_bytes())
        rc, out = run("build", str(target), "--brief", str(tmp / "brief.md"))
        assert rc == 1 and "repo checkout" in out, out
    assert npm_log(tmp) == []
    assert sorted(p.name for p in (live / "node_modules").iterdir()) == ["keep.txt"]


def test_ld4_real_node_modules_not_ours(w):
    tmp, tree, _ = w
    (tree / "node_modules").unlink()
    (tree / "node_modules").mkdir()
    (tree / "node_modules" / "mine.txt").write_text("x")
    rc, out = run("build", str(tree), "--brief", str(tmp / "brief.md"))
    assert rc == 1 and "never deleted here" in out and (tree / "node_modules" / "mine.txt").exists()
    assert npm_log(tmp) == []


def test_ld4_no_lockfile(w):
    tmp, tree, _ = w
    (tree / "package-lock.json").unlink()
    rc, out = run("build", str(tree), "--brief", str(tmp / "brief.md"))
    assert rc == 1 and "the tree has no package-lock.json" in out and npm_log(tmp) == []


# LD-5
def test_ld5_brief_without_line(w):
    tmp, tree, _ = w
    (tmp / "b.md").write_text("#!queue repo=clinical-mp\n# T\n")
    rc, out = run("build", str(tree), "--brief", str(tmp / "b.md"))
    assert rc == 1 and "carries no '## Dependency change:' line" in out and npm_log(tmp) == []


def test_ld5_brief_with_a_range(w):
    tmp, tree, _ = w
    (tmp / "b.md").write_text(BRIEF.replace("vitest-axe@0.1.0", "vitest-axe@^0.1.0"))
    rc, out = run("build", str(tree), "--brief", str(tmp / "b.md"))
    assert rc == 1 and "DEPCHANGE ❌" in out and npm_log(tmp) == []
    assert (tree / "node_modules").is_symlink()


# LD-6
@pytest.mark.parametrize("mode,words", [
    ("bad-registry", "is not resolved from https://registry.npmjs.org/"),
    ("remove-entry", "entry 'node_modules/a' removed"),
    ("change-entry", "entry 'node_modules/a' changed"),
    ("also-add", "dependencies 'left-pad' None → 1.3.0 is not an approved change"),
])
def test_ld6_unapproved_lock_change(w, monkeypatch, mode, words):
    tmp, tree, live = w
    before = snap(tree)
    monkeypatch.setenv("FAKE_NPM_MODE", mode)
    rc, out = run("build", str(tree), "--brief", str(tmp / "brief.md"))
    assert rc == 1 and words in out, out
    assert snap(tree) == before, "the manifests are put back"
    assert (tree / "node_modules").is_symlink() and os.readlink(tree / "node_modules") == str(live / "node_modules")
    assert not any(l.startswith("ci ") for l in npm_log(tmp)), "npm ci never ran"


# LD-7
E = [{"pkg": "vitest-axe", "version": "0.1.0", "kind": "dev"}]


def _added(pkg=None, lock=None):
    p, k = _pkg(), _lock()
    p["devDependencies"]["vitest-axe"] = "0.1.0"
    k["packages"][""]["devDependencies"]["vitest-axe"] = "0.1.0"
    k["packages"]["node_modules/vitest-axe"] = {"version": "0.1.0", "integrity": "sha512-x",
                                                "resolved": "https://registry.npmjs.org/vitest-axe/-/vitest-axe-0.1.0.tgz"}
    return p, k


def test_ld7_approved_add_is_clean():
    p, k = _added()
    probs, added = ld.lock_problems(_pkg(), p, _lock(), k, E)
    assert probs == [] and added == ["node_modules/vitest-axe"]


def test_ld7_cases():
    p, k = _added()
    assert any("not an approved change" in x for x in ld.lock_problems(_pkg(), p, _lock(), k,
                                                                       [dict(E[0], kind="prod")])[0])
    q = json.loads(json.dumps(p)); q["devDependencies"]["vitest-axe"] = "^0.1.0"
    assert any("not the exact approved 0.1.0" in x for x in ld.lock_problems(_pkg(), q, _lock(), k, E)[0])
    q = json.loads(json.dumps(p)); q["scripts"]["x"] = "y"
    assert any("'scripts' changed" in x for x in ld.lock_problems(_pkg(), q, _lock(), k, E)[0])
    assert any("lacks 'vitest-axe'" in x for x in ld.lock_problems(_pkg(), _pkg(), _lock(), k, E)[0])
    m = json.loads(json.dumps(k)); m["lockfileVersion"] = 2
    assert any("lockfileVersion" in x for x in ld.lock_problems(_pkg(), p, _lock(), m, E)[0])
    m = json.loads(json.dumps(k)); m["packages"][""]["devDependencies"]["vitest"] = "4.2.0"
    assert any("root devDependencies 'vitest' changed" in x for x in ld.lock_problems(_pkg(), p, _lock(), m, E)[0])
    m = json.loads(json.dumps(k)); m["packages"][""]["name"] = "other"
    assert any("root entry changed beyond" in x for x in ld.lock_problems(_pkg(), p, _lock(), m, E)[0])
    m = json.loads(json.dumps(k)); m["packages"]["node_modules/l"] = {"link": True, "resolved": "../l"}
    assert any("is a link" in x for x in ld.lock_problems(_pkg(), p, _lock(), m, E)[0])
    m = json.loads(json.dumps(k)); m["packages"]["node_modules/vitest-axe"]["integrity"] = "sha1-x"
    assert any("no sha512 integrity" in x for x in ld.lock_problems(_pkg(), p, _lock(), m, E)[0])


def test_ld7_approved_upgrade_of_its_own_entry():
    base_p, base_k = _added()
    p, k = _added()
    p["devDependencies"]["vitest-axe"] = "0.2.0"
    k["packages"][""]["devDependencies"]["vitest-axe"] = "0.2.0"
    k["packages"]["node_modules/vitest-axe"]["version"] = "0.2.0"
    probs, _ = ld.lock_problems(base_p, p, base_k, k, [dict(E[0], version="0.2.0")])
    assert probs == []


# LD-8
@pytest.mark.parametrize("mode,words", [("install-fails", "`npm install vitest-axe@0.1.0"), ("ci-fails", "`npm ci` exit 1")])
def test_ld8_npm_fails(w, monkeypatch, mode, words):
    tmp, tree, live = w
    before = snap(tree)
    monkeypatch.setenv("FAKE_NPM_MODE", mode)
    rc, out = run("build", str(tree), "--brief", str(tmp / "brief.md"))
    assert rc == 1 and words in out, out
    assert snap(tree) == before
    assert (tree / "node_modules").is_symlink() and os.readlink(tree / "node_modules") == str(live / "node_modules")
    assert sorted(p.name for p in (live / "node_modules").iterdir()) == ["keep.txt"]


# LD-9
def test_ld9_kill_switch(w, monkeypatch):
    tmp, tree, _ = w
    monkeypatch.setenv(ld.OFF_VAR, "OFF")
    for cmd in (["build", str(tree)], ["verify", str(tree)], ["check", str(tree), str(tree)]):
        rc, out = run(*cmd, "--brief", str(tmp / "brief.md"))
        assert rc == 3 and "LANE-DEPS off" in out
    monkeypatch.delenv(ld.OFF_VAR)
    (tmp / "state").mkdir()
    (tmp / "state" / "lane-deps.off").write_text("")
    rc, out = run("build", str(tree), "--brief", str(tmp / "brief.md"))
    assert rc == 3 and npm_log(tmp) == [] and (tree / "node_modules").is_symlink()


# LD-10
def test_ld10_check_and_usage(w):
    tmp, tree, live = w
    new = tmp / "new"
    new.mkdir()
    p, k = _added()
    (new / "package.json").write_text(json.dumps(p))
    (new / "package-lock.json").write_text(json.dumps(k))
    rc, out = run("check", str(live), str(new), "--brief", str(tmp / "brief.md"))
    assert rc == 0 and "lock diff approved: +1 entries" in out, out
    k["packages"].pop("node_modules/a")
    (new / "package-lock.json").write_text(json.dumps(k))
    rc, out = run("check", str(live), str(new), "--brief", str(tmp / "brief.md"))
    assert rc == 1 and "removed" in out
    assert run()[0] == 2 and run("build")[0] == 2 and run("nope", "x")[0] == 2
