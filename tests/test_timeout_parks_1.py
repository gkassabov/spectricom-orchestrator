"""ORCH-TIMEOUT-PARKS (D-S7CORE96-05, DR-2026-12-24-3; George 2026-12-24 08:51 ET "yes"; S7-CORE-96 Lane TP).

A build that ran out of time with no gate started and nothing merged is set aside in queue/held/parked/ and the queue goes on,
SAFETY tier too. Every other stop stays. The case is the real one: LC1, 2026-12-23 22:35:07 ET, whose whole route log is
tests/fixtures/route_timeout_lc1_20261223.txt and whose record is LC1_RECORD, both verbatim.

TK-1  LC1 replayed → parked, said once in one line, what waits waits, what is independent fires; the branch is kept
TK-2  another tier parks too; its alert is recorded, not shown on the desktop
TK-3  a gate had started → the stop of before
TK-4  a merge, a push, or a merge state that cannot be read → the stop of before
TK-5  the work is not kept, or lies in the live checkout → the stop of before
TK-6  the route log cannot be read or does not say it → the stop of before
TK-7  any other INCOMPLETE or failed record, no record, the daemon's wall → the stop of before
TK-8  two builds in a row out of time → the queue stops; a finished route between them ends the row
TK-9  TIMEOUT_PARKS=off, and George's QS-1 switch for SAFETY tier → the stop of before
TK-10 status line 1, status --json and qstat.sh say it
TK-11 a process of the ended build that still runs → the queue stops; one that ends in time does not count; none is ended
TK-12 it is no attempt (D-S7CORE96-22) and is not fired again; a parked red still is one
TK-13 the side lane is judged the same way
TK-14 the verdict's words are orchestrator.py's own
TK-15 a timeout that left nothing on the tree parks too
TK-16 fire_toni ends every process of its executor at the timeout, by the group ids it recorded, and no other
TK-17 nothing of it raises into the daemon's loop or holds a fire: git missing, git hanging, an unexpected exception,
      before and after the fire → the route fires, and the queue is the one of before
TK-18 KILL is read once more just before the fire, in both lanes
"""
import json
import os
import signal
import subprocess
import sys
import threading
import time
import types
from datetime import datetime
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(1, str(Path(__file__).resolve().parent))
import orchestrator  # noqa: E402
import owner_alert  # noqa: E402
import prefire  # noqa: E402
import queue_daemon  # noqa: E402
from test_safety_red_park_1 import Q, RWQ1_ERROR, git  # noqa: E402

LC1 = "0000000lc1-longevity-door-checks-bundle-1.md"
LC1_LOG = (Path(__file__).parent / "fixtures" / "route_timeout_lc1_20261223.txt").read_text(encoding="utf-8")
# Verbatim: state.json `failed`, the record the daemon read at 22:35:07 (times, durations and log paths left out)
LC1_ERROR = ("INCOMPLETE(timeout) — executor exit -1 (killed at the 75m route timeout) with work on the tree; no gate run, "
             "nothing merged. Salvage is an operator act — inspect: cd /home/gkassa/spectricom-clinical-mp && git log "
             "--oneline main..orch-mp-0000000lc1-longevity-door-checks-bundle-1")
LC1_RECORD = {"status": "incomplete", "exit_code": -1, "briefs": 1, "playwright_ok": None, "pw_tests": 0, "new_migrations": [],
              "error": LC1_ERROR, "worktree": None, "no_changes": False, "gate_outcome": None, "gate_collection": None,
              "unit_collection": None, "tampered": None}
PASS = {"status": "passed", "exit_code": 0, "gate_outcome": "PASS", "error": None}
RED = {"status": "failed", "exit_code": 0, "gate_outcome": "FAIL(product)", "error": RWQ1_ERROR}
PREFIRE = {"status": "failed", "exit_code": -1, "gate_outcome": None, "error": queue_daemon.PREFIRE_REFUSED + ": A1"}
BEFORE_FINAL = "22:35:06 [INFO   ] 🏁 FINAL STATUS: incomplete"
# Verbatim but for the name: logs/clinical-mp/orch-1170-medgemma2-eval-1-20261204-104526.log, a timeout that left nothing
NOTHING_TAIL = ("12:35:32 [WARNING] ⚠️ Batch failed — branch orch-mp-%s left for inspection\n"
                "12:35:32 [INFO   ] 🏁 FINAL STATUS: failed | gate: not run\n")
NOTHING = {**LC1_RECORD, "status": "failed", "error": None}
GRACE = getattr(queue_daemon, "LEFTOVER_GRACE_S", None)
HOLD = getattr(queue_daemon, "BEFORE_FIRE_READ_S", None)


