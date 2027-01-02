# filename: tests/test_red_on_main_lifts_1.py
"""RED-ON-MAIN-LIFTS-1 (PL-1; George 2027-01-01 10:24 ET "Tf5 pl1 : yes") — a red-on-main pause lifts itself when the test it
names is green on a new main; the nightly full test runs through that pause. Every other pause is as it was.

The daemon's real run_loop over the scratch queue of tests/test_queue_park_red.py; `named-tests` is answered by a stand-in
(its own half is LM-8, on orchestrator.named_tests).

  LM-1  a merge turns the named test green → the pause lifts, one line, one push, the waiting brief fires
  LM-2  main has not moved → nothing is asked, the pause stays
  LM-3  the named test is still red, or was not run there → the pause stays, said once, asked once for that main
  LM-4  another new red of the last full test: a unit one is asked too; a live one keeps the pause unless a build merged since
        ran that very file green in its own gate, on record by name and commit; no full test on record keeps it
  LM-5  a full test finished since asks again; a main that lacks the red commit, or a verdict that names no test, keeps it
  LM-6  two-product-reds, safety-red, stop-on-failure, executor-auth, operator, the cap: never asked, never lifted
  LM-7  the nightly runs through red-on-main, through no other new one; the switch turns both halves off
  LM-8  named-tests: green, red, and everything that is not a measurement; its own wall ends before the daemon's
  LM-9  the gate writes that record: only for a whole, committed, unskipped green run of the files it names
"""
import json
import subprocess
import types

import pytest

from tests.test_executor_auth_watch_1 import Night
from tests.test_queue_park_red import Q, git, orchestrator, queue_daemon

RED = "src/lib/x.test.ts"
OTHER = "src/lib/other.test.ts"
LIVE = "sit/integration/y.integration.test.ts"


def verdict(sha, files=RED):
    return ("blocked", "BLOCKED(environment)", f"BLOCKED(environment) — unit: already-red-on-main ({files} fail(s) at merge-base "
            f"{sha[:7]} too — already red on main, not this route's change (merge-base {sha[:7]} run of 1 file(s) in 3.0s))")


class L(Q):
    def __init__(self, tmp_path, monkeypatch):
        super().__init__(tmp_path, monkeypatch)
        self.asked, self.pushed, self.answer = [], [], (0, "named-tests cmp: green — 1 passed")
        self.full(outcome="PASS")
        self.d._run_named_tests = lambda repo, sha, files: (self.asked.append((repo, sha, list(files))), self.answer)[1]
        monkeypatch.setattr(queue_daemon, "owner_push", lambda kind, text, key=None, toast=None: self.pushed.append((kind, text)) or "pushed")
        monkeypatch.delenv(queue_daemon.RED_MAIN_LIFTS_VAR, raising=False)
        self.red = git(self.repo, "rev-parse", "main")
        self.branch("701-a")
        self.brief("701-a", ["src/a.ts"])
        self.script["701-a.md"] = verdict(self.red)
        self.naps = 0

    def full(self, at="2026-12-31T04:27:55", **kw):
        (self.orch / "state" / "full-gate-cmp.json").write_text(json.dumps({"finished_at": at, "sit": {}, "unit": {}, **kw}))

    def merge(self):
        git(self.repo, "commit", "-q", "--allow-empty", "-m", "the repair")
        return git(self.repo, "rev-parse", "main")

    def loop(self, monkeypatch, *steps):
        """run_loop; at each of its naps the next step runs, after the last one it stops."""
        steps = list(steps)

        def nap(_s):
            if steps:
                steps.pop(0)()
            else:
                self.d.status = "stopped"
            self.naps += 1
        monkeypatch.setattr(queue_daemon, "time", types.SimpleNamespace(sleep=nap))
        self.d.run_loop()
        return self.d


@pytest.fixture
def l(tmp_path, monkeypatch):
    return L(tmp_path, monkeypatch)


