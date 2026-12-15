"""[GATE-OVERLOAD-CLASSIFY-1] S7-CORE-85 Lane ORCH3 — repeat flakes came mostly from gate runs where 6–28 unrelated test
files failed at once on per-test timeouts under machine load (sit-archive/orchestrator-unit-log.json 2026-11-19…12-15:
40 route runs with 6+ newly-failing files, 39 timeout-dominated, 10 ended FAIL(product)). The unit gate now judges such
a run OVERLOADED — enough unrelated newly-failing files, mostly on a timeout line, AND load evidence (a SLOW /
IMPLAUSIBLE leg, or heavy.lock held by another process) — says it in one `🏋 overload:` line, writes it to the unit-log
entry and sit-archive/overload-runs.json. The judgement alone changes no verdict.
  OC-1  overload_judgement (pure): all three conditions; each one missing → not OVERLOADED, said; a file the branch
        changed is not unrelated; an unknown diff counts every file and says so
  OC-2  _leg_load_said: SLOW against the recorded history, nothing recorded; dormant history / an implausible leg
        (that verdict is _judge_leg's, read from the run's `.clock`) → None
  OC-3  _heavy_lock_holders: holders of THIS lock only, waiters and this process's own ancestry excluded; unreadable → ()
  OC-4  a route gate, OVERLOADED, re-run switch off (the default): today's FAIL(product) `regression`, the unit-log
        entry carries `overload`, one record (no request), the OVERLOADED line, the flakes are not noted in the ledger
  OC-5  not OVERLOADED (no load evidence): the unit-log entry has today's keys, no record, a `not overloaded` line
  OC-6  ORCH_OVERLOAD=off: no line, no record, no key; the verdict today's
  OC-7  a full gate: the state's unit leg carries `overload` only when OVERLOADED; its log line; a record; the verdict
        today's
All on tmp_path; the live archive is never read or written.
"""
import json
import logging
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

import orchestrator  # noqa: E402
from canon_assert import LegClocks  # noqa: E402
from tests.test_gate_cost import FullGate, vitest  # noqa: E402
from tests.test_unit_load_check import RouteRepo  # noqa: E402
from tests.test_unit_confirm_errors import GREEN, HEAD_KEYS  # noqa: E402

F = tuple(f"src/o/f{i}.test.ts" for i in range(7))
SLOW = "SLOW unit-branch Δwall 600.0s > 5 × median 100.0s; clocks agree"


def tblock(f: str, n: int, timeout: bool = True) -> str:
    line = "Error: Test timed out in 5000ms." if timeout else f"AssertionError: expected {n} to be {n + 1}"
    return f" FAIL  {f} > suite > case {n}\n{line}\n ❯ {f}:{10 + n}:7\n⎯⎯⎯⎯⎯⎯⎯[{n + 1}/9]⎯\n\n"


def out(files, timeouts=None, total_files=700) -> str:
    body = "".join(tblock(f, i, timeouts is None or f in timeouts) for i, f in enumerate(files))
    ff = len(files)
    return (body + f" Test Files  {ff} failed | {total_files - ff} passed ({total_files})\n"
            f"      Tests  {ff} failed | {3 * total_files - ff} passed ({3 * total_files})\n   Duration  61.0s\n")


def run_of(files, timeouts=None) -> "orchestrator.UnitSuiteRun":
    raw = out(files, timeouts)
    return orchestrator.UnitSuiteRun(ref="route", exit_code=1, failing_files=tuple(files),
                                     file_errors=orchestrator._unit_file_errors(raw),
                                     test_errors=orchestrator._unit_test_errors(raw))


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    for v in (orchestrator.OVERLOAD_VAR, orchestrator.OVERLOAD_RERUN_VAR):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setenv(orchestrator.HEAVY_LOCK_VAR, str(tmp_path / "no-heavy.lock"))


def slow_branch(monkeypatch):
    monkeypatch.setattr(orchestrator, "_leg_load_said",
                        lambda kind, clocks, archive, files=None: SLOW if kind == "unit-branch" else None)


def _runs(archive: Path) -> list:
    p = archive / orchestrator.OVERLOAD_RUNS_FILE
    return json.loads(p.read_text()) if p.exists() else []