class T(Q):
    """Q's scratch queue over a real git repo. A route does what the real one did: cut its branch, commit the work there,
    leave the checkout on main, write its log and its record. `late` names the builds that run out of time; `twist[b]` runs
    in the repo just before the route returns; `patch[b]` changes its record; `log[b]` its log text."""

    def __init__(self, tmp_path, monkeypatch):
        super().__init__(tmp_path, monkeypatch)
        monkeypatch.delenv("TIMEOUT_PARKS", raising=False)
        monkeypatch.delenv(owner_alert.TOAST_VAR, raising=False)
        monkeypatch.setattr(queue_daemon, "LEFTOVER_GRACE_S", 0, raising=False)
        self.mp = monkeypatch
        self.late, self.nothing, self.twist, self.patch, self.log, self.exit = set(), set(), {}, {}, {}, {}
        self.d._run_route = self._real

    def _real(self, cmd, name, log_path, **_kw):
        self.fired.append(name)
        stem, branch = Path(name).stem, f"orch-mp-{Path(name).stem}"
        late = name in self.late
        rec = dict(NOTHING if name in self.nothing else LC1_RECORD if late else PASS)
        if name in self.nothing:
            git(self.repo, "branch", branch)
        elif late:
            git(self.repo, "checkout", "-q", "-b", branch)
            (self.repo / f"{stem}.txt").write_text("work\n")
            git(self.repo, "add", "-A")
            git(self.repo, "commit", "-q", "-m", f"fix: {stem} — 1 briefs")
            git(self.repo, "checkout", "-q", "main")
        rec.update(self.patch.get(name) or {})
        if name in self.twist:
            self.twist[name](self, branch)
        text = LC1_LOG.replace(Path(LC1).stem, stem) if late else "🏁 FINAL STATUS: %s | gate: x\n" % rec["status"]
        if name in self.nothing:
            text = text.split("22:35:05 [ERROR  ] ⛔ INCOMPLETE")[0] + NOTHING_TAIL % stem
        Path(log_path).parent.mkdir(parents=True, exist_ok=True)
        text = self.log[name](text) if name in self.log else text
        if text is not None:
            Path(log_path).write_text(text, encoding="utf-8")
        if rec.get("status") != "none":
            f = self.orch / "state.json"
            data = json.loads(f.read_text()) if f.exists() else {"completed": [], "failed": [], "stopped": []}
            data["completed" if rec["status"] == "passed" else "failed"].append(
                {"batch_file": name, "started": datetime.now().isoformat(), **rec})
            f.write_text(json.dumps(data))
        return self.exit.get(name, 0 if rec["status"] == "passed" else 1)

    def out_of_time(self, *names):
        self.late |= {f"{Path(n).stem}.md" for n in names}

    def two(self, first=LC1):
        """`first` runs out of time and an independent brief waits behind it."""
        self.brief(first, ["src/a.ts"])
        self.brief("00z-next", ["src/z.ts"])
        self.out_of_time(first)

    def stopped_as_before(self, name=LC1, says=None):
        """The stop of before this change, in every trace it leaves."""
        d = self.run()
        assert self.fired == [name], self.fired
        assert d.paused_reason == f"stop-on-failure:{name}" and d.status == "stopped"      # paused; the harness ends the loop
        assert self.at("failed", name) and not self.at("held", "parked", name) and self.at("00z-next.md")
        assert not [a for a in self.alerts() if a["kind"] in ("safety-timeout", "build-timeout")]
        if says is not None:
            assert says in str(d.failed[-1].get("timeout_park")), d.failed[-1]
        return d

    def went_on(self, name=LC1):
        d = self.run()
        assert self.fired == [name, "00z-next.md"], (self.fired, d.paused_reason, d.failed)
        assert d.paused_reason is None and self.at("held", "parked", name) and not self.at("failed", name)
        return d

    def reason(self, name=LC1):
        return (self.queue / "held" / "parked" / f"{Path(name).stem}.reason").read_text(encoding="utf-8")


@pytest.fixture
def t(tmp_path, monkeypatch):
    return T(tmp_path, monkeypatch)


# ── TK-1 · the real case ─────────────────────────────────────────────────────────────────────────────────────────────
def test_tk1_lc1_is_set_aside_and_the_queue_goes_on(t, capsys):
    t.brief(LC1, ["src/lib/cds/order-checks.ts", "src/lib/clinical/longevity/synthesis/commit.ts"])
    t.brief("0000000sh-shares", ["src/lib/cds/order-checks.ts"])
    t.brief("000000dp-depends", ["src/dp.ts"], extra=f"## Depends-on: {Path(LC1).stem}\n")
    t.brief("0000000ok-independent", ["src/ok.ts"])
    t.brief("00z-next", ["src/z.ts"])
    t.out_of_time(LC1)
    main = git(t.repo, "rev-parse", "main")
    d = t.run()
    out = capsys.readouterr().out
    assert t.fired == [LC1, "0000000ok-independent.md", "00z-next.md"], (t.fired, d.paused_reason)
    assert d.paused_reason is None and t.at("held", "parked", LC1) and not t.at("failed", LC1)
    assert t.at("0000000sh-shares.md") and "0000000sh-shares.md: WAITING — shares src/lib/cds/order-checks.ts" in out
    assert t.at("held", "depends-on", "000000dp-depends.md")                     # waits, never fired
    branch = f"orch-mp-{Path(LC1).stem}"
    assert git(t.repo, "rev-parse", "main") == main and git(t.repo, "rev-list", "--count", f"main..{branch}") == "1"
    why = t.reason()
    assert "PARKED after a timeout" in why and "75 min" in why and f"{branch}" in why and "FAIL(product)" not in why
    assert 'George 2026-12-24 08:51 ET "yes"' in why
    assert "owner-resume" not in out and "stop_on_failure=true" not in out
    (a,) = t.alerts()
    assert a["kind"] == "safety-timeout" and "\n" not in a["text"], a
    for part in ("SAFETY", Path(LC1).stem, "ran out of time", "nothing merged", "the queue goes on"):
        assert part in a["text"], (part, a["text"])
    assert a["toast"] != owner_alert.RECORD_ONLY_TOAST and "toast" in a["toast"]        # shown, not only recorded
    assert d.failed[0]["file"] == LC1 and d.failed[0]["red"] == "timeout"


