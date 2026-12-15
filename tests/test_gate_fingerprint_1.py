"""[GATE-FAILURE-FINGERPRINT-1] HX-2 — scripts/gate_fingerprint.py groups failed gate runs (sit-archive unit + SIT logs)
by kind = (step, file, error class), says NEW only the first time the archive shows a kind (CLI exit 3), and gives each
file its flake sightings from FCN1's flake_census. In the gate, orchestrator._log_unit_outcome / _log_sit_outcome call
_gate_fingerprint_note right after the append: a new kind logs a 🆕 line and pushes ONE record-only owner alert
(`gate-new-kind`, into the archive's own orchestrator dir); seen kinds alert nothing; GATE_FINGERPRINT=off skips it.
Read-only on the logs; tmp_path only."""
import importlib.util
import json
import logging
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location("gate_fingerprint", ROOT / "scripts" / "gate_fingerprint.py")
gf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gf)
import orchestrator  # noqa: E402
import owner_alert  # noqa: E402

A = "src/a.test.ts"
B = "src/b.test.ts"
S = "sit/integration/x.integration.test.ts"


def run(at, route, files=(), errs=None, signal="regression", passed=False, repo="clinical-mp", flaky=(), as_repr=False):
    branch = {"ref": route, "failing_files": list(files)}
    return {"timestamp": at, "repo_name": repo, "passed": passed, "signal": signal,
            "branch": repr(branch) if as_repr else branch, "confirm_errors": errs or {}, "flaky_files": list(flaky)}


def sit(at, passed=False, confirmed=(), error=None, excerpt="", repo="/home/u/spectricom-clinical-mp"):
    e = {"timestamp": at, "repo": repo, "passed": passed, "exit_code": 0 if passed else 1, "error": error}
    if confirmed:
        e["isolation"] = {"confirmed": list(confirmed), "contaminated": []}
    if excerpt:
        e["error_excerpt"] = excerpt
    return e


def archive(tmp_path, unit=None, sit_entries=None):
    d = tmp_path / "orch" / "sit-archive"
    d.mkdir(parents=True)
    if unit is not None:
        (d / gf.UNIT_LOG).write_text(json.dumps(unit))
    if sit_entries is not None:
        (d / gf.SIT_LOG).write_text(json.dumps(sit_entries))
    return d


def cli(d, *argv):
    return gf.main(list(argv), archive=d, logs_dir=d.parent / "logs", repos_yaml=d.parent / "repos.yaml")


# ── GF-1 · the error class of a failing file's first error line ─────────────────────────────────────────────────────
@pytest.mark.parametrize("lines,want", [
    (["AssertionError: expected 1 to be 2"], "AssertionError"), (["TypeError: x is not a function"], "TypeError"),
    (["pkg.CustomException: boom"], "CustomException"), (["Error: Test timed out in 5000ms."], "Timeout"),
    (["Error: something else"], "Error"), (["\x1b[31mTestingLibraryElementError: Unable to find\x1b[0m"],
                                            "TestingLibraryElementError"),
    (["- Expected"], "other"), ([], "unconfirmed"), (None, "unconfirmed"),
])
def test_GF1_error_class(lines, want):
    assert gf.error_class(lines) == want


# ── GF-2 · unit kinds: one per failing file (step · file · class); a pass none; no file → the signal ───────────────
def test_GF2_unit_kinds():
    assert gf.unit_kinds(run("t", "r1", [B, A], {A: ["AssertionError: x"]})) == [
        ("unit", A, "AssertionError"), ("unit", B, "unconfirmed")]
    assert gf.unit_kinds(run("t", "r1", [A], passed=True)) == []
    assert gf.unit_kinds(run("t", "r1", [A], passed="True")) == []
    assert gf.unit_kinds(run("t", "r1", signal="timeout")) == [("unit", "-", "timeout")]
    assert gf.unit_kinds(run("t", "r1", [A], as_repr=True)) == [("unit", A, "unconfirmed")]   # an older repr entry


# ── GF-3 · SIT kinds: isolation files, else FAIL lines, else '-'; class = the error word, else the excerpt's ─────────
def test_GF3_sit_kinds():
    assert gf.sit_kinds(sit("t", confirmed=[S], excerpt="boom ReferenceError: x is not defined")) == [
        ("sit", S, "ReferenceError")]
    assert gf.sit_kinds(sit("t", error="timeout")) == [("sit", "-", "timeout")]
    assert gf.sit_kinds(sit("t", excerpt=" FAIL  sit/integration/y.integration.test.tsx > case\nnothing typed")) == [
        ("sit", "sit/integration/y.integration.test.tsx", "other")]
    assert gf.sit_kinds(sit("t", passed=True, confirmed=[S])) == []


