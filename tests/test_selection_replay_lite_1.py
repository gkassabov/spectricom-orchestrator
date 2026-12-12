# filename: tests/test_selection_replay_lite_1.py
"""ORCH-SELECTION-REPLAY-LITE-1 (authors backlog 1498 ORCH-SELECTION-REPLAY-1; retro 12-04→12-11 §6 fix 5 / §13
GUARDS-CLOSE; L-727; Roadmap v2-126 §4DD Inc 4 AC-GC-4; George 2026-12-11 "agree with recom"; RA-3) — an ORCH patch
that changes the gate's test selection is replayed, selection only, on the last three merged clinical-mp routes.

  SR-1  the thresholds: more than double (against at least 5 files) or more than +150 files ⇒ refused
  SR-2  what counts as selection code: a name _unit_scope / _sit_related_files reach, or a repos.yaml clinical-mp key
        that code reads by name; any other name or key is not
  SR-3  the routes: newest first from the logs, a failed route and a log naming no merge skipped, the recorded set read
  SR-4  a widening patch ⇒ one refusal per route and leg that grows past the line, each naming route, counts, recovery;
        the tmp dir is gone afterwards
  SR-5  a mild change passes, its line naming every replayed route's counts; a route git cannot find is skipped, said
  SR-6  not applicable: a patch that touches neither orchestrator.py nor config/repos.yaml, or changes no selection code
  SR-7  fails closed: new selection code that raises, a patch that does not apply, no merged route to replay
  SR-8  prefire wiring: check(enqueue=True) carries SELECT for a meta-fire brief, the fire and the daemon's enqueue do
        not; another repo is not judged; the off switch; a raising script fails closed; prefire holds no subprocess
A toy orchestrator.py (the five names the replay calls) in a temp git repo stands in for the orchestrator's merge
target; a temp clinical-mp repo with four route commits and their logs stands in for the routes. Nothing live is read.
"""
import importlib.util
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import prefire  # noqa: E402

_spec = importlib.util.spec_from_file_location("selection_replay_t", ROOT / "scripts" / "selection_replay.py")
sr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sr)


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), "-c", "user.email=t@t", "-c", "user.name=t", *args], check=True,
                          capture_output=True, text=True).stdout.strip()


TOY = '''import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import yaml

ACTIVE_REPO_NAME = ""
ACTIVE_REPO_CONFIG: dict = {}
TEST_CMD = ""
_UNIT_TEST_FILE_RE = re.compile(r"\\.test\\.ts$")
WIDEN = 0


@dataclass
class BranchDiff:
    base: Optional[str] = None
    tip: Optional[str] = None
    paths: Optional[tuple] = None
    error: Optional[str] = None


@dataclass
class SitPlan:
    files: list = field(default_factory=list)


@dataclass
class UnitScope:
    capable: bool = True
    files: Optional[tuple] = None
    reason: str = ""


def set_active_repo(name):
    global ACTIVE_REPO_NAME, ACTIVE_REPO_CONFIG, TEST_CMD
    cfg = yaml.safe_load((Path(__file__).parent / "config" / "repos.yaml").read_text())
    ACTIVE_REPO_NAME, ACTIVE_REPO_CONFIG = name, cfg["repos"][name]
    TEST_CMD = ACTIVE_REPO_CONFIG.get("test_cmd", "")


def branch_changed_paths(repo_path, base, branch):
    r = subprocess.run(["git", "-C", str(repo_path), "diff", "--name-only", base + "..." + branch],
                       capture_output=True, text=True)
    return tuple(r.stdout.split()) if r.returncode == 0 else None


def _unit_listing(repo_path, cmd):
    raise RuntimeError("the replay replaces the listing")


def _pick(suite, changed):
    if ACTIVE_REPO_CONFIG.get("pick_all"):
        return list(suite)
    stems = {p.rsplit(".", 1)[0] for p in changed}
    picked = [f for f in suite if f in changed or f[:-len(".test.ts")] in stems]
    return picked + [f for f in suite if f not in picked][:WIDEN]


def _unit_scope(repo_path, test_cmd, diff):
    suite, _ = _unit_listing(repo_path, "list")
    return UnitScope(files=tuple(_pick(suite, set(diff.paths))), reason="toy")


def _sit_related_files(repo_path, plan, diff):
    return _pick(plan.files, set(diff.paths)), "toy sit"


def unrelated():
    return 1
'''