def test_tk1_the_toast_is_not_sent_while_the_state_lock_is_held(t, monkeypatch):
    held = []
    monkeypatch.setattr(queue_daemon, "owner_push", lambda kind, text, key=None, toast=None: held.append(
        (kind, t.d.lock.locked())) or "said")
    t.two()
    t.run()
    assert held == [("safety-timeout", False)], held


# ── TK-2 · another tier ──────────────────────────────────────────────────────────────────────────────────────────────
def test_tk2_another_tier_parks_too_and_is_recorded_only(t):
    t.two("000000md1-medicine-dates-bundle-1.md")
    t.went_on("000000md1-medicine-dates-bundle-1.md")
    (a,) = t.alerts()
    assert a["kind"] == "build-timeout" and a["toast"] == owner_alert.RECORD_ONLY_TOAST and "SAFETY" not in a["text"]


# ── TK-3 · a gate had started ────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("line", [
    "22:35:05 [INFO   ] 🧾 Pre-merge gate on orch-mp-x: 6 file(s) changed against merge-base 539a167 — not briefs-only (briefs/); the gates run",
    "22:35:05 [INFO   ] Running build gate: npm run build", "22:35:05 [INFO   ] Running SIT post-merge gate",
    "22:35:05 [INFO   ] Unit baseline gate [merge-base]: 454 files"])
def test_tk3_a_gate_line_in_the_log_stops(t, line):
    t.two()
    t.log[LC1] = lambda s: s.replace(BEFORE_FINAL, line + "\n" + BEFORE_FINAL)
    t.stopped_as_before(says="a gate had started")


@pytest.mark.parametrize("field,value", [("gate_outcome", "BLOCKED(environment)"), ("gate_collection", "sit: 7 files"),
                                         ("unit_collection", "baseline merge-base")])
def test_tk3_a_gate_verdict_in_the_record_stops(t, field, value):
    t.two()
    t.patch[LC1] = {field: value}
    t.stopped_as_before(says="gate verdict")


# ── TK-4 · merged, pushed, or not known ──────────────────────────────────────────────────────────────────────────────
def _merge(t, branch):
    git(t.repo, "merge", "-q", "--no-ff", "--no-edit", branch)


def _fast_forward(t, branch):
    git(t.repo, "merge", "-q", "--ff-only", branch)


def _other_commit(t, branch):
    git(t.repo, "commit", "-q", "--allow-empty", "-m", "somebody else's")


def _mid_merge(t, branch):
    (t.repo / ".git" / "MERGE_HEAD").write_text(git(t.repo, "rev-parse", branch) + "\n")


def _git_gone(t, branch):
    (t.repo / ".git").rename(t.repo / ".git-away")


def _pushed_main(t, branch):
    git(t.repo, "update-ref", "refs/remotes/origin/main", branch)


def _pushed_by_somebody(t, branch):
    """A commit of another hand on the remote copy of main; a build that made nothing has none of its own to push."""
    git(t.repo, "update-ref", "refs/remotes/origin/main", git(t.repo, "commit-tree", "main^{tree}", "-p", "main", "-m", "x"))


def _pushed_branch(t, branch):
    git(t.repo, "update-ref", f"refs/remotes/origin/{branch}", branch)


@pytest.mark.parametrize("twist,says", [
    (_merge, "main moved"), (_fast_forward, "main moved"), (_other_commit, "main moved"), (_mid_merge, "middle of a merge"),
    (_git_gone, "after the route is unknown"), (_pushed_main, "remote copy"), (_pushed_branch, "remote copy")])
def test_tk4_a_merge_a_push_or_an_unknown_state_stops(t, twist, says):
    t.two()
    git(t.repo, "update-ref", "refs/remotes/origin/main", "main")
    t.twist[LC1] = twist
    t.stopped_as_before(says=says)


def test_tk4_a_state_that_could_not_be_read_before_the_fire_stops(t):
    t.two()
    (t.repo / ".git").rename(t.repo / ".git-away")
    t.d._run_route = lambda *a, **k: ((t.repo / ".git-away").rename(t.repo / ".git"), t._real(*a, **k))[1]
    t.stopped_as_before(says="before the fire is unknown")


def test_tk4_a_merge_line_in_the_log_stops(t):
    t.two()
    t.log[LC1] = lambda s: s.replace(BEFORE_FINAL, "Self-mod auto-merge: brought 2 commits\n" + BEFORE_FINAL)
    t.stopped_as_before(says="merge line")


def test_tk4_a_repo_with_an_unmoved_remote_goes_on(t):
    t.two()
    git(t.repo, "update-ref", "refs/remotes/origin/main", "main")
    t.went_on()


# ── TK-5 · the work is not kept, or lies in the live checkout ────────────────────────────────────────────────────────
@pytest.mark.parametrize("twist,says", [
    (lambda t, b: git(t.repo, "branch", "-D", b), "git rev-parse answered"),
    (lambda t, b: git(t.repo, "branch", "-f", b, "main"), "no commit of its own"),
    (lambda t, b: git(t.repo, "checkout", "-q", b), "still on"),
    (lambda t, b: (t.repo / "half.ts").write_text("x"), "uncommitted work (half.ts)")])
def test_tk5_work_not_kept_or_in_the_live_checkout_stops(t, twist, says):
    t.two()
    t.twist[LC1] = twist
    t.stopped_as_before(says=says)


def test_tk5_uncommitted_work_in_the_routes_own_worktree_goes_on(t, tmp_path):
    t.two()
    wt = tmp_path / "orch-fire"
    wt.mkdir()
    t.twist[LC1] = lambda t, b: git(t.repo, "branch", "-f", b, "main")
    t.patch[LC1] = {"worktree": str(wt)}
    t.went_on()


