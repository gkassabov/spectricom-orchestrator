"""[GATE-OVERLOAD-CENSUS-1] S7-CORE-85 Lane ORCH3 — a flake sighting from an OVERLOADED gate run (orchestrator.py
GATE-OVERLOAD-CLASSIFY-1: many unrelated files failing on timeouts under load) is not a rule #17 sighting. The census
tags it and leaves it out of TWICE-SEEN; the row says so; `--include-overloaded` counts it as before.
  CO-1  two route runs, one OVERLOADED → not TWICE-SEEN; the row ends `(+1 in OVERLOADED runs, not counted)`; --json
        row `overloaded: 1`, `runs` still 2; a note says how many files
  CO-2  --include-overloaded → TWICE-SEEN as before, no `not counted` words
  CO-3  the ledger's sighting of the same run id is tagged with it (one run, overloaded)
  CO-4  a full-gate log with a `🏋 overload: OVERLOADED` line tags its sightings; a log without it does not
  CO-5  a re-gate's serial re-run entry (`overload.rerun`) is tagged
  CO-6  no OVERLOADED run → today's row keys and row line; the shared constants equal orchestrator's
All on tmp_path; the live archive is never read.
"""
import io
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))

import flake_census as fc  # noqa: E402
from tests.test_flake_census_1 import B, C, clean, rep, run, unit, world  # noqa: E402

HOT = {"overloaded": True, "files": 9, "unrelated": 9, "timeouts": 9, "share": 1.0, "evidence": ["branch leg SLOW x"]}


def hot(ts, ref, files):
    return {**unit(ts, ref, files), "overload": HOT}


def test_co1_overloaded_run_not_counted(tmp_path):
    w = world(tmp_path, units=[unit("2026-12-10T10:00:00", "r-1", [B]), hot("2026-12-11T10:00:00", "r-2", [B, C])])
    r, notes, ok = rep(w)
    assert r["clinical-mp"][B]["runs"] == 2 and r["clinical-mp"][B]["twice"] is False
    assert r["clinical-mp"][B]["overloaded"] == 1 and r["clinical-mp"][C]["overloaded"] == 1
    rc, text = run(tmp_path, [], w)
    row_line = next(x for x in text.splitlines() if x.endswith(B) or f"{B}  " in x)
    assert rc == 0 and row_line.endswith(f"{B}  (+1 in OVERLOADED runs, not counted)")
    assert "total: 2 file(s), 0 TWICE-SEEN" in text
    assert "overloaded: 2 file(s) seen in OVERLOADED gate runs — not counted toward TWICE-SEEN" in text
    rc, js = run(tmp_path, ["--json"], w)
    row = json.loads(js)["report"]["clinical-mp"][B]
    assert row["overloaded"] == 1 and row["runs"] == 2 and row["twice"] is False


def test_co2_include_overloaded(tmp_path):
    w = world(tmp_path, units=[unit("2026-12-10T10:00:00", "r-1", [B]), hot("2026-12-11T10:00:00", "r-2", [B])])
    rc, text = run(tmp_path, ["--include-overloaded"], w)
    assert f"{B}  TWICE-SEEN" in text and "not counted)" not in text
    assert "counted (--include-overloaded)" in text
    r, _, _ = rep(w, include_overloaded=True)
    assert r["clinical-mp"][B]["twice"] is True


def test_co3_ledger_sighting_of_the_same_run(tmp_path):
    ledger = {"version": 1, "repos": {"clinical-mp": {B: [{"at": "2026-12-11T10:00:00", "route": "r-2"},
                                                          {"at": "2026-12-12T10:00:00", "route": "r-3"}]}}}
    w = world(tmp_path, units=[hot("2026-12-11T10:00:00", "r-2", [B])], ledger=ledger)
    r, _, _ = rep(w)
    assert r["clinical-mp"][B]["runs"] == 2 and r["clinical-mp"][B]["overloaded"] == 1
    assert r["clinical-mp"][B]["twice"] is False                                     # r-3 alone counts


def test_co4_full_gate_log(tmp_path):
    w = world(tmp_path, gates={
        "full-gate-20261211-023000.log": "02:40:00 [WARNING] 🏋 overload: OVERLOADED — full gate x: 9 files\n" + clean([B]),
        "full-gate-20261212-023000.log": "02:40:00 [INFO   ] 🏋 overload: not overloaded — full gate y\n" + clean([B])})
    r, _, _ = rep(w)
    assert r["clinical-mp"][B]["runs"] == 2 and r["clinical-mp"][B]["full_gates"] == 2
    assert r["clinical-mp"][B]["overloaded"] == 1 and r["clinical-mp"][B]["twice"] is False


def test_co5_rerun_entry_tagged(tmp_path):
    rr = {**unit("2026-12-11T11:00:00", "overload-rerun orch-x-recheck", [B]),
          "overload": {"overloaded": False, "rerun": {"result": "passed", "files": [B]}}}
    w = world(tmp_path, units=[unit("2026-12-10T10:00:00", "r-1", [B]), rr])
    r, _, _ = rep(w)
    assert r["clinical-mp"][B]["overloaded"] == 1 and r["clinical-mp"][B]["twice"] is False
    assert fc.entry_overloaded(rr) and not fc.entry_overloaded(unit("x", "y", [B]))
    assert not fc.entry_overloaded({**unit("x", "y", [B]), "overload": {"overloaded": False}})


def test_co6_today_unchanged_and_constants(tmp_path):
    w = world(tmp_path, units=[unit("2026-12-10T10:00:00", "r-1", [B]), unit("2026-12-11T10:00:00", "r-2", [B])])
    r, _, _ = rep(w)
    assert set(r["clinical-mp"][B]) == {"runs", "routes", "full_gates", "first", "last", "twice"}
    rc, text = run(tmp_path, [], w)
    row_line = next(x for x in text.splitlines() if f"{B}  " in x)
    assert row_line.endswith(f"{B}  TWICE-SEEN") and "OVERLOADED" not in text
    sys.path.insert(0, str(Path(__file__).parent.parent))
    import orchestrator
    assert fc._OVERLOAD_LINE == orchestrator.OVERLOAD_LINE
    assert fc._TIMEOUT.pattern == orchestrator._OVERLOAD_TIMEOUT_RE.pattern
    assert fc._TIMEOUT.flags == orchestrator._OVERLOAD_TIMEOUT_RE.flags
    assert fc._OVERLOADED.search(f"{orchestrator.OVERLOAD_LINE} OVERLOADED — route gate r")
