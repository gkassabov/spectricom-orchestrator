"""[PILOT-REFRESH-1] scripts/pilot_refresh.py — rebuild the SYNTHETIC pilot (:3006 / :8116 / its daemon, Project
fac84705) to a clinical-mp sha in a new tree, switch the 3 pilot units with a health check, roll back on a failed check.
George 2026-12-07 14:37 ET on O-1: "every other day or on demand". Everything runs in tmp_path: fake unit files, fake
trees, a fake Host (no subprocess, no systemctl, no HTTP, no git) — never the live pilot, units, queue or state.

  R-1  plan / run --dry-run: reads only — no build, no systemctl, no state written
  R-2  run on demand: build → switch → health PASS → units name the new sha, backups kept, state PASS
  R-3  health check fails (build-info stays old) → rolled back at once: units restored, pilot back on the old sha
  R-4  `rollback` after a PASS switch puts the old build back and health-checks it
  R-5  --scheduled on a red (NEW FAILURES) or BLOCKED nightly → exit 3, nothing built
  R-6  --scheduled with no nightly today → exit 3
  R-7  a tester FREEZE marker → exit 3, nothing built
  R-8  a STOP marker (orchestrator STOP or ~/_eos/<session>/STOP) → exit 3
  R-9  a route gating, or a full gate running → exit 3
  R-10 every other day: a scheduled refresh yesterday → skip; two days ago → runs, and builds the nightly's sha
  R-11 a pilot unit whose live line names Dr K's :3002 / 824403cc → refused, nothing restarted
  R-12 a tree dir that is not a finished pilot-refresh build is never overwritten
  R-13 target == running build → UP TO DATE, nothing built
  R-14 another refresh holds the lock → exit 4
  R-15 a daemon module-resolve error in the new log lines → health FAIL → rolled back
  R-16 status --json: the pilot's sha, the last refresh and its outcome
"""
import fcntl
import json
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import pilot_refresh as pr  # noqa: E402

OLD = "a" * 40
NEW = "b" * 40
NOW = datetime(2026, 12, 9, 3, 40, 0)
CID = "pilot-client-id-0001"
LIVE_CID = "project1-client-id-9999"


def unit_text(sha, port, extra=""):
    return (f"# comment: never :3002/:8112\n[Service]\nWorkingDirectory=/x/scp-review/pilot-{sha}\n"
            f"Environment=BFF_PORT=8116\nExecStart=/n/npx vite preview --port {port} --strictPort\n{extra}")


@pytest.fixture
def lab(tmp_path, monkeypatch):
    # the post-switch checks (the scripted T1 journey, PILOT-T1-JOURNEY-1) are stubbed PASS here; R-17 stubs a FAIL
    monkeypatch.setattr(pr, "post_switch_checks", lambda cfg, host, sha, args, log: {"outcome": "PASS",
                                                                                        "summary": "T1 PASS (stub)"})
    orch = tmp_path / "spectricom-orchestrator"
    (orch / "state").mkdir(parents=True)
    (orch / "queue-state.json").write_text(json.dumps({"daemon_status": "running", "current_batch": None}))
    monkeypatch.setattr(pr, "ORCH_DIR", orch)
    trees, dtrees, units = tmp_path / "scp-review", tmp_path / "sca-agentic", tmp_path / "units"
    repo = tmp_path / "clinical-mp"
    for p in (trees, dtrees, units, repo):
        p.mkdir()
    (repo / ".env").write_text(f"VITE_MEDPLUM_CLIENT_ID={LIVE_CID}\n")
    old = trees / f"pilot-{OLD}"
    (old / "dist").mkdir(parents=True)
    (old / ".env").write_text(f"VITE_MEDPLUM_CLIENT_ID={CID}\nSECRET=never-printed\n")
    (old / "dist" / "build-info.json").write_text(json.dumps({"sha": OLD}))
    (dtrees / OLD / ".state").mkdir(parents=True)
    (dtrees / OLD / ".state" / "cursor.json").write_text("{}")
    (units / "spectricom-pilot-app.service").write_text(unit_text(OLD, 3006).replace("pilot-" + OLD, f"pilot-{OLD}")
                                                        .replace("/x/scp-review", str(trees)))
    (units / "spectricom-pilot-bff.service").write_text(unit_text(OLD, 8116).replace("/x/scp-review", str(trees)))
    (units / "spectricom-pilot-daemon.service").write_text("[Service]\nExecStart=/p/p2-daemon.sh\n")
    script = tmp_path / "p2-daemon.sh"
    script.write_text(f"#!/bin/bash\n# tree {OLD[:8]}\ncd {dtrees}/{OLD}\nexec npx tsx src/daemon/agentic-daemon.ts\n")
    dlog = tmp_path / "p2-daemon.log"
    dlog.write_text("old line\n")
    cfg = pr.config({"repo": str(repo), "trees_dir": str(trees), "daemon_trees_dir": str(dtrees),
                     "units_dir": str(units), "daemon_script": str(script), "daemon_log": str(dlog),
                     "heavy_lock": str(tmp_path / "heavy.lock"), "freeze_markers": [str(trees / "FREEZE")],
                     "verify_wait_s": 4, "daemon_wait_s": 4})
    return {"orch": orch, "trees": trees, "dtrees": dtrees, "units": units, "repo": repo, "script": script,
            "dlog": dlog, "cfg": cfg, "tmp": tmp_path}