# ── TK-6 · the route log ─────────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("change,says", [
    (lambda s: None, "cannot be read"),
    (lambda s: "", "executor's start"),
    (lambda s: s.replace("Toni TIMEOUT after 75m", "Toni finished: exit -1"), "ran out of time"),
    (lambda s: s.split("22:35:06 [INFO   ] 🏁")[0], "FINAL STATUS"),
    (lambda s: s.replace("gate: not run (INCOMPLETE(timeout)", "gate: BLOCKED(environment) ("), "FINAL STATUS")])
def test_tk6_a_log_that_does_not_show_it_stops(t, change, says):
    t.two()
    t.log[LC1] = change
    t.stopped_as_before(says=says)


# ── TK-7 · everything that is not this timeout ───────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("patch,code", [
    ({"error": "INCOMPLETE(executor) — executor output advertises outstanding work: in-flight at line 30", "exit_code": 0}, 1),
    ({"error": "INCOMPLETE(executor-error) — executor exit 1 (the executor did not exit 0)", "exit_code": 1}, 1),
    ({"error": "INCOMPLETE(executor-auth) — the executor could not sign in (exit 1)", "exit_code": 1}, 1),
    ({"status": "failed", "error": None}, 1),                       # the record and the log do not agree
    ({"status": "failed", "error": None, "exit_code": -2}, 1),      # the executor could not be started
    ({"status": "failed", "error": "could not cut the branch"}, 1),
    ({"tampered": "TAMPERED — main moved"}, 1),
    ({"status": "none"}, 1),                                        # no record
    ({"status": "none"}, -1)])                                      # the daemon's route wall ended the route: no record
def test_tk7_any_other_end_stops_as_before(t, patch, code):
    t.two()
    t.patch[LC1], t.exit[LC1] = patch, code
    t.stopped_as_before()


def test_tk7_the_daemons_wall_after_the_record_stops(t):
    t.two()
    t.exit[LC1] = -1
    t.stopped_as_before(says="did not end by itself")


# ── TK-8 · two in a row ──────────────────────────────────────────────────────────────────────────────────────────────
A, B, M = "0000000a-first.md", "0000000c-second.md", "0000000b-between.md"


def _pair(t, between=None, second=B):
    t.brief(A, ["src/a.ts"])
    if between is not None:
        t.brief(M, ["src/b.ts"])
        t.patch[M] = between
    t.brief(second, ["src/c.ts"])
    t.brief("00z-next", ["src/z.ts"])
    t.out_of_time(A, second)


def test_tk8_two_in_a_row_stop_the_queue(t):
    _pair(t)
    d = t.run()
    assert t.fired == [A, B] and d.paused_reason == f"stop-on-failure:{B}", (t.fired, d.paused_reason)
    assert t.at("held", "parked", A) and t.at("failed", B) and t.at("00z-next.md")
    assert queue_daemon.owner_stop(d.paused_reason) == "a SAFETY-tier red (D-S7CORE55-50)"      # George's, as before
    detail = json.loads((t.orch / "state" / "queue-paused.json").read_text())["detail"]
    assert "two builds in a row" in detail and A in detail and B in detail and "machine" in detail
    assert [a["kind"] for a in t.alerts()].count("safety-timeout") == 1


@pytest.mark.parametrize("between", [PASS, RED])
def test_tk8_a_finished_route_between_them_ends_the_row(t, between):
    _pair(t, between)
    d = t.run()
    assert t.fired == [A, M, B, "00z-next.md"] and d.paused_reason is None, (t.fired, d.paused_reason)
    assert t.at("held", "parked", A) and t.at("held", "parked", B)


def test_tk8_a_prefire_refusal_between_them_is_no_finished_route(t):
    _pair(t, PREFIRE)
    d = t.run()
    assert t.fired == [A, M, B] and d.paused_reason == f"stop-on-failure:{B}", (t.fired, d.paused_reason)


def test_tk8_a_daemon_restart_between_them_does_not_hide_the_first(t):
    t.two(A)
    t.d._next_brief, real = lambda q: real(q) if not t.fired else None, t.d._next_brief
    t.run()
    assert t.fired == [A] and t.at("held", "parked", A)
    (t.queue / "00z-next.md").unlink()
    t.brief(B, ["src/c.ts"])
    t.out_of_time(B)
    d = queue_daemon.QueueDaemon()                     # a new process: only what is on disk
    d.start_running, d._run_route = True, t._real
    d.config.update(cooldown_seconds=0)
    t.mp.setattr(queue_daemon, "time", type("S", (), {"sleep": staticmethod(lambda s: setattr(d, "status", "stopped"))}))
    d.run_loop()
    assert t.fired == [A, B] and d.paused_reason == f"stop-on-failure:{B}" and t.at("failed", B)


def test_tk8_a_first_timeout_that_stopped_the_queue_counts_too(t):
    t.two(A)
    t.d.failed = [{"file": "0000000w-wall.md", "exit_code": -1, "finished_at": "2026-12-23T22:00:00", "red": "other"}]
    t.stopped_as_before(A, says="0000000w-wall.md")


def test_tk8_the_same_brief_twice_stops_too(t):
    t.two(A)
    t.d.failed = [{"file": A, "exit_code": 1, "finished_at": "2026-12-23T22:00:00", "red": "timeout", "timeout_park": "x"}]
    t.stopped_as_before(A, says="two builds in a row")