NOP = lambda: None                                                                      # noqa: E731
lifted = lambda l: [t for k, t in l.pushed if k == queue_daemon.RED_MAIN_LIFTED_KIND]    # noqa: E731


def test_lm1_a_merge_that_turns_it_green_lifts_the_pause(l, monkeypatch, capsys):
    l.brief("702-b", ["src/b.ts"])
    d = l.loop(monkeypatch, l.merge, NOP)
    out = capsys.readouterr().out
    tip = git(l.repo, "rev-parse", "main")
    assert l.fired == ["701-a.md", "702-b.md"], "the brief that waited has fired"
    assert l.asked == [("cmp", tip, [RED])] and d.paused_reason is None and d.red_on_main is None
    assert len(lifted(l)) == 1 and RED in lifted(l)[0] and l.red[:7] in lifted(l)[0] and tip[:7] in lifted(l)[0]
    assert out.count("▶ The pause red-on-main:701-a.md") == 1


def test_lm2_main_has_not_moved(l, monkeypatch):
    d = l.loop(monkeypatch, NOP, NOP)
    assert l.asked == [] and d.paused_reason == "red-on-main:701-a.md" and not lifted(l)


@pytest.mark.parametrize("answer", [(1, "named-tests cmp: red — 1 failed"), (2, "named-tests cmp: not measured — 0 of 1 collected")],
                         ids=["still-red", "not-run-there"])
def test_lm3_red_or_not_run_keeps_it(l, monkeypatch, capsys, answer):
    l.answer = answer
    l.brief("702-b", ["src/b.ts"])
    d = l.loop(monkeypatch, l.merge, NOP, NOP)
    assert d.paused_reason == "red-on-main:701-a.md" and l.fired == ["701-a.md"] and not lifted(l)
    assert len(l.asked) == 1 and capsys.readouterr().out.count(f"the pause stays — {answer[1]}") == 1


def test_lm4_another_live_red_keeps_it(l, monkeypatch, capsys):
    l.full(outcome="NEW FAILURES", sit={"new": [LIVE]})
    d = l.loop(monkeypatch, l.merge, NOP)
    assert d.paused_reason == "red-on-main:701-a.md" and l.asked == []
    assert f"found another new red, a live test: {LIVE}" in capsys.readouterr().out


FN1 = "sit/integration/finalize-sign-narrow-1.integration.test.ts"


class TestLM4TheNightOf1231:
    """2026-12-31 as it was: the full test of 04:27 ET on 0ea4218 named finalize-sign-narrow-1; FN1 mended it, its gate ran that
    one live file green, merged 06:05; DM2 met the red order-doors-listed-1 at 09:11; its repair was merged at 09:44."""

    def night(self, l, monkeypatch, record=True, **change):
        full, sha = git(l.repo, "rev-parse", "main"), {}
        git(l.repo, "branch", "-f", "tested", full)

        def before_the_red():
            sha["fn1"] = l.merge()
            l.full(outcome="NEW FAILURES", sha=full, sit={"new": [FN1]})
            green = {"sha": sha["fn1"], "files": [FN1], **change.get("green", {})}
            entry = {"passed": True, "scope": "related 1/295", **({"green": green} if record else {}), **change.get("entry", {})}
            (l.orch / "sit-archive").mkdir()
            (l.orch / "sit-archive" / "orchestrator-sit-log.json").write_text(json.dumps([{"passed": False}, entry, {"passed": True}]))
            l.script["701-a.md"] = verdict(sha["fn1"])
        before_the_red()
        return sha["fn1"], l.loop(monkeypatch, l.merge, NOP)

    def test_fn1_is_on_record_and_the_pause_lifts(self, l, monkeypatch):
        fn1, d = self.night(l, monkeypatch)
        assert d.paused_reason is None and len(l.asked) == 1 and l.asked[0][2] == [RED], "the live file is not asked, it is on record"
        assert f"{FN1}, red in the last full test, was green in the gate of {fn1[:7]}." in lifted(l)[0]

    def test_without_the_record_it_stays(self, l, monkeypatch, capsys):
        _, d = self.night(l, monkeypatch, record=False)
        assert d.paused_reason == "red-on-main:701-a.md" and l.asked == [] and not lifted(l)
        assert "no gate of a build merged since has it on record as green" in capsys.readouterr().out

    @pytest.mark.parametrize("change", [
        {"green": {"files": [LIVE]}}, {"green": {"files": None}}, {"green": {"sha": None}}, {"green": {"sha": "0" * 40}},
        {"green": {"sha": "tested"}}, {"entry": {"passed": False}}],
        ids=["another-file", "no-names", "no-commit", "a-commit-nobody-has", "the-commit-that-was-red", "a-red-gate"])
    def test_a_record_that_does_not_say_it_keeps_the_pause(self, l, monkeypatch, change):
        if change.get("green", {}).get("sha") == "tested":
            change = {"green": {"sha": git(l.repo, "rev-parse", "main")}}
        _, d = self.night(l, monkeypatch, **change)
        assert d.paused_reason == "red-on-main:701-a.md" and l.asked == []

    def test_a_green_gate_that_was_not_merged_keeps_it(self, l, monkeypatch):
        _, d = self.night(l, monkeypatch, green={"sha": git(l.repo, "rev-parse", "orch-mp-701-a")})
        assert d.paused_reason == "red-on-main:701-a.md" and l.asked == []