class FakeHost(pr.Host):
    """Plays git, tar, npm, systemctl, the pilot's HTTP and its daemon log. `serves` follows the app unit's tree."""

    def __init__(self, lab, main=NEW, broken_build_info=False, daemon_error=False, bff_code="401"):
        self.lab, self.main, self.calls = lab, main, []
        self.broken_build_info, self.daemon_error, self.bff_code = broken_build_info, daemon_error, bff_code
        self.serves = OLD

    def run(self, argv, cwd=None, env=None, timeout=None, stdout=None):
        self.calls.append(list(argv))
        ok = lambda out="": subprocess.CompletedProcess(argv, 0, out, None)   # noqa: E731
        if argv[:2] == ["pgrep", "-f"]:
            return subprocess.CompletedProcess(argv, 1, "", None)
        if argv[0] == "git" and "rev-parse" in argv:
            ref = argv[-1].split("^")[0]
            return ok((self.main if ref == "main" else ref) + "\n")
        if argv[0] == "bash" and "archive" in argv[2]:
            dest = Path(argv[-1])
            (dest / "src" / "daemon").mkdir(parents=True, exist_ok=True)
            (dest / "src" / "daemon" / "agentic-daemon.ts").write_text("//")
            return ok()
        if argv[0] == "flock":
            d, sha = Path(argv[-2]), argv[-1]
            (d / "dist").mkdir(exist_ok=True)
            (d / "node_modules").mkdir(exist_ok=True)
            (d / "dist" / "build-info.json").write_text(json.dumps({"sha": sha}))
            (d / "dist" / "app.js").write_text(f'const c="{CID}";')
            return ok()
        if argv[:2] == ["systemctl", "--user"]:
            if argv[2] == "restart" and argv[3] == "spectricom-pilot-app.service":
                self.serves = pr.current_sha(self.lab["cfg"])
            if argv[2] == "restart" and argv[3] == "spectricom-pilot-daemon.service":
                with open(self.lab["dlog"], "a") as f:
                    f.write("[agentic-daemon] Cycle: 0 open patient thread(s) to triage.\n")
                    if self.daemon_error and self.serves == NEW:
                        f.write("Error: Could not resolve './missing'\n")
            return ok()
        raise AssertionError(f"unexpected command {argv}")

    def http_code(self, url):
        if url.endswith("/bff/auth/me"):
            return self.bff_code if self.serves == NEW else "401"
        return "200"

    def http_json(self, url):
        if self.broken_build_info and self.serves == NEW:
            return {"sha": OLD}
        return {"sha": self.serves}

    def sleep(self, s):
        pass

    def now(self):
        return NOW


def nightly(lab, outcome="PASS", day=NOW, sha=NEW, trigger="nightly"):
    (lab["orch"] / "state" / "full-gate-clinical-mp.json").write_text(json.dumps({
        "repo": "clinical-mp", "sha": sha, "trigger": trigger, "outcome": outcome,
        "started_at": day.replace(hour=2, minute=30).isoformat(), "finished_at": day.replace(hour=3).isoformat()}))


def run(lab, host, *argv):
    return pr.main(list(argv), host=host, cfg=lab["cfg"])


def state(lab):
    return json.loads((lab["orch"] / "state" / "pilot-refresh.json").read_text())


def systemctl_calls(host):
    return [c for c in host.calls if c[0] == "systemctl"]


