"""[FLAKE-CENSUS-SAME-ERROR-1] S7-CORE-85 Lane ORCH2 — rule #17's census says how often a file flaked, now also
whether it flaked the SAME way: each TWICE-SEEN file (every row of a --file query) gets one `error:` line under its
row from the archived error text (gate-failure-errors.jsonl, else the unit log's confirm_errors for a route run).
  SE-1  two route runs, the same timeout at different millisecond counts → SAME ERROR in 2 of 2, the Timeout shape
  SE-2  an assertion one run and a timeout the next → DIFFERENT ERRORS, 2 kinds, both said
  SE-3  the jsonl wins over the unit log for one (repo, run, file); its test ids reach --json's kinds
  SE-4  a full-gate sighting (its log's CLEAN line) pairs with the jsonl line of the same run id
  SE-5  no text → "no error text archived (0 of n runs)"; one run's text → "one run's error"; a row seen once gets no
        error line unless --file asks for it
  SE-6  today's rows unchanged: the row line still ends TWICE-SEEN, the error line never repeats the path, census()
        returns today's keys
  SE-7  error_shape: numbers → N, hex ids → H, whitespace one space, capped; error_class per gate_fingerprint
  SE-8  a bad jsonl line is skipped and said; reading changes no archive byte or mtime
All on tmp_path (tests.test_flake_census_1's world, imported unedited); the live archive is never read.
"""
import io
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))

import flake_census as fc  # noqa: E402
from tests.test_flake_census_1 import B, C, unit, world  # noqa: E402

T1 = "Error: Test timed out in 5000ms."
T2 = "Error: Test timed out in 15000ms."
A1 = "AssertionError: expected 3 to be 2"


def ce(ts, ref, files, errs, repo="clinical-mp"):
    e = unit(ts, ref, files, repo)
    e["confirm_errors"] = errs
    return e


def run(w, argv):
    out = io.StringIO()
    rc = fc.main(argv, archive=w[0], logs_dir=w[1], repos_yaml=w[2], out=out)
    return rc, out.getvalue()


def jsonl(arch, recs):
    (arch / fc.GATE_ERRORS).write_text("".join(json.dumps(r) + "\n" for r in recs))


def errline(out, after):
    lines = out.splitlines()
    i = next(k for k, x in enumerate(lines) if after in x)
    return lines[i + 1].strip()


def test_se1_same_error(tmp_path):
    w = world(tmp_path, units=[ce("2026-12-01T10:00:00", "r1", [B], {B: [T1, "  at x"]}),
                               ce("2026-12-02T10:00:00", "r2", [B], {B: [T2]})])
    rc, out = run(w, [])
    assert rc == 0 and errline(out, B) == "error: SAME ERROR in 2 of 2 runs — Timeout: Error: Test timed out in Nms."


def test_se2_different_errors(tmp_path):
    w = world(tmp_path, units=[ce("2026-12-01T10:00:00", "r1", [B], {B: [A1]}),
                               ce("2026-12-02T10:00:00", "r2", [B], {B: [T1]}),
                               ce("2026-12-03T10:00:00", "r3", [B], {B: ["AssertionError: expected 9 to be 2"]})])
    rc, out = run(w, [])
    line = errline(out, B)
    assert line.startswith("error: DIFFERENT ERRORS in 3 of 3 runs — 2 kinds: ")
    assert '×2 "AssertionError: expected N to be N"' in line and '×1 "Timeout: Error: Test timed out in Nms."' in line


def test_se3_jsonl_wins_and_names_tests(tmp_path):
    w = world(tmp_path, units=[ce("2026-12-01T10:00:00", "r1", [B], {B: [A1]}),
                               ce("2026-12-02T10:00:00", "r2", [B], {B: [A1]})])
    jsonl(w[0], [{"at": "2026-12-01T10:00:00", "repo": "clinical-mp", "run": "route:r1", "kind": "route", "file": B,
                  "test": f"{B} > s > t", "outcome": "flaky", "class": "Timeout", "first": T1},
                 {"at": "2026-12-02T10:00:00", "repo": "clinical-mp", "run": "route:r2", "kind": "route", "file": B,
                  "test": f"{B} > s > t", "outcome": "flaky", "class": "Timeout", "first": T2}])
    rc, out = run(w, ["--json"])
    v = json.loads(out)["errors"]["clinical-mp"][B]
    assert v["verdict"] == "same" and v["with_text"] == 2 and len(v["kinds"]) == 1
    assert v["kinds"][0]["class"] == "Timeout" and v["kinds"][0]["tests"] == [f"{B} > s > t"]
    assert json.loads(out)["report"]["clinical-mp"][B]["runs"] == 2


