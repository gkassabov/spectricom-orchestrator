# filename: tests/test_orch_verify_commit_handback_1.py
"""Tests for ORCH-VERIFY-COMMIT-HANDBACK-1 (Kanban 1123; LNX-2; George 2026-11-30 18:28 ET "agree with all recs").

`orchestrator.py verify <stem> --commit <feature sha>` printed a false FORMAT MISS ("… is not committed at <sha>") when the
executor committed its handback in a later `docs: <n> handback names commit <sha>` commit (1085 774da65a, 1018 b8c6ab0,
1089r 44d98cbd, 2026-11-29). verify now looks for the handback after the given commit before it calls a miss:

  VC-1  the orch log's merge commit holds it → no miss; the handback is shown at that commit, said so
  VC-2  control: no merge line in the orch log → the miss as before (the route's range cannot be told)
  VC-6  control (1123r — the park's tests/test_orch_lane.py case): --commit names a commit from BEFORE the route (an
        ancestor of the merge's old main) → the miss as before, though the merge holds the handback
  VC-3  control: never committed anywhere → the same FORMAT MISS as before, recorded
  VC-4  control: --commit names the commit that holds it → read there, no "committed after" line
  VC-5  a later handback with no `## STATUS` is still a miss — at the commit it was read from

Harness: tests.test_gate_cost's real-repo helpers; LOG_DIR / QUEUE_DIR under tmp_path, so nothing reads or writes the live
orchestrator's queue/ or logs/. Module-level imports are existing symbols only, so the RED run on the base collects.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import orchestrator  # noqa: E402
from tests.test_gate_cost import REPO, _git, _repo, _toni_log  # noqa: E402

STEM = "1085-x"
HB = f"briefs/{STEM}.handback.md"
DONE = "## STATUS: DONE\n\nAll green.\n"


def _main_commit(repo: Path, msg: str, write: dict) -> str:
    for rel, text in write.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", msg)
    return _git(repo, "rev-parse", "HEAD")


def _world(tmp_path, monkeypatch, handback: str | None, merge_line: bool):
    """main: M0 → F (the feature, no handback) → D (the docs commit adding the handback, when given)."""
    repo = _repo(tmp_path / "repo")
    feature = _main_commit(repo, "feat: 1085", {"src/b.ts": "export const b = 2;\n", f"briefs/{STEM}.md": "## Repo: cost-repo\n"})
    docs = _main_commit(repo, "docs: 1085 handback names its commit", {HB: handback}) if handback is not None else None
    repos = {REPO: {"project_dir": str(repo), "log_subdir": "cost", "briefs_subdir": "briefs",
                    "branch_prefix": "orch", "merge_target": "main"}}
    monkeypatch.setattr(orchestrator, "load_repo_config", lambda: {"repos": repos})
    logs = tmp_path / "logs"
    monkeypatch.setattr(orchestrator, "LOG_DIR", logs)
    monkeypatch.setattr(orchestrator, "QUEUE_DIR", tmp_path / "queue")
    monkeypatch.setattr(orchestrator, "QUEUE_DONE", tmp_path / "queue" / "done")
    (tmp_path / "queue" / "done").mkdir(parents=True)
    (tmp_path / "queue" / "done" / f"{STEM}.md").write_text(f"#!queue repo={REPO}\n")
    (logs / "cost").mkdir(parents=True)
    merged = docs or feature
    old = _git(repo, "rev-parse", "--short=7", f"{feature}~1")   # main before the route: M0
    (logs / "cost" / f"orch-{STEM}-20261129-003000.log").write_text(
        (f"00:30:01 [INFO   ] 🔀 Merged orch-{STEM} → main ({old} → {merged[:7]})\n" if merge_line else "")
        + "00:30:02 [INFO   ] 🏁 FINAL STATUS: passed | gate: PASS\n")
    _toni_log(logs / "cost" / f"toni-{STEM}-20261129-003000.log")
    return repo, feature, docs, logs


def _misses(logs: Path) -> list:
    f = logs / "opx" / orchestrator.FORMAT_MISS_LOG
    return [json.loads(line) for line in f.read_text().splitlines()] if f.exists() else []


def test_VC1_the_merge_commit_holds_it_no_miss(tmp_path, monkeypatch, capsys):
    _, feature, docs, logs = _world(tmp_path, monkeypatch, DONE, merge_line=True)
    rc = orchestrator.verify_route(STEM, commit=feature)
    out = capsys.readouterr().out
    print(out)
    assert "FORMAT MISS" not in out
    assert f"== handback: not in {feature} itself — committed after it, at {docs[:7]} (the orch log's merge line)" in out
    assert f"== handback {HB} @ {docs[:7]}" in out
    assert _misses(logs) == []
    assert rc == 0, out


def test_VC2_control_no_merge_line_is_still_a_miss(tmp_path, monkeypatch, capsys):
    _, feature, _, logs = _world(tmp_path, monkeypatch, DONE, merge_line=False)
    orchestrator.verify_route(STEM, commit=feature)
    out = capsys.readouterr().out
    print(out)
    assert "committed after it" not in out
    assert f"FORMAT MISS (rule #15 (k), L-557): {HB} is not committed at {feature}" in out
    assert [m["sha"] for m in _misses(logs)] == [feature]


def test_VC6_control_a_commit_before_the_route_is_still_a_miss(tmp_path, monkeypatch, capsys):
    repo, feature, docs, logs = _world(tmp_path, monkeypatch, DONE, merge_line=True)
    base = _git(repo, "rev-parse", f"{feature}~1")
    rc = orchestrator.verify_route(STEM, commit=base)
    out = capsys.readouterr().out
    print(out)
    assert "committed after it" not in out
    assert f"no {HB} at {base}" in out
    assert rc == 1


def test_VC3_control_never_committed_is_still_a_miss(tmp_path, monkeypatch, capsys):
    _, feature, _, logs = _world(tmp_path, monkeypatch, None, merge_line=True)
    rc = orchestrator.verify_route(STEM, commit=feature)
    out = capsys.readouterr().out
    print(out)
    assert f"FORMAT MISS (rule #15 (k), L-557): {HB} is not committed at {feature}" in out
    assert [m["sha"] for m in _misses(logs)] == [feature]
    assert rc == 1


def test_VC4_control_the_commit_that_holds_it(tmp_path, monkeypatch, capsys):
    _, _, docs, logs = _world(tmp_path, monkeypatch, DONE, merge_line=True)
    rc = orchestrator.verify_route(STEM, commit=docs)
    out = capsys.readouterr().out
    assert "committed after it" not in out
    assert f"== handback {HB} @ {docs}" in out
    assert "FORMAT MISS" not in out and _misses(logs) == []
    assert rc == 0, out


def test_VC5_a_later_handback_with_no_status_is_a_miss_where_it_was_read(tmp_path, monkeypatch, capsys):
    _, feature, docs, logs = _world(tmp_path, monkeypatch, "# handback\n\nno status here\n", merge_line=True)
    orchestrator.verify_route(STEM, commit=feature)
    out = capsys.readouterr().out
    assert f"FORMAT MISS (rule #15 (k), L-557): {HB} @ {docs[:7]} has no `## STATUS` line" in out
    assert [m["sha"] for m in _misses(logs)] == [docs[:7]]