def builds(host):
    return [c for c in host.calls if c[0] == "flock"]


def test_r1_plan_and_dry_run_read_only(lab):
    for argv in (["plan"], ["run", "--dry-run"]):
        h = FakeHost(lab)
        assert run(lab, h, *argv) == 0
        assert not systemctl_calls(h) and not builds(h), h.calls
        assert not (lab["orch"] / "state" / "pilot-refresh.json").exists()
        assert not (lab["trees"] / f"pilot-{NEW}").exists()
    assert pr.current_sha(lab["cfg"]) == OLD


def test_r2_run_on_demand_happy_path(lab, capsys):
    h = FakeHost(lab)
    assert run(lab, h, "run") == 0
    assert pr.current_sha(lab["cfg"]) == NEW
    assert NEW in (lab["units"] / "spectricom-pilot-bff.service").read_text()
    assert f"{lab['dtrees']}/{NEW}" in lab["script"].read_text() and f"tree {NEW[:8]}" in lab["script"].read_text()
    d = lab["trees"] / f"pilot-{NEW}"
    assert (d / ".pilot-refresh-built").exists() and oct((d / ".env").stat().st_mode)[-3:] == "600"
    assert (lab["dtrees"] / NEW / "node_modules").is_symlink()
    assert (lab["dtrees"] / NEW / ".state" / "cursor.json").exists()
    st = state(lab)
    assert st["last"]["outcome"] == "PASS" and st["pilot_sha"] == NEW and st["previous_sha"] == OLD
    bk = Path(st["switch"]["backup"])
    assert OLD in (bk / "spectricom-pilot-app.service").read_text()
    restarts = [c[3] for c in systemctl_calls(h) if c[2] == "restart"]
    assert restarts == ["spectricom-pilot-bff.service", "spectricom-pilot-app.service",
                        "spectricom-pilot-daemon.service"]
    out = capsys.readouterr().out
    assert "PILOT-REFRESH PASS" in out and "never-printed" not in out
    assert not (lab["orch"] / "state" / "pilot-refresh-running.json").exists()


def test_r3_failed_health_check_rolls_back(lab):
    h = FakeHost(lab, broken_build_info=True)
    assert run(lab, h, "run") == 1
    assert pr.current_sha(lab["cfg"]) == OLD
    assert OLD in lab["script"].read_text() and NEW not in lab["script"].read_text()
    st = state(lab)
    assert st["last"]["outcome"] == "ROLLED BACK" and st["pilot_sha"] == OLD and st["last_rollback"]["ok"] is True
    assert len([c for c in systemctl_calls(h) if c[2] == "restart"]) == 6


def test_r4_rollback_command(lab):
    h = FakeHost(lab)
    assert run(lab, h, "run") == 0 and pr.current_sha(lab["cfg"]) == NEW
    assert run(lab, h, "rollback") == 0
    assert pr.current_sha(lab["cfg"]) == OLD and h.serves == OLD
    assert state(lab)["last_rollback"]["to"] == OLD


@pytest.mark.parametrize("outcome", ["NEW FAILURES", "BLOCKED"])
def test_r5_scheduled_never_on_red_or_blocked_nightly(lab, outcome):
    nightly(lab, outcome=outcome)
    h = FakeHost(lab)
    assert run(lab, h, "run", "--scheduled") == 3
    assert not builds(h) and not systemctl_calls(h)
    assert "never refresh on a red or blocked nightly" in state(lab)["last"]["detail"]


def test_r6_scheduled_needs_tonights_nightly(lab):
    nightly(lab, day=NOW - timedelta(days=1))
    h = FakeHost(lab)
    assert run(lab, h, "run", "--scheduled") == 3 and not builds(h)
    assert "no nightly full gate today" in state(lab)["last"]["detail"]


def test_r7_freeze_marker(lab):
    (lab["trees"] / "FREEZE").write_text("")
    h = FakeHost(lab)
    assert run(lab, h, "run") == 3 and not builds(h)
    assert "FREEZE" in state(lab)["last"]["detail"]


@pytest.mark.parametrize("where", ["orch", "session"])
def test_r8_stop_marker(lab, where):
    if where == "orch":
        (lab["orch"] / "STOP").write_text("")
    else:
        (lab["tmp"] / "_eos" / "s7core76").mkdir(parents=True)
        (lab["tmp"] / "_eos" / "s7core76" / "STOP").write_text("")
    h = FakeHost(lab)
    assert run(lab, h, "run") == 3 and not builds(h)
    assert "STOP marker" in state(lab)["last"]["detail"]


