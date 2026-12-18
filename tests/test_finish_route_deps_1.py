"""[FINISH-DEPS-1] S7-CORE-87 Lane AXE (RA-3: the finisher only adds a check; Kanban 1889 parked 12-17 because a lane's
legs ran on the linked live node_modules). The fake world of tests/test_finish_route_1.py; nothing real runs.
  FD-1  a draft with no Dependency change line and a patch with no lockfile: nothing new runs
  FD-2  a Dependency change line and no deps_tree: red at step 1, no leg runs, nothing minted
  FD-3  with deps_tree: `lane_deps.py verify <tree> --brief <draft>` runs first, its line is said, its log written
  FD-4  verify not 0: red at step 1 naming the exit and its last line; no leg runs
  FD-5  a patch changing a lockfile with no Dependency change line is red; one changing only package.json is not
  FD-6  a line inside a code fence is not a Dependency change line
  FD-7  --no-legs still verifies the tree (it installs nothing)
  FD-8  FINISH_DEPS=off skips the check, said; deps_tree takes ~
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
import finish_route as fr  # noqa: E402
from tests.test_finish_route_1 import go, w  # noqa: E402,F401  (w: the shared fixture)

LINE = '## Dependency change: vitest-axe@0.1.0 (dev) — George go "All recs" (2026-11-27 08:50 ET, D-S7CORE64-08 (4))\n'
OK = (0, "LANE-DEPS ✅ verified /t: vitest-axe@0.1.0 installed in its own node_modules; lock diff approved (+3 entries)")
LOCK_PATCH = ("diff --git a/package-lock.json b/package-lock.json\n--- a/package-lock.json\n+++ b/package-lock.json\n"
              "@@ -1 +1 @@\n-x\n+y\n")
PKG_PATCH = ("diff --git a/package.json b/package.json\n--- a/package.json\n+++ b/package.json\n@@ -1 +1 @@\n-x\n+y\n")


def with_line(tmp, text=LINE):
    d = tmp / "draft.md"
    d.write_text(d.read_text() + text)


def test_fd1_nothing_new(w, monkeypatch):
    tmp, env = w
    monkeypatch.delenv(fr.DEPS_VAR, raising=False)
    rc, out = go(tmp, env)
    assert rc == 0, out
    assert "deps" not in env.kinds() and "step 1 deps" not in out


def test_fd2_line_without_tree(w, monkeypatch):
    tmp, env = w
    monkeypatch.delenv(fr.DEPS_VAR, raising=False)
    with_line(tmp)
    rc, out = go(tmp, env)
    assert rc == 1 and "✗ step 1 legs: the draft carries a '## Dependency change:' line but the spec names no " \
                       "deps_tree" in out
    assert "leg" not in env.kinds() and env.minted == 0


def test_fd3_verify_runs_first(w, monkeypatch):
    tmp, env = w
    monkeypatch.delenv(fr.DEPS_VAR, raising=False)
    with_line(tmp)
    env.h["deps"] = OK
    rc, out = go(tmp, env, deps_tree=str(tmp / "tree"))
    assert rc == 0, out
    kinds = env.kinds()
    assert kinds.index("deps") < kinds.index("leg")
    argv = [a for k, a, _ in env.calls if k == "deps"][0]
    assert argv[1].endswith("scripts/lane_deps.py") and argv[2:] == ["verify", str(tmp / "tree"), "--brief",
                                                                      str(tmp / "draft.md")]
    assert "· step 1 deps: LANE-DEPS ✅ verified" in out
    assert (tmp / "work" / "legs" / "deps.log").read_text() == OK[1]


def test_fd4_verify_red(w, monkeypatch):
    tmp, env = w
    monkeypatch.delenv(fr.DEPS_VAR, raising=False)
    with_line(tmp)
    env.h["deps"] = (1, "LANE-DEPS ❌ node_modules/vitest-axe is missing, not 0.1.0")
    rc, out = go(tmp, env, deps_tree=str(tmp / "tree"))
    assert rc == 1 and "✗ step 1 legs: deps_tree %s not verified (lane_deps.py verify exit 1) — LANE-DEPS ❌ " \
                       "node_modules/vitest-axe is missing" % (tmp / "tree") in out
    assert "leg" not in env.kinds() and env.minted == 0


def test_fd5_lockfile_in_patch(w, monkeypatch):
    tmp, env = w
    monkeypatch.delenv(fr.DEPS_VAR, raising=False)
    (tmp / "own.patch").write_text(LOCK_PATCH)
    rc, out = go(tmp, env, patch=str(tmp / "own.patch"))
    assert rc == 1 and "✗ step 1 legs: the patch changes package-lock.json but the draft carries no " \
                       "'## Dependency change:' line" in out
    assert "leg" not in env.kinds()
    (tmp / "own.patch").write_text(PKG_PATCH)
    rc, out = go(tmp, env, patch=str(tmp / "own.patch"))
    assert "✗ step 1" not in out and "leg" in env.kinds(), out     # step 1 passes (the fixture draft names
    assert "deps" not in env.kinds()                                # another patch path: a step-2 red, not ours)


def test_fd6_fenced_line(w, monkeypatch):
    tmp, env = w
    monkeypatch.delenv(fr.DEPS_VAR, raising=False)
    with_line(tmp, "```\n" + LINE + "```\n")
    rc, out = go(tmp, env)
    assert rc == 0, out
    assert "deps" not in env.kinds()
    assert fr.declares_dependency(LINE) and not fr.declares_dependency("```\n" + LINE + "```\n")
    assert fr.declares_dependency("##   dependency CHANGE : x")


def test_fd7_no_legs_still_verifies(w, monkeypatch):
    tmp, env = w
    monkeypatch.delenv(fr.DEPS_VAR, raising=False)
    with_line(tmp)
    env.h["deps"] = OK
    rc, out = go(tmp, env, "--dry", deps_tree=str(tmp / "tree"))
    assert rc == 0, out
    n = env.kinds().count("deps")
    rc, out = go(tmp, env, "--dry", "--no-legs", deps_tree=str(tmp / "tree"))
    assert rc == 0, out
    assert env.kinds().count("deps") == n + 1


def test_fd8_off_and_tilde(w, monkeypatch):
    tmp, env = w
    with_line(tmp)
    monkeypatch.setenv(fr.DEPS_VAR, "Off")
    rc, out = go(tmp, env)
    assert rc == 0, out
    assert "deps" not in env.kinds() and "FINISH_DEPS=off — the dependency check skipped, said" in out
    monkeypatch.delenv(fr.DEPS_VAR)
    env.h["deps"] = OK
    rc, out = go(tmp, env, "--dry", deps_tree="~/x-tree")
    assert rc == 0, out
    assert [a for k, a, _ in env.calls if k == "deps"][0][3] == os.path.expanduser("~/x-tree")
    spec = fr.load_spec(tmp / "spec.json")
    assert spec["deps_tree"] == os.path.expanduser("~/x-tree")


def test_fd9_patch_paths_helper(tmp_path):
    p = tmp_path / "p.patch"
    p.write_text(LOCK_PATCH + "diff --git a/yorsie/package.json b/yorsie/package.json\n")
    assert fr.patch_paths(str(p)) == ["package-lock.json", "yorsie/package.json"]
    assert fr.patch_paths(str(tmp_path / "missing.patch")) == []
