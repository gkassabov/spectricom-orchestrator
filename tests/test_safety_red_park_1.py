"""SAFETY-RED-PARK-1 · QS-1 (George 2026-12-18 08:19 ET "Yes"; S7-CORE-87 Lane QS1).

A SAFETY-tier FAIL(product) whose own record shows a route-caused regression (newly failing against the merge base,
green on main there, no safety scan among the files) is PARKED in queue/held/parked/ and the queue keeps firing; every
other SAFETY red keeps the full stop (red on main, a failed safety scan, a verdict that cannot be read, a SIT / build /
lint red, a killed leg, two product reds in a row). It counts toward H-2, is named in `status` line 1, `status --json`
and qstat.sh, and ORCH_SAFETY_PARK=off / state/safety-park.off puts the old stop back.

SP-1  RWQ1 replay (this morning's record and log lines, verbatim) → parked, the queue keeps firing, never silent
SP-2  the three earlier SAFETY reds on record (950, 938, 977r) → route-caused (would have parked)
SP-3  red on main → the red-on-main pause, not parked; a regression red at the merge base too → safety-red
SP-4  a failed safety scan → safety-red; a repo's own safety_scan_globs count too
SP-5  a verdict that cannot be read or is not a merge-base unit regression → the stop, as before
SP-6  the kill switch (env and state file) → safety-red, as before
SP-7  a parked SAFETY red counts toward two product reds in a row
SP-8  H-2: a parked SAFETY route is a failed attempt; a third fire at its row is refused
SP-9  status: line 1 leads with the SAFETY alert; --json carries safety_parked
SP-10 qstat.sh names the parked SAFETY route
SP-11 a brief sharing the parked SAFETY route's ALLOWED paths still waits
SP-12 the owner alert kind is record only (a Gemma step)
"""
import json
import os
import subprocess
import sys
import types
from datetime import datetime
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import executor_auth  # noqa: E402
import owner_alert  # noqa: E402
import prefire  # noqa: E402
import queue_daemon  # noqa: E402

# Verbatim: ~/spectricom-orchestrator/state.json `failed` record of 0000000rwq1-clinician-wait-release-bundle-1.md
# (started 2026-12-18T05:48:28) — the record the daemon read at 06:02 and paused `safety-red:` on.
RWQ1 = "0000000rwq1-clinician-wait-release-bundle-1.md"
RWQ1_ERROR = ("FAIL(product) — unit: regression (unit suite REGRESSED against merge-base a6ee6cf — newly-failing "
              "file(s): scripts/__tests__/gen-member-allowlist.test.ts; already-red check: merge-base a6ee6cf run of 1 "
              "file(s) in 4.2s — red there too: none; green there: scripts/__tests__/gen-member-allowlist.test.ts "
              "(baseline known-reds))")
# Verbatim: logs/clinical-mp/orch-0000000rwq1-clinician-wait-release-bundle-1-20261218-054811.log lines 92 and 94 (the
# FINAL STATUS line cut after its gate verdict).
RWQ1_LOG = ("06:02:31 [ERROR  ] ⛔ Pre-merge gate on orch-mp-0000000rwq1-clinician-wait-release-bundle-1: " + RWQ1_ERROR
            + "\n06:02:31 [INFO   ] 🏁 FINAL STATUS: failed | gate: " + RWQ1_ERROR + "\nFinished: "
            "2026-12-18T06:02:31.974621\nExit: 1\n")
