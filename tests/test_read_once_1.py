# filename: tests/test_read_once_1.py
"""[PREFIRE-READ-ONCE-1] [RETIRE-OWN-COMMIT-1] S7-CORE-99 Lane RO1. Trees under tmp_path only; no daemon, no live checkout.
  RO-1  files_at gives what `git show` gave, file by file: text, blank ends, CRLF, an empty file, a name with a blank, no such
        path, a folder, bytes that are no text, a name with a line break; and in a folder that is no checkout
  RO-2  many files cost one read, a second question about the same commit none
  RO-3  a branch that moved between two questions gives the new text, also when it is asked by its name
  RO-4  prefire's three readers (PIN, GUARD, CALLS) ask by files_at alone; the PIN judge on a real small repo: one read, and
        main as it is now when it moved during the run
  OC-1  a route branch that stands at main without a commit is not merged: its brief stays queued, also when main moved on
        and when the branch was set anew
  OC-2  a fast-forward merge with the branch kept is merged as before; so is one whose reflog has expired
"""
import re
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
ROOT = Path(__file__).resolve().parent.parent
import canon_assert  # noqa: E402
import prefire  # noqa: E402
from canon_assert import QueueRepo, check_queue_trunk_invariants  # noqa: E402
from test_prefire_pin_grep_1 import PATCH_SYMBOL, pin  # noqa: E402,F401
from test_queue_retire import _commit, _git, _init_repo, _queued, _run_route  # noqa: E402

ODD = {"a.ts": b"\n  const a = 1;\n\n", "crlf.ts": b"one\r\ntwo\r\n", "empty.ts": b"", "with blank.ts": b"x\n",
       "deep/er/b.ts": "naïve ✓\n".encode(), "no-end.ts": b"last line", "line\nbreak.ts": b"y\n"}


def _show(repo, ref, path):
    return canon_assert.git(repo, "show", "%s:%s" % (ref, path))


@pytest.fixture
def repo(tmp_path):
    r = _init_repo(tmp_path / "repo")
    for name, body in ODD.items():
        (r / name).parent.mkdir(parents=True, exist_ok=True)
        (r / name).write_bytes(body)
    _git(r, "add", "-A")
    _git(r, "commit", "-q", "-m", "files")
    canon_assert._files_at.clear()
    return r


@pytest.fixture
def calls(monkeypatch):
    seen, real = [], subprocess.run

    def run(argv, *a, **k):
        seen.append(argv)
        return real(argv, *a, **k)
    monkeypatch.setattr(subprocess, "run", run)
    return seen


def test_ro1_the_same_text_as_git_show(repo, tmp_path):
    paths = [*ODD, "gone.ts"]
    assert canon_assert.files_at(repo, "main", ["deep"])["deep"].startswith("tree "), "a folder: git's own words, not a file"
    got = canon_assert.files_at(repo, "main", paths)
    assert got == {p: _show(repo, "main", p) for p in paths}
    assert got["a.ts"] == "const a = 1;" and got["crlf.ts"] == "one\ntwo" and got["empty.ts"] == "" and got["gone.ts"] is None
    assert canon_assert.files_at(repo, "main", []) == {}
    assert canon_assert.files_at(repo, "no-such-branch", ["a.ts"]) == {"a.ts": None}
    assert canon_assert.files_at(tmp_path / "nowhere", "main", ["a.ts"]) == {"a.ts": None}


def test_ro1_bytes_that_are_no_text_fail_as_before(repo):
    (repo / "raw.bin").write_bytes(b"\xff\xfe\x00")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "raw")
    with pytest.raises(UnicodeDecodeError):
        _show(repo, "main", "raw.bin")
    with pytest.raises(UnicodeDecodeError):
        canon_assert.files_at(repo, "main", ["a.ts", "raw.bin"])


def test_ro2_many_files_one_read(repo, calls):
    for i in range(40):
        (repo / ("t%d.ts" % i)).write_text("text %d\n" % i)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "forty")
    names = ["t%d.ts" % i for i in range(40)]
    calls.clear()
    got = canon_assert.files_at(repo, "main", names + names)
    assert got["t7.ts"] == "text 7" and len(got) == 40
    assert [c[3] for c in calls] == ["rev-parse", "cat-file"]
    calls.clear()
    assert canon_assert.files_at(repo, "main", names) == got
    assert [c[3] for c in calls] == ["rev-parse"], "the same commit is not read again; the branch is looked up each time"


