"""MERGE-WAIT-STEM-1 (LESSONS L-748, George 2026-12-09 08:40 ET "all recs").

S7-CORE-77: a waiter grepped for "fix: <stem>"; route 1143e3a merged as "TEN-2-PRACTICE-STAMP-1e3a (1143e3a,
Kanban 1321)" and the waiter never fired (queue idle 06:41 -> 07:25). scripts/merge_wait.py asks route_merged first,
then any first-parent subject naming the route. Every case builds its own git repo in tmp_path.
"""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT))

import canon_assert  # noqa: E402
import merge_wait  # noqa: E402

ENV = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
       "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid", "GIT_CONFIG_NOSYSTEM": "1",
       "HOME": "/nonexistent-merge-wait-test"}
E3A = "1143e3a-ten2-resource-stamp-fax-marks-1e3a"


def g(repo: Path, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, env=ENV)


def repo_with(tmp_path, *subjects) -> "canon_assert.QueueRepo":
    r = tmp_path / "repo"
    r.mkdir(parents=True)
    g(r, "init", "-q", "-b", "main")
    g(r, "commit", "-q", "--allow-empty", "-m", "base")
    for s in subjects:
        g(r, "commit", "-q", "--allow-empty", "-m", s)
    return canon_assert.QueueRepo(name="t", path=r, merge_target="main", branch_prefix="orch")


def test_w1_the_l748_subject_is_seen_as_merged(tmp_path):
    repo = repo_with(tmp_path, "TEN-2-PRACTICE-STAMP-1e3a (1143e3a, Kanban 1321)")
    hit = merge_wait.merged(repo, E3A)
    assert hit and hit[2] == "subject names the route", hit
    rc, line = merge_wait.wait(repo, E3A, 0, 0, once=True)
    assert rc == 0 and line.startswith(f"MERGED {E3A} ") and "(1143e3a, Kanban 1321)" in line, line


def test_w2_the_route_commit_subject_and_the_semicolon_form(tmp_path):
    repo = repo_with(tmp_path, "fix: 0000h1-hrt-mht-regimen-bundle-1 — 1 briefs",
                     "LITERAL-EXPANSION-CAP-1 (1283; red-class queue blocker)")
    assert merge_wait.merged(repo, "0000h1-hrt-mht-regimen-bundle-1")
    assert merge_wait.merged(repo, "00000001283-literal-expansion-cap-1")


def test_w3_a_merged_route_branch_is_found_by_route_merged_first(tmp_path):
    repo = repo_with(tmp_path)
    stem = "00000999-some-route-1"
    g(repo.path, "checkout", "-q", "-b", f"orch-{stem}")
    g(repo.path, "commit", "-q", "--allow-empty", "-m", "work with no name in it")
    g(repo.path, "checkout", "-q", "main")
    g(repo.path, "merge", "-q", "--no-ff", "-m", f"Merge branch 'orch-{stem}'", f"orch-{stem}")
    hit = merge_wait.merged(repo, stem)
    assert hit and hit[2] == "merge commit", hit


def test_w4_near_misses_do_not_match(tmp_path):
    repo = repo_with(tmp_path, "OTHER-1 (1143e3ab, Kanban 1400)", "notes on 1143e3a later",
                     "fix: 1143e3a-ten2-resource-stamp-fax-marks-1e3ab — 1 briefs", "X (h1x, Kanban 2)")
    assert merge_wait.merged(repo, E3A) is None
    assert merge_wait.merged(repo, "0000h1-hrt-mht-regimen-bundle-1") is None
    rc, line = merge_wait.wait(repo, E3A, 0, 0, once=True)
    assert rc == 1 and line.startswith(f"NOT MERGED {E3A} on t/main"), line


def test_w5_row_tokens():
    assert merge_wait.row_token("0000000736-crisis-line-avs-2") == "736"
    assert merge_wait.row_token(E3A) == "1143e3a"
    assert merge_wait.row_token("0000h1-hrt-mht-regimen-bundle-1") == "h1"
    assert merge_wait.row_token("00000001289r-gate-phase-machine-clear-1") == "1289r"
    assert merge_wait.stem_of("/x/briefs/0000h1-hrt-mht-regimen-bundle-1.md") == "0000h1-hrt-mht-regimen-bundle-1"


def test_w6_it_polls_until_merged_and_times_out_otherwise(tmp_path):
    repo = repo_with(tmp_path)
    t = [0.0]
    calls = []

    def sleep(s):
        calls.append(s)
        t[0] += s
        if len(calls) == 3:
            g(repo.path, "commit", "-q", "--allow-empty", "-m", "TEN-2-PRACTICE-STAMP-1e3a (1143e3a, Kanban 1321)")

    rc, line = merge_wait.wait(repo, E3A, 3600, 30, sleep=sleep, clock=lambda: t[0])
    assert rc == 0 and len(calls) == 3, (rc, line, calls)
    repo2 = repo_with(tmp_path / "b")
    t2 = [0.0]
    rc2, line2 = merge_wait.wait(repo2, E3A, 90, 30, sleep=lambda s: t2.__setitem__(0, t2[0] + s),
                                 clock=lambda: t2[0])
    assert rc2 == 1 and "after 90 s" in line2, line2


def test_w7_a_stopped_route_is_exit_3_not_merged(tmp_path):
    repo = repo_with(tmp_path, "stop: 0000h1-hrt-mht-regimen-bundle-1 — 1 briefs — handback STOP (b)")
    rc, line = merge_wait.wait(repo, "0000h1-hrt-mht-regimen-bundle-1", 0, 0, once=True)
    assert rc == 3 and line.startswith("STOPPED 0000h1-hrt-mht-regimen-bundle-1 "), line


def test_w8_cli_unknown_repo_is_exit_2():
    p = subprocess.run([sys.executable, str(ROOT / "scripts" / "merge_wait.py"), E3A, "--repo", "no-such-repo-x",
                        "--once"], capture_output=True, text=True, timeout=60, cwd=str(ROOT))
    assert p.returncode == 2 and "not in config/repos.yaml" in p.stderr, (p.returncode, p.stdout, p.stderr)