def test_lm4_another_unit_red_is_asked_with_it(l, monkeypatch):
    l.full(outcome="NEW FAILURES", unit={"new": [OTHER, RED]})
    d = l.loop(monkeypatch, l.merge, NOP)
    assert l.asked[0][2] == [RED, OTHER] and d.paused_reason is None


@pytest.mark.parametrize("state", [None, {"outcome": "BLOCKED"}, {"outcome": "PASS", "at": None}], ids=["none", "blocked", "unfinished"])
def test_lm4_no_finished_full_test_keeps_it(l, monkeypatch, state):
    l.full(**state) if state else (l.orch / "state" / "full-gate-cmp.json").unlink()
    d = l.loop(monkeypatch, l.merge, NOP)
    assert d.paused_reason == "red-on-main:701-a.md" and l.asked == []


def test_lm5_a_later_full_test_asks_again(l, monkeypatch):
    l.full(outcome="NEW FAILURES", sit={"new": [LIVE]})
    d = l.loop(monkeypatch, l.merge, NOP, lambda: l.full(at="2027-01-01T04:30:00", outcome="PASS"), NOP)
    assert len(l.asked) == 1 and d.paused_reason is None and len(lifted(l)) == 1


def test_lm5_a_main_without_the_red_commit_keeps_it(l, monkeypatch, capsys):
    def rewritten():
        git(l.repo, "checkout", "-q", "--orphan", "new")
        git(l.repo, "commit", "-q", "--allow-empty", "-m", "another history")
        git(l.repo, "branch", "-f", "main", "new")
    d = l.loop(monkeypatch, rewritten, NOP)
    assert d.paused_reason == "red-on-main:701-a.md" and l.asked == [] and "does not hold" in capsys.readouterr().out


@pytest.mark.parametrize("files", ["", "src/a.ts", "a sentence"])
def test_lm5_no_test_is_named(l, files):
    assert queue_daemon.red_main_named({"error": verdict("a" * 40, files)[2]}) == ([], "")


def test_lm5_the_gates_own_words_are_read(l):
    """The words of 2026-12-31 09:11 (0000000dm2), and two files of one verdict."""
    said = ("BLOCKED(environment) — unit: already-red-on-main (src/lib/cds/__tests__/order-doors-listed-1.test.tsx fail(s) at "
            "merge-base f01e4d1 too — already red on main, not this route's change (merge-base f01e4d1 run of 1 file(s) in 33.2s)")
    assert queue_daemon.red_main_named({"error": said}) == (["src/lib/cds/__tests__/order-doors-listed-1.test.tsx"], "f01e4d1")
    assert queue_daemon.red_main_named({"error": verdict("b" * 40, f"{RED}, {OTHER}")[2]}) == ([RED, OTHER], "b" * 7)


