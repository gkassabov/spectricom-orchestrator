"""QUEUE-OVERLAP-1 + QUEUE-STACK-APPLY-1 + QUEUE-OVERLAP-REPORT-1 (S7-CORE-83 Lane B; RA-3 — an orchestrator change that
only adds a check; George 2026-11-28 10:13 ET "yes on ra 1-8").

00phcc1 and 00ss1 sat in queue/ both changing src/lib/clinical/labs/synth-result-generator.ts; ss1's patch no longer
applied once phcc1 lands and neither brief named the other — found by hand, not by a check.
  QO-1  a queued brief of the same repo changing a path this patch changes ⇒ one QOVL ❌ naming it, before / after
  QO-2  its stem on a '## Queue overlap' line with >= 3 words ⇒ no problem; the ✅ line names it
  QO-3  fewer than 3 words beside the stem ⇒ still refused
  QO-4  another repo, a held/ brief, a disjoint patch ⇒ no overlap
  QO-5  no readable patch ⇒ not judged, said; PREFIRE_QUEUE_OVERLAP=off ⇒ nothing judged
  QO-6  the stem on '## Depends-on:' names it
  QO-7  check() carries the QOVL line at enqueue only
  SA-1  stack: applies / does NOT apply on main + the queued patches before it, in filename order
  SA-2  a queued patch that does not apply on its own stack ⇒ "stack not judged", never a refusal by itself
  QR-1  queue_overlap_report: one line per queued brief, fire order; clean False when a stack does not apply
  QR-2  `prefire.py --queue-overlap <empty dir>` exits 0, writes nothing
A temp git repo stands in for the brief's repo (its `main`); config/repos.yaml, HOME and queue/ are tmp_path.
"""
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import prefire  # noqa: E402

BASE = "".join("line %d\n" % i for i in range(1, 11))


def edit(path: str, line: int, new: str) -> str:
    """A git patch (3 lines of context, as `git diff` writes) changing line `line` of BASE in `path` to `new`."""
    lo, hi = max(1, line - 3), min(10, line + 3)
    body = []
    for i in range(lo, hi + 1):
        body += ["-line %d" % i, "+" + new] if i == line else [" line %d" % i]
    n = hi - lo + 1
    return ("diff --git a/{p} b/{p}\n--- a/{p}\n+++ b/{p}\n@@ -{lo},{n} +{lo},{n} @@\n".format(p=path, lo=lo, n=n)
            + "\n".join(body) + "\n")


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


@pytest.fixture
def q(tmp_path, monkeypatch):
    repo = tmp_path / "cmp"
    for p in ("src/a.ts", "src/b.ts"):
        (repo / p).parent.mkdir(parents=True, exist_ok=True)
        (repo / p).write_text(BASE)
    git(repo, "init", "-q", "-b", "main")
    git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "add", "-A")
    git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "base")
    cfg = tmp_path / "repos.yaml"
    cfg.write_text(yaml.safe_dump({"repos": {
        "clinical-mp": {"project_dir": str(repo), "merge_target": "main"},
        "orchestrator": {"project_dir": str(repo), "merge_target": "main"}}}))
    monkeypatch.setattr(prefire, "REPOS_CONFIG", cfg)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("PREFIRE_QUEUE_OVERLAP", raising=False)
    qd = tmp_path / "queue"
    (qd / "held" / "parked").mkdir(parents=True)
    monkeypatch.setattr(prefire, "QUEUE_DIR", qd)
    (tmp_path / "_eos").mkdir()
    n = [0]

    def brief(name: str, patch, extra: str = "", where: Path = None, repo_name: str = "clinical-mp") -> Path:
        n[0] += 1
        ref = ""
        if patch is not None:
            pp = tmp_path / "_eos" / f"p{n[0]}.patch"
            pp.write_text(patch)
            ref = f"- apply `~/_eos/p{n[0]}.patch`\n"
        b = (where or tmp_path) / name
        b.write_text(f"#!queue model=m effort=high repo={repo_name}\n\n# T\n{extra}\n## G-LINES\n{ref}\n## STOP\n(a) x\n")
        return b
    brief.qd = qd
    return brief


def test_qo1_overlap_refused_naming_queued_brief_and_order(q):
    q("00aa-first.md", edit("src/a.ts", 2, "two"), where=q.qd)
    q("00zz-last.md", edit("src/a.ts", 9, "nine"), where=q.qd)
    mine = q("00mm-mine.md", edit("src/a.ts", 5, "five"))
    problems, said = prefire.queue_overlap_judge(mine)
    assert said is None and len(problems) == 2
    first = next(p for p in problems if "00aa-first.md" in p)
    assert first.startswith("QOVL ❌ QUEUE-OVERLAP — src/a.ts also changed by queued 00aa-first.md, which fires before")
    assert "Name 00aa-first on a line under '## Queue overlap'" in first
    assert any("00zz-last.md, which fires after" in p for p in problems)


def test_qo2_named_with_reason_clears_and_is_said(q):
    q("00aa-first.md", edit("src/a.ts", 2, "two"), where=q.qd)
    mine = q("00mm-mine.md", edit("src/a.ts", 9, "nine"),
             extra="\n## Queue overlap\n- 00aa-first — read its hunk, line 2 only; ours is line 9\n")
    problems, said = prefire.queue_overlap_judge(mine)
    assert problems == []
    assert said.startswith("✅ QUEUE-OVERLAP — 1 overlap(s) named: 00aa-first (src/a.ts)")
    assert "stack: applies on main + 1 queued before it" in said