class World:
    def __init__(self, tmp_path, monkeypatch):
        self.tmp = tmp_path
        self.cm = tmp_path / "cm"
        self.cm.mkdir()
        git(self.cm, "init", "-q", "-b", "main")
        for i in range(30):
            (self.cm / "src").mkdir(exist_ok=True)
            (self.cm / "src" / f"m{i}.ts").write_text(f"export const m{i} = {i};\n")
            (self.cm / "src" / f"m{i}.test.ts").write_text(f"import {{ m{i} }} from './m{i}';\n")
        (self.cm / "sit").mkdir()
        for i in range(5):
            (self.cm / "sit" / f"s{i}.test.ts").write_text("x\n")
        git(self.cm, "add", "-A")
        git(self.cm, "commit", "-q", "-m", "base")
        self.logs = tmp_path / "logs"
        self.logs.mkdir()
        self.merges = []
        for k in range(4):
            base = git(self.cm, "rev-parse", "HEAD")
            (self.cm / "src" / f"m{k}.ts").write_text(f"export const m{k} = {k + 100};\n")
            git(self.cm, "commit", "-q", "-am", f"route {k}")
            head = git(self.cm, "rev-parse", "HEAD")
            self.merges.append((base, head))
            self.log(f"10{k}-route-{k}", f"2026121{k}-120000", base, head)
        self.orch = tmp_path / "orch"
        (self.orch / "config").mkdir(parents=True)
        (self.orch / "orchestrator.py").write_text(TOY)
        self.cfg = {"repos": {"clinical-mp": {"project_dir": str(self.cm), "test_cmd": "npm test", "pick_all": False,
                                              "colour": "blue", "log_subdir": "clinical-mp"}}}
        (self.orch / "config" / "repos.yaml").write_text(yaml.safe_dump(self.cfg))
        git(self.orch, "init", "-q", "-b", "main")
        git(self.orch, "add", "-A")
        git(self.orch, "commit", "-q", "-m", "toy orchestrator")
        self.tmpdirs = tmp_path / "t"
        self.tmpdirs.mkdir()
        monkeypatch.setattr(tempfile, "tempdir", str(self.tmpdirs))

    def log(self, stem, ts, base, head, status="passed"):
        (self.logs / f"orch-{stem}-{ts}.log").write_text(
            f"🎯 Unit gate: related 1/30 files — toy\n🔀 Merged orch-mp-{stem} → main ({base[:7]} → {head[:7]})\n"
            f"🏁 FINAL STATUS: {status} | gate: PASS\n")

    def patch(self, old: str = None, new: str = None, cfg: dict = None, path: str = "orchestrator.py") -> str:
        if cfg is not None:
            (self.orch / "config" / "repos.yaml").write_text(yaml.safe_dump(cfg))
        elif old is None:
            (self.orch / path).write_text("notes\n")
            git(self.orch, "add", "-N", path)
        else:
            src = (self.orch / "orchestrator.py").read_text()
            assert src.count(old) == 1
            (self.orch / "orchestrator.py").write_text(src.replace(old, new))
        text = subprocess.run(["git", "-C", str(self.orch), "diff"], check=True, capture_output=True,
                              text=True).stdout   # unstripped: a blank context line is " "
        git(self.orch, "reset", "-q", "--hard")
        git(self.orch, "clean", "-qfd")
        return text

    def judge(self, *patches):
        return sr.judge(list(patches), self.orch, "main", self.cm, self.logs)


@pytest.fixture
def w(tmp_path, monkeypatch):
    return World(tmp_path, monkeypatch)


