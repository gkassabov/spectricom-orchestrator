# filename: tests/test_finish_once_and_tree_1.py
"""S7-CORE-102 Lane WV108: what the finisher does before the queue. [SAME-TREE-1] (Kanban 2786), [PREDECESSOR-RETIRED-1] (2851),
[LIST-GUARDS-ONCE-1] (2852), [MERGED-TESTS-ONCE-1] (2854); George 2026-12-30 10:47 ET, D-S7CORE101-07, -10. The fake world of
test_finish_route_1 on a real git repo in tmp_path; no real leg, prefire, mint or queue.
  ST-1  the patch in front went to main unchanged, a handback beside it: the record is taken, said, and the brief is enqueued
  ST-2  refused: the front patch changed by one line on its way, another commit on main, packages or settings, the own patch changed,
        a front patch that no longer applies, a leg that is missing or another command
  ST-3  a brief in the queue in front that the spec does not name: refused; one it names, one behind, one of another repo: not
  ST-4  a record without a tree, a damaged one, a daemon that does not answer, the switch: refused as before
  ST-5  an unchanged list is judged as before, main may have moved; ST-6 nothing is written into the repo; ST-7 a copy cut anew: no tree
  TO-1  the list by script   TO-2 once for each build, in the brief   TO-3 a red names the file and the list   TO-4 who runs them, when not
  MT-1  a test of a merged build that imports the changed file runs once, at live main   MT-2 red   MT-3 which are not run   MT-4 no leg
  PR-1  a draft of the same name that was never queued is set aside before the mint; one that was queued is refused with nothing minted;
        this finisher's own render of an earlier press is judged as before
  PR-2  the parked first cut goes to _superseded with its reason; others stay   PR-3 it still counts as an attempt
  PR-4  the daemon passes over a parked brief whose next cut is queued
"""
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
for d in (ROOT / "tests", ROOT / "scripts", ROOT):
    sys.path.insert(0, str(d))
import finish_route as fr  # noqa: E402
import prefire  # noqa: E402
from test_finish_route_1 import Fake, go, w  # noqa: E402,F401
from test_safety_red_park_1 import Q  # noqa: E402

try:
    import text_only_tests as tot
except ImportError:                # the file loads without the patch: every case then fails for itself
    tot = None

REAL = {"tree", "cut-at", "merged", "git", "recut", "apply-check"}
STEM = "00000t1-x"


def git(cwd, *a):
    return subprocess.run(["git", "-C", str(cwd), "-c", "user.name=t", "-c", "user.email=t@t", *a], capture_output=True, text=True, check=True).stdout.strip()


class Env(Fake):
    def run(self, kind, argv, cwd=None, timeout=None, log=None):
        if kind in REAL:
            self.calls.append((kind, argv, self.t))
            return fr.Env.run(self, kind, argv, cwd=cwd, timeout=timeout, log=log)
        return super().run(kind, argv, cwd=cwd, timeout=timeout, log=log)