RWQ1_REC = ("failed", "FAIL(product)", RWQ1_ERROR)
# Verbatim: the three other SAFETY-tier FAIL(product) records in state.json (all paused the queue safety-red).
EARLIER = {
    "0000000950-orch-sit-list-parallel-1.md":
        "FAIL(product) — unit: regression (unit suite REGRESSED against merge-base f9197de — newly-failing file(s): "
        "tests/test_unit_baseline_gate.py; 1 failures vs baseline 0 (baseline measured))",
    "0000000938-demotion-worktree-main-detect-1.md":
        "FAIL(product) — unit: regression (unit suite REGRESSED against merge-base 55ee990 — newly-failing file(s): "
        "tests/test_control_verdict_lines.py; 1 failures vs baseline 0 (baseline measured))",
    "0000000977r-assign-count-later-1r.md":
        "FAIL(product) — unit: regression (unit suite REGRESSED against merge-base 380ee1b — newly-failing file(s): "
        "src/lib/clinical/time-dimension/date-semantics-invariants.test.ts; flaky in isolation, not blocking: "
        "src/components/healthspan/precedents/__tests__/precedent-panel-guards.test.tsx, "
        "src/lib/clinical/care-plans/__tests__/phase-gates.test.ts; already-red check: merge-base 380ee1b run of 1 "
        "file(s) in 19.6s — red there too: none; green there: "
        "src/lib/clinical/time-dimension/date-semantics-invariants.test.ts (baseline known-reds))",
}
ON_MAIN = ("blocked", "BLOCKED(environment)", "BLOCKED(environment) — unit: already-red-on-main "
           "(scripts/__tests__/gen-member-allowlist.test.ts fail(s) at merge-base a6ee6cf too — already red on main, "
           "not this route's change (merge-base a6ee6cf run of 1 file(s) in 4.2s — red there too: "
           "scripts/__tests__/gen-member-allowlist.test.ts; green there: none); off the known-red list (x))")
PASS = ("passed", "PASS", None)


def _err(files="src/a.test.ts", base="a6ee6cf", tail="; already-red check: merge-base a6ee6cf run of 1 file(s) in "
                                                     "1.0s — red there too: none; green there: x (baseline known-reds))"):
    return f"FAIL(product) — unit: regression (unit suite REGRESSED against merge-base {base} — newly-failing file(s): " \
           f"{files}{tail}"


def git(repo, *a):
    return subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True, check=True).stdout.strip()


class Q:
    """A daemon over a scratch queue (as tests/test_queue_park_red.py); each fired route answers from `script`, writes
    `logs[batch]` (or a FINAL STATUS line) and records itself in state.json the way `orchestrator.py run` does."""

    def __init__(self, tmp_path, monkeypatch):
        self.tmp = tmp_path
        self.orch = tmp_path / "orch"
        (self.orch / "state").mkdir(parents=True)
        self.queue = self.orch / "queue"
        self.queue.mkdir()
        self.repo = tmp_path / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "config", "user.name", "t")
        git(self.repo, "config", "user.email", "t@t")
        git(self.repo, "commit", "-q", "--allow-empty", "-m", "base")
        self.cfg = tmp_path / "repos.yaml"
        self.cfg.write_text(yaml.safe_dump({"repos": {
            "cmp": {"project_dir": str(self.repo), "branch_prefix": "orch-mp", "merge_target": "main"},
            "scan": {"project_dir": str(self.repo), "branch_prefix": "orch-s", "merge_target": "main",
                     "safety_scan_globs": ["*allowlist*"]}}}))
        for name, val in (("ORCH_DIR", self.orch), ("QUEUE_DIR", self.queue), ("QUEUE_DONE", self.queue / "done"),
                          ("QUEUE_FAILED", self.queue / "failed"), ("QUEUE_STATE", tmp_path / "queue-state.json"),
                          ("REPOS_CONFIG", self.cfg), ("LOG_DIR", tmp_path / "logs")):
            monkeypatch.setattr(queue_daemon, name, val)
        monkeypatch.setattr(queue_daemon, "full_gate_schedule", lambda: {})
        monkeypatch.setattr(queue_daemon.admission, "admit", lambda *a, **k: (True, "admitted"))
        monkeypatch.setattr(queue_daemon.admission, "release", lambda *a, **k: None)
        monkeypatch.setenv(executor_auth.PROBE_VAR, "off")
        monkeypatch.delenv(queue_daemon.PARK_ENV, raising=False)
        monkeypatch.delenv(queue_daemon.SAFETY_PARK_ENV, raising=False)
        monkeypatch.delenv(owner_alert.OFF_VAR, raising=False)
        monkeypatch.setenv(owner_alert.DIR_VAR, str(tmp_path / "owner-alerts"))
        self.script, self.logs, self.fired = {}, {}, []
        d = self.d = queue_daemon.QueueDaemon()
        d.start_running = True
        d.config.update(cooldown_seconds=0, stop_on_failure=True)
        d._run_route = self._route
        monkeypatch.setattr(queue_daemon, "time", types.SimpleNamespace(sleep=lambda s: setattr(d, "status", "stopped")))

    def brief(self, stem, allowed=("src/a.ts",), repo="cmp", extra=""):
        files = "".join(f"- `{p}`\n" for p in (allowed or ()))
        body = (f"#!queue repo={repo}\n# {stem}\n{extra}" +
                (f"\n## A2 · ALLOWED FILES\n{files}" if allowed is not None else "") + "\n## STOP\n(a)\n")
        p = self.queue / f"{Path(stem).stem}.md"
        p.write_text(body)
        return p

    def _route(self, cmd, batch_name, log_path):
        self.fired.append(batch_name)
        status, gate, error = self.script.get(batch_name, PASS)
        Path(log_path).parent.mkdir(parents=True, exist_ok=True)
        Path(log_path).write_text(self.logs.get(batch_name) or f"🏁 FINAL STATUS: {status} | gate: {gate}\n")
        state = self.orch / "state.json"
        data = json.loads(state.read_text()) if state.exists() else {"completed": [], "failed": [], "stopped": []}
        key = {"passed": "completed", "stopped": "stopped"}.get(status, "failed")
        data[key].append({"batch_file": batch_name, "status": status, "started": datetime.now().isoformat(),
                          "gate_outcome": gate, "error": error, "exit_code": 0})
        state.write_text(json.dumps(data))
        return {"passed": 0, "stopped": 5}.get(status, 1)

    def run(self):
        self.d.run_loop()
        return self.d

    def at(self, *parts):
        return (self.queue.joinpath(*parts)).exists()

    def alerts(self):
        d = self.tmp / "owner-alerts"
        return [json.loads(p.read_text()) for p in sorted(d.glob("*.json"))] if d.is_dir() else []

    def safety_alerts(self):
        return [a for a in self.alerts() if a.get("kind") == queue_daemon.SAFETY_PARK_KIND]


