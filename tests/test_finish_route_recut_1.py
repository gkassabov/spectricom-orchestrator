"""[FINISH-RECUT-1] S7-CORE-89 Lane OF (FLK1 BLOCKED(environment) "stale tree" three times on 12-19). A fake world for
the finisher (nothing here runs a leg, prefire, kanban_write or queue_daemon, mints or enqueues); RC-8 runs the RECUT
script itself with real git on tmp_path repos only.
  RC-1  a stale archive copy under ~/_eos, main changed none of the patch's files: re-cut at live main (patch passed
        verbatim), pin_leg runs the new PIN hit on the re-cut tree, every spec leg is named "not re-run", exit 0
  RC-2  main changed a file the patch changes: not re-cut, BLOCKED(environment) exactly as before, said why
  RC-3  `ran` test files main changed since the base are re-run by pin_leg with the new hits; others are not
  RC-4  not re-cut (BLOCKED as before, said): a worktree tree (HEAD read), a tree not on disk, a tree outside ~/_eos,
        a lane_deps.py tree with its own node_modules
  RC-5  the re-cut fails, or the re-cut tree does not read live main: BLOCKED(environment), exit 3, nothing minted
  RC-6  FINISH_RECUT=off keeps the BLOCKED stop, said; --dry re-cuts and ends `dry PASS`
  RC-7  base patches go to the re-cut before the route's own patch; the old tree path is `<tree>.stale-<base8>`
  RC-8  RECUT on real tmp repos: the new tree's commit reads `main <sha>`, links carried (not copied), the patch is
        applied, the old tree kept, a patch that does not apply leaves the old tree in place (exit non-zero)
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import finish_route as fr  # noqa: E402

SHA = "cd" * 32
MAIN = "488ee47f28fe42064af9b8e2cc05ea4b46ac645f"            # clinical-mp main after MHR1 merged (FLK1 05:58)
OLD = "3c89435f0000000000000000000000000000beef"             # the tree FLK1's dry/flk1 was re-cut at by hand
HIT = "src/shell/__tests__/bell-read-failed-1.test.tsx"      # the RDS1 PIN hit FLK1 ran each time
DRAFT = """#!queue repo=orchestrator model=claude-opus-5-5
# Toni Batch — TEST
## Repo: orchestrator
## Kanban: {ROW1}
## Estimated runtime: 30-45 min
## DRY RUN (pasted)
- patch sha256 `{SHA}` at `{BASE7}`
- GREEN: {LEG:green}
"""
ROW = "| NEW | `X-1` (test; sha {SHA8}) | what | `~/_eos/sx/briefs/00000rc1-x.md` | READY (dry {LEG:green}) | m | t |\n"
PATCH = "diff --git a/src/hooks/useMine.ts b/src/hooks/useMine.ts\n--- a/src/hooks/useMine.ts\n+++ b/src/hooks/useMine.ts\n"


class Fake(fr.Env):
    """A fake world on a fake clock; the tree at `dry` starts as an archive copy at OLD."""

    def __init__(self, dry):
        self.t, self.calls, self.dry = 1_000_000.0, [], str(dry)
        self.tree = {self.dry: ("9aaebc104f9c578b0c04476526ee8e2bee6f9415", "main " + OLD)}
        self.on_disk = {self.dry}
        self.moved = "src/shell/Bell.tsx\n" + HIT + "\n\nsrc/a.test.ts\nsrc/b.test.ts\n"
        self.h = {"leg": (0, "5 passed in 0.1s"), "sha": (0, SHA + "  own.patch"), "apply-check": (0, ""),
                  "autofill": self.autofill, "draft": (0, "=== b: DRAFT ✅ ready to mint — 0 problems"),
                  "mint": (0, "ok SCP_Kanban_v0-9: row(s) 1700 minted READY after the highest row"),
                  "prefire-enqueue": (0, "ALL PASS"), "enqueue": (0, '{"ok": true}'),
                  "pin-leg": (0, "Test Files  2 passed (2)\n      Tests  9 passed (9)"), "recut": self.do_recut}
        self.n_autofill, self.hit, self.recut_rc, self.recut_to = 0, [HIT], 0, MAIN

    def autofill(self, argv):
        self.n_autofill += 1
        if self.n_autofill == 2 and self.hit:                # step 3: a test file new on live main
            return 1, "".join("TO REVIEW: %s — new on main (re-pin, grant or run it)\n" % h for h in self.hit)
        return 1, "· nothing"

    def do_recut(self, argv):
        if self.recut_rc:
            return self.recut_rc, "error: patch failed: src/hooks/useMine.ts:12"
        self.tree[self.dry] = ("1111111111111111111111111111111111111111", "main " + self.recut_to)
        return 0, "re-cut %s at %s; old tree kept at %s" % (argv[4], argv[6], argv[7])

    def git(self, argv):
        if argv[-2:] == ["rev-parse", "main"]:
            return 0, MAIN + "\n"
        cwd = argv[2]
        if argv[3:6] == ["log", "--format=", "--name-only"]:
            return 0, self.moved
        if argv[3:] == ["rev-parse", "HEAD"]:
            return (0, self.tree[cwd][0] + "\n") if cwd in self.tree else (128, "fatal: not a git repository")
        if argv[3:5] == ["log", "-1"]:
            return 0, self.tree[cwd][1] + "\n"
        if argv[3:5] == ["cat-file", "-e"]:
            return (0, "") if argv[5].split("^")[0] in (MAIN, OLD) else (128, "fatal: Not a valid object name")
        raise AssertionError("unexpected git call %s" % argv)

    def run(self, kind, argv, cwd=None, timeout=None, log=None):
        self.calls.append((kind, argv, cwd))
        h = self.git if kind == "git" else self.h[kind]
        rc, out = h(argv) if callable(h) else h
        if log:
            log.parent.mkdir(parents=True, exist_ok=True)
            log.write_text(out)
        return rc, out

    def now(self):
        return self.t

    def sleep(self, s):
        self.t += s

    def status(self, orch):
        return {}

    def enqueued(self, orch):
        return {}

    def newest_bump(self, kdir):
        return 0.0

    def is_file(self, path):
        return True

    def exists(self, path):
        return path in self.on_disk

    def kinds(self):
        return [k for k, _, _ in self.calls]

    def argv_of(self, kind):
        return [a for k, a, _ in self.calls if k == kind]


@pytest.fixture
def w(tmp_path):
    dry = tmp_path / "_eos" / "sx" / "dry" / "rc1"
    dry.mkdir(parents=True)
    (tmp_path / "orch" / "queue" / "done").mkdir(parents=True)
    (tmp_path / "briefs").mkdir()
    (tmp_path / "draft.md").write_text(DRAFT)
    (tmp_path / "row-1.txt").write_text(ROW)
    (tmp_path / "ran.txt").write_text("src/a.test.ts\nsrc/c.test.ts\n")
    (tmp_path / "own.patch").write_text(PATCH)
    spec = {"brief": "00000rc1-x.md", "draft": str(tmp_path / "draft.md"), "rows": [str(tmp_path / "row-1.txt")],
            "patch": str(tmp_path / "own.patch"), "briefs_dir": str(tmp_path / "briefs"), "by": "test",
            "work": str(tmp_path / "work"), "orch_dir": str(tmp_path / "orch"), "repo_dir": str(tmp_path / "repo"),
            "kanban_dir": str(tmp_path / "k"), "ran": str(tmp_path / "ran.txt"),
            "stage_log": str(tmp_path / "stages.jsonl"), "session_log": str(tmp_path / "session-log.md"),
            "legs": [{"name": "compile", "cmd": "true"}, {"name": "green", "cmd": "true"}],
            "pin_leg": {"cmd": "npx vitest run {FILES}", "cwd": str(dry)}}
    (tmp_path / "spec.json").write_text(json.dumps(spec))
    return tmp_path, dry, Fake(dry)


def go(tmp_path, env, *args, **spec_over):
    s = json.loads((tmp_path / "spec.json").read_text())
    s.update(spec_over)
    (tmp_path / "spec.json").write_text(json.dumps(s))
    out = []
    rc = fr.Finisher(fr.load_spec(tmp_path / "spec.json"), env, dry="--dry" in args, say=out.append).run()
    return rc, "\n".join(out)


def stages(tmp):
    p = tmp / "stages.jsonl"
    return [json.loads(l)["stage"] for l in p.read_text().splitlines()] if p.exists() else []


def pin_files(env):
    return [a[2] for a in env.argv_of("pin-leg")]


def assert_blocked(tmp, env, rc, out, words):
    assert rc == 3, out
    assert "⊘ step 3 pin: BLOCKED(environment) — " + words in out, out
    assert "not a product attempt, nothing minted" in out
    assert not {"pin-leg", "mint", "prefire-enqueue", "enqueue"} & set(env.kinds())
    assert stages(tmp)[-1].endswith("blocked at step 3 (environment)")


def test_rc1_stale_archive_copy_is_recut_and_pin_leg_runs(w):
    tmp, dry, env = w
    rc, out = go(tmp, env)
    assert rc == 0, out
    [argv] = env.argv_of("recut")
    assert argv[:2] == ["bash", "-c"] and argv[2] == fr.RECUT
    assert argv[4:8] == [str(dry), str(tmp / "repo"), MAIN, "%s.stale-3c89435f" % dry]
    assert argv[8:] == [str(tmp / "own.patch")]
    assert env.kinds().index("recut") < env.kinds().index("pin-leg")
    assert HIT in pin_files(env)[0]
    assert "· step 3 pin: re-cut %s at live main 488ee47f (was 3c89435f; patch applied verbatim; old tree kept at " \
           "%s.stale-3c89435f; main changed 4 file(s) since, none the patch changes)" % (dry, dry) in out
    assert "legs not re-run — their logs stand from base 3c89435f" in out and ": compile, green" in out
    assert "BLOCKED" not in out and stages(tmp)[-1] == "enqueued"


def test_rc2_main_changed_a_patch_file_stays_blocked(w):
    tmp, dry, env = w
    env.moved = "src/hooks/useMine.ts\nsrc/a.test.ts\n"
    rc, out = go(tmp, env)
    assert_blocked(tmp, env, rc, out, "stale tree: base 3c89435f ≠ main 488ee47f — re-cut %s at live main" % dry)
    assert "not re-cut — main changed 1 file(s) since 3c89435f that the patch changes too (src/hooks/useMine.ts): " \
           "the legs ran on other code" in out
    assert "recut" not in env.kinds()


def test_rc3_changed_ran_files_rerun_with_new_hits(w):
    tmp, dry, env = w
    rc, out = go(tmp, env)
    assert rc == 0, out
    files = pin_files(env)[0]
    assert HIT in files and "src/a.test.ts" in files
    assert "src/b.test.ts" not in files and "src/c.test.ts" not in files     # b not in ran; c not changed
    assert "pin_leg runs 1 new PIN hit(s) (%s) + 1 `ran` test file(s) main changed since 3c89435f: src/a.test.ts" \
        % HIT in out
    ran = (tmp / "work" / "ran.txt").read_text().split()
    assert HIT in ran and "src/a.test.ts" in ran


def test_rc4_trees_that_are_not_recut(w, tmp_path):
    tmp, dry, env = w
    env.tree[str(dry)] = (OLD, "fix: something")                 # a detached worktree: HEAD is a commit of the repo
    rc, out = go(tmp, env)
    assert_blocked(tmp, env, rc, out, "stale tree: base 3c89435f ≠ main 488ee47f")
    assert "not re-cut — %s is not an archive copy (its base was read from the tree HEAD)" % dry in out
    env = Fake(dry)
    env.on_disk = set()
    rc, out = go(tmp, env)
    assert_blocked(tmp, env, rc, out, "stale tree: base 3c89435f ≠ main 488ee47f")
    assert "not re-cut — %s is not on disk" % dry in out
    outside = tmp_path / "elsewhere" / "rc1"
    outside.mkdir(parents=True)
    env = Fake(outside)
    rc, out = go(tmp, env, pin_leg={"cmd": "x {FILES}", "cwd": str(outside)})
    assert_blocked(tmp, env, rc, out, "stale tree: base 3c89435f ≠ main 488ee47f")
    assert "is not under a ~/_eos/ folder" in out
    (dry / "node_modules").mkdir()
    env = Fake(dry)
    rc, out = go(tmp, env, pin_leg={"cmd": "x {FILES}", "cwd": str(dry)})
    assert_blocked(tmp, env, rc, out, "stale tree: base 3c89435f ≠ main 488ee47f")
    assert "has its own node_modules (a lane_deps.py tree, FINISH-DEPS-1)" in out
    assert "recut" not in env.kinds()


def test_rc5_recut_failure_or_wrong_base_is_blocked(w):
    tmp, dry, env = w
    env.recut_rc = 1
    rc, out = go(tmp, env)
    assert_blocked(tmp, env, rc, out, "stale tree: base 3c89435f ≠ main 488ee47f — the finisher's re-cut of %s at live "
                                      "main failed (exit 1: error: patch failed: src/hooks/useMine.ts:12" % dry)
    env = Fake(dry)
    env.recut_to = OLD
    rc, out = go(tmp, env)
    assert_blocked(tmp, env, rc, out, "stale tree: the re-cut %s reads base 3c89435f" % dry)


def test_rc6_kill_switch_and_dry(w, monkeypatch):
    tmp, dry, env = w
    monkeypatch.setenv("FINISH_RECUT", "off")
    rc, out = go(tmp, env)
    assert_blocked(tmp, env, rc, out, "stale tree: base 3c89435f ≠ main 488ee47f")
    assert "FINISH_RECUT=off — the stale tree is not re-cut, said" in out and "recut" not in env.kinds()
    monkeypatch.delenv("FINISH_RECUT")
    env = Fake(dry)
    rc, out = go(tmp, env, "--dry")
    assert rc == 0 and "recut" in env.kinds() and stages(tmp)[-1] == "dry PASS", out
    assert not {"mint", "enqueue"} & set(env.kinds())


def test_rc7_base_patches_first(w):
    tmp, dry, env = w
    (tmp / "base.patch").write_text("diff --git a/src/other.ts b/src/other.ts\n")
    rc, out = go(tmp, env, base_patches=[str(tmp / "base.patch")])
    assert rc == 0, out
    [argv] = env.argv_of("recut")
    assert argv[8:] == [str(tmp / "base.patch"), str(tmp / "own.patch")]
    assert "patch + 1 base patch(es) applied verbatim" in out
    env = Fake(dry)
    env.moved = "src/other.ts\n"
    rc, out = go(tmp, env, base_patches=[str(tmp / "base.patch")])
    assert rc == 3 and "that the patch changes too (src/other.ts)" in out


def _git(cwd, *a):
    return subprocess.run(["git", "-C", str(cwd), *a], capture_output=True, text=True, check=True).stdout.strip()


def test_rc8_recut_script_on_real_repos(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    (repo / "a.txt").write_text("one\n")
    (repo / "b.txt").write_text("keep\n")
    _git(repo, "add", "-A")
    _git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "c1")
    old = _git(repo, "rev-parse", "HEAD")
    (repo / "c.txt").write_text("new on main\n")
    _git(repo, "add", "-A")
    _git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "c2")
    new = _git(repo, "rev-parse", "HEAD")
    dry = tmp_path / "_eos" / "s" / "dry" / "t1"
    dry.mkdir(parents=True)
    (dry / "old-only.txt").write_text("x")
    (tmp_path / "mods").mkdir()
    os.symlink(str(tmp_path / "mods"), str(dry / "node_modules"))
    patch = tmp_path / "p.patch"
    patch.write_text("diff --git a/b.txt b/b.txt\n--- a/b.txt\n+++ b/b.txt\n@@ -1 +1 @@\n-keep\n+patched\n")
    stale = "%s.stale-%s" % (dry, old[:8])
    rc, out = fr.Env().run("recut", ["bash", "-c", fr.RECUT, "recut", str(dry), str(repo), new, stale, str(patch)])
    assert rc == 0, out
    assert _git(dry, "log", "-1", "--format=%s") == "main " + new
    assert (dry / "c.txt").read_text() == "new on main\n" and (dry / "b.txt").read_text() == "patched\n"
    assert os.path.islink(dry / "node_modules") and os.readlink(dry / "node_modules") == str(tmp_path / "mods")
    assert (dry / ".sha").read_text().strip() == new and not (dry / "old-only.txt").exists()
    assert (Path(stale) / "old-only.txt").exists()
    bad = tmp_path / "bad.patch"
    bad.write_text("diff --git a/b.txt b/b.txt\n--- a/b.txt\n+++ b/b.txt\n@@ -1 +1 @@\n-nothere\n+x\n")
    rc, out = fr.Env().run("recut", ["bash", "-c", fr.RECUT, "recut", str(dry), str(repo), new, stale, str(bad)])
    assert rc != 0
    assert (dry / "b.txt").read_text() == "patched\n" and _git(dry, "log", "-1", "--format=%s") == "main " + new