class World:
    def __init__(self, tmp, env):
        self.tmp, self.repo, self.dry = tmp, tmp / "repo", tmp / "_eos" / "sx" / "dry" / "own"
        self.env = Env()
        self.env.h.update({"leg": env.h["leg"], "text-leg": (0, "Tests  9 passed (9)"), "merged-leg": (0, "Tests  4 passed (4)"),
                           "drywhen-due": (0, '{"due": [], "problems": [], "errors": []}')})
        (tmp / "draft.md").write_text((tmp / "draft.md").read_text().replace("~/_eos/sx/patches/own.patch", "own"))
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        self.commit("base", {"src/a.ts": "a1\na2\na3\n", "src/b.ts": "b1\nb2\nb3\n", "src/keep.ts": "k\n", "package.json": "{}\n",
                             "tsconfig.json": "{}\n", "briefs/old.md": "x\n"})
        self.own = self.patch("own", "src/a.ts", "a2", "a2 own")
        self.front = self.patch("0000000fr-front-1", "src/b.ts", "b2", "b2 front")
        self.copy()

    def commit(self, msg, files):
        for f, text in files.items():
            p = self.repo / f
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text)
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", msg)

    def patch(self, name, f, old, new):
        p = self.repo / f
        was = p.read_text()
        p.write_text(was.replace(old, new))
        out = self.tmp / ("%s.patch" % name)
        out.write_text(subprocess.run(["git", "-C", str(self.repo), "diff"], capture_output=True, text=True).stdout)
        p.write_text(was)
        return out

    def copy(self):
        """The lane's dry copy: main as a commit `main <sha>`, the patches on it."""
        if self.dry.exists():
            subprocess.run(["rm", "-rf", str(self.dry)], check=True)
        self.dry.mkdir(parents=True)
        subprocess.run("git -C %s archive main | tar -x -C %s" % (self.repo, self.dry), shell=True, check=True)
        git(self.dry, "init", "-q", "-b", "main")
        git(self.dry, "add", "-A")
        git(self.dry, "commit", "-q", "-m", "main %s" % git(self.repo, "rev-parse", "main"))
        for p in (self.front, self.own):
            git(self.dry, "apply", str(p))

    def spec(self, **over):
        s = {"patch": str(self.own), "base_patches": [str(self.front)], "run_leg": {"cmd": "leg pins {FILES}", "cwd": str(self.dry)}}
        s.update(over)
        return s

    def go(self, *args, **over):
        self.env.calls.clear()
        return go(self.tmp, self.env, *args, **self.spec(**over))

    def land_front(self, text="b1\nb2 front\nb3\n", more=None):
        self.commit("0000000fr: front", {"src/b.ts": text, **(more or {})})
        self.commit("handback", {"briefs/0000000fr-front-1.handback.md": "done\n"})

    def kinds(self):
        return self.env.kinds()


@pytest.fixture
def x(w, monkeypatch):  # noqa: F811
    for v in ("FINISH_SAME_TREE", "FINISH_TEXT_ONLY", "FINISH_MERGED_TESTS", "FINISH_RETIRE", "FINISH_RECUT", "FINISH_FRESH_TREE"):
        monkeypatch.delenv(v, raising=False)
    tmp, env = w
    return World(tmp, env)


def refused(rc, out, x, *words):
    assert rc == 1 and "✗ step 1 legs: --no-legs, but" in out and all(s in out for s in words), out
    assert not {"leg", "mint", "enqueue"} & set(x.kinds())


# ── ST ──────────────────────────────────────────────────────────────────────────────────────────────────────────────
def test_st1_the_front_patch_went_to_main_as_it_was(x):
    rc, out = x.go("--dry")
    assert rc == 0, out
    rec = json.loads((x.tmp / "work" / "legs" / fr.LEGS_RAN).read_text())
    assert rec["tree"]["base"] == git(x.repo, "rev-parse", "main") and set(rec["tree"]["top"]) == {"src", "package.json", "tsconfig.json"}
    x.land_front()
    rc, out = x.go("--no-legs", base_patches=[])
    assert rc == 0 and "the tree is the same" in out and "(SAME-TREE-1)" in out, out
    assert "leg" not in x.kinds() and x.kinds().count("enqueue") == 1 and (x.tmp / "briefs" / (STEM + ".md")).exists()


@pytest.mark.parametrize("how, words", [
    ("a line", "the tree is another one: src differs"), ("another commit", "the tree is another one: src differs"),
    ("packages", "package.json differs"), ("settings", "tsconfig.json differs"), ("a new folder", "docs differs"),
    ("own", "the legs ran on patch"), ("does not lie", "cannot be told: a patch does not apply")])
def test_st2_another_tree_is_refused(x, how, words):
    assert x.go("--dry")[0] == 0
    more = {"packages": "package.json", "settings": "tsconfig.json", "a new folder": "docs/x.md"}
    if how == "a line":
        x.land_front("b1\nb2 front!\nb3\n")
    elif how == "another commit":
        x.land_front()
        x.commit("elsewhere", {"src/keep.ts": "k2\n"})
    elif how in more:
        x.land_front(more={more[how]: "{ }\n"})
    elif how == "own":
        x.land_front()
        x.own.write_text(x.own.read_text().replace("a2 own", "a2 owm"))
        x.env.h["sha"] = (0, "cd" * 32 + "  own.patch")
    else:
        x.land_front(more={"src/a.ts": "quite another file\n"})
    refused(*x.go("--no-legs", base_patches=[]), x, words)