@pytest.fixture
def q(tmp_path, monkeypatch):
    return Q(tmp_path, monkeypatch)


def judge(error, status="failed", gate="FAIL(product)", repo=None, **extra):
    return queue_daemon.safety_red_judgement({"status": status, "gate_outcome": gate, "error": error, **extra}, repo)


# ── SP-1 · this morning's RWQ1 red, replayed → parked; the queue keeps firing; never silent ───────────────────────
def test_sp1_rwq1_replay_parks_and_the_queue_keeps_firing(q, capsys):
    q.brief(RWQ1, ["docs/portal-read-map.md", "src/lib/release/wait.ts"])
    q.brief("00psv6m-portal-messages-v5-bundle-1", ["src/pages/portal/Messages.tsx"])
    q.brief("00psv6v-portal-visits-v5-bundle-1", ["src/pages/portal/Visits.tsx"])
    q.script[RWQ1] = RWQ1_REC
    q.logs[RWQ1] = RWQ1_LOG
    d = q.run()
    out = capsys.readouterr().out
    assert q.fired == [RWQ1, "00psv6m-portal-messages-v5-bundle-1.md", "00psv6v-portal-visits-v5-bundle-1.md"], q.fired
    assert d.paused_reason is None, d.paused_reason
    assert q.at("held", "parked", RWQ1) and not q.at("failed", RWQ1)
    reason = (q.queue / "held" / "parked" / "0000000rwq1-clinician-wait-release-bundle-1.reason").read_text()
    assert f"{RWQ1}: SAFETY-tier route PARKED (QS-1) after a route-caused FAIL(product)" in reason
    assert "scripts/__tests__/gen-member-allowlist.test.ts newly failing against merge-base a6ee6cf" in reason
    assert "red there too: none" in reason and 'George 2026-12-18 08:19 ET "Yes"' in reason
    assert "orch-mp-0000000rwq1-clinician-wait-release-bundle-1 is kept" in reason and "(RA-5)" in reason
    assert "⚠ SAFETY-tier route PARKED (QS-1): route-caused" in out and "not parked" not in out
    assert d.failed[0]["red"] == "product" and d.failed[0]["safety_park"].startswith("route-caused")
    (a,) = q.alerts()                     # the only alert: no George-only stop was pushed
    assert a["kind"] == "safety-parked" and a["text"].startswith(f"{RWQ1}: SAFETY-tier route PARKED (QS-1)")
    assert a["toast"] == owner_alert.RECORD_ONLY_TOAST