# ── TK-9 · the switches ──────────────────────────────────────────────────────────────────────────────────────────────
def test_tk9_off_is_the_queue_of_before(t, monkeypatch, capsys):
    monkeypatch.setenv("TIMEOUT_PARKS", " OFF ")
    t.two()
    d = t.stopped_as_before()
    assert "timeout_park" not in d.failed[-1] and d.failed[-1]["red"] == "other"
    assert "detail" not in json.loads((t.orch / "state" / "queue-paused.json").read_text())
    assert "TIMEOUT" not in capsys.readouterr().out


def test_tk9_georges_safety_park_switch_holds_for_a_safety_build_only(t):
    (t.orch / "state" / queue_daemon.SAFETY_PARK_OFF_FILE).write_text("George: off\n")
    t.brief("0000000z-safety", ["src/s.ts"])
    t.brief("000000l-longevity", ["src/l.ts"])
    t.brief("00z-next", ["src/z.ts"])
    t.out_of_time("0000000z-safety", "000000l-longevity")
    d = t.run()
    assert t.fired == ["0000000z-safety.md"] and d.paused_reason == "stop-on-failure:0000000z-safety.md"
    assert "safety-park.off" in str(d.failed[-1].get("timeout_park")), d.failed[-1]
    t2 = T(t.tmp / "two", t.mp) if (t.tmp / "two").mkdir() is None else None
    (t2.orch / "state" / queue_daemon.SAFETY_PARK_OFF_FILE).write_text("George: off\n")
    t2.two("000000l-longevity.md")
    t2.went_on("000000l-longevity.md")


# ── TK-10 · said where one looks ─────────────────────────────────────────────────────────────────────────────────────
def test_tk10_status_names_it_first_and_does_not_call_it_a_red(t, capsys):
    t.two()
    d = t.went_on()
    st = d.get_status()
    assert st.get("timeout_parked") == [LC1] and st["safety_parked"] == [LC1]
    capsys.readouterr()
    assert queue_daemon.main(["status"]) == 0
    line1 = capsys.readouterr().out.splitlines()[0]
    lead = line1.split(" | ")[0]
    assert lead.startswith("⚠ SAFETY build out of time") and LC1 in lead and "nothing merged" in lead, line1
    assert "the queue goes on" in lead and "route-caused red" not in line1


def test_tk10_qstat_names_it(tmp_path):
    orch = tmp_path / "spectricom-orchestrator"
    tray = orch / "queue" / "held" / "parked"
    tray.mkdir(parents=True)
    (orch / "state").mkdir()
    (orch / "config").mkdir()
    (orch / "config" / "repos.yaml").write_text(yaml.safe_dump({"repos": {}}))
    (orch / "queue-state.json").write_text(json.dumps({"daemon_status": "running", "pid": os.getpid()}))
    for n in (LC1, "00y-other.md"):
        (tray / n).write_text("#!queue repo=cmp\n")
        (tray / n.replace(".md", ".reason")).write_text(f"2026-12-23T22:35:07 {n}: PARKED after a timeout — x\n")
    r = subprocess.run(["bash", str(Path(__file__).resolve().parents[1] / "qstat.sh")], capture_output=True, text=True,
                       timeout=60, env={**os.environ, "HOME": str(tmp_path)})
    assert f"⚠ SAFETY OUT OF TIME {LC1} | set aside, nothing merged, the queue goes on" in r.stdout, r.stdout + r.stderr
    assert "🅿 OUT OF TIME 00y-other.md | set aside" in r.stdout and "route-caused red" not in r.stdout


# ── TK-11 · a process of the ended build still runs ──────────────────────────────────────────────────────────────────
def _left_behind(t, seconds, then=None):
    """A process in a session of its own, with the fire's claim in its environment, as a command of the executor's CLI has."""
    procs = []

    def spawn(t, _branch):
        claim = queue_daemon.admission.claim_path(queue_daemon.ORCH_DIR)
        what = ["bash", "-c", then] if then else [sys.executable, "-c", f"import time; time.sleep({seconds})"]
        procs.append(subprocess.Popen(what, start_new_session=True,
                                      env={**os.environ, queue_daemon.admission.CLAIM_ENV: str(claim)}))
        threading.Thread(target=procs[0].wait, daemon=True).start()       # reaped when it ends, as init does
        time.sleep(0.3)
    t.twist[LC1] = spawn
    return procs


def test_tk11_a_process_still_running_stops_and_is_not_ended(t):
    t.two()
    procs = _left_behind(t, 60)
    try:
        t.stopped_as_before(says="still runs")
        assert str(procs[0].pid) in t.d.failed[-1]["timeout_park"] and procs[0].poll() is None
    finally:
        procs[0].kill()


def test_tk11_one_that_ends_in_time_does_not_count(t, monkeypatch):
    monkeypatch.setattr(queue_daemon, "LEFTOVER_GRACE_S", 30, raising=False)
    t.two()
    _left_behind(t, 2)
    t.went_on()


@pytest.mark.parametrize("act,says", [
    ("git merge -q --no-ff --no-edit %s", "main moved"), ("git update-ref refs/remotes/origin/main %s", "remote copy"),
    ("echo x > half.ts", "uncommitted work (half.ts)"), ("git checkout -q %s", "still on")],
    ids=["merge", "push", "dirty", "on-branch"])
def test_tk11_what_it_does_in_the_wait_is_seen(t, monkeypatch, act, says):
    monkeypatch.setattr(queue_daemon, "LEFTOVER_GRACE_S", 30, raising=False)
    t.two()
    git(t.repo, "update-ref", "refs/remotes/origin/main", "main")
    _left_behind(t, 0, then=f"sleep 2; cd {t.repo} && " + act.replace("%s", f"orch-mp-{Path(LC1).stem}"))
    t.stopped_as_before(says=says)