def test_st2_a_leg_that_is_missing_or_another_is_refused_as_before(x):
    assert x.go("--dry")[0] == 0
    x.land_front()
    legs = json.loads((x.tmp / "spec.json").read_text())["legs"]
    refused(*x.go("--no-legs", base_patches=[], legs=legs + [{"name": "more", "cmd": "true"}]), x, "are not the spec's legs")
    f = x.tmp / "work" / "legs" / fr.LEGS_RAN
    f.write_text(json.dumps({**json.loads(f.read_text()), "ended": False}))
    refused(*x.go("--no-legs", base_patches=[], legs=legs), x, "cut off")


@pytest.mark.parametrize("name, repo, firing, over, ok", [
    ("0000000zz-alien-1", "orchestrator", False, {}, False), ("0000000zz-alien-1", "orchestrator", False, {"depends_on": ["0000000zz-alien-1"]}, True),
    ("0000000zz-alien-1", "clinical-mp", False, {}, True), ("00zz-behind-1", "orchestrator", False, {}, True),
    ("00zz-behind-1", "orchestrator", True, {}, False), ("0000000zz-alien-1", None, False, {}, False)])
def test_st3_what_lies_in_the_queue_before_it(x, name, repo, firing, over, ok):
    assert x.go("--dry")[0] == 0
    x.land_front()
    (x.tmp / "orch" / "queue" / (name + ".md")).write_text("#!queue repo=%s\n" % repo if repo else "no header\n")
    if firing:
        x.env.status = lambda orch: {"current_batch": {"file": name + ".md"}}
    rc, out = x.go("--no-legs", base_patches=[], **over)
    if ok:
        assert "(SAME-TREE-1)" in out and "leg" not in x.kinds(), out
    else:
        refused(rc, out, x, "in the queue before it and not named in the spec: " + name)


@pytest.mark.parametrize("harm, words", [
    ("no tree", "does not say which tree"), ("damaged", "does not say which tree"), ("silent daemon", "status cannot be read"),
    ("switch", "FINISH_SAME_TREE=off")])
def test_st4_what_cannot_be_told_is_refused(x, harm, words, monkeypatch):
    assert x.go("--dry")[0] == 0
    x.land_front()
    f = x.tmp / "work" / "legs" / fr.LEGS_RAN
    rec = json.loads(f.read_text())
    if harm == "no tree":
        rec.pop("tree")
    elif harm == "damaged":
        rec["tree"] = {"base": rec["tree"]["base"], "top": []}
    elif harm == "silent daemon":
        x.env.status = lambda orch: {}
    else:
        monkeypatch.setenv("FINISH_SAME_TREE", "off")
    f.write_text(json.dumps(rec))
    refused(*x.go("--no-legs", base_patches=[]), x, "the patch or a base patch is not the one the legs ran on", words)


def test_st5_an_unchanged_list_is_judged_as_before(x):
    assert x.go("--dry")[0] == 0
    x.commit("elsewhere", {"src/keep.ts": "k2\n"})
    rc, out = x.go("--no-legs")
    assert rc == 0 and "SAME-TREE-1" not in out, out


def test_st6_nothing_is_written_into_the_repo(x):
    def seen():
        return sorted((str(p.relative_to(x.repo)), p.stat().st_mtime_ns) for p in x.repo.rglob("*") if p.is_file())
    before = seen()
    rc, out = fr.Env().run("tree", ["bash", "-c", fr.TREE_OF, "tree", str(x.repo), "main", str(x.front), str(x.own)])
    top = fr.tree_top(out)
    assert rc == 0 and seen() == before, out
    assert top["top"]["src"].split()[-1] != git(x.repo, "rev-parse", "main:src") and "briefs" not in top["top"], out
    assert fr.tree_top("fatal: x") is None is fr.tree_top("base " + "a" * 40)


def test_st7_a_copy_cut_anew_between_the_legs_leaves_no_tree(x):
    first = x.env.h["leg"]

    def leg(argv):
        if argv[2] == "false":
            x.commit("elsewhere", {"src/keep.ts": "k2\n"})
            x.copy()
        return first(argv)
    x.env.h["leg"] = leg
    assert x.go("--dry")[0] == 0
    assert json.loads((x.tmp / "work" / "legs" / fr.LEGS_RAN).read_text())["tree"] is None