def test_sp1_rwq1_record_alone_is_route_caused():
    ok, why = judge(RWQ1_ERROR)
    assert ok, why
    assert why.startswith("route-caused: scripts/__tests__/gen-member-allowlist.test.ts newly failing against "
                          "merge-base a6ee6cf, green there")


# ── SP-2 · the three earlier SAFETY reds on record would have parked too ──────────────────────────────────────────
@pytest.mark.parametrize("name", sorted(EARLIER))
def test_sp2_the_earlier_safety_reds_are_route_caused(name):
    ok, why = judge(EARLIER[name])
    assert ok, (name, why)


# ── SP-3 · red on main keeps the pause ────────────────────────────────────────────────────────────────────────────
def test_sp3_red_on_main_pauses_and_is_not_parked(q, capsys):
    q.brief(RWQ1, ["docs/portal-read-map.md"])
    q.brief("00psv6m-portal-messages-v5-bundle-1", ["src/pages/portal/Messages.tsx"])
    q.script[RWQ1] = ON_MAIN
    d = q.run()
    assert q.fired == [RWQ1] and d.paused_reason == f"red-on-main:{RWQ1}"
    assert q.at("failed", RWQ1) and not q.at("held", "parked", RWQ1) and q.at("00psv6m-portal-messages-v5-bundle-1.md")
    assert "main is red" in capsys.readouterr().out and not q.safety_alerts()


def test_sp3_a_regression_also_red_at_the_merge_base_pauses(q):
    err = _err(files="src/a.test.ts, src/b.test.ts", tail="; already-red check: merge-base a6ee6cf run of 2 file(s) in "
               "2.0s — red there too: src/b.test.ts; green there: src/a.test.ts (baseline known-reds))")
    ok, why = judge(err)
    assert not ok and "main is red" in why and "src/b.test.ts" in why
    q.brief("0000000x1-s", ["src/a.ts"])
    q.brief("00y-next", ["src/y.ts"])
    q.script["0000000x1-s.md"] = ("failed", "FAIL(product)", err)
    d = q.run()
    assert q.fired == ["0000000x1-s.md"] and d.paused_reason == "safety-red:0000000x1-s.md"
    assert q.at("failed", "0000000x1-s.md") and d.failed[0]["safety_park"] == why


# ── SP-4 · a failed safety scan keeps the stop ────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("scan", ["src/lib/tasks/__tests__/safety-status-writers-guard.test.ts",
                                  "src/components/encounter/rooming/__tests__/before-this-visit.test.tsx",
                                  "src/components/encounter/rooming/__tests__/rooming-tied-responses.test.tsx",
                                  "src/lib/crisis/__tests__/crisis-check.test.ts",
                                  "src/components/healthspan/HardStopSignals.test.tsx",
                                  "src/lib/cds/__tests__/interrupt-floor-guard.test.ts"])
def test_sp4_a_safety_scan_red_stops(q, scan):
    ok, why = judge(_err(files=f"src/a.test.ts, {scan}"))
    assert not ok and why == f"a safety scan failed: {scan}"
    q.brief("0000000x2-s", ["src/a.ts"])
    q.brief("00y-next", ["src/y.ts"])
    q.script["0000000x2-s.md"] = ("failed", "FAIL(product)", _err(files=scan))
    d = q.run()
    assert q.fired == ["0000000x2-s.md"] and d.paused_reason == "safety-red:0000000x2-s.md"
    assert not q.at("held", "parked", "0000000x2-s.md") and not q.safety_alerts()