@pytest.mark.parametrize("reason", ["two-product-reds:701-a.md,702-b.md", "safety-red:701-a.md", "stop-on-failure:701-a.md",
                                    "executor-auth:701-a.md", "operator", "max-consecutive:8", "red-on-main:another.md"])
def test_lm6_no_other_pause_is_asked_or_lifted(l, reason):
    l.d.red_on_main = {"brief": "701-a.md", "repo": "cmp", "error": verdict(l.red)[2]}
    l.merge()
    l.d.status, l.d.paused_reason = "paused", reason
    assert l.d._red_main_lift_step() is False and l.asked == [] and l.d.paused_reason == reason


def test_lm6_a_pause_given_meanwhile_wins(l):
    l.d.red_on_main = {"brief": "701-a.md", "repo": "cmp", "error": verdict(l.red)[2]}
    l.merge()
    l.d.status, l.d.paused_reason, l.d.paused_at = "paused", "red-on-main:701-a.md", "t"
    l.d._poll_control = lambda: setattr(l.d, "paused_reason", "operator")
    assert l.d._red_main_lift_step() is False and (l.d.status, l.d.paused_reason) == ("paused", "operator")


def test_lm6_the_cap_still_holds_the_queue(l, monkeypatch):
    l.brief("702-b", ["src/b.ts"])

    def at_the_cap():
        l.merge()
        l.d.consecutive_count = l.d.config["max_consecutive"]
    d = l.loop(monkeypatch, at_the_cap, NOP)
    assert l.fired == ["701-a.md"] and str(d.paused_reason).startswith("max-consecutive:")