# ── TO ──────────────────────────────────────────────────────────────────────────────────────────────────────────────
WALK = "import { readdirSync } from 'node:fs';\nit('x', () => { expect(readdirSync('src')).toEqual([]) });\n"
LIST = "src/__tests__/list-1.test.ts"


@pytest.mark.parametrize("f, text, why", [
    ("src/__tests__/a.test.ts", WALK, None), ("server/__tests__/a.test.ts", WALK.replace("readdirSync", "globSync"), None),
    ("scripts/a.spec.tsx", "const m = import.meta.glob('./*.ts');\n", None), ("src/a.test.ts", "// render(\n/* vi.mock( */\n" + WALK, None),
    ("src/a.test.ts", WALK + "render(<X/>)\n", ["page"]), ("src/a.test.ts", WALK + "vi.mock('x')\n", ["stand-in"]),
    ("src/a.test.ts", WALK + "await fetch(u)\n", ["store"]), ("src/a.test.ts", WALK + "app.listen(1)\n", ["server"]),
    ("src/a.test.ts", WALK + "execSync('ls')\n", ["program"]), ("src/a.test.ts", WALK + "writeFileSync(p, '')\n", ["writes"]),
    ("src/a.test.ts", "// readdirSync\n", ["walks in a comment only"]), ("src/a.ts", WALK, 0), ("sit/a.test.ts", WALK, 0),
    ("src/node_modules/a.test.ts", WALK, 0), ("src/plain.test.ts", "it('x', () => {})\n", 0)])
def test_to1_the_list(tmp_path, f, text, why):
    (tmp_path / f).parent.mkdir(parents=True)
    (tmp_path / f).write_text(text)
    assert tot.listing(tmp_path) == (([f], {}) if why is None else ([], {f: why} if why else {}))
    assert tot.main([str(tmp_path)]) == (0 if why is None else 1)
    p = tmp_path / "p.patch"
    p.write_text("diff --git a/%s b/%s\n" % (f, f))
    assert tot.main([str(tmp_path), "--patch", str(p)]) == 1 and tot.main([str(tmp_path / "gone")]) == 2


@pytest.fixture
def lists(x):
    x.commit("a list", {LIST: WALK})
    x.copy()
    return x


def ran(x, kind="text-leg"):
    return [a[2] for k, a, _ in x.env.calls if k == kind]


def work_copy(x):
    return (x.tmp / "work" / "pf" / (STEM + ".md")).read_text()


def test_to2_once_for_each_build(lists):
    x = lists
    rc, out = x.go("--dry")
    assert rc == 0 and ran(x) == ["leg pins " + LIST] and "· step 1 text-only: 1 test files that only read" in out, out
    line = "- Once before the queue (George 2026-12-27 09:38 ET, JT-2): 1 test files that only read the program's text, exit 0 — Tests  9 passed (9)"
    assert work_copy(x).count(line) == 1
    rc, out = x.go("--dry")
    assert rc == 0 and ran(x) == [] and "ran once already for this patch on this tree" in out and line in work_copy(x), out
    rc, out = x.go("--no-legs")
    assert rc == 0 and ran(x) == [] and line in (x.tmp / "briefs" / (STEM + ".md")).read_text(), out


def test_to2_another_tree_runs_them_again(lists):
    x = lists
    assert x.go("--dry")[0] == 0
    x.commit("elsewhere", {"src/keep.ts": "k2\n"})
    x.copy()
    assert x.go("--dry")[0] == 0 and ran(x) == ["leg pins " + LIST]


RED = """ FAIL   app  src/__tests__/list-1.test.ts > who may write > every file is on the list
AssertionError: expected [ Array(1) ] to deeply equal []
- []
+ [
+   "src/a.ts:75 writes a visit",
+   "src/a.tsx",
+ ]
 ❯ src/__tests__/list-1.test.ts:117:69
      Tests  1 failed | 8 passed (9)
"""