def test_qo3_too_few_words_still_refused(q):
    q("00aa-first.md", edit("src/a.ts", 2, "two"), where=q.qd)
    mine = q("00mm-mine.md", edit("src/a.ts", 5, "five"), extra="\n## Queue overlap\n- 00aa-first.md — fine\n")
    problems, _ = prefire.queue_overlap_judge(mine)
    assert len(problems) == 1 and "00aa-first.md" in problems[0]


def test_qo4_other_repo_held_and_disjoint_are_not_overlaps(q):
    q("00aa-orch.md", edit("src/a.ts", 2, "two"), where=q.qd, repo_name="orchestrator")
    q("00bb-held.md", edit("src/a.ts", 3, "three"), where=q.qd / "held" / "parked")
    q("00cc-other-file.md", edit("src/b.ts", 3, "three"), where=q.qd)
    mine = q("00mm-mine.md", edit("src/a.ts", 5, "five"))
    problems, said = prefire.queue_overlap_judge(mine)
    assert problems == []
    assert said == "✅ QUEUE-OVERLAP — no queued brief of this repo changes a path this patch changes"


def test_qo5_no_patch_not_judged_and_off(q, monkeypatch):
    q("00aa-first.md", edit("src/a.ts", 2, "two"), where=q.qd)
    bare = q("00mm-bare.md", None)
    problems, said = prefire.queue_overlap_judge(bare)
    assert problems == [] and said.startswith("— not judged: the brief names no readable patch")
    mine = q("00mm-mine.md", edit("src/a.ts", 5, "five"))
    monkeypatch.setenv("PREFIRE_QUEUE_OVERLAP", "off")
    assert prefire.queue_overlap_judge(mine) == ([], None)


def test_qo6_depends_on_names_it(q):
    q("00aa-first.md", edit("src/a.ts", 2, "two"), where=q.qd)
    mine = q("00mm-mine.md", edit("src/a.ts", 5, "five"), extra="\n## Depends-on: 00aa-first\n")
    problems, said = prefire.queue_overlap_judge(mine)
    assert problems == [] and "00aa-first (src/a.ts; Depends-on)" in said


def test_qo7_check_carries_qovl_at_enqueue_only(q):
    q("00aa-first.md", edit("src/a.ts", 2, "two"), where=q.qd)
    mine = q("00mm-mine.md", edit("src/a.ts", 5, "five"))
    assert any(f.startswith("QOVL ❌") for f in prefire.check(mine, enqueue=True))
    assert not any(f.startswith("QOVL ❌") for f in prefire.check(mine, enqueue=False))


def test_sa1_stack_applies_or_not_in_filename_order(q):
    q("00aa-first.md", edit("src/a.ts", 2, "two"), where=q.qd)
    q("00ab-second.md", edit("src/b.ts", 2, "two"), where=q.qd)
    clash = q("00mm-clash.md", edit("src/a.ts", 2, "TWO"))
    assert prefire.queue_stack_apply(clash).startswith("does NOT apply on main + 2 queued before it (")
    ok = q("00mm-ok.md", edit("src/a.ts", 9, "nine"))
    assert prefire.queue_stack_apply(ok) == "applies on main + 2 queued before it"
    early = q("00a0-early.md", edit("src/a.ts", 2, "TWO"))           # sorts before both: nothing ahead of it
    assert prefire.queue_stack_apply(early) == "applies on main + 0 queued before it"


def test_sa2_broken_queued_patch_is_said_not_refused(q):
    q("00aa-first.md", edit("src/a.ts", 2, "two"), where=q.qd)
    q("00ab-second.md", edit("src/a.ts", 2, "again"), where=q.qd)    # made on main, not on 00aa: breaks the stack
    mine = q("00mm-mine.md", edit("src/a.ts", 9, "nine"))
    assert prefire.queue_stack_apply(mine) == "stack not judged: queued 00ab-second.md does not apply on main + the 1 queued before it"
    problems, _ = prefire.queue_overlap_judge(mine)
    assert len(problems) == 2 and all("stack: stack not judged" in p for p in problems)


def test_qr1_report_fire_order_and_clean(q):
    q("00aa-first.md", edit("src/a.ts", 2, "two"), where=q.qd)
    q("00mm-second.md", edit("src/a.ts", 2, "TWO"), where=q.qd)
    lines, clean = prefire.queue_overlap_report()
    assert [ln.split(" ")[0] for ln in lines] == ["00aa-first.md", "00mm-second.md"]
    assert lines[0] == "00aa-first.md [clinical-mp] — 00mm-second.md fires after it (src/a.ts; not named); stack: applies on main + 0 queued before it"
    assert "00aa-first.md fires before it (src/a.ts; not named); stack: does NOT apply on main + 1 queued before it" in lines[1]
    assert clean is False


def test_qr2_cli_empty_queue_exits_zero(tmp_path):
    empty = tmp_path / "emptyq"
    empty.mkdir()
    r = subprocess.run([sys.executable, str(ROOT / "prefire.py"), "--queue-overlap", str(empty)],
                       capture_output=True, text=True, cwd=str(ROOT))
    assert r.returncode == 0 and "=== queue overlap: 0 queued brief(s)" in r.stdout
    assert list(empty.iterdir()) == []