def test_sp4_repo_safety_scan_globs_are_read(q):
    assert judge(RWQ1_ERROR, repo="cmp")[0] is True
    ok, why = judge(RWQ1_ERROR, repo="scan")
    assert not ok and why == "a safety scan failed: scripts/__tests__/gen-member-allowlist.test.ts"
    assert "*allowlist*" in queue_daemon.safety_scan_globs("scan") and "*allowlist*" not in queue_daemon.safety_scan_globs("cmp")


# ── SP-5 · a verdict that cannot be read, or is not a merge-base unit regression, keeps the stop ─────────────────
@pytest.mark.parametrize("error,says", [
    ("FAIL(product) — unit: regression (newly-failing file(s): src/a.test.ts)", "names no merge base"),
    ("FAIL(product) — sit: exit 1 (no F-20 environment signal in gate output (3 failed assertions); confirmed failing "
     "alone: sit/integration/x.test.ts — product verdict stands)", "the sit gate's FAIL(product) is not a unit regression"),
    ("FAIL(product) — build: exit 2 (no F-20 environment signal in gate output — product verdict stands)",
     "the build gate's"),
    ("FAIL(product) — lint: lint (2 errors in src/a.ts)", "the lint gate's"),
    (_err(tail="; 1 failures vs baseline 0 (baseline known-reds))"), "no already-red check"),
    (_err(tail=" (baseline unmeasurable))"), "no already-red check"),
    ("FAIL(product) — unit: regression (unit suite REGRESSED against merge-base a6ee6cf — count rose from 1 to 2 with no "
     "newly-failing file (baseline measured))", "names no newly-failing file or test"),
    ("FAIL(product) — build: exit -1 (no F-20 environment signal in gate output — product verdict stands)", "killed"),
    ("", "is not a unit regression"),
])
def test_sp5_unreadable_or_unshown_keeps_the_stop(error, says):
    ok, why = judge(error)
    assert not ok and says in why, why


def test_sp5_a_tests_level_regression_measured_at_the_base_parks():
    err = ("FAIL(product) — unit: regression (unit suite REGRESSED against merge-base a6ee6cf — count rose from 1 to 2 "
           "with no newly-failing file; still failing alone: src/a.test.ts > adds one (baseline measured))")
    ok, why = judge(err)
    assert ok and why.startswith("route-caused: src/a.test.ts newly failing"), why


@pytest.mark.parametrize("record", [None, {"status": "failed", "gate_outcome": "FAIL(product)", "error": RWQ1_ERROR,
                                           "tampered": "moved"},
                                    {"status": "blocked", "gate_outcome": "FAIL(product)", "error": RWQ1_ERROR}])
def test_sp5_no_record_tampered_or_not_failed_is_not_route_caused(record):
    assert queue_daemon.safety_red_judgement(record)[0] is False


def test_sp5_no_record_at_all_stops_as_george_only(q):
    q.brief("0000000x3-s", ["src/a.ts"])
    q.brief("00y-next", ["src/y.ts"])
    q.d._run_route = lambda c, b, l: (q.fired.append(b), 1)[1]      # no state.json record at all
    d = q.run()
    assert q.fired == ["0000000x3-s.md"] and d.paused_reason == "stop-on-failure:0000000x3-s.md"
    assert queue_daemon.owner_stop(d.paused_reason) == "a SAFETY-tier red (D-S7CORE55-50)"


def test_sp5_a_short_unit_verdict_stops_as_before(q, capsys):
    q.brief("0000000729-s", ["src/crisis.ts"])
    q.brief("000000731-l", ["src/l.ts"])
    q.script["0000000729-s.md"] = ("failed", "FAIL(product)",
                                   "FAIL(product) — unit: regression (newly-failing file(s): src/a.test.ts)")
    d = q.run()
    assert q.fired == ["0000000729-s.md"] and d.paused_reason == "safety-red:0000000729-s.md"
    out = capsys.readouterr().out
    assert "FAIL(product) on a SAFETY-tier brief — not parked; the queue stops" in out
    assert "QS-1 not parked: the unit verdict names no merge base" in out