def test_to3_a_red_names_the_file_and_the_list(lists):
    x = lists
    x.env.h["text-leg"] = (1, RED)
    rc, out = x.go("--dry")
    assert rc == 1 and "✗ step 1 text-only: exit 1 — src/a.ts is missing from the list in src/__tests__/list-1.test.ts (log" in out, out
    assert "    • add src/a.ts to the list in src/__tests__/list-1.test.ts" in out
    assert not (x.tmp / "work" / "textonly.json").exists() and not (x.tmp / "work" / "legs" / "patch.sha256").exists()
    refused(*x.go("--no-legs"), x, "records no leg run")


def test_to3_the_red_may_stand_in_the_lanes_own_log(lists):
    x = lists
    d = x.tmp / "legs"
    d.mkdir()

    def leg(argv):
        (d / "pinapp1.log").write_text(RED)
        return 1, "PINS rc=1"
    x.env.h["text-leg"] = leg
    rc, out = x.go("--dry")
    assert rc == 1 and "src/a.ts is missing from the list in src/__tests__/list-1.test.ts" in out, out


def test_to3_no_result_uses_no_try(lists):
    x = lists
    x.env.h["text-leg"] = (4, "heavy_leg: REFUSED — /x/heavy.lock not taken within 30s; nothing run")
    rc, out = x.go("--dry")
    assert rc == 3 and "⊘ step 1 text-only: BLOCKED(environment)" in out, out


@pytest.mark.parametrize("how, words", [("own leg", "the spec's own leg `textonly` ran them"), ("switch", "FINISH_TEXT_ONLY=off"),
                                        ("no tree", "not listed"), ("no list", "has no test that only reads")])
def test_to4_when_they_do_not_run(lists, how, words, monkeypatch):
    x, over = lists, {}
    if how == "own leg":
        over["legs"] = json.loads((x.tmp / "spec.json").read_text())["legs"] + [{"name": "textonly", "cmd": "true"}]
    elif how == "switch":
        monkeypatch.setenv("FINISH_TEXT_ONLY", "off")
    elif how == "no tree":
        over["run_leg"] = {"cmd": "x {FILES}", "cwd": str(x.tmp / "gone")}
    else:
        (x.dry / LIST).unlink()
    rc, out = x.go("--dry", **over)
    assert rc == 0 and ran(x) == [] and words in out, out


# ── MT ──────────────────────────────────────────────────────────────────────────────────────────────────────────────
NEW = "src/__tests__/of-a-merged-build-1.test.ts"
USES = "import { a } from '../a';\nit('x', () => {});\n"


@pytest.fixture
def merged(x):
    x.commit("another build", {NEW: USES, "src/__tests__/other.test.ts": "import { k } from '../keep';\n", "src/__tests__/no-test.ts": USES,
                               "sit/live-1.integration.test.ts": "import '../src/a';\n"})
    return x


def test_mt1_once_at_live_main(merged):
    x = merged
    base = git(x.repo, "rev-parse", "main~1")
    rc, out = x.go("--dry")                            # the copy is of before: the finisher cuts it anew at live main
    assert rc == 0 and ran(x, "merged-leg") == ["leg pins " + NEW], out
    assert (x.dry / NEW).exists() and "re-cut" in out and "live-store test(s)" in out and "sit/live-1.integration.test.ts" in out
    assert ("(George 2026-12-30 10:47 ET, D-S7CORE101-07): 1 test file(s) that came with builds merged since the cut and import what this "
            "patch changes, exit 0") in work_copy(x)
    rc, out = x.go("--no-legs", base=base)
    assert rc == 0 and ran(x, "merged-leg") == [], out


def test_mt1_a_test_that_changed_since_runs_again(merged):
    x = merged
    x.copy()
    s = json.loads((x.tmp / "spec.json").read_text())
    s.update(x.spec())
    (x.tmp / "spec.json").write_text(json.dumps(s))
    base = git(x.repo, "rev-parse", "main~1")
    f = fr.Finisher(fr.load_spec(x.tmp / "spec.json"), x.env, say=lambda m: None)
    f.cut_at = lambda: base
    f.work.mkdir(parents=True, exist_ok=True)
    f.main_sha = git(x.repo, "rev-parse", "main")
    f.merged_tests(x.repo, "main")
    f.merged_tests(x.repo, "main")
    assert ran(x, "merged-leg") == ["leg pins " + NEW] and NEW in f.ran.read_text()
    x.commit("the test changed", {NEW: USES + "// more\n"})
    x.copy()
    f.main_sha = git(x.repo, "rev-parse", "main")
    f.merged_tests(x.repo, "main")
    assert len(ran(x, "merged-leg")) == 2