# ── TK-12 · no attempt, and no second fire ───────────────────────────────────────────────────────────────────────────
def test_tk12_it_is_no_attempt_and_is_not_fired_again(t, monkeypatch):
    monkeypatch.setattr(prefire, "QUEUE_DIR", t.queue)
    row = "## Kanban: SCP_Kanban row 2431 X-1\n"
    t.brief(LC1, ["src/a.ts"], extra=row)
    t.brief("00z-next", ["src/z.ts"])
    t.out_of_time(LC1)
    t.went_on()
    assert t.fired.count(LC1) == 1 and t.d.recheck is None and not list(t.queue.glob("0000000lc1*"))
    again = t.tmp / "0000000lc1-longevity-door-checks-bundle-1r.md"
    again.write_text("#!queue repo=cmp\n" + row)
    assert prefire.failed_attempts(again)["2431"] == []
    tray = t.queue / "held" / "parked"                    # a parked red, and one with no readable reason, still count
    (tray / "0000000x1-red.md").write_text("#!queue repo=cmp\n" + row)
    (tray / "0000000x1-red.reason").write_text("PARKED after FAIL(product) — x\n")
    (tray / "0000000x2-unread.md").write_text("#!queue repo=cmp\n" + row)
    (tray / "0000000x3-quote.md").write_text("#!queue repo=cmp\n" + row)                   # a red that quotes the words
    (tray / "0000000x3-quote.reason").write_text("2026-12-24T10:00:00 0000000x3-quote.md: PARKED after FAIL(product) — "
                                                 "unit: expected 'x y: PARKED after a timeout'\n")
    assert len(prefire.failed_attempts(again)["2431"]) == 3
    assert t.d.get_status()["timeout_parked"] == [LC1]


# ── TK-13 · the side lane ────────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("twist", [None, _merge])
def test_tk13_the_side_lane_is_judged_the_same_way(t, twist):
    brief = t.brief(LC1, ["src/a.ts"])
    t.out_of_time(LC1)
    if twist:
        t.twist[LC1] = twist
    t.d.status = "running"
    claim = queue_daemon.admission.claim_path(queue_daemon.ORCH_DIR, tag=queue_daemon.SIDE_CLAIM_TAG)
    t.d._side_route_run(brief, LC1, "cmp", "cmd", t.tmp / "logs" / "side.log", datetime.now(), claim, {})
    assert (t.d.status, t.at("held", "parked", LC1)) == (("paused", False) if twist else ("running", True))


# ── TK-14 · the verdict's words ──────────────────────────────────────────────────────────────────────────────────────
def test_tk14_the_words_are_the_orchestrators_own(t, monkeypatch):
    assert LC1_ERROR.startswith(orchestrator.INCOMPLETE_TIMEOUT_VERDICT)
    monkeypatch.setattr(orchestrator, "TONI_TIMEOUT", 90 * 60)
    hold = orchestrator._executor_exit_hold(-1, "orch-mp-x")
    t.two()
    t.patch[LC1] = {"error": hold.error}
    t.log[LC1] = lambda s: s.replace("Toni TIMEOUT after 75m", "Toni TIMEOUT after 90m")
    t.went_on()
    assert "90 min" in t.reason()


# ── TK-15 · nothing on the tree ──────────────────────────────────────────────────────────────────────────────────────
def test_tk15_a_timeout_that_left_nothing_parks_too(t):
    t.two()
    t.nothing.add(LC1)
    t.went_on()
    assert "it had made nothing" in t.reason() and "75 min" in t.reason()
    (a,) = t.alerts()
    assert a["kind"] == "safety-timeout" and "nothing merged" in a["text"]


def test_tk15_a_run_whose_empty_branch_was_deleted_parks_too(t):
    t.two()
    t.patch[LC1] = {"no_changes": True}
    t.twist[LC1] = lambda t, b: git(t.repo, "branch", "-D", b)
    t.went_on()


@pytest.mark.parametrize("twist,says", [
    (_merge, "main moved"), (_other_commit, "main moved"), (_git_gone, "after the route is unknown"),
    (_pushed_by_somebody, "remote copy"),
    (lambda t, b: (t.repo / "half.ts").write_text("x"), "uncommitted work (half.ts)"),
    (lambda t, b: (git(t.repo, "checkout", "-q", b), git(t.repo, "commit", "-q", "--allow-empty", "-m", "x"),
                   git(t.repo, "checkout", "-q", "main")), "but orch-mp-")])
def test_tk15_the_same_facts_are_measured(t, twist, says):
    t.two()
    git(t.repo, "update-ref", "refs/remotes/origin/main", "main")
    t.nothing.add(LC1)
    t.twist[LC1] = ((lambda t, b: (git(t.repo, "commit", "-q", "--allow-empty", "-m", "y"))) if twist is _merge else twist)
    t.stopped_as_before(says=says)


def test_tk15_a_gate_line_stops_it(t):
    t.two()
    t.nothing.add(LC1)
    t.log[LC1] = lambda s: s.replace("12:35:32 [WARNING]", "12:35:31 [INFO   ] Running build gate: x\n12:35:32 [WARNING]")
    t.stopped_as_before(says="a gate had started")


def test_tk15_one_with_nothing_and_one_with_work_are_two_in_a_row(t):
    _pair(t)
    t.nothing.add(A)
    d = t.run()
    assert t.fired == [A, B] and d.paused_reason == f"stop-on-failure:{B}" and t.at("held", "parked", A)


