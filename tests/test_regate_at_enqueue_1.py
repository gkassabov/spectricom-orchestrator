# filename: tests/test_regate_at_enqueue_1.py
"""REGATE-AT-ENQUEUE-1 (backlog 1495; retro 12-04→12-11 §6 fix 4 / §13 GUARDS-CLOSE; L-692, L-705, L-729; George
2026-12-11 "agree with recom"; RA-3) — a wrong re-gate is refused at enqueue, naming the recovery.

  RG-1  a re-gate file whose stem is the route's (its own branch would be the route branch) ⇒ refused, rename named
  RG-2  a re-gate of a tip whose recorded verdict is FAIL(product) ⇒ refused, the re-cut and the override named
  RG-3  the newest override decides: FAIL(product) overridden to BLOCKED(environment) passes; the reverse is refused
  RG-4  a re-gate of a meta-fire route ⇒ refused, the re-cut named
  RG-5  a good re-gate (BLOCKED(environment), its own name) ⇒ []; no re-gate line / a malformed one (A2's) ⇒ []
  RG-6  a note git cannot read ⇒ not refused here (the fire's own check stands)
  RG-7  wiring: enqueue_problems and check(enqueue=True) carry it, check() at the fire does not; the daemon's enqueue
        refuses and copies nothing into queue/
  RG-8  PREFIRE_REGATE_ENQUEUE=off ⇒ []
A temp git repo with git notes stands in for the route's repo; config/repos.yaml is tmp_path's.
"""
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import prefire  # noqa: E402


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), "-c", "user.email=t@t", "-c", "user.name=t", *args], check=True,
                          capture_output=True, text=True).stdout.strip()


class World:
    def __init__(self, tmp_path, monkeypatch):
        self.tmp = tmp_path
        self.repo = tmp_path / "cmp"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "commit", "-q", "--allow-empty", "-m", "base")
        cfg = tmp_path / "repos.yaml"
        cfg.write_text(yaml.safe_dump({"repos": {
            "clinical-mp": {"project_dir": str(self.repo), "branch_prefix": "orch-mp", "merge_target": "main"},
            "orchestrator": {"project_dir": str(self.repo), "branch_prefix": "orch-orch", "merge_target": "main",
                             "meta_fire": True},
            "nogit": {"project_dir": str(tmp_path / "absent"), "branch_prefix": "orch-ng"}}}))
        monkeypatch.setattr(prefire, "REPOS_CONFIG", cfg)
        monkeypatch.delenv(prefire.REGATE_ENQ_ENV, raising=False)

    def route(self, branch: str, *note: str) -> str:
        git(self.repo, "checkout", "-q", "-b", branch, "main")
        git(self.repo, "commit", "-q", "--allow-empty", "-m", branch)
        tip = git(self.repo, "rev-parse", "HEAD")
        git(self.repo, "checkout", "-q", "main")
        for k, line in enumerate(note):
            git(self.repo, "notes", "append" if k else "add", "-m", line, tip)
        return tip

    def brief(self, stem: str, regate: str, repo: str = "clinical-mp") -> Path:
        p = self.tmp / "briefs" / f"{stem}.md"
        p.parent.mkdir(exist_ok=True)
        p.write_text(f"#!queue model=m effort=e repo={repo}\n\n# {stem}\n## Re-gate of: {regate}\n\n## HANDBACK\nx\n")
        return p


@pytest.fixture
def w(tmp_path, monkeypatch):
    return World(tmp_path, monkeypatch)


ENV = "PRE-MERGE GATE: BLOCKED(environment) — build: timeout"
PRODUCT = "PRE-MERGE GATE: FAIL(product) — unit: regression"


def refusals(lines):
    return [l for l in lines if l.startswith("REGATE ❌ REGATE-AT-ENQUEUE")]