def test_mt2_red(merged):
    x = merged
    x.env.h["merged-leg"] = (1, " FAIL  %s > x\n      Tests  1 failed (1)\n" % NEW)
    rc, out = x.go("--dry")
    assert rc == 1 and "✗ step 3 pin: a test that came with a build merged since the cut" in out and NEW in out.split("✗ step 3")[1], out


@pytest.mark.parametrize("how, words", [("switch", "FINISH_MERGED_TESTS=off"), ("own", None), ("no base", "NOT READ")])
def test_mt3_not_run(merged, how, words, monkeypatch):
    x = merged
    if how == "switch":
        monkeypatch.setenv("FINISH_MERGED_TESTS", "off")
    elif how == "own":                                 # the patch changes that test itself: it runs with the own cases
        x.own.write_text(x.own.read_text() + "diff --git a/%s b/%s\n--- a/%s\n+++ b/%s\n@@ -1 +1 @@\n-x\n+y\n" % ((NEW,) * 4))
        monkeypatch.setattr(sys.modules[__name__], "REAL", REAL - {"apply-check"})
    else:
        git(x.dry, "commit", "-q", "--amend", "-m", "no main here")
    out = x.go("--dry")[1]
    assert ran(x, "merged-leg") == [] and (words is None or words in out), out


def test_mt4_no_leg_is_a_red(merged):
    x = merged
    rc, out = x.go("--dry", run_leg=None, base=git(x.repo, "rev-parse", "main~1"))
    assert rc == 1 and "give the spec a run_leg" in out and NEW in out, out


@pytest.mark.parametrize("text, at, hit", [
    ("import { a } from '../a';", "src/x/y/t.test.ts", False), ("import { a } from '../a';", "src/__tests__/t.test.ts", True),
    ("import a from '@/a'", "server/t.test.ts", True), ("vi.mock('@/a', () => ({}))", "src/t.test.ts", True), ("const m = await import('./a.ts')", "src/t.test.ts", True),
    ("import 'a'", "src/t.test.ts", False), ("export * from './a/index'", "src/t.test.ts", False), ("import x from './abc'", "src/t.test.ts", False)])
def test_mt3_what_a_test_imports(text, at, hit):
    assert bool(fr.touches(fr.imported(text, at), ["src/a.ts"])) is hit


def test_mt3_an_index_and_a_python_test():
    assert fr.touches(fr.imported("import x from '@/lib/orders'", "src/t.test.ts"), ["src/lib/orders/index.ts"]) == ["src/lib/orders/index.ts"]
    for t in ("import finish_route as fr\n", "from scripts import finish_route\n", "from scripts.finish_route import x\n"):
        assert fr.touches(fr.imported(t, "tests/test_x.py"), ["scripts/finish_route.py", "prefire.py"]) == ["scripts/finish_route.py"], t
    assert fr.touches(fr.imported("import route\n", "tests/test_x.py"), ["scripts/finish_route.py"]) == []


# ── PR ──────────────────────────────────────────────────────────────────────────────────────────────────────────────
def test_pr1_a_draft_that_was_never_queued_is_set_aside(x):
    dest = x.tmp / "briefs" / (STEM + ".md")
    dest.write_text("a draft of the lane\n")
    rc, out = x.go("--dry")
    assert rc == 0 and "was never queued; a full run sets it aside" in out and dest.read_text() == "a draft of the lane\n", out
    rc, out = x.go()
    assert rc == 0 and "set aside as %s.md.never-queued-" % STEM in out and x.kinds().count("mint") == 1, out
    [aside] = (x.tmp / "briefs").glob("*.never-queued-*")
    assert aside.read_text() == "a draft of the lane\n" and "1700, 1701" in dest.read_text()