def test_sr1_the_thresholds():
    assert sr.growth_problem(100, 200) is None
    assert "more than doubles" in sr.growth_problem(100, 201)
    assert sr.growth_problem(0, 10) is None and sr.growth_problem(2, 9) is None     # judged against 5 files
    assert "more than doubles" in sr.growth_problem(0, 11)
    assert sr.growth_problem(300, 450) is None
    assert "+151 files > the 150-file cap" in sr.growth_problem(300, 451)
    assert sr.growth_problem(299, 4) is None                                        # a smaller set is not refused here
    assert (sr.FACTOR, sr.FLOOR, sr.CAP, sr.ROUTES) == (2, 5, 150, 3)


def test_sr2_what_counts_as_selection_code():
    old_cfg = {"pick_all": False, "colour": "blue"}
    assert sr.changed_selection(TOY, TOY, old_cfg, dict(old_cfg)) == []
    assert sr.changed_selection(TOY, TOY.replace("WIDEN = 0", "WIDEN = 3"), old_cfg, old_cfg) == ["WIDEN"]
    assert sr.changed_selection(TOY, TOY.replace("return 1\n", "return 2\n"), old_cfg, old_cfg) == []
    assert sr.changed_selection(TOY, TOY, old_cfg, {"pick_all": True, "colour": "blue"}) == [
        "repos.yaml clinical-mp.pick_all"]
    assert sr.changed_selection(TOY, TOY, old_cfg, {"pick_all": False, "colour": "red"}) == []
    assert set(sr.ROOTS) <= set(sr.selection_closure(TOY)) and "_unit_listing" not in sr.selection_closure(TOY)


def test_sr3_the_routes_newest_first(w):
    w.log("199-red", "20261219-120000", *w.merges[0], status="failed")
    (w.logs / "orch-198-nomerge-20261218-120000.log").write_text("🏁 FINAL STATUS: passed\n")
    got = sr.merged_routes(w.logs)
    assert [r.stem for r in got] == ["103-route-3", "102-route-2", "101-route-1", "100-route-0"]
    assert (got[0].base, got[0].head) == (w.merges[3][0][:7], w.merges[3][1][:7]) and got[0].recorded == "1/30"


def test_sr4_a_widening_patch_is_refused_per_route(w):
    out, said = w.judge(w.patch("WIDEN = 0", "WIDEN = 20"))
    assert said is None and len(out) == 3, out
    for line, stem in zip(out, ("103-route-3", "102-route-2", "101-route-1")):
        assert line.startswith("SELECT ❌ SELECTION-REPLAY — %s (merged " % stem), line
        assert "the unit related set goes 1 → 21 files" in line and "more than doubles" in line, line
        assert "(changed: WIDEN)" in line and "PREFIRE_SELECTION_REPLAY=off" in line and "L-727" in line, line
    cfg = yaml.safe_load(yaml.safe_dump(w.cfg))
    cfg["repos"]["clinical-mp"]["pick_all"] = True
    out, _ = w.judge(w.patch(cfg=cfg, path="config/repos.yaml"))
    assert len(out) == 3 and all("repos.yaml clinical-mp.pick_all" in l for l in out), out   # unit 1 → 30; sit 0 → 5
    assert list(w.tmpdirs.iterdir()) == []


def test_sr5_a_mild_change_passes_and_a_missing_route_is_skipped(w):
    w.log("104-gone", "20261215-120000", "1234567", "89abcde")
    out, said = w.judge(w.patch("WIDEN = 0", "WIDEN = 3"))
    assert out == [] and said.startswith("✅ SELECTION-REPLAY — selection code changed (WIDEN)"), (out, said)
    assert "103-route-3 unit 1→4 sit 0→3; 102-route-2 unit 1→4" in said and "101-route-1 unit 1→4" in said, said
    assert "skipped (not in the repo): 104-gone" in said and "100-route-0" not in said, said


def test_sr6_not_applicable(w):
    out, said = w.judge(w.patch(path="NOTES.md"))
    assert out == [] and "not applicable: the patch touches neither orchestrator.py nor config/repos.yaml" in said
    out, said = w.judge(w.patch("return 1\n", "return 2\n"))
    assert out == [] and "not applicable: the patch changes no selection code" in said, said