def test_rg1_a_file_named_as_the_route_is_refused_with_the_rename(w):
    tip = w.route("orch-mp-700-x", ENV)
    out = prefire.regate_enqueue_problems(w.brief("700-x", f"orch-mp-700-x {tip[:8]}"))
    assert len(out) == 1 and "the route itself (L-692)" in out[0] and "700-x-regate1.md" in out[0], out


def test_rg2_a_regate_of_a_product_red_is_refused_with_the_recut(w):
    tip = w.route("orch-mp-701-y", PRODUCT)
    out = prefire.regate_enqueue_problems(w.brief("701-y-regate1", f"orch-mp-701-y {tip}"))
    assert len(out) == 1 and "FAIL(product)" in out[0] and "(L-705)" in out[0], out
    assert "701-yr.md" in out[0] and "queue_daemon.py override clinical-mp orch-mp-701-y" in out[0], out


def test_rg3_the_newest_override_decides(w):
    ok = w.route("orch-mp-702-z", PRODUCT, "PRE-MERGE GATE OVERRIDE: BLOCKED(environment) — by George: infra")
    assert prefire.regate_enqueue_problems(w.brief("702-z-regate1", f"orch-mp-702-z {ok}")) == []
    red = w.route("orch-mp-703-q", ENV, "PRE-MERGE GATE OVERRIDE: FAIL(product) — by Gemma: real red")
    assert refusals(prefire.regate_enqueue_problems(w.brief("703-q-regate1", f"orch-mp-703-q {red}")))


def test_rg4_a_regate_of_a_meta_fire_route_is_refused_with_the_recut(w):
    tip = w.route("orch-orch-1289-g", ENV)
    out = prefire.regate_enqueue_problems(w.brief("1289-g-regate1", f"orch-orch-1289-g {tip}", repo="orchestrator"))
    assert len(out) == 1 and "meta-fire route" in out[0] and "(L-729)" in out[0] and "1289-gr.md" in out[0], out


def test_rg5_a_good_regate_and_non_regates_pass(w):
    tip = w.route("orch-mp-704-a", ENV)
    assert prefire.regate_enqueue_problems(w.brief("704-a-regate1", f"orch-mp-704-a {tip}")) == []
    plain = w.tmp / "plain.md"
    plain.write_text("#!queue repo=clinical-mp\n# plain\n")
    assert prefire.regate_enqueue_problems(plain) == []
    assert prefire.regate_enqueue_problems(w.brief("704-a-regate2", "orch-mp-704-a")) == []   # A2 RE-GATE's


def test_rg6_a_note_git_cannot_read_is_left_to_the_fire(w):
    assert prefire.regate_enqueue_problems(w.brief("705-b-regate1", "orch-ng-705-b abcdef1", repo="nogit")) == []
    assert prefire.regate_enqueue_problems(w.brief("706-c-regate1", "orch-mp-706-c abcdef1")) == []   # no such tip


def test_rg7_wiring_enqueue_not_the_fire_and_the_daemon_refuses(w, monkeypatch):
    tip = w.route("orch-mp-707-d", PRODUCT)
    b = w.brief("707-d-regate1", f"orch-mp-707-d {tip}")
    assert refusals(prefire.enqueue_problems(b))
    assert refusals(prefire.check(b, enqueue=True))
    assert not refusals(prefire.check(b))
    import queue_daemon
    from tests.test_control_scope import Daemon
    (w.tmp / "dq").mkdir()
    d = Daemon(w.tmp / "dq", monkeypatch)
    res = d.d.enqueue(str(b))
    assert res["ok"] is False and "REGATE ❌ REGATE-AT-ENQUEUE" in res["error"], res
    assert not (queue_daemon.QUEUE_DIR / b.name).exists()


def test_rg8_the_off_switch(w, monkeypatch):
    tip = w.route("orch-mp-708-e", PRODUCT)
    b = w.brief("708-e", f"orch-mp-708-e {tip}")
    assert len(prefire.regate_enqueue_problems(b)) == 2
    monkeypatch.setenv(prefire.REGATE_ENQ_ENV, "Off")
    assert prefire.regate_enqueue_problems(b) == []