@pytest.mark.parametrize("q", [{"current_batch": {"file": "0001-x.md"}}, {"full_gate_running": {"repo": "clinical-mp"}}])
def test_r9_route_gating_or_full_gate_running(lab, q):
    (lab["orch"] / "queue-state.json").write_text(json.dumps({"daemon_status": "running", **q}))
    h = FakeHost(lab)
    assert run(lab, h, "run") == 3 and not builds(h)


def test_r10_every_other_day(lab):
    nightly(lab, sha=NEW)
    pr.write_json(lab["orch"] / "state" / "pilot-refresh.json", {"last_scheduled_day": "2026-12-08"})
    h = FakeHost(lab, main="c" * 40)
    assert run(lab, h, "run", "--scheduled") == 3 and not builds(h)
    assert "every 2 days" in state(lab)["last"]["detail"]
    pr.write_json(lab["orch"] / "state" / "pilot-refresh.json", {"last_scheduled_day": "2026-12-07"})
    h = FakeHost(lab, main="c" * 40)
    assert run(lab, h, "run", "--scheduled") == 0
    assert pr.current_sha(lab["cfg"]) == NEW       # the sha the nightly passed, not main
    assert state(lab)["last_scheduled_day"] == "2026-12-09"


def test_r11_forbidden_unit_line_refused(lab):
    f = lab["units"] / "spectricom-pilot-bff.service"
    f.write_text(f.read_text() + "Environment=BFF_ALLOWED_ORIGIN=http://localhost:3002\n")
    h = FakeHost(lab)
    assert run(lab, h, "plan") == 2
    assert run(lab, h, "run") == 2
    assert not systemctl_calls(h) and not builds(h) and pr.current_sha(lab["cfg"]) == OLD
    assert state(lab)["last"]["outcome"] == "REFUSED" and ":3002" in state(lab)["last"]["detail"]


def test_r12_foreign_tree_never_overwritten(lab):
    (lab["trees"] / f"pilot-{NEW}").mkdir()
    (lab["trees"] / f"pilot-{NEW}" / "keep.txt").write_text("someone's")
    h = FakeHost(lab)
    assert run(lab, h, "run") == 1
    assert (lab["trees"] / f"pilot-{NEW}" / "keep.txt").read_text() == "someone's"
    assert state(lab)["last"]["outcome"] == "BUILD FAILED" and not systemctl_calls(h)


def test_r13_up_to_date(lab):
    h = FakeHost(lab, main=OLD)
    assert run(lab, h, "run") == 0 and not builds(h) and not systemctl_calls(h)
    assert state(lab)["last"]["outcome"] == "UP TO DATE"


def test_r14_lock_held(lab):
    p = lab["orch"] / "state" / "pilot-refresh.lock"
    with open(p, "w") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        h = FakeHost(lab)
        assert run(lab, h, "run") == 4 and not builds(h)


def test_r15_daemon_error_rolls_back(lab):
    h = FakeHost(lab, daemon_error=True)
    assert run(lab, h, "run") == 1
    assert pr.current_sha(lab["cfg"]) == OLD and state(lab)["last"]["outcome"] == "ROLLED BACK"


def test_r16_status_json(lab, capsys):
    h = FakeHost(lab)
    run(lab, h, "run")
    capsys.readouterr()
    assert run(lab, h, "status", "--json") == 0
    s = json.loads(capsys.readouterr().out)
    assert s["pilot_sha"] == NEW and s["last"]["outcome"] == "PASS" and s["previous_sha"] == OLD


def test_r17_post_switch_fail_rolls_back(lab, monkeypatch):
    monkeypatch.setattr(pr, "post_switch_checks", lambda cfg, host, sha, args, log: {
        "outcome": "FAIL", "summary": "T1 FAIL 3/10 steps (stub)"})
    h = FakeHost(lab)
    assert run(lab, h, "run") == 1
    assert pr.current_sha(lab["cfg"]) == OLD and h.serves == OLD
    st = state(lab)
    assert st["last"]["outcome"] == "ROLLED BACK" and st["last"]["t1"]["outcome"] == "FAIL"
    assert "T1 FAIL" in pr.summary_line(st["last"])