@pytest.mark.parametrize("where", ["queue/done", "queue/held/parked", "queue/held/_superseded", "enqueued", "log", "switch"])
def test_pr1_one_that_was_queued_is_refused_before_the_mint(x, where, monkeypatch):
    dest = x.tmp / "briefs" / (STEM + ".md")
    dest.write_text("the first cut\n")
    if where.startswith("queue"):
        (x.tmp / "orch" / where).mkdir(parents=True, exist_ok=True)
        (x.tmp / "orch" / where / (STEM + ".md")).write_text("x")
    elif where == "enqueued":
        x.env.enq[STEM + ".md"] = 1.0
    elif where == "log":
        (x.tmp / "orch" / "logs" / "or").mkdir(parents=True)
        (x.tmp / "orch" / "logs" / "or" / ("orch-%s-20261227-060000.log" % STEM)).write_text("x")
    else:
        monkeypatch.setenv("FINISH_RETIRE", "off")
    rc, out = x.go()
    assert rc == 1 and "%s exists with other text — a re-cut gets its own name" % dest in out and dest.read_text() == "the first cut\n", out
    assert ("mint" in x.kinds()) is (where == "switch")


@pytest.mark.parametrize("second", [(), ("--dry",)])
def test_pr1_its_own_render_of_an_earlier_press_is_judged_as_before(x, second):
    rc, out = x.go()
    assert rc == 0, out
    rc, out = x.go(*second)                                     # a second press of the same brief: nothing set aside, no red of this route
    assert rc == 0 and "a re-cut gets its own name" not in out and "set aside" not in out, out
    assert x.kinds().count("mint") == (0 if second else 1) and not list((x.tmp / "briefs").glob("*.never-queued-*"))


FIRST = "0000000aa-first-cut-1"
PARKED = "2026-12-27T07:00:00 {0}.md: PARKED after FAIL(product) — a.test.ts. x"


def park(orch, stem, rows, repo="orchestrator", reason=PARKED, tray="parked"):
    d = orch / "queue" / "held" / tray
    d.mkdir(parents=True, exist_ok=True)
    (d / (stem + ".md")).write_text("#!queue repo=%s\n# x\n## Kanban: %s\n## A2 · ALLOWED FILES\n- `src/a.ts`\n" % (repo, rows))
    if reason:
        (d / (stem + ".reason")).write_text(reason.format(stem) + "\n")
    return d / (stem + ".md")


def second_cut(x, **over):
    draft = x.tmp / "draft.md"
    draft.write_text(draft.read_text().replace("## Kanban: {ROW1}, {ROW2}", "## Kanban: row {ROW1} A-1 · row {ROW2} B-1"))
    return x.go("--rows", "1700,1701", **over)


def test_pr2_the_first_cut_goes_aside(x):
    orch = x.tmp / "orch"
    p = park(orch, FIRST, "row 1700 A-1 · row 1701 B-1")
    others = [park(orch, "0000000bb-other-1", "row 1700 A-1 · row 1900 C-1"), park(orch, "0000000cc-elsewhere-1", "row 1700 A-1", repo="clinical-mp"),
              park(orch, "0000000dd-no-row-1", "none")]
    rc, out = second_cut(x)
    assert rc == 0 and "the first cut %s.md went from queue/held/parked to queue/held/_superseded" % FIRST in out, out
    assert not p.exists() and not p.with_suffix(".reason").exists() and all(o.exists() and o.with_suffix(".reason").exists() for o in others)
    aside = orch / "queue" / "held" / "_superseded"
    reason = (aside / (FIRST + ".reason")).read_text().splitlines()
    assert reason[0] == PARKED.format(FIRST) and "%s.md: SUPERSEDED by %s, its next cut" % (FIRST, STEM) in reason[1] and (aside / (FIRST + ".md")).exists()


def test_pr2_a_named_one_goes_and_a_red_moves_nothing(x):
    p = park(x.tmp / "orch", FIRST, "row 1500 Z-1", reason=None)
    x.env.h["prefire-enqueue"] = (1, "  • PIN ❌ x")
    assert second_cut(x, supersedes=[FIRST])[0] == 1 and p.exists()
    x.env.h["prefire-enqueue"] = (0, "ALL PASS")
    rc, out = x.go("--rows", "1700,1701", supersedes=[FIRST])
    assert rc == 0 and not p.exists() and "no reason was kept" in (x.tmp / "orch/queue/held/_superseded" / (FIRST + ".reason")).read_text(), out