def test_se4_full_gate_pairs_by_run_id(tmp_path):
    w = world(tmp_path, units=[ce("2026-12-01T10:00:00", "r1", [B], {B: [T1]})],
              gates={"full-gate-20261215-023005.log":
                     f"02:50:01 [INFO ] 🛡 unit-confirm: CLEAN — every newly-failing file passed alone (flaky): {B}\n"})
    jsonl(w[0], [{"at": "2026-12-15T02:30:06", "repo": "clinical-mp", "run": "full-gate:20261215-023005",
                  "kind": "full-gate", "trigger": "nightly", "file": B, "test": None, "outcome": "flaky",
                  "class": "Timeout", "first": T2}])
    rc, out = run(w, [])
    assert errline(out, B) == "error: SAME ERROR in 2 of 2 runs — Timeout: Error: Test timed out in Nms."


def test_se5_none_one_and_single_rows(tmp_path):
    w = world(tmp_path, units=[unit("2026-12-01T10:00:00", "r1", [B]), unit("2026-12-02T10:00:00", "r2", [B]),
                               ce("2026-12-01T10:00:00", "r1", [C], {C: [A1]}),
                               ce("2026-12-02T10:00:00", "r2", [C], {C: []})])
    rc, out = run(w, [])
    assert errline(out, B) == "error: no error text archived (0 of 2 runs)"
    assert errline(out, C) == "error: one run's error in 1 of 2 runs — AssertionError: expected N to be N"
    (tmp_path / "two").mkdir()
    w2 = world(tmp_path / "two", units=[ce("2026-12-01T10:00:00", "r1", [B], {B: [A1]})])
    rc, out = run(w2, [])
    assert "error:" not in out
    rc, out = run(w2, ["--file", B])
    assert errline(out, B) == "error: one run's error in 1 of 1 runs — AssertionError: expected N to be N"


def test_se6_todays_rows_unchanged(tmp_path):
    w = world(tmp_path, units=[ce("2026-12-01T10:00:00", "r1", [B], {B: [f"Error: cannot load {B}"]}),
                               ce("2026-12-02T10:00:00", "r2", [B], {B: [T1]})])
    rc, out = run(w, [])
    rows = [x for x in out.splitlines() if B in x]
    assert len(rows) == 1 and rows[0].endswith("TWICE-SEEN")       # the shape never repeats the path
    s, notes, ok = fc.collect(*w)
    assert set(fc.census(s)["clinical-mp"][B]) == {"runs", "routes", "full_gates", "first", "last", "twice"}


def test_se7_shape_and_class():
    assert fc.error_shape("Error: Test timed out in 5000ms.") == fc.error_shape("Error:  Test timed out in 15000ms.")
    assert fc.error_shape("Patient/1a2b3c4d5e not found (404)") == "Patient/H not found (N)"
    assert len(fc.error_shape("x" * 500)) == fc.SHAPE_CHARS
    assert fc.error_class(T1) == "Timeout" and fc.error_class(A1) == "AssertionError" and fc.error_class(None) == \
        "unconfirmed"


def test_se8_bad_line_said_and_read_only(tmp_path):
    w = world(tmp_path, units=[ce("2026-12-01T10:00:00", "r1", [B], {B: [T1]}),
                               ce("2026-12-02T10:00:00", "r2", [B], {B: [T1]})])
    (w[0] / fc.GATE_ERRORS).write_text("not json\n" + json.dumps({"repo": "clinical-mp", "run": "route:r9",
                                                                  "file": C, "first": A1}) + "\n")
    before = {p: (p.read_bytes(), os.stat(p).st_mtime_ns) for p in w[0].iterdir()}
    rc, out = run(w, [])
    assert rc == 0 and "1 archived error line(s) read" in out and "1 unreadable line(s) skipped" in out
    assert {p: (p.read_bytes(), os.stat(p).st_mtime_ns) for p in w[0].iterdir()} == before
