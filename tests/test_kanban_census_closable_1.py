# filename: tests/test_kanban_census_closable_1.py
"""KANBAN-CENSUS-CLOSABLE-1 — `scripts/kanban_census.py` names a READY row whose brief is in queue/done/ and whose route
canon_assert.route_merged finds on the repo's merge target as "closable", with the merge commit and the exact
`kanban_write.py close` line (the auto-close missed it: 9 rows of 6 merged bundles on 12-11…12-13). Read-only.
  CC-1  done + merged → closable with sha and the close command; next_row is unchanged (closable is not authorable)
  CC-2  done + not merged, failed/, or no merged reader (the default) → fired, as before
  CC-3  merged_commit on a real scratch git repo: the merged route's commit; an unmerged route, an unknown repo → None
  CC-4  main(): --no-merge-check keeps fired; --json carries sha; the board and queue are byte-identical after a run
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import kanban_census as kc  # noqa: E402

HEAD = "| # | Item | Why | Brief | State | Executor | Gate notes |\n|---|---|---|---|---|---|---|\n"
ROWS = [
    "| 921 | `C-1` (ORCH tier; repo orchestrator) | w | `~/_eos/s/briefs/00000c1-x.md` | READY (a) | `m` | t |",
    "| 922 | `C-2` (ORCH tier; repo orchestrator) | w | `~/_eos/s/briefs/00000c2-x.md` | READY (a) | `m` | t |",
    "| 923 | `C-3` (S tier; repo clinical-mp) | w | `~/_eos/s/briefs/000c3-x.md` | READY (a) | `m` | t |",
    "| 924 | `C-4` (S tier; repo clinical-mp) | w | not authored | backlog (x) | - | - |",
]
SHA = "a" * 40


def g(cwd, *a):
    return subprocess.run(["git", *a], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def world(tmp_path):
    k = tmp_path / "canon"
    k.mkdir()
    (k / "SCP_Kanban_v0-5.md").write_text("# SCP Kanban\n\n" + HEAD + "\n".join(ROWS) + "\n")
    q = tmp_path / "queue"
    for d in ("done", "failed"):
        (q / d).mkdir(parents=True)
    (q / "done" / "00000c1-x.md").write_text("x")
    (q / "done" / "00000c2-x.md").write_text("x")
    (q / "failed" / "000c3-x.md").write_text("x")
    return k, q


def recs(world, merged=None):
    k, q = world
    return {r["row"]: r for r in kc.census((k / "SCP_Kanban_v0-5.md").read_text().split("\n"), q, merged=merged)}


def test_cc1_done_and_merged_is_closable(world):
    asked = []

    def merged(name, repo):
        asked.append((name, repo))
        return SHA if name == "00000c1-x.md" else None
    by = recs(world, merged)
    assert by[921]["cls"] == "closable" and by[921]["sha"] == SHA
    assert by[922]["cls"] == "fired" and by[922]["sha"] is None
    assert by[923]["cls"] == "fired" and ("000c3-x.md", "clinical-mp") not in asked     # failed/ is never asked
    line = kc.render(list(by.values()))
    assert (f"921 `C-1` (ORCH tier, repo orchestrator) — brief 00000c1-x.md — merged `aaaaaaaa`: python3 "
            f'scripts/kanban_write.py close --by "<who>" --row 921 --sha {SHA} --route 00000c1-x') in line
    assert "closable: 1" in line and "fired: 2" in line
    assert kc.next_row(list(by.values()))["row"] == 924


def test_cc2_default_is_fired(world):
    by = recs(world)
    assert [by[n]["cls"] for n in (921, 922, 923)] == ["fired", "fired", "fired"]


def test_cc3_merged_commit_on_a_real_repo(tmp_path):
    repo = tmp_path / "r"
    repo.mkdir()
    g(repo, "init", "-q", "-b", "main")
    g(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "base")
    g(repo, "checkout", "-q", "-b", "orch-00000c1-x")
    g(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "route")
    g(repo, "checkout", "-q", "main")
    g(repo, "-c", "user.email=t@t", "-c", "user.name=t", "merge", "-q", "--no-ff", "orch-00000c1-x", "-m", "merge c1")
    g(repo, "checkout", "-q", "-b", "orch-00000c2-x")
    g(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "unmerged")
    g(repo, "checkout", "-q", "main")
    cfg = tmp_path / "repos.yaml"
    cfg.write_text(yaml.safe_dump({"repos": {"orchestrator": {"project_dir": str(repo), "merge_target": "main",
                                                              "branch_prefix": "orch"}}}))
    assert kc.merged_commit("00000c1-x.md", "orchestrator", cfg) == g(repo, "rev-parse", "main")
    assert kc.merged_commit("00000c2-x.md", "orchestrator", cfg) is None
    assert kc.merged_commit("00000c1-x.md", "clinical-mp", cfg) is None
    assert kc.merged_commit("00000c1-x.md", None, cfg) is None


def test_cc4_main_flags_json_and_read_only(world, tmp_path, capsys, monkeypatch):
    k, q = world
    cfg = tmp_path / "repos.yaml"
    cfg.write_text(yaml.safe_dump({"kanban_dir": str(k)}))
    monkeypatch.setattr(kc, "merged_commit", lambda name, repo, config: SHA if name == "00000c1-x.md" else None)
    before = {p: p.read_bytes() for p in list(k.rglob("*")) + list(q.rglob("*")) if p.is_file()}
    assert kc.main(["--json", "--config", str(cfg), "--queue-dir", str(q)]) == 0
    j = json.loads(capsys.readouterr().out)
    assert {r["row"]: r["sha"] for r in j["rows"]}[921] == SHA
    assert kc.main(["--quiet", "--no-merge-check", "--config", str(cfg), "--queue-dir", str(q)]) == 0
    out = capsys.readouterr().out
    assert "closable: 0" in out and "fired: 3" in out
    after = {p: p.read_bytes() for p in list(k.rglob("*")) + list(q.rglob("*")) if p.is_file()}
    assert before == after
