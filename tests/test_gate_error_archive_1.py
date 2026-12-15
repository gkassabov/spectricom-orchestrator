"""[GATE-ERROR-ARCHIVE-1] S7-CORE-85 Lane ORCH2 — rule #17's census (scripts/flake_census.py) could not evidence a
harness fix: the archive kept no per-test failure text (a route's unit log kept ≤5 lines per newly-failing FILE; a full
gate's only in its latest state file). Each route unit gate and each full gate now appends one JSON line per failed
test of each newly-failing file to sit-archive/gate-failure-errors.jsonl — the census's run id, the test id, its
first error line and error class. No verdict, no unit-log key, no state-file verdict changes.
  GE-1  _unit_test_errors (vitest): the first line under each `FAIL <file> > <suite> > <test>` header, keyed as
        failing_tests spells the test (project label stripped); a file-level header names no test; `.env` elided
  GE-2  _unit_test_errors (pytest): `FAILED <file>::<test> - <msg>` keyed as failing_tests spells it
  GE-3  error_records: one record per failed test; a file with no named test → one record (test None) from its first
        line; outcome flaky / failed; class as gate_fingerprint's
  GE-4  a route gate (tests.test_unit_load_check.RouteRepo, unedited): one line per failed test, run route:<the unit
        log's branch.ref>, flaky / failed as the verdict said; the unit-log entry's keys are today's
  GE-5  a full gate (tests.test_gate_cost.FullGate, unedited): lines with run full-gate:<its log's stamp>, trigger, the
        test ids; the state file's unit leg carries confirm_tests
  GE-6  ORCH_GATE_ERRORS=off → nothing written, the verdict today's; no newly-failing file → no file
  GE-7  an unwritable archive is said and costs nothing: the verdict stands, no raise
  GE-8  the shared constants: the census's full-gate stamp pattern, the line cap, gate_fingerprint's class words
All on tmp_path; the live archive is never read or written.
"""
import json
import logging
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))

import orchestrator  # noqa: E402
import flake_census as fc  # noqa: E402
import gate_fingerprint as gf  # noqa: E402
from tests.test_gate_cost import UA, UB, FullGate, vitest  # noqa: E402
from tests.test_unit_load_check import RouteRepo  # noqa: E402
from tests.test_unit_confirm_errors import BIG, GREEN, HEAD_KEYS, UA_ALONE  # noqa: E402


def _lines(archive: Path) -> list:
    p = Path(archive) / fc.GATE_ERRORS
    return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []


@pytest.fixture(autouse=True)
def _on(monkeypatch):
    monkeypatch.delenv(fc.GATE_ERRORS_VAR, raising=False)


def test_ge1_vitest_test_errors():
    raw = ("\x1b[31m FAIL \x1b[39m |app| src/a.test.ts > suite > case one\n"
           "AssertionError: expected 1 to be 2\n- Expected\n"
           " FAIL  src/a.test.ts > suite > case two\n\n"
           "Error: Test timed out in 5000ms.\n"
           " FAIL  src/b.test.ts [ src/b.test.ts ]\nError: failed to load\n"
           " FAIL  src/c.test.ts > s > t\nError: could not read ./.env: KEY=v\n"
           "⎯⎯⎯⎯⎯⎯⎯[1/3]⎯\n"
           " Test Files  3 failed | 1 passed (4)\n      Tests  3 failed | 5 passed (8)\n   Duration  1.0s\n")
    got = orchestrator._unit_test_errors(raw)
    assert got == {"src/a.test.ts > suite > case one": "AssertionError: expected 1 to be 2",
                   "src/a.test.ts > suite > case two": "Error: Test timed out in 5000ms.",
                   "src/c.test.ts > s > t": "<a line naming .env, elided — its values are never logged>"}
    named = set(orchestrator._parse_unit_summary(raw)["failing_tests"])
    assert set(got) <= named and "KEY=v" not in json.dumps(got)


def test_ge2_pytest_test_errors():
    raw = ("FAILED tests/test_x.py::test_a - AssertionError: assert 1 == 2\n"
           "FAILED tests/test_x.py::TestK::test_b - TimeoutError: slow\n"
           "ERROR tests/test_y.py - ImportError: no module named nope\n2 failed, 1 error in 0.1s\n")
    got = orchestrator._unit_test_errors(raw)
    assert got["tests/test_x.py::test_a"] == "AssertionError: assert 1 == 2"
    assert got["tests/test_x.py::TestK::test_b"] == "TimeoutError: slow"
    assert set(got) <= set(orchestrator._parse_unit_summary(raw)["failing_tests"])