# ── SP-6 · the kill switch puts the old stop back ────────────────────────────────────────────────────────────────
def test_sp6_env_kill_switch(q, monkeypatch, capsys):
    monkeypatch.setenv(queue_daemon.SAFETY_PARK_ENV, "off")
    q.brief(RWQ1, ["docs/portal-read-map.md"])
    q.brief("00y-next", ["src/y.ts"])
    q.script[RWQ1] = RWQ1_REC
    d = q.run()
    assert q.fired == [RWQ1] and d.paused_reason == f"safety-red:{RWQ1}" and q.at("failed", RWQ1)
    assert "QS-1 not parked: the QS-1 park is off (ORCH_SAFETY_PARK=off)" in capsys.readouterr().out
    assert not q.safety_alerts()


def test_sp6_state_file_kill_switch_read_at_each_red(q):
    off = q.orch / "state" / queue_daemon.SAFETY_PARK_OFF_FILE
    off.write_text("George: off\n")
    assert queue_daemon.safety_park_off() == f"{off} exists"
    q.brief(RWQ1, ["docs/portal-read-map.md"])
    q.brief("00y-next", ["src/y.ts"])
    q.script[RWQ1] = RWQ1_REC
    d = q.run()
    assert d.paused_reason == f"safety-red:{RWQ1}" and q.at("failed", RWQ1)
    off.unlink()
    assert queue_daemon.safety_park_off() is None


def test_sp6_control_the_old_park_kill_switch_still_stops_every_red(q, monkeypatch):
    monkeypatch.setenv(queue_daemon.PARK_ENV, "off")
    q.brief(RWQ1, ["docs/portal-read-map.md"])
    q.script[RWQ1] = RWQ1_REC
    assert q.run().paused_reason == f"stop-on-failure:{RWQ1}"


# ── SP-7 · a parked SAFETY red counts toward two product reds in a row ───────────────────────────────────────────
def test_sp7_two_product_reds_in_a_row_with_a_parked_safety_red(q, capsys):
    q.brief(RWQ1, ["docs/portal-read-map.md"])
    q.brief("00a-red", ["src/a.ts"])
    q.brief("00b-next", ["src/b.ts"])
    q.script.update({RWQ1: RWQ1_REC, "00a-red.md": ("failed", "FAIL(product)", _err())})
    d = q.run()
    assert q.fired == [RWQ1, "00a-red.md"] and d.paused_reason == f"two-product-reds:{RWQ1},00a-red.md"
    assert q.at("held", "parked", RWQ1) and q.at("held", "parked", "00a-red.md") and q.at("00b-next.md")
    assert "two product reds in a row" in capsys.readouterr().out


# ── SP-8 · H-2: a parked SAFETY route is a failed attempt; a third fire is refused ───────────────────────────────
def test_sp8_a_parked_safety_route_counts_toward_h2(q, monkeypatch):
    monkeypatch.setattr(prefire, "QUEUE_DIR", q.queue)
    monkeypatch.delenv(prefire.REFIRE_ENV, raising=False)
    kan = "## Kanban: SCP_Kanban row 1999 SAFETY-X-1\n"
    q.brief("0000000sx1-safety-x-1", ["src/a.ts"], extra=kan)
    q.script["0000000sx1-safety-x-1.md"] = ("failed", "FAIL(product)", _err())
    q.run()
    assert q.at("held", "parked", "0000000sx1-safety-x-1.md")
    third = q.tmp / "0000000sx1r2-safety-x-1r2.md"
    third.write_text("#!queue repo=cmp\n" + kan)
    assert prefire.failed_attempts(third) == {"1999": ["0000000sx1-safety-x-1 (parked red, queue/held/parked/)"]}
    assert prefire.refire_problems(third) == []
    second = q.queue / "held" / "parked" / "0000000sx1q-safety-x-1q.md"
    second.write_text("#!queue repo=cmp\n" + kan)
    (line,) = prefire.refire_problems(third)
    assert line.startswith("REFIRE ❌ Kanban row(s) 1999 already have 2 failed attempts")


