# filename: tests/test_overlap_first_1.py
"""[ORCH-OVERLAP-CHECK-1 / FINISH-OVERLAP-FIRST-1 / FINISH-WAIT-NOT-ATTEMPT-1] S7-CORE-94 Lane ORC (L-926): two routes that change one
file go to the queue in the order of the tests behind them. The fake world of test_finish_route_early_checks_1; no real leg,
prefire or mint.
  OL-1  the check: more minutes elsewhere waits; fewer goes first, said; no shared file, another repo, a lane at rest or a brief
        already queued or done says nothing
  OL-2  a full-set route (safety or privacy) does not wait for a normal one; two of a kind go by minutes
  OL-3  `overlap_ok`, the switch, and what cannot be read: nothing held, each said
  OL-4  the finisher: a full run stops with exit 3 and nothing minted; a dry run says it and passes
  OL-5  the lane's finish.sh: a wait is no attempt, twice over; any other exit 3 and a red still are
"""
import json
import subprocess
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_finish_route_early_checks_1 import fr, go, w  # noqa: E402,F401
from test_lane_bootstrap_1 import lane as boot_lane, world  # noqa: E402,F401
import lane_bootstrap  # noqa: E402
import patch_overlap  # noqa: E402

NORMAL, SAFE = "src/components/layout/Box.tsx", "src/lib/clinical/refill.ts"


def stamp(minutes_ago):
    return time.strftime("%Y-%m-%d %H:%M:%S EST", time.localtime(time.time() - 60 * minutes_ago))


def lane(root, name, files, legs=(), repo="clinical-mp", session="s1", **over):
    """legs: (started, finished or None) in minutes ago."""
    d = root / session / ("lane-" + name)
    (d / "legs").mkdir(parents=True)
    (d / "draft.md").write_text("#!queue model=x repo=%s\n# T\n" % repo)
    (d / "own.patch").write_text("".join("diff --git a/%s b/%s\n--- a/%s\n+++ b/%s\n@@ -1 +1 @@\n-old\n+const width = 12;\n" % (f, f, f, f) for f in files))
    for i, (a, b) in enumerate(legs):
        (d / "legs" / ("l%d.state" % i)).write_text(json.dumps({"started": stamp(a), **({} if b is None else {"finished": stamp(b)})}))
    spec = {"brief": "00%s.md" % name, "draft": str(d / "draft.md"), "patch": str(d / "own.patch"), "orch_dir": str(root / "orch"), **over}
    (d / "route.json").write_text(json.dumps(spec))
    return d / "route.json"


@pytest.fixture(autouse=True)
def _on(monkeypatch):
    monkeypatch.delenv(patch_overlap.VAR, raising=False)


def test_ol1_more_minutes_goes_first(tmp_path):
    own = lane(tmp_path, "ui1", [NORMAL], [(12, 10)])
    lane(tmp_path, "am1", [NORMAL, "src/b.ts"], [(140, 60), (50, 10)], session="s0")
    say, wait = patch_overlap.verdict(own)
    assert say == [] and "00am1.md (120 min of tests) changes %s too; this route has 2 min" % NORMAL in wait
    say, wait = patch_overlap.verdict(tmp_path / "s0" / "lane-am1" / "route.json")
    assert wait == "" and len(say) == 1 and "goes first, that lane tests again" in say[0]


@pytest.mark.parametrize("over", [
    {"files": ["src/b.ts"]}, {"repo": "orchestrator"}, {"legs": [(400, 200)]}, {"legs": []}, {"done": "queue"}, {"done": "queue/done"}, {"done": "queue/held/parked"},
])
def test_ol1_says_nothing(tmp_path, over):
    own = lane(tmp_path, "ui1", [NORMAL], [(12, 10)])
    lane(tmp_path, "am1", over.get("files", [NORMAL]), over.get("legs", [(140, None)]), repo=over.get("repo", "clinical-mp"))
    if "done" in over:
        (tmp_path / "orch" / over["done"]).mkdir(parents=True)
        (tmp_path / "orch" / over["done"] / "00am1.md").write_text("x")
    assert patch_overlap.verdict(own) == ([], "")