# ── GF-4 · NEW only at a kind's first run; later runs SEEN with the count; a new class on a file is a new kind ───────
def test_GF4_new_then_seen_and_class_matters(tmp_path):
    d = archive(tmp_path, unit=[
        run("2026-12-01T10:00", "r1", [A], {A: ["AssertionError: x"]}),
        run("2026-12-02T10:00", "r2", [A], {A: ["AssertionError: y"]}, signal="already-red-on-main"),
        run("2026-12-02T11:00", "ok", [A], passed=True),
        run("2026-12-03T10:00", "r3", [A], {A: ["Error: Test timed out in 5000ms."]}),
    ], sit_entries=[])
    rep = gf.judge(gf.read_runs(d, []), latest=5)
    assert [r["where"] for r in rep["runs"]] == ["r1", "r2", "r3"]
    first, second, third = (r["kinds"][0] for r in rep["runs"])
    assert first["new"] is True
    assert second["new"] is False and second["runs"] == 2 and second["first"].startswith("2026-12-01"), \
        "the step is the gate step, not its signal: the same file and class is the same kind"
    assert third["kind"] == ["unit", A, "Timeout"] and third["new"] is True and rep["alert"] is True


# ── GF-5 · the CLI: exit 3 only when the NEWEST failed run shows a new kind; flake census sightings are shown ────────
def test_GF5_cli_alert_and_flake_column(tmp_path, capsys):
    d = archive(tmp_path, unit=[
        run("2026-12-01T09:00", "f1", flaky=[B]), run("2026-12-01T09:30", "f2", passed=True, flaky=[B]),
        run("2026-12-01T10:00", "r1", [A], {A: ["AssertionError: x"]}),
        run("2026-12-03T10:00", "r3", [A, B], {A: ["AssertionError: x"], B: ["TypeError: t"]}),
    ], sit_entries=[sit("2026-12-02T10:00", confirmed=[S], error="timeout")])
    assert cli(d, "--latest", "1") == gf.EXIT_NEW
    out = capsys.readouterr().out
    assert "🆕 NEW  unit · src/b.test.ts · TypeError  (flake census: 2 run(s), TWICE-SEEN)" in out
    assert "· seen 2x since 2026-12-01  unit · src/a.test.ts · AssertionError" in out
    assert "ALERT: the newest failed run shows a new kind" in out
    assert "sit: 1 failed run(s) of 1 read" in out
    d2 = archive(tmp_path / "x", unit=[run("2026-12-01T10:00", "r1", [A], {A: ["AssertionError: x"]}),
                                       run("2026-12-03T10:00", "r3", [A], {A: ["AssertionError: z"]})])
    assert cli(d2, "--latest", "1") == 0
    out = capsys.readouterr().out
    assert "no alert" in out and "⚠ sit:" in out, "a missing source is said, the other still read"


# ── GF-6 · --repo, --new-since, --json, and the exit codes for no readable source and bad usage ────────────────────
def test_GF6_repo_new_since_json_and_exits(tmp_path, capsys):
    d = archive(tmp_path, unit=[run("2026-11-01T10:00", "o1", ["tests/t.py"], repo="orchestrator"),
                                run("2026-12-05T10:00", "r5", [A], {A: ["AssertionError: x"]})])
    assert cli(d, "--repo", "orchestrator", "--json") == gf.EXIT_NEW
    rep = json.loads(capsys.readouterr().out)
    assert [r["where"] for r in rep["runs"]] == ["o1"] and rep["failed_runs"] == 1
    cli(d, "--new-since", "2026-12-01", "--latest", "0")
    out = capsys.readouterr().out
    assert "kinds first seen since 2026-12-01: 1" in out and "src/a.test.ts" in out and "tests/t.py" not in out
    assert cli(tmp_path / "missing") == 1
    assert cli(d, "--new-since", "12/01") == 2
    assert cli(d, "--bogus") == 2