def test_pr2_never_over_another(x):
    p = park(x.tmp / "orch", FIRST, "row 1700 A-1")
    park(x.tmp / "orch", FIRST, "row 1", tray="_superseded")
    rc, out = second_cut(x)
    assert rc == 0 and p.exists() and "move it by hand" in out, out


def test_pr2_what_goes_wrong_is_never_a_red(x, monkeypatch):
    p, real = park(x.tmp / "orch", FIRST, "row 1700 A-1"), prefire.kanban_rows
    monkeypatch.setattr(prefire, "kanban_rows", lambda f: 1 / 0 if "parked" in str(f) else real(f))
    rc, out = second_cut(x)
    assert rc == 0 and p.exists() and "the first cut was not moved (ZeroDivisionError" in out, out


MOVED = "\n2026-12-27T09:00:00 {0}.md: SUPERSEDED by 0000000ab-x, its next cut"


@pytest.mark.parametrize("reason, n", [(PARKED + MOVED, 1), (PARKED, 0), ("moved by hand", 0), (None, 0),
                                       ("2026-12-27T07:00:00 {0}.md: PARKED after a timeout — 75 min" + MOVED, 0)])
def test_pr3_it_still_counts_as_an_attempt(tmp_path, monkeypatch, reason, n):
    monkeypatch.setattr(prefire, "QUEUE_DIR", tmp_path / "queue")
    monkeypatch.delenv(prefire.REFIRE_ENV, raising=False)
    monkeypatch.setenv("OWNER_ALERT", "off")
    park(tmp_path, FIRST, "row 1700 A-1", reason=reason, tray="_superseded")
    third = tmp_path / "0000000ac-third-1.md"
    third.write_text("#!queue repo=orchestrator\n## Kanban: row 1700 A-1\n")
    assert len(prefire.failed_attempts(third)["1700"]) == n and prefire.refire_problems(third) == []
    park(tmp_path, "0000000ab-x", "row 1700 A-1")
    assert bool(prefire.refire_problems(third)) is (n == 1)
    assert prefire.SUPERSEDED_MARK == fr.SUPERSEDED_MARK


ROWS = "row 1700 A-1 · row 1701 B-1"


@pytest.mark.parametrize("rows, repo, waits", [(ROWS, "cmp", False), ("row 1700 A-1", "cmp", True), ("none", "cmp", True), (ROWS, "scan", True)])
def test_pr4_the_daemon_passes_over_a_parked_brief_whose_next_cut_is_queued(tmp_path, monkeypatch, capsys, rows, repo, waits):
    q = Q(tmp_path, monkeypatch)
    first = park(q.queue.parent, FIRST, ROWS, repo="cmp")
    other = q.brief("00zz-shares-the-file", ["src/a.ts"])
    assert "shares src/a.ts with parked" in q.d._parked_overlap(other)
    cut = q.brief("0000000ab-second-cut", ["src/a.ts"], repo=repo, extra="## Kanban: %s\n" % rows)
    assert bool(q.d._parked_overlap(other)) is waits
    assert repo != "cmp" or bool(q.d._parked_overlap(cut)) is waits
    assert (capsys.readouterr().out.count("holds nothing any more") == 1) is (not waits)
    if not waits:
        q.run()
        assert q.fired[0] == cut.name and first.exists()


def test_pr4_a_parked_brief_without_rows_holds_as_before(tmp_path, monkeypatch):
    q = Q(tmp_path, monkeypatch)
    park(q.queue.parent, "00x-1", "none", repo="cmp")
    assert q.d._parked_overlap(q.brief("00zz-shares", ["src/a.ts"]))


def test_the_doc_names_the_switches():
    for v in (fr.SAME_TREE_VAR, fr.TEXT_ONLY_VAR, fr.MERGED_TESTS_VAR, fr.RETIRE_VAR):
        assert re.search(r"%s=off" % v, fr.__doc__), v