# ── SP-9 · status names the parked SAFETY route ──────────────────────────────────────────────────────────────────
def test_sp9_status_line_one_leads_with_the_safety_alert(q, capsys):
    q.brief(RWQ1, ["docs/portal-read-map.md"])
    q.brief("00a-ok", ["src/a.ts"])
    q.brief("00b-red", ["src/b.ts"])
    q.script.update({RWQ1: RWQ1_REC, "00b-red.md": ("failed", "FAIL(product)", _err())})
    q.run()
    st = q.d.get_status()
    assert st["safety_parked"] == [RWQ1] and {p["file"] for p in st["parked"]} == {RWQ1, "00b-red.md"}
    capsys.readouterr()
    assert queue_daemon.main(["status"]) in (0, None)
    line1 = capsys.readouterr().out.splitlines()[0]
    assert line1.startswith(f"⚠ SAFETY route parked (QS-1): {RWQ1} — route-caused red, nothing merged, the queue keeps "
                            f"firing"), line1
    assert f"🅿 parked in queue/held/parked/: {RWQ1}, 00b-red.md" in line1
    assert queue_daemon.main(["status", "--json"]) in (0, None)
    out = capsys.readouterr().out
    assert json.loads(out[out.index("{"):])["safety_parked"] == [RWQ1]


def test_sp9_no_line_when_only_a_non_safety_brief_is_parked():
    assert queue_daemon.safety_parked_line(queue_daemon.safety_parked_files([{"file": "00b-red.md"},
                                                                              {"file": "00000000x-eight.md"}])) == ""


# ── SP-10 · qstat.sh names it ────────────────────────────────────────────────────────────────────────────────────
def test_sp10_qstat_names_the_parked_safety_route(tmp_path):
    orch = tmp_path / "spectricom-orchestrator"
    tray = orch / "queue" / "held" / "parked"
    tray.mkdir(parents=True)
    (orch / "state").mkdir()
    (orch / "config").mkdir()
    (orch / "config" / "repos.yaml").write_text(yaml.safe_dump({"repos": {}}))
    (orch / "queue-state.json").write_text(json.dumps({"daemon_status": "running", "pid": os.getpid()}))
    (tray / RWQ1).write_text("#!queue repo=cmp\n")
    (tray / RWQ1.replace(".md", ".reason")).write_text(f"2026-12-18T06:02:31 {RWQ1}: SAFETY-tier route PARKED (QS-1) "
                                                        f"after a route-caused FAIL(product) — x\n")
    (tray / "701-a.md").write_text("#!queue repo=cmp\n")
    (tray / "701-a.reason").write_text("2026-11-17T01:00:00 701-a.md: PARKED after FAIL(product) — unit: regression\n")
    root = Path(__file__).resolve().parents[1]
    r = subprocess.run(["bash", str(root / "qstat.sh")], capture_output=True, text=True, timeout=60,
                       env={**os.environ, "HOME": str(tmp_path)})
    out = r.stdout + r.stderr
    assert f"⚠ SAFETY PARKED {RWQ1} | route-caused red, nothing merged, the queue keeps firing" in out, out
    assert f"🅿 PARKED {RWQ1}" not in out
    assert "🅿 PARKED 701-a.md | waiting for George | 2026-11-17T01:00:00 701-a.md: PARKED after FAIL(product)" in out


# ── SP-11 · a brief sharing its ALLOWED paths still waits ────────────────────────────────────────────────────────
def test_sp11_a_brief_sharing_the_parked_safety_paths_waits(q, capsys):
    q.brief(RWQ1, ["docs/portal-read-map.md", "src/lib/release/wait.ts"])
    q.brief("00sharer-release-wait", ["src/lib/release/wait.ts"])
    q.brief("00z-free", ["src/z.ts"])
    q.script[RWQ1] = RWQ1_REC
    d = q.run()
    assert q.fired == [RWQ1, "00z-free.md"] and d.paused_reason is None
    assert q.at("00sharer-release-wait.md")
    assert f"shares src/lib/release/wait.ts with parked {RWQ1}" in capsys.readouterr().out


# ── SP-12 · the alert kind is a Gemma step: recorded, never toasted ──────────────────────────────────────────────
def test_sp12_the_alert_kind_is_record_only():
    assert queue_daemon.SAFETY_PARK_KIND in owner_alert.KINDS
    assert queue_daemon.SAFETY_PARK_KIND in owner_alert.RECORD_ONLY_KINDS