def test_ge3_error_records():
    recs = fc.error_records("clinical-mp", "route:br", "2026-12-15T10:00:00", "route",
                            {UA: ["AssertionError: x"], UB: []},
                            failing_tests=(f"{UA} > s > t1", f"{UA} > s > t2"),
                            test_errors={f"{UA} > s > t1": "Error: Test timed out in 5000ms."}, flaky=(UB,))
    assert [(r["file"], r["test"], r["outcome"], r["class"], r["first"]) for r in recs] == [
        (UA, f"{UA} > s > t1", "failed", "Timeout", "Error: Test timed out in 5000ms."),
        (UA, f"{UA} > s > t2", "failed", "AssertionError", "AssertionError: x"),
        (UB, None, "flaky", "unconfirmed", None)]
    assert all(r["run"] == "route:br" and r["kind"] == "route" and "trigger" not in r for r in recs)


def test_ge4_route_gate_archives_each_failed_test(tmp_path, monkeypatch):
    r = RouteRepo(tmp_path, monkeypatch, branch_out=BIG, base_out=GREEN, confirm_out=UA_ALONE)
    o = orchestrator.run_unit_gate(r.repo, "route")
    e = json.loads((r.archive / "orchestrator-unit-log.json").read_text())[-1]
    assert not o.passed and o.flaky_files == (UB,)                       # today's verdict
    assert set(e) == HEAD_KEYS | {"confirm_errors"}                       # today's unit-log keys
    got = _lines(r.archive)
    assert [(x["file"], x["test"], x["outcome"], x["class"]) for x in got] == [
        (UA, f"{UA} > suite > case 0", "failed", "AssertionError"),
        (UB, f"{UB} > suite > case 1", "flaky", "AssertionError")]
    assert {x["run"] for x in got} == {f"route:{e['branch']['ref']}"} and {x["kind"] for x in got} == {"route"}
    assert got[0]["first"] == "AssertionError: expected 0 to be 1" and got[0]["at"] == e["timestamp"]
    assert "s3cr3t" not in (r.archive / fc.GATE_ERRORS).read_text()


@pytest.fixture
def fg(tmp_path, monkeypatch):
    return FullGate(tmp_path, monkeypatch)


def test_ge5_full_gate_archives_with_its_log_stamp(fg, tmp_path):
    fg.unit_out = BIG
    fg.confirm_out = vitest(total_tests=6, total_files=2)
    log = tmp_path / "full-gate-20261215-023005.log"
    fg.run(log_path=str(log), trigger="nightly")
    u = fg.state()["unit"]
    assert u["outcome"] == "PASS" and u["flaky"] == [UA, UB]               # today's verdict
    assert u["confirm_tests"] == {f"{UA} > suite > case 0": "AssertionError: expected 0 to be 1",
                                  f"{UB} > suite > case 1": "AssertionError: expected 1 to be 2"}
    got = _lines(fg.archive)
    assert [(x["file"], x["test"], x["outcome"]) for x in got] == [
        (UA, f"{UA} > suite > case 0", "flaky"), (UB, f"{UB} > suite > case 1", "flaky")]
    assert {x["run"] for x in got} == {"full-gate:20261215-023005"}
    assert {x["kind"] for x in got} == {"full-gate"} and {x["trigger"] for x in got} == {"nightly"}


def test_ge6_off_switch_and_nothing_new(tmp_path, monkeypatch):
    monkeypatch.setenv(fc.GATE_ERRORS_VAR, "off")
    r = RouteRepo(tmp_path, monkeypatch, branch_out=BIG, base_out=GREEN, confirm_out=UA_ALONE)
    o = orchestrator.run_unit_gate(r.repo, "route")
    assert not o.passed and o.flaky_files == (UB,) and _lines(r.archive) == []
    monkeypatch.delenv(fc.GATE_ERRORS_VAR)
    r2 = RouteRepo(tmp_path / "two", monkeypatch, branch_out=BIG, base_out=BIG, confirm_out=UA_ALONE)
    orchestrator.run_unit_gate(r2.repo, "route")
    assert not (r2.archive / fc.GATE_ERRORS).exists()


def test_ge7_unwritable_archive_is_said(tmp_path, caplog):
    blocker = tmp_path / "a-file"
    blocker.write_text("x")
    with caplog.at_level(logging.WARNING):
        n = orchestrator._gate_errors_note(blocker, "route:br", "route", {UA: ["Error: x"]})
    assert n == 0 and "gate errors not archived" in caplog.text


def test_ge8_shared_constants():
    assert orchestrator._FULL_GATE_RUN_RE.pattern == fc._FG_TS.pattern
    assert fc.ERROR_LINE_CHARS == orchestrator._GATE_STDERR_LINE_CHARS
    assert fc._CLASS.pattern == gf._CLASS.pattern
    for line in ("AssertionError: expected 1 to be 2", "Error: Test timed out in 5000ms.", "Error: boom",
                 "TypeError: Cannot read properties of undefined", "foo.BarException: x", "plain words", "",
                 "\x1b[31mTestingLibraryElementError: Unable to find\x1b[39m"):
        assert fc.error_class(line) == gf.error_class([line] if line else []), line
