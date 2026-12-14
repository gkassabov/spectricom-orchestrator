# filename: tests/test_kanban_census_cache_1.py
"""KANBAN-CENSUS-CACHE-1 — `scripts/kanban_census.py --cache` (L-822): the census answer is kept under a key made of the
board file's name, every configured repo's merge-target SHA, the queue listing and the arguments, and re-run only when
one of them moves. Scratch board, queue, git repo and cache under tmp_path.
  CC-1  miss then hit: the second run prints the "cached" line and the same answer; the board is not re-read
  CC-2  a Kanban bump (new SCP_Kanban_v0-N.md) re-runs it
  CC-3  a merge-target move (a commit on the repo's main) re-runs it
  CC-4  a queue change (a brief enqueued) re-runs it
  CC-5  --refresh re-runs it; other arguments keep their own entry
  CC-6  without --cache: no cache file, no "cached" line — today's behaviour
  CC-7  a garbage cache is a miss and is rewritten; an unwritable cache warns on stderr, still prints, exit 0
  CC-8  --json hit prints the JSON only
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
    "| 901 | `Q-1` (ORCH tier; repo orchestrator) | w | `~/_eos/s/briefs/00000q1-x.md` | READY (a) | `m` | t |",
    "| 905 | `A-1` (S tier; repo clinical-mp) | w | not authored | backlog (x) | - | - |",
]


def _git(d, *a):
    subprocess.run(["git", "-C", str(d), *a], check=True, capture_output=True,
                   env={"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
                        "GIT_COMMITTER_EMAIL": "t@t", "HOME": str(d), "PATH": "/usr/bin:/bin"})


@pytest.fixture
def world(tmp_path):
    k = tmp_path / "canon"
    k.mkdir()
    (k / "SCP_Kanban_v0-5.md").write_text("# SCP Kanban\n\n" + HEAD + "\n".join(ROWS) + "\n")
    q = tmp_path / "queue"
    for d in ("held/parked", "done", "failed"):
        (q / d).mkdir(parents=True)
    (q / "00000q1-x.md").write_text("x")
    r = tmp_path / "repo"
    r.mkdir()
    _git(r, "init", "-q", "-b", "main")
    (r / "a").write_text("1")
    _git(r, "add", "a")
    _git(r, "commit", "-q", "-m", "one")
    cfg = tmp_path / "repos.yaml"
    cfg.write_text(yaml.safe_dump({"kanban_dir": str(k),
                                   "repos": {"orchestrator": {"project_dir": str(r), "merge_target": "main"}}}))
    cache = tmp_path / "state" / "census-cache.json"
    return {"k": k, "q": q, "r": r, "cfg": cfg, "cache": cache}


def run(w, capsys, *extra, cache=True):
    argv = ["--kanban-dir", str(w["k"]), "--queue-dir", str(w["q"]), "--config", str(w["cfg"]), "--no-merge-check"]
    if cache:
        argv += ["--cache", "--cache-file", str(w["cache"])]
    rc = kc.main(argv + list(extra))
    o = capsys.readouterr()
    return rc, o.out, o.err


def test_cc1_miss_then_hit(world, capsys):
    rc, out1, _ = run(world, capsys)
    assert rc == 0 and "cached" not in out1 and "census of SCP_Kanban_v0-5.md" in out1
    assert world["cache"].is_file()
    # same name, content changed: the key is the board version (its file name), so the board is not re-read
    (world["k"] / "SCP_Kanban_v0-5.md").write_text("not a board")
    rc, out2, _ = run(world, capsys)
    assert rc == 0
    first, rest = out2.split("\n", 1)
    assert first.startswith("cached ") and "SCP_Kanban_v0-5.md" in first and "--refresh" in first
    assert rest == out1


def test_cc2_kanban_bump_reruns(world, capsys):
    run(world, capsys)
    (world["k"] / "SCP_Kanban_v0-6.md").write_text((world["k"] / "SCP_Kanban_v0-5.md").read_text())
    rc, out, _ = run(world, capsys)
    assert rc == 0 and not out.startswith("cached") and "census of SCP_Kanban_v0-6.md" in out


def test_cc3_merge_target_move_reruns(world, capsys):
    run(world, capsys)
    (world["r"] / "a").write_text("2")
    _git(world["r"], "commit", "-q", "-am", "two")
    rc, out, _ = run(world, capsys)
    assert rc == 0 and not out.startswith("cached")
    assert kc.repo_heads(world["cfg"])["orchestrator"] is not None


def test_cc4_queue_change_reruns(world, capsys):
    run(world, capsys)
    (world["q"] / "00new-y.md").write_text("y")
    rc, out, _ = run(world, capsys)
    assert rc == 0 and not out.startswith("cached")
    rc, out, _ = run(world, capsys)
    assert out.startswith("cached")


def test_cc5_refresh_and_args(world, capsys):
    run(world, capsys)
    rc, out, _ = run(world, capsys, "--refresh")
    assert rc == 0 and not out.startswith("cached")
    rc, out, _ = run(world, capsys, "--quiet")
    assert not out.startswith("cached")
    rc, out, _ = run(world, capsys, "--quiet")
    assert out.startswith("cached")
    entries = json.loads(world["cache"].read_text())["entries"]
    assert len(entries) == 2


def test_cc6_no_cache_is_today(world, capsys):
    rc, out, _ = run(world, capsys, cache=False)
    rc2, out2, _ = run(world, capsys, cache=False)
    assert rc == rc2 == 0 and out == out2 and not out.startswith("cached")
    assert not world["cache"].exists()


def test_cc7_garbage_and_unwritable(world, capsys):
    world["cache"].parent.mkdir(parents=True)
    world["cache"].write_text("{not json")
    rc, out, _ = run(world, capsys)
    assert rc == 0 and not out.startswith("cached")
    assert json.loads(world["cache"].read_text())["entries"]
    bad = dict(world, cache=world["cache"].parent / "adir")
    bad["cache"].mkdir()
    rc, out, err = run(bad, capsys)
    assert rc == 0 and "census of" in out and "census cache not written" in err


def test_cc8_json_hit(world, capsys):
    rc, out1, _ = run(world, capsys, "--json")
    rc, out2, _ = run(world, capsys, "--json")
    assert rc == 0 and out1 == out2
    assert json.loads(out2)["board"] == "SCP_Kanban_v0-5.md"