# ── TK-16 · the executor's processes at its timeout ──────────────────────────────────────────────────────────────────
CHILD = ("import signal, sys, time\n"
         "if sys.argv[1] == 'deaf': signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
         "print('ready', flush=True); time.sleep(120)\n")
CLAUDE = """#!{py}
import json, subprocess, sys, time
out = {{}}
for name, how, own in (("deaf", "deaf", False), ("own", "plain", True), ("own-deaf", "deaf", True)):
    p = subprocess.Popen([sys.executable, {child!r}, how], stdout=subprocess.PIPE, start_new_session=own)
    p.stdout.readline()
    out[name] = p.pid
open({pids!r}, "w").write(json.dumps(out))
time.sleep(120)
"""


def _alive(pid):
    try:
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] != "Z"
    except OSError:
        return False


@pytest.fixture
def executor(tmp_path, monkeypatch):
    """The real fire_toni with a stand-in `claude` that starts three commands, and a bystander with the same command line."""
    (tmp_path / "bin").mkdir()
    (tmp_path / "logs").mkdir()
    proj = tmp_path / "proj"
    proj.mkdir()
    child, pids = tmp_path / "command.py", tmp_path / "pids.json"
    child.write_text(CHILD)
    fake = tmp_path / "bin" / "claude"
    fake.write_text(CLAUDE.format(py=sys.executable, child=str(child), pids=str(pids)))
    fake.chmod(0o755)
    brief = proj / "brief.md"
    brief.write_text("# a brief\n")
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}:{os.environ['PATH']}")
    monkeypatch.delenv("TIMEOUT_PARKS", raising=False)
    monkeypatch.setattr(orchestrator, "ensure_log_subdir", lambda _s: tmp_path / "logs")
    monkeypatch.setattr(orchestrator, "RUNNING_FILE", tmp_path / "running.json")
    monkeypatch.setattr(orchestrator, "TONI_TIMEOUT", 8)
    other = subprocess.Popen([sys.executable, str(child), "plain"], stdout=subprocess.PIPE, start_new_session=True)
    other.stdout.readline()

    def fire():
        ec, _log = orchestrator.fire_toni(brief, proj)
        assert ec == -1 and pids.exists(), "the stand-in had started its commands before the timeout"
        got, end = json.loads(pids.read_text()), time.monotonic() + 5
        while _alive(got["deaf"]) and time.monotonic() < end:          # SIGKILL was sent just now
            time.sleep(0.05)
        return {name: _alive(pid) for name, pid in got.items()}, _alive(other.pid)
    yield fire
    other.kill()
    other.wait()
    for pid in json.loads(pids.read_text()).values() if pids.exists() else []:
        if _alive(pid):
            os.kill(pid, signal.SIGKILL)


def test_tk16_every_command_of_the_executor_is_ended_and_no_other(executor):
    left, bystander = executor()
    assert left == {"deaf": False, "own": False, "own-deaf": False}, left
    assert bystander, "a process with the same command line that is not the executor's is left alone"


def test_tk16_off_signals_the_executors_group_only(executor, monkeypatch):
    monkeypatch.setenv("TIMEOUT_PARKS", "off")
    left, bystander = executor()
    assert left == {"deaf": False, "own": True, "own-deaf": True} and bystander, left


def test_tk16_the_daemon_waits_five_minutes_for_what_is_left():
    assert GRACE == 300


# ── TK-17 · nothing of it reaches the daemon's loop ──────────────────────────────────────────────────────────────────
def _break_git(t, how):
    """The daemon's git is missing, hangs, or its call raises what nobody expects; the undo is returned."""
    if how == "exception":
        real = queue_daemon.subprocess
        queue_daemon.subprocess = types.SimpleNamespace(Popen=subprocess.Popen, STDOUT=subprocess.STDOUT,
                                                        TimeoutExpired=subprocess.TimeoutExpired)
        return lambda: setattr(queue_daemon, "subprocess", real)
    bad, path = t.tmp / f"bin-{how}", os.environ["PATH"]
    bad.mkdir()
    if how == "hanging":
        (bad / "git").write_text("#!/bin/sh\nexec /bin/sleep 20\n")
        (bad / "git").chmod(0o755)
    os.environ["PATH"] = str(bad)
    return lambda: os.environ.__setitem__("PATH", path)


@pytest.fixture
def broken_git(t, monkeypatch):
    """broken_git(how, when): git is broken around the first fire only: from the reading before it, or after its route. Not
    from the daemon's start on: retire_merged_briefs calls git there with no guard, on main too."""
    monkeypatch.setenv("PATH", os.environ["PATH"])                              # both are put back whatever happens
    monkeypatch.setattr(queue_daemon, "subprocess", queue_daemon.subprocess)
    monkeypatch.setattr(queue_daemon, "BEFORE_FIRE_READ_S", 1, raising=False)
    monkeypatch.setattr(queue_daemon, "AFTER_ROUTE_READ_S", 4, raising=False)
    t.at_fire = []

    def arm(how, when):
        state, real = {"undo": None}, getattr(queue_daemon, "merge_state", None)

        def reading(*a):
            if when == "before" and not t.at_fire:
                state["undo"] = _break_git(t, how)
            return real(*a)
        monkeypatch.setattr(queue_daemon, "merge_state", reading, raising=False)

        def route(*a, **k):
            t.at_fire.append(time.monotonic())
            if state["undo"]:
                state["undo"]()
                state["undo"] = None
            code = t._real(*a, **k)
            if when == "after" and len(t.at_fire) == 1:
                _break_git(t, how)
            return code
        t.d._run_route = route
    return arm