def test_ro3_a_branch_that_moved_gives_the_new_text(repo):
    assert canon_assert.files_at(repo, "main", ["a.ts", "empty.ts"])["a.ts"] == "const a = 1;"
    (repo / "a.ts").write_text("const a = 2;\n")
    _git(repo, "rm", "-q", "empty.ts")
    _git(repo, "commit", "-q", "-a", "-m", "moved")
    assert canon_assert.files_at(repo, "main", ["a.ts", "empty.ts"]) == {"a.ts": "const a = 2;", "empty.ts": None}
    assert canon_assert.files_at(repo, "main~1", ["a.ts", "empty.ts"]) == {"a.ts": "const a = 1;", "empty.ts": ""}
    assert len(canon_assert._files_at) == 1, "one commit per repo is kept"


def test_ro4_the_three_readers_ask_once(repo):
    src = (ROOT / "prefire.py").read_text()
    for name in ("_pin_judge", "guard_test_judge", "call_count_judge"):
        body = src.split("\ndef %s(" % name)[1].split("\ndef ")[0]
        assert body.count("canon_assert.files_at(") == 1, name
        loops = re.findall(r"\n( +)for .*\n(?:\1 +.*\n)*", body)
        assert loops and "canon_assert.git(" not in body, "%s reads a file with a call of its own" % name


def test_ro4_the_pin_judge_reads_main_once_and_main_as_it_is_now(pin, calls):  # noqa: F811
    brief, repo, *_ = pin
    b, late = brief(PATCH_SYMBOL), "src/lib/clinical/__tests__/late.test.ts"
    calls.clear()
    before, _ = prefire._pin_judge(b)
    kinds = [c[3] for c in calls if c[:1] == ["git"]]
    assert kinds.count("cat-file") == 1 and "show" not in kinds, kinds
    assert any("due-symbol.test.ts" in p for p in before) and not any("late.test.ts" in p for p in before)
    (repo / late).write_text("import { computeDueLabel } from '../due';\n")
    _git(repo, "add", "-A")
    _git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "main moved during the run")
    assert any(late in p for p in prefire._pin_judge(b)[0])


# ── RETIRE-OWN-COMMIT-1 ─────────────────────────────────────────────────────────────────────────────────────────────
@pytest.fixture
def queue(tmp_path):
    q = tmp_path / "queue"
    for sub in ("", "done", "failed", "held"):
        (q / sub).mkdir(parents=True, exist_ok=True)
    return q


@pytest.fixture
def route(tmp_path):
    return QueueRepo(name="testrepo", path=_init_repo(tmp_path / "live"), merge_target="main", branch_prefix="orch-t")


@pytest.mark.parametrize("then", ["nothing", "main moves on", "set anew", "caught up with main"])
def test_oc1_a_branch_without_a_commit_of_its_own_is_not_merged(queue, route, then):
    _queued(queue, "rn1-dies-early")
    _git(route.path, "branch", "orch-t-rn1-dies-early", "main")
    if then != "nothing":
        _commit(route.path, "other.py", "another route")
    if then == "set anew":
        _git(route.path, "branch", "-f", "orch-t-rn1-dies-early", "main")
    if then == "caught up with main":
        _git(route.path, "checkout", "-q", "orch-t-rn1-dies-early")
        _git(route.path, "merge", "-q", "--ff-only", "main")
        _git(route.path, "checkout", "-q", "main")
    assert check_queue_trunk_invariants(queue, route) == []


@pytest.mark.parametrize("expired", [False, True])
def test_oc2_a_merged_branch_is_still_merged(queue, route, expired):
    _queued(queue, "sf9-done")
    tip = _run_route(route.path, "orch-t-sf9-done", expire_reflog=expired)
    _git(route.path, "reflog", "expire", "--expire=all", "refs/heads/main")       # only the branch itself can answer
    (v,) = check_queue_trunk_invariants(queue, route)
    assert v.commit == tip and v.evidence == "branch ref merged into main"