# ── GF-7 · gate_note: a new kind → 🆕 lines + one alert text and key; all seen → one line, no new; a pass → None ─────
def test_GF7_gate_note():
    prior = [run("2026-12-01T10:00", "r1", [A], {A: ["AssertionError: x"]})]
    note = gf.gate_note("unit", prior + [run("2026-12-02T10:00", "r2", [A, B], {A: ["AssertionError: y"],
                                                                              B: ["TypeError: t"]})])
    assert note["new"] == [("unit", B, "TypeError")]
    assert note["lines"][0] == "· gate fingerprint: unit · src/a.test.ts · AssertionError — seen in 1 earlier failed run(s)"
    assert note["lines"][1].startswith("🆕 GATE-FAILURE-FINGERPRINT-1: NEW failure kind unit · src/b.test.ts · TypeError")
    assert "r2 (clinical-mp): 1 new kind(s) — unit · src/b.test.ts · TypeError. Seen before: 1." in note["alert"]
    assert note["key"] == "gate-new-kind:unit·src/b.test.ts·TypeError"
    seen = gf.gate_note("unit", prior + [run("2026-12-02T10:00", "r2", [A], {A: ["AssertionError: z"]})])
    assert seen["new"] == [] and seen["lines"][-1].endswith("was seen before — no alert")
    assert gf.gate_note("unit", prior + [run("2026-12-02T10:00", "ok", [A], passed=True)]) is None
    assert gf.gate_note("sit", [sit("t1", error="timeout"), sit("t2", error="timeout")])["new"] == []


# ── GF-8 · in the gate: _log_unit_outcome / _log_sit_outcome alert once per new kind, record-only, in the archive's dir
def test_GF8_in_the_gate(tmp_path, monkeypatch, caplog):
    monkeypatch.delenv("OWNER_ALERT", raising=False)
    monkeypatch.delenv("OWNER_ALERT_DIR", raising=False)
    monkeypatch.delenv(orchestrator.GATE_FINGERPRINT_ENV, raising=False)
    assert "gate-new-kind" in owner_alert.KINDS and "gate-new-kind" in owner_alert.RECORD_ONLY_KINDS
    d = archive(tmp_path)
    alerts = d.parent / "state" / "owner-alerts"
    caplog.set_level(logging.INFO)
    for at in ("1", "2"):
        orchestrator._log_sit_outcome(d, tmp_path, passed=False, exit_code=1, duration=1.0, report_path=None,
                                      error="timeout")
    recs = [json.loads(p.read_text()) for p in sorted(alerts.glob("*.json"))]
    assert len(recs) == 1, "the second run shows the same kind: seen, no alert"
    assert recs[0]["kind"] == "gate-new-kind" and recs[0]["toast"] == owner_alert.RECORD_ONLY_TOAST
    assert "sit · - · timeout" in recs[0]["text"]
    assert any(r.getMessage().startswith("🆕 GATE-FAILURE-FINGERPRINT-1") for r in caplog.records)
    entries = json.loads((d / gf.SIT_LOG).read_text())
    assert len(entries) == 2 and set(entries[0]) == {"timestamp", "repo", "passed", "exit_code", "duration_s",
                                                     "report_path", "error", "test_files_total", "test_files_passed",
                                                     "tests_total", "tests_passed", "tests_failed", "batches"}, \
        "the log entry's shape is unchanged"
    entries = [run("2026-12-01T10:00", "r1", [A], {A: ["AssertionError: x"]}),
               run("2026-12-02T10:00", "r2", [B], {B: ["TypeError: t"]})]
    monkeypatch.setenv(orchestrator.GATE_FINGERPRINT_ENV, "off")
    assert orchestrator._gate_fingerprint_note("unit", entries, d) is None
    assert len(list(alerts.glob("*.json"))) == 1, "GATE_FINGERPRINT=off: nothing read, nothing alerted"
    monkeypatch.delenv(orchestrator.GATE_FINGERPRINT_ENV)
    assert orchestrator._gate_fingerprint_note("unit", entries, d)["new"] == [("unit", B, "TypeError")]
    assert len(list(alerts.glob("*.json"))) == 2
    caplog.clear()                                      # a reader error never takes the gate down: said, None
    assert orchestrator._gate_fingerprint_note("no-such-log", entries, d) is None
    assert any("gate fingerprint not read (KeyError" in r.getMessage() for r in caplog.records)


# ── GF-9 · read-only: the archive files are byte-identical after a CLI run ──────────────────────────────────────────
def test_GF9_read_only(tmp_path):
    d = archive(tmp_path, unit=[run("2026-12-01T10:00", "r1", [A], {A: ["AssertionError: x"]})],
                sit_entries=[sit("2026-12-01T11:00", error="timeout")])
    before = {p.name: p.read_bytes() for p in d.iterdir()}
    cli(d)
    assert {p.name: p.read_bytes() for p in d.iterdir()} == before