def test_sr7_fails_closed(w):
    out, said = w.judge(w.patch('    suite, _ = _unit_listing(repo_path, "list")\n',
                                '    raise ValueError("boom")\n'))
    assert said is None and len(out) == 1 and "the replay could not run" in out[0] and "new side" in out[0], out
    assert "boom" in out[0], out
    bad = "diff --git a/orchestrator.py b/orchestrator.py\n--- a/orchestrator.py\n+++ b/orchestrator.py\n" \
          "@@ -1,1 +1,1 @@\n-no such line\n+x\n"
    out, _ = w.judge(bad)
    assert len(out) == 1 and "does not apply at the merge target" in out[0], out
    for p in w.logs.iterdir():
        p.unlink()
    out, _ = w.judge(w.patch("WIDEN = 0", "WIDEN = 1"))
    assert len(out) == 1 and "no merged clinical-mp route to replay" in out[0], out
    assert list(w.tmpdirs.iterdir()) == []


@pytest.fixture
def pf(tmp_path, monkeypatch):
    cfg = tmp_path / "repos.yaml"
    cfg.write_text(yaml.safe_dump({"repos": {
        "orchestrator": {"project_dir": str(tmp_path), "branch_prefix": "orch-orch", "meta_fire": True},
        "clinical-mp": {"project_dir": str(tmp_path / "cm"), "branch_prefix": "orch-mp"}}}))
    monkeypatch.setattr(prefire, "REPOS_CONFIG", cfg)
    monkeypatch.setattr(prefire, "_select_cache", {})
    monkeypatch.delenv(prefire.SELECT_ENV, raising=False)
    monkeypatch.setattr(prefire, "_pin_patch_texts", lambda f: ["diff --git a/orchestrator.py b/orchestrator.py\n"])
    stub = tmp_path / "stub_replay.py"
    stub.write_text("def judge(patches, orch, target, clinical, log_dir):\n"
                    "    return ['SELECT ❌ SELECTION-REPLAY — stub refusal %s' % len(patches)], None\n")
    monkeypatch.setattr(prefire, "SELECT_SCRIPT", stub)

    def brief(stem, repo="orchestrator"):
        p = tmp_path / "briefs" / f"{stem}.md"
        p.parent.mkdir(exist_ok=True)
        p.write_text(f"#!queue model=m effort=e repo={repo}\n\n# {stem}\n\n## HANDBACK\nx\n")
        return p
    return brief, stub, monkeypatch


def sel(lines):
    return [l for l in lines if l.startswith("SELECT ❌ SELECTION-REPLAY")]


def test_sr8_prefire_wiring(pf):
    brief, stub, monkeypatch = pf
    b = brief("00000x1-orch-x")
    assert prefire.selection_replay_judge(b) == (["SELECT ❌ SELECTION-REPLAY — stub refusal 1"], None)
    assert sel(prefire.check(b, enqueue=True)) == ["SELECT ❌ SELECTION-REPLAY — stub refusal 1"]
    assert sel(prefire.check(b)) == [] and sel(prefire.enqueue_problems(b)) == []
    assert prefire.selection_replay_judge(brief("1500-x", repo="clinical-mp")) == ([], None)
    monkeypatch.setenv(prefire.SELECT_ENV, "Off")
    assert prefire.selection_replay_judge(b) == ([], "— skipped: PREFIRE_SELECTION_REPLAY=off")
    monkeypatch.delenv(prefire.SELECT_ENV)
    monkeypatch.setattr(prefire, "_select_cache", {})
    stub.write_text("def judge(*a):\n    raise RuntimeError('broken')\n")
    out, said = prefire.selection_replay_judge(b)
    assert said is None and len(out) == 1 and "could not run (RuntimeError: broken)" in out[0], out
    src = (ROOT / "prefire.py").read_text()
    assert "subprocess" not in src and "selection_replay.py" in src
