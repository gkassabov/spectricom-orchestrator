# filename: tests/test_red_main_lane_1.py
"""RED-MAIN-LANE-1 — a tests-only P0 route whose brief names the red file passes the red-on-main pause; nothing else does.

LESSONS L-752 (George 2026-12-09 19:18 ET "Yes to P1–P5"): 1287's FAIL 17:57 named SF23 red at the merge base; the
tests-only P0 1310 was enqueued 19:46 and waited behind the red-on-main pause until 21:58. While the daemon is paused
`red-on-main:<brief>`, a queued brief with a `## Red-on-main fix: <file>` line naming a file of the red verdict, only
test files in ALLOWED FILES (its handback aside), a P0/P1 `## Micro-fire trigger:` and the red's repo fires alone; the
queue is then paused again with the same reason. The daemon runs its real run_loop over the scratch queue of
tests/test_queue_park_red.py (routes stubbed; every record written as orchestrator.py writes it).

  RL-1  the fix fires through the pause; the other brief does not; paused again, same reason, after it
  RL-2  a fix whose named file the verdict does not name, a non-test ALLOWED path, no micro-fire trigger, another
        repo → does not pass; each said once with why
  RL-3  a red lane route that is itself red → paused (its own reason, or the red-on-main one) — never running
  RL-4  ORCH_RED_LANE=off → nothing passes the pause
  RL-5  the verdict is persisted and read back; red_lane_problems is the one judge
"""
from tests.test_queue_park_red import ON_MAIN, PRODUCT, Q, q, queue_daemon  # noqa: F401  (q is a fixture)

RED_FILE = "src/x.test.ts"
FIX = (f"## Red-on-main fix: `{RED_FILE}`\n## Micro-fire trigger: P0-infra red main — {RED_FILE} red at the merge "
       f"base\n")


def red_then(q, fix_stem="703-fix", allowed=(RED_FILE, "briefs/703-fix.handback.md"), extra=FIX, repo="cmp"):
    q.branch("701-a")
    q.brief("701-a", ["src/a.ts"])
    q.brief("702-b", ["src/b.ts"])
    q.brief(fix_stem, list(allowed), repo=repo, extra=extra)
    q.script["701-a.md"] = ON_MAIN


def test_rl1_the_fix_passes_the_pause_alone(q, capsys):
    red_then(q)
    d = q.run()
    out = capsys.readouterr().out
    assert q.fired == ["701-a.md", "703-fix.md"], q.fired
    assert d.paused_reason == "red-on-main:701-a.md" and d.red_lane is None
    assert q.at("702-b.md"), "the other brief waits in queue/"
    assert "🚑 RED-MAIN LANE: 703-fix.md — a tests-only P0 fix naming src/x.test.ts fires alone" in out, out
    assert "703-fix.md PASSED — the queue is paused (red-on-main:701-a.md)" in out
    assert d.red_on_main["brief"] == "701-a.md" and RED_FILE in d.red_on_main["error"]


def test_rl1_the_state_says_paused_after_the_lane(q):
    red_then(q)
    q.run()
    st = queue_daemon.read_persisted_state()
    assert st["paused_reason"] == "red-on-main:701-a.md" and st["red_lane"] is None
    assert st["red_on_main"]["brief"] == "701-a.md"


def _no_pass(q, capsys, why, **kw):
    red_then(q, **kw)
    d = q.run()
    out = capsys.readouterr().out
    assert q.fired == ["701-a.md"] and d.paused_reason == "red-on-main:701-a.md", q.fired
    assert "does not pass the red-on-main pause" in out and why in out, out
    assert out.count("703-fix.md does not pass") == 1


def test_rl2_a_file_the_verdict_does_not_name(q, capsys):
    _no_pass(q, capsys, "the red verdict names none of them",
             extra=FIX.replace(f"`{RED_FILE}`", "`src/other.test.ts`"), allowed=("src/other.test.ts",))


def test_rl2_a_non_test_allowed_path(q, capsys):
    _no_pass(q, capsys, "a red-main lane route is tests only", allowed=(RED_FILE, "src/a.ts"))


def test_rl2_no_micro_fire_trigger(q, capsys):
    _no_pass(q, capsys, "no `## Micro-fire trigger:`", extra=f"## Red-on-main fix: `{RED_FILE}`\n")


def test_rl2_another_repo(q, capsys):
    _no_pass(q, capsys, "the red is on cmp", repo="other")


def test_rl3_a_red_lane_route_leaves_the_queue_paused(q):
    red_then(q)
    q.script["703-fix.md"] = PRODUCT                 # parked, which alone would keep the queue running
    d = q.run()
    assert q.fired == ["701-a.md", "703-fix.md"] and d.status != "running"
    assert d.paused_reason == "red-on-main:701-a.md" and q.at("702-b.md") and d.red_lane is None


def test_rl4_the_switch_off(q, monkeypatch):
    monkeypatch.setenv(queue_daemon.RED_LANE_ENV, "off")
    red_then(q)
    d = q.run()
    assert q.fired == ["701-a.md"] and d.paused_reason == "red-on-main:701-a.md"


def test_rl5_persisted_and_judged_by_one_function(q):
    red_then(q)
    q.run()
    d2 = queue_daemon.QueueDaemon()
    assert d2.red_on_main["brief"] == "701-a.md"
    assert queue_daemon.red_lane_problems(q.queue / "702-b.md", d2.red_on_main) == [
        "no `## Red-on-main fix: <red test file>` line"]
    assert queue_daemon.red_lane_problems(q.queue / "702-b.md", None) == ["no red-on-main verdict is recorded"]
    assert queue_daemon.red_fix_paths(q.tmp / "nope.md") == []
