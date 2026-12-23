# filename: tests/test_sit_red_at_base_1.py
"""[SIT-RED-AT-BASE-1 / SIT-FILE-ALONE-ONE-OWNER-1 / SAFETY-SIT-RED-PARK-1] S7-CORE-94 Lane ORC: was a red live test red
before this route? Occasion: 2026-12-23 05:05 ET, LH1, two live files confirmed failing alone, the queue stopped
"route-caused not shown". A real git repo under tmp_path and a stand-in runner; no live store, no real gate.
  SB-1  a confirmed file runs alone in a detached worktree at the merge base: green there, red there, new on the route
  SB-2  what cannot be read there is said as not measured; the switch and an error change nothing else; no worktree is left
  SB-3  the verdict stays FAIL(product) either way and carries the words; without them it reads as before
  SB-4  the related gate asks for confirmed files only, with the route's merge base; a gate with no diff does not ask
  SP-1  the daemon: every confirmed file green at the base is route-caused; red there, not every file, not measured, a
        jumped clock, a safety scan: the queue stops as before
  SP-2  the words the orchestrator writes are the words the daemon reads (one round trip)
"""
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import orchestrator as o  # noqa: E402
import queue_daemon as qd  # noqa: E402
from test_safety_red_park_1 import judge  # noqa: E402

A, B, N = ("sit/integration/%s.integration.test.ts" % x for x in ("a", "b", "new"))
RUNNER = """f="$2"; w=$(cat "$f")
case "$w" in
  ok)    printf ' Test Files  1 passed (1)\\n      Tests  3 passed (3)\\n'; exit 0;;
  red)   printf ' Test Files  1 failed (1)\\n      Tests  1 failed | 2 passed (3)\\n'; exit 1;;
  *)     echo nothing; exit 1;;
esac
"""