def test_oc1_judgement():
    j = orchestrator.overload_judgement(F, run_of(F), (), ["branch leg " + SLOW])
    assert j["overloaded"] and j["files"] == 7 and j["unrelated"] == 7 and j["timeouts"] == 7 and j["share"] == 1.0
    assert "branch leg SLOW" in j["why"]
    few = orchestrator.overload_judgement(F[:5], run_of(F[:5]), (), ["x"])
    assert not few["overloaded"] and "5 unrelated newly-failing file(s) < 6" in few["why"]
    mixed = orchestrator.overload_judgement(F, run_of(F, timeouts=F[:4]), (), ["x"])
    assert not mixed["overloaded"] and "4 of 7 on a timeout line < 0.6" in mixed["why"]
    assert orchestrator.overload_judgement(F, run_of(F, timeouts=F[:5]), (), ["x"])["overloaded"]   # 5/7 ≥ 0.6
    calm = orchestrator.overload_judgement(F, run_of(F), (), [])
    assert not calm["overloaded"] and "no load evidence" in calm["why"]
    mine = orchestrator.overload_judgement(F, run_of(F), F[:2], ["x"])          # the branch changed two of them
    assert not mine["overloaded"] and mine["unrelated"] == 5
    unknown = orchestrator.overload_judgement(F, run_of(F), None, ["x"])
    assert unknown["overloaded"] and "branch diff unknown" in unknown["why"] and unknown["diff_known"] is False
    assert not orchestrator.overload_judgement(F, None, (), ["x"])["overloaded"]   # no text: no timeout
    assert not orchestrator.overload_judgement((), None, (), ["x"])["overloaded"]


def test_oc2_leg_load_said(tmp_path, monkeypatch):
    monkeypatch.setattr(orchestrator, "ACTIVE_REPO_NAME", "r")
    a = tmp_path / "archive"
    c0 = LegClocks(wall=0.0, monotonic=0.0, boottime=0.0)
    slow = (c0, LegClocks(wall=600.0, monotonic=600.0, boottime=600.0))
    assert orchestrator._leg_load_said("unit-branch", slow, a) is None              # dormant: no history
    for _ in range(3):
        orchestrator._gate_durations_record(a, "unit-branch", 100.0, 100.0)
    before = (a / orchestrator.GATE_DURATIONS_FILE).read_text()
    got = orchestrator._leg_load_said("unit-branch", slow, a)
    assert got.startswith("SLOW unit-branch Δwall 600.0s > 5 × median 100.0s")
    jump = (c0, LegClocks(wall=600.0, monotonic=10.0, boottime=10.0))
    assert orchestrator._leg_load_said("unit-branch", jump, a) is None              # IMPLAUSIBLE is _judge_leg's
    assert orchestrator._leg_load_said("unit-branch", (c0, LegClocks(110.0, 110.0, 110.0)), a) is None
    assert orchestrator._leg_load_said("unit-branch", None, a) is None
    assert (a / orchestrator.GATE_DURATIONS_FILE).read_text() == before            # nothing recorded


def test_oc3_heavy_lock_holders(tmp_path):
    lock, other = tmp_path / "heavy.lock", tmp_path / "other.lock"
    lock.write_text("")
    other.write_text("")
    st, so = os.stat(lock), os.stat(other)
    key = "%02x:%02x:%d" % (os.major(st.st_dev), os.minor(st.st_dev), st.st_ino)
    okey = "%02x:%02x:%d" % (os.major(so.st_dev), os.minor(so.st_dev), so.st_ino)
    me, parent = os.getpid(), os.getppid()
    table = tmp_path / "locks"
    table.write_text(f"1: FLOCK  ADVISORY  WRITE 424242 {key} 0 EOF\n"            # /proc/locks' own shape
                     f"1: -> FLOCK  ADVISORY  WRITE 434343 {key} 0 EOF\n"          # a waiter
                     f"2: FLOCK  ADVISORY  WRITE 454545 {okey} 0 EOF\n"            # another lock
                     f"3: FLOCK  ADVISORY  WRITE {me} {key} 0 EOF\n"               # this process
                     f"4: FLOCK  ADVISORY  WRITE {parent} {key} 0 EOF\n")          # an ancestor (heavy_leg)
    assert orchestrator._heavy_lock_holders(lock, table) == (424242,)
    assert orchestrator._heavy_lock_holders(tmp_path / "missing.lock", table) == ()
    assert orchestrator._heavy_lock_holders(lock, tmp_path / "no-table") == ()