HOWS = ["missing", "hanging", "exception"]


@pytest.mark.parametrize("when,says", [("before", "before the fire is unknown"), ("after", "after the route is unknown")])
@pytest.mark.parametrize("how", HOWS)
def test_tk17_a_broken_git_leaves_the_queue_of_before(t, broken_git, how, when, says, capsys):
    t.two()
    broken_git(how, when)
    start = time.monotonic()
    t.stopped_as_before(says=says)
    assert t.at_fire[0] - start < 8, "the fire was held"
    assert time.monotonic() - start < 15
    assert capsys.readouterr().out.count("the merge state of cmp could not be read") == 1


@pytest.mark.parametrize("how", HOWS)
def test_tk17_a_broken_git_before_a_route_that_passes_changes_nothing(t, broken_git, how):
    t.two()
    t.late.clear()
    broken_git(how, "before")
    start = time.monotonic()
    d = t.run()
    assert t.fired == [LC1, "00z-next.md"] and d.paused_reason is None and t.at("done", LC1)
    assert t.at_fire[0] - start < 8, "the fire was held"


def _boom(*_a, **_k):
    raise ZeroDivisionError("nobody expects it")


@pytest.mark.parametrize("what", ["route_leftovers", "live_checkout_writes", "_timeout_log_facts", "previous_timeout",
                                  "timeout_parked_text"])
def test_tk17_an_unexpected_exception_after_the_fire_stops_as_before(t, monkeypatch, what):
    monkeypatch.setattr(queue_daemon, what, _boom, raising=False)
    t.two()
    t.stopped_as_before(says="nobody expects it")
    assert not t.at("held", "parked", LC1) and json.loads((t.orch / "state" / "queue-paused.json").read_text())["detail"]


def test_tk17_a_checkout_that_does_not_answer_stops_as_before(t, monkeypatch):
    monkeypatch.setattr(queue_daemon, "AFTER_ROUTE_READ_S", 1, raising=False)
    monkeypatch.setattr(queue_daemon, "live_checkout_writes", lambda *_a: time.sleep(15) or [])
    t.two()
    start = time.monotonic()
    t.stopped_as_before(says="no answer within 1 s")
    assert time.monotonic() - start < 10


def test_tk17_an_alert_that_raises_does_not_stop_the_queue(t, monkeypatch):
    monkeypatch.setattr(queue_daemon, "owner_push", _boom)
    t.two()
    t.went_on()


@pytest.mark.parametrize("what", ["groups", "signal"])
def test_tk17_a_tree_that_cannot_be_read_leaves_the_executors_own_kill(executor, monkeypatch, what):
    if getattr(orchestrator, "_ExecutorTree", None):
        monkeypatch.setattr(orchestrator._ExecutorTree, what, _boom)
    left, bystander = executor()
    assert left["deaf"] is False and left["own"] is True and bystander, left


def test_tk17_the_longest_a_fire_can_be_held_is_ten_seconds():
    assert HOLD == 10


def test_tk17_a_reason_that_cannot_be_written_stops_as_before(t, monkeypatch):
    real = Path.write_text

    def full(self, *a, **k):
        if self.suffix == ".reason":
            raise OSError(28, "No space left on device")
        return real(self, *a, **k)
    monkeypatch.setattr(Path, "write_text", full)
    t.two()
    t.stopped_as_before(says="No space left")


def test_tk17_a_gate_line_before_a_second_start_of_the_executor_stops(t):
    t.two()
    t.log[LC1] = lambda s: s.replace("22:35:01 [ERROR  ] Toni TIMEOUT", "22:00:00 [INFO   ] Running build gate: x\n"
                                     "22:00:01 [INFO   ] Firing Toni: again\n22:35:01 [ERROR  ] Toni TIMEOUT")
    t.stopped_as_before(says="a gate had started")


# ── TK-18 · KILL, once more ──────────────────────────────────────────────────────────────────────────────────────────
@pytest.fixture
def freed(monkeypatch):
    claims = []
    monkeypatch.setattr(queue_daemon.admission, "release", lambda c, *a, **k: claims.append(Path(c).name))
    return claims


def test_tk18_a_kill_given_during_the_login_check_stops_the_fire(t, freed):
    t.two()
    real = t.d._executor_auth_step
    t.d._executor_auth_step = lambda *a: (real(*a), queue_daemon.kill_file().write_text('{"reason": "drill"}'))[0]
    d = t.run()
    assert t.fired == [] and t.at(LC1) and d.current_batch is None, t.fired
    assert "KILL present" in d.waiting and "drill" in d.waiting and freed == [f"admitted-{os.getpid()}.json"]


def test_tk18_the_side_lane_too(t, freed, monkeypatch, capsys):
    brief, real = t.brief(LC1, ["src/a.ts"]), getattr(queue_daemon, "merge_state", None)
    monkeypatch.setattr(queue_daemon, "merge_state", lambda *a: (real(*a), queue_daemon.kill_file().write_text("{}"))[0],
                        raising=False)
    t.d.status, t.d.side_batch = "running", {"file": LC1, "repo": "cmp"}
    claim = queue_daemon.admission.claim_path(queue_daemon.ORCH_DIR, tag=queue_daemon.SIDE_CLAIM_TAG)
    t.d._side_route_run(brief, LC1, "cmp", "cmd", t.tmp / "logs" / "side.log", datetime.now(), claim, {})
    assert t.fired == [] and t.at(LC1) and t.d.side_batch is None and t.d.status == "running", t.fired
    assert freed == [claim.name] and "not fired — KILL present" in capsys.readouterr().out