def test_lm7_the_nightly_runs_through_it(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv(queue_daemon.RED_MAIN_LIFTS_VAR, raising=False)
    n = Night(tmp_path, monkeypatch)
    assert n.paused("red-on-main:x.md") is True and n.events == ["cmp"]
    assert "running through the pause (red-on-main:x.md)" in capsys.readouterr().out
    assert n.d.status == "paused" and n.d.paused_reason == "red-on-main:x.md", "the pause itself stands"


def test_lm7_the_switch(l, tmp_path, monkeypatch):
    monkeypatch.setenv(queue_daemon.RED_MAIN_LIFTS_VAR, "off")
    d = l.loop(monkeypatch, l.merge, NOP)
    assert d.paused_reason == "red-on-main:701-a.md" and l.asked == []
    n = Night(tmp_path, monkeypatch)
    assert n.paused("red-on-main:x.md") is False and n.events == []


RUN = dict(ref="r", exit_code=0, test_files_total=1, tests_total=3, tests_passed=3, failures=0)


@pytest.mark.parametrize("run,rc", [
    (RUN, 0), ({**RUN, "failures": 1, "exit_code": 1, "failing_files": (RED,)}, 1), ({**RUN, "exit_code": 1}, 1),
    ({**RUN, "error": "timeout"}, 2), ({**RUN, "failures": None}, 2), ({**RUN, "test_files_total": 0}, 2),
    ({**RUN, "test_files_total": 2}, 2), ({**RUN, "tests_skipped": 1}, 2), ({**RUN, "tests_passed": None}, 2)],
    ids=["green", "red", "exit-1", "timeout", "no-count", "none-collected", "other-files", "skipped", "nothing-passed"])
def test_lm8_named_tests(tmp_path, monkeypatch, capsys, run, rc):
    repo = tmp_path / "r"
    (repo / "src/lib").mkdir(parents=True)
    (repo / RED).write_text("x")
    for a in (["init", "-q", "-b", "main"], ["config", "user.name", "t"], ["config", "user.email", "t@t"], ["add", "."],
              ["commit", "-q", "-m", "x"]):
        subprocess.run(["git", "-C", str(repo), *a], check=True)
    sha, ran = git(repo, "rev-parse", "HEAD"), []
    monkeypatch.setattr(orchestrator, "PROJECT_ROOT", repo)
    monkeypatch.setattr(orchestrator, "ACTIVE_REPO_CONFIG", {"test_cmd": "npm test"})
    monkeypatch.setattr(orchestrator, "_run_unit_baseline",
                        lambda p, s, cmd, timeout: ran.append((s, cmd, timeout)) or orchestrator.UnitSuiteRun(**run))
    assert orchestrator.named_tests(sha, [RED]) == rc
    assert ran == [(sha, f"npm test -- {RED}", orchestrator.NAMED_TESTS_TIMEOUT_S)] and capsys.readouterr().out.startswith("named-tests ")
    assert orchestrator.named_tests(sha, ["src/lib/gone.test.ts"]) == 2 and len(ran) == 1


def test_lm8_its_own_wall_ends_first(tmp_path, monkeypatch):
    """The run's wall ends the process tree and takes the worktree away; the daemon's would end the one process alone."""
    assert orchestrator.NAMED_TESTS_TIMEOUT_S + 600 <= queue_daemon.NAMED_TESTS_WALL_S
    repo = tmp_path / "r"
    (repo / "src/lib").mkdir(parents=True)
    (repo / RED).write_text("x")
    for a in (["init", "-q", "-b", "main"], ["config", "user.name", "t"], ["config", "user.email", "t@t"], ["add", "."],
              ["commit", "-q", "-m", "x"]):
        subprocess.run(["git", "-C", str(repo), *a], check=True)
    monkeypatch.setattr(orchestrator, "PROJECT_ROOT", repo)
    monkeypatch.setattr(orchestrator, "ISOLATED_DEPS", False)
    monkeypatch.setattr(orchestrator, "NAMED_TESTS_TIMEOUT_S", 1)
    pid = tmp_path / "pid"
    monkeypatch.setattr(orchestrator, "ACTIVE_REPO_CONFIG", {"test_cmd": f"sh -c 'echo $$ > {pid}; sleep 60' x"})
    assert orchestrator.named_tests(git(repo, "rev-parse", "HEAD"), [RED]) == 2
    assert subprocess.run(["ps", "-o", "stat=", "-p", pid.read_text().strip()], capture_output=True, text=True).stdout.strip() in ("", "Z")
    assert git(repo, "worktree", "list").count("\n") == 0, "no worktree stays behind"


# ═══ LM-9 · the record ═══
OK = dict(test_files_total=1, test_files_passed=1, tests_total=2, tests_passed=2)


@pytest.mark.parametrize("counts,tallies,dirty,kept", [
    (OK, {}, None, True), (OK, {"skipped": 0}, "briefs/x.handback.md", True), (OK, {"skipped": 1}, None, False),
    ({**OK, "test_files_total": 2}, {}, None, False), ({**OK, "tests_passed": 1}, {}, None, False),
    ({**OK, "tests_total": None}, {}, None, False), ({}, {}, None, False), (OK, {}, "src/a.ts", False)],
    ids=["whole", "beside-the-handback", "skipped", "other-count", "one-not-passed", "no-count", "nothing", "not-committed"])
def test_lm9_what_is_recorded(l, counts, tallies, dirty, kept):
    if dirty:
        (l.repo / dirty).parent.mkdir(parents=True, exist_ok=True)
        (l.repo / dirty).write_text("x")
    rec = orchestrator._sit_green_record(l.repo, [LIVE], counts, tallies)
    assert rec == ({"sha": git(l.repo, "rev-parse", "HEAD"), "files": [LIVE]} if kept else None)


def test_lm9_it_stands_in_the_gates_log(tmp_path):
    orchestrator._log_sit_outcome(tmp_path, tmp_path, True, 0, 1.0, None, green={"sha": "a", "files": [LIVE]})
    orchestrator._log_sit_outcome(tmp_path, tmp_path, True, 0, 1.0, None)
    a, b = json.loads((tmp_path / "orchestrator-sit-log.json").read_text())
    assert a["green"] == {"sha": "a", "files": [LIVE]} and "green" not in b