def git(d, *a):
    return subprocess.run(["git", "-C", str(d), "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True,
                          capture_output=True, text=True).stdout.strip()


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.setattr(o, "ACTIVE_REPO_CONFIG", {})
    monkeypatch.setattr(o, "ACTIVE_REPO_NAME", "demo")
    monkeypatch.setattr(o, "ISOLATED_DEPS", False)
    monkeypatch.delenv(o.SIT_BASE_CHECK_VAR, raising=False)
    r = tmp_path / "repo"
    (r / "sit/integration").mkdir(parents=True)
    (r / "run.sh").write_text(RUNNER)
    (r / A).write_text("ok")
    (r / B).write_text("red")
    git(r, "init", "-q", "-b", "main")
    git(r, "add", "-A")
    git(r, "commit", "-q", "-m", "base")
    base = git(r, "rev-parse", "HEAD")
    (r / A).write_text("red")
    (r / N).write_text("red")
    git(r, "add", "-A")
    git(r, "commit", "-q", "-m", "route")
    return r, base


def ask(repo, *files):
    return o._sit_red_at_base(repo[0], repo[1], "sh run.sh", files)


def test_sb1_green_red_and_new(repo):
    sha = repo[1][:7]
    said = ask(repo, A)
    assert said.startswith("live-test merge-base check: merge-base %s run of 1 file(s), each alone, in " % sha)
    assert said.endswith("s — red there too: none; green there: " + A)
    assert ask(repo, A, B).endswith("— red there too: %s; green there: %s" % (B, A))
    assert ask(repo, A, N).endswith("green there: %s; not there, new on this route: %s" % (A, N))
    assert (repo[0] / A).read_text() == "red", "the route's own tree is not touched"


def test_sb2_not_measured_is_said(repo, monkeypatch):
    assert "not measured at merge-base" in ask(repo, N) and "new on this route" in ask(repo, N)
    git(repo[0], "checkout", "-q", "-b", "odd", repo[1])
    (repo[0] / A).write_text("odd")
    git(repo[0], "commit", "-aqm", "odd")
    odd = git(repo[0], "rev-parse", "HEAD")
    said = o._sit_red_at_base(repo[0], odd, "sh run.sh", (A,))
    assert "not measured at merge-base %s (%s: collected ? files, not 1)" % (odd[:7], A) in said
    assert git(repo[0], "worktree", "list").count("\n") == 0
    monkeypatch.setattr(o, "_link_unit_deps", lambda *a, **k: 1 / 0)
    assert "(ZeroDivisionError)" in ask(repo, A)
    assert git(repo[0], "worktree", "list").count("\n") == 0
    monkeypatch.setenv(o.SIT_BASE_CHECK_VAR, "off")
    assert ask(repo, A) == ""


def verdict(at_base):
    iso = o.SitIsolation(confirmed=(A,), at_base=at_base)
    return o._classify_gate_failure("sit", "Tests 1 failed | 2 passed (3)", Path("/nowhere"), 1, tests_failed=1, isolation=iso)


def test_sb3_the_verdict_does_not_change(repo):
    plain = verdict("")
    assert plain.outcome is o.GateOutcome.FAIL_PRODUCT and plain.detail.endswith("confirmed failing alone: %s — product verdict stands" % A)
    for files in ((A,), (B,)):
        said = ask(repo, *files)
        v = verdict(said)
        assert v.outcome is plain.outcome and v.signal == plain.signal
        assert v.detail == plain.detail.replace(" — product verdict", "; %s — product verdict" % said)


def test_sb4_who_asks():
    src = Path(o.__file__).read_text(encoding="utf-8")
    assert src.count("_sit_red_at_base(") == 2, "its def and one call"
    call = src[src.index("if isolation.confirmed and not isolation.error and diff is not None"):][:260]
    assert "_sit_red_at_base(repo_path, diff.base, sit_cmd, isolation.confirmed)" in call


SAID = ("live-test merge-base check: merge-base 79b0313 run of 2 file(s), each alone, in 97.4s — red there too: none; "
        "green there: %s, %s" % (A, B))


def red(said=SAID, alone="%s, %s" % (A, B), more=""):
    return ("FAIL(product) — sit: exit 1 (no F-20 environment signal in gate output (2 failed assertions); confirmed failing "
            "alone: %s%s%s — product verdict stands)" % (alone, more, "; " + said if said else ""))


def test_sp1_every_file_green_at_the_base_is_the_routes():
    ok, why = judge(red())
    assert ok and why == "route-caused: %s, %s failing alone on the branch and green alone at merge-base 79b0313; no safety scan among them" % (A, B)
    assert judge(red(more="; contaminated (passed alone, not counted): sit/integration/c.integration.test.ts"))[0]


@pytest.mark.parametrize("error, says", [
    (red(said=""), "the sit gate's FAIL(product) is not a unit regression"),
    (red(said="live-test merge-base check: not measured at merge-base 79b0313 (x)"), "not measured against the merge base"),
    (red(said=SAID.replace("too: none", "too: " + B).replace(", " + B, "")), "red at merge-base 79b0313 too"),
    (red(said=SAID.replace(", " + B, "")), "not every failing live test ran at merge-base 79b0313"),
    (red(said=SAID.replace(", " + B, "") + "; not there, new on this route: " + B), "not every failing live test ran"),
    (red(more=" (measured on an implausible clock — re-run before believing: x)"), "clock"),
])
def test_sp1_else_the_queue_stops_as_before(error, says):
    ok, why = judge(error)
    assert not ok and says in why, why


def test_sp1_a_safety_scan_stops(monkeypatch):
    monkeypatch.setattr(qd, "safety_scan_globs", lambda repo=None: (B,))
    ok, why = judge(red())
    assert not ok and why == "a safety scan failed: " + B


def test_sp2_one_round_trip(repo):
    v = verdict(ask(repo, A))
    ok, why = judge("FAIL(product) — sit: %s (%s)" % (v.signal, v.detail))
    assert ok and A in why
    v = o._classify_gate_failure("sit", "", Path("/nowhere"), 1, tests_failed=1, isolation=o.SitIsolation(confirmed=(A, B), at_base=ask(repo, A, B)))
    assert "red at merge-base" in judge("FAIL(product) — sit: %s (%s)" % (v.signal, v.detail))[1]