def test_ol2_safety_does_not_wait_for_a_normal_route(tmp_path):
    own = lane(tmp_path, "sf1", [NORMAL, SAFE], [(12, 10)])
    lane(tmp_path, "ui1", [NORMAL], [(140, None)])
    say, wait = patch_overlap.verdict(own)
    assert wait == "" and "it goes first" in say[0]
    lane(tmp_path, "sf2", [NORMAL, SAFE], [(140, None)])
    assert "00sf2.md" in patch_overlap.verdict(own)[1]


def test_ol3_nothing_held_and_said(tmp_path, monkeypatch):
    own = lane(tmp_path, "ui1", [NORMAL], [(12, 10)], overlap_ok="its owner re-cuts anyway")
    other = lane(tmp_path, "am1", [NORMAL], [(140, None)])
    say, wait = patch_overlap.verdict(own)
    assert wait == "" and say[0].endswith("goes on: its owner re-cuts anyway")
    (other.parent / "own.patch").unlink()
    say, wait = patch_overlap.verdict(own)
    assert wait == "" and "lane lane-am1 not read (FileNotFoundError" in say[0]
    (own.parent / "own.patch").unlink()
    say, wait = patch_overlap.verdict(own)
    assert wait == "" and "not read (FileNotFoundError" in say[0]
    monkeypatch.setenv(patch_overlap.VAR, "off")
    assert patch_overlap.verdict(own) == (["OVERLAP_FIRST=off: the lanes' shared files not looked at"], "")


def test_ol3_the_command(tmp_path, capsys):
    own = lane(tmp_path, "ui1", [NORMAL], [(12, 10)])
    assert patch_overlap.main([str(own)]) == 0 and "no other lane" in capsys.readouterr().out
    lane(tmp_path, "am1", [NORMAL], [(140, None)])
    assert patch_overlap.main([str(own)]) == 3 and "⊘ waits: 00am1.md" in capsys.readouterr().out


def test_ol4_the_finisher(w, monkeypatch):  # noqa: F811
    tmp, env = w
    monkeypatch.setattr(patch_overlap, "verdict", lambda *a, **k: (["one"], "00am1.md (120 min of tests) changes a.ts too"))
    rc, out = go(tmp, env, "--dry")
    assert rc == 0 and "a full run would wait — 00am1.md" in out and "· shared files: one" in out
    rc, out = go(tmp, env, "--no-legs")
    assert rc == 3 and "⊘ step 5 mint: BLOCKED(environment) — another lane goes first, nothing minted: 00am1.md" in out
    assert not [a for k, a, _ in env.calls if k == "mint"] and not (tmp / "briefs" / "00000t3-x.md").exists()


def test_ol4_an_error_holds_nothing(w, monkeypatch):  # noqa: F811
    tmp, env = w

    def boom(*a, **k):
        raise RuntimeError("x")
    monkeypatch.setattr(patch_overlap, "verdict", boom)
    rc, out = go(tmp, env, "--dry")
    assert rc == 0 and "not looked at (RuntimeError: x)" in out


def test_ol5_a_wait_is_no_attempt(world):  # noqa: F811
    assert lane_bootstrap.bootstrap("s7core91", "QX", "demo", copies=False, **world["kw"]) == 0
    d, orch = boot_lane(world), world["kw"]["orch_dir"]
    (orch / "scripts").mkdir(parents=True)
    (orch / "scripts" / "heavy_leg.py").write_text("")            # `nightly-done` answers 0: the hour does not matter here

    def full(words, rc):
        (orch / "scripts" / "finish_route.py").write_text("import sys\nprint(%r)\nsys.exit(%d)\n" % (words, rc))
        return subprocess.run(["bash", str(d / "finish.sh"), "full"], capture_output=True, text=True).returncode

    wait = "⊘ step 5 mint: BLOCKED(environment) — another lane goes first, nothing minted: 00am1.md"
    assert [full(wait, 3) for _ in range(3)] == [3, 3, 3]
    assert (d / "finish.attempts").read_text().count(" waited for another lane") == 3
    # [NO-VERDICT-NO-ATTEMPT-1] George 2026-12-25 20:31 ET Q98-45: a stale tree is no attempt either; two judged reds are two
    assert [full("⊘ step 3 pin: BLOCKED(environment) — stale tree", 3), full("✗ step 1 legs", 1), full("✗ step 1 legs", 1),
            full(wait, 3)] == [3, 1, 1, 23]