def test_oc4_route_gate_overloaded_switch_off(tmp_path, monkeypatch, caplog):
    slow_branch(monkeypatch)
    r = RouteRepo(tmp_path, monkeypatch, branch_out=out(F), base_out=GREEN, confirm_out=out(F[:1], total_files=7))
    with caplog.at_level(logging.INFO):
        o = orchestrator.run_unit_gate(r.repo, "route")
    assert not o.passed and o.signal == "regression" and not o.env                 # today's verdict
    assert o.flaky_files == F[1:]
    e = json.loads((r.archive / "orchestrator-unit-log.json").read_text())[-1]
    assert e["overload"]["overloaded"] and e["overload"]["files"] == 7 and e["overload"]["timeouts"] == 7
    assert e["overload"]["evidence"] == [f"branch leg {SLOW}"] and "request" not in e["overload"]
    runs = _runs(r.archive)
    assert len(runs) == 1 and runs[0]["kind"] == "route" and runs[0]["run"] == "route:route"
    assert runs[0]["verdict"] == "regression" and "request" not in runs[0] and runs[0]["files"] == 7
    assert caplog.text.count("🏋 overload: OVERLOADED — route gate route") == 1
    assert "no re-run — no `overload_rerun: true`" in caplog.text
    # every file flaky alone → today's PASS; an OVERLOADED run's flakes are not noted in the flake ledger
    r2 = RouteRepo(tmp_path / "pass", monkeypatch, branch_out=out(F), base_out=GREEN,
                   confirm_out=vitest(total_tests=21, total_files=7))
    with caplog.at_level(logging.INFO):
        o2 = orchestrator.run_unit_gate(r2.repo, "route")
    assert o2.passed and o2.flaky_files == F and o2.repeat_flakes == ()
    assert "not noted in flake-ledger.json — an OVERLOADED run" in caplog.text
    assert not (r2.archive / orchestrator.FLAKE_LEDGER_FILE).exists()
    assert _runs(r2.archive)[-1]["verdict"] == "PASS"


def test_oc5_not_overloaded_keeps_todays_entry(tmp_path, monkeypatch, caplog):
    r = RouteRepo(tmp_path, monkeypatch, branch_out=out(F), base_out=GREEN,
                  confirm_out=vitest(total_tests=21, total_files=7))
    with caplog.at_level(logging.INFO):
        o = orchestrator.run_unit_gate(r.repo, "route")
    assert o.passed and o.flaky_files == F                                         # today's PASS
    e = json.loads((r.archive / "orchestrator-unit-log.json").read_text())[-1]
    assert set(e) == HEAD_KEYS | {"confirm_errors"}                                 # today's keys
    assert _runs(r.archive) == []
    assert "🏋 overload: not overloaded — route gate route" in caplog.text and "no load evidence" in caplog.text
    assert (r.archive / orchestrator.FLAKE_LEDGER_FILE).exists()                    # flakes noted as today


def test_oc6_off_switch(tmp_path, monkeypatch, caplog):
    monkeypatch.setenv(orchestrator.OVERLOAD_VAR, "off")
    slow_branch(monkeypatch)
    r = RouteRepo(tmp_path, monkeypatch, branch_out=out(F), base_out=GREEN, confirm_out=out(F[:1], total_files=7))
    with caplog.at_level(logging.INFO):
        o = orchestrator.run_unit_gate(r.repo, "route")
    assert not o.passed and o.signal == "regression" and o.overload is None
    assert "🏋 overload" not in caplog.text and _runs(r.archive) == []
    e = json.loads((r.archive / "orchestrator-unit-log.json").read_text())[-1]
    assert set(e) == HEAD_KEYS | {"confirm_errors"}


def test_oc7_full_gate(tmp_path, monkeypatch, caplog):
    fg = FullGate(tmp_path, monkeypatch)
    monkeypatch.setattr(orchestrator, "_leg_load_said",
                        lambda kind, clocks, archive, files=None: SLOW if kind == "unit-baseline" else None)
    fg.unit_out = out(F)
    fg.confirm_out = vitest(total_tests=21, total_files=7)
    with caplog.at_level(logging.INFO):
        fg.run(log_path=str(tmp_path / "full-gate-20261215-023005.log"), trigger="nightly")
    u = fg.state()["unit"]
    assert u["outcome"] == "PASS" and u["flaky"] == list(F)                       # today's verdict
    assert u["overload"]["overloaded"] and u["overload"]["unrelated"] == 7
    assert "🏋 overload: OVERLOADED — full gate full-gate" in caplog.text
    runs = _runs(fg.archive)
    assert len(runs) == 1 and runs[0]["kind"] == "full-gate" and "request" not in runs[0]
    # not OVERLOADED → the state's unit leg has no key
    monkeypatch.setattr(orchestrator, "_leg_load_said", lambda *a, **k: None)
    fg.run(log_path=str(tmp_path / "full-gate-20261216-023005.log"), trigger="nightly")
    assert "overload" not in fg.state()["unit"] and len(_runs(fg.archive)) == 1
