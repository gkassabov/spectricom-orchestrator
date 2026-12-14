"""[FLAKE-CENSUS-ARCHIVE-1] LESSONS L-819 / rule #17 / D-S7CORE83-08 — scripts/flake_census.py counts a flaky file
from the ARCHIVE (route unit log + flake ledger + every full-gate log), not from one night's logs.
  FC-1  routes: a route re-gated counts once; a second route makes it TWICE-SEEN; repos never mix
  FC-2  ledger: a route only the ledger holds is counted; the same route in both counts once
  FC-3  full gates: CLEAN by file, CLEAN by test (counted on its file), FAIL's "flaky:" part; the -ondemand- twin of
        one start time counts once; "(none)" and colour codes are not files
  FC-4  the L-819 shape: one night's log holds 1 sighting, the archive holds 4 — --file says 4 and TWICE-SEEN;
        a file the archive never saw says "seen 0 times"
  FC-5  --since, --twice, --repo filter; --json carries the same numbers
  FC-6  an unreadable unit log is said (PARTIAL) and the rest still counted, exit 0; nothing readable → exit 1;
        a bad --since → exit 2
  FC-7  read-only: every archive and log file is byte-for-byte and mtime unchanged
  FC-8  its constants are the gate's: FLAKE_REPEAT_AT, the ledger file name, the full-gate log prefix
All on tmp_path; the live archive is never read.
"""
import io
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))

import flake_census as fc  # noqa: E402

NAV = "src/shell/__tests__/nav-overflow-1.test.tsx"
B = "src/b.test.tsx"
C = "src/c.test.ts"


def unit(ts, ref, files, repo="clinical-mp"):
    return {"timestamp": ts, "repo_name": repo, "branch": {"ref": ref}, "flaky_files": list(files)}


def world(tmp_path, units=(), ledger=None, gates=None, yaml_text=None):
    arch, logs = tmp_path / "sit-archive", tmp_path / "logs"
    arch.mkdir()
    (logs / "clinical-mp").mkdir(parents=True)
    (arch / fc.UNIT_LOG).write_text(json.dumps(list(units)))
    if ledger is not None:
        (arch / fc.LEDGER).write_text(json.dumps(ledger))
    for name, text in (gates or {}).items():
        (logs / "clinical-mp" / name).write_text(text)
    cfg = tmp_path / "repos.yaml"
    cfg.write_text(yaml_text if yaml_text is not None else "repos:\n  clinical-mp:\n    log_subdir: clinical-mp\n"
                   "  orchestrator: {}\n")
    return arch, logs, cfg


def run(tmp_path, argv, w):
    out = io.StringIO()
    rc = fc.main(argv, archive=w[0], logs_dir=w[1], repos_yaml=w[2], out=out)
    return rc, out.getvalue()


def rep(w, **kw):
    s, notes, ok = fc.collect(*w)
    return fc.census(s, **kw), notes, ok


def clean(files):
    return f"03:43:33 [INFO   ] 🛡 unit-confirm: CLEAN — every newly-failing file passed alone (flaky): {', '.join(files)}\n"


# ── FC-1 · routes ───────────────────────────────────────────────────────────
def test_FC1_route_once_second_route_twice_repos_apart(tmp_path):
    w = world(tmp_path, units=[unit("2026-11-11T10:00:00", "r-1", [B]), unit("2026-11-11T11:00:00", "r-1", [B]),
                               unit("2026-11-12T10:00:00", "r-2", [B, C]),
                               unit("2026-11-12T12:00:00", "y-1", [C], repo="yorsie")])
    r, _, ok = rep(w)
    print(f"[FC-1] {r}")
    assert ok
    assert r["clinical-mp"][B] == {"runs": 2, "routes": 2, "full_gates": 0, "first": "2026-11-11",
                                   "last": "2026-11-12", "twice": True}
    assert r["clinical-mp"][C]["runs"] == 1 and r["clinical-mp"][C]["twice"] is False
    assert r["yorsie"][C]["runs"] == 1


# ── FC-2 · ledger ───────────────────────────────────────────────────────────
def test_FC2_ledger_only_route_counts_and_a_shared_route_once(tmp_path):
    led = {"version": 1, "repos": {"clinical-mp": {B: [{"at": "2026-12-01T09:00:00", "route": "r-1"},
                                                       {"at": "2026-12-02T09:00:00", "route": "r-9"}]}}}
    w = world(tmp_path, units=[unit("2026-12-01T09:00:00", "r-1", [B])], ledger=led)
    r, notes, _ = rep(w)
    print(f"[FC-2] {r} {notes}")
    assert r["clinical-mp"][B]["runs"] == 2 and r["clinical-mp"][B]["routes"] == 2


# ── FC-3 · full gates ───────────────────────────────────────────────────────
def test_FC3_full_gate_lines_and_the_ondemand_twin(tmp_path):
    by_test = ("12:10:40 [INFO   ] 🛡 unit-confirm: CLEAN — every extra failing test passed alone (flaky): "
               f"{C} > P3 · a > b; {C} > P4 · c\n")
    fail = f"\x1b[31m05:00:00 [ERROR  ] 🛡 unit-confirm: FAIL — still failing alone: src/x.test.ts; flaky: {B}\x1b[0m\n"
    none = "05:00:01 [ERROR  ] 🛡 unit-confirm: FAIL — still failing alone: src/y.test.ts; flaky: (none)\n"
    w = world(tmp_path, gates={"full-gate-20261213-062846.log": clean([NAV, B]),
                               "full-gate-ondemand-20261213-062846.log": clean([NAV]),
                               "full-gate-20261214-023005.log": by_test + fail + none,
                               "toni-route-20261214-023005.log": clean([NAV])})
    r, notes, _ = rep(w)
    print(f"[FC-3] {r} {notes}")
    cm = r["clinical-mp"]
    assert cm[NAV]["runs"] == 1 and cm[NAV]["full_gates"] == 1              # the twin is the same run; toni log not read
    assert cm[B]["runs"] == 2 and cm[B]["twice"] and cm[B]["last"] == "2026-12-14"
    assert cm[C]["runs"] == 1                                                # two tests of one file, one run
    assert "src/x.test.ts" not in cm and "src/y.test.ts" not in cm and "(none)" not in cm
    assert any("3 log(s) read" in n for n in notes)


# ── FC-4 · the L-819 shape ──────────────────────────────────────────────────
def test_FC4_one_night_says_one_the_archive_says_four(tmp_path):
    units = [unit(f"2026-11-{d}T10:00:00", f"r-{d}", [NAV]) for d in (11, 12, 13)]
    w = world(tmp_path, units=units, gates={"full-gate-20261214-023005.log": clean([NAV])})
    one_night = clean([NAV]).count(NAV)
    rc, out = run(tmp_path, ["--file", "nav-overflow-1"], w)
    print(f"[FC-4] one night: {one_night}\n{out}")
    assert rc == 0 and one_night == 1
    line = [x for x in out.splitlines() if NAV in x][0]
    assert line.split()[0] == "4" and "routes 3 · full gates 1" in line and line.endswith("TWICE-SEEN")
    rc, out = run(tmp_path, ["--file", "never-flaked-1"], w)
    assert rc == 0 and "never-flaked-1: seen 0 times in the archive" in out


# ── FC-5 · filters and --json ───────────────────────────────────────────────
def test_FC5_since_twice_repo_and_json(tmp_path):
    w = world(tmp_path, units=[unit("2026-10-01T10:00:00", "r-1", [B]), unit("2026-12-01T10:00:00", "r-2", [B]),
                               unit("2026-12-02T10:00:00", "r-3", [C]),
                               unit("2026-12-02T10:00:00", "y-1", [B], repo="yorsie")])
    r, _, _ = rep(w, since="2026-11-01")
    assert r["clinical-mp"][B]["runs"] == 1 and r["clinical-mp"][B]["twice"] is False
    rc, out = run(tmp_path, ["--twice"], w)
    assert rc == 0 and B in out and C not in out and "yorsie" not in out
    rc, out = run(tmp_path, ["--repo", "yorsie", "--json"], w)
    data = json.loads(out)
    print(f"[FC-5] {data}")
    assert rc == 0 and data["repeat_at"] == 2 and list(data["report"]) == ["yorsie"]
    assert data["report"]["yorsie"][B]["runs"] == 1


# ── FC-6 · partial, nothing, usage ──────────────────────────────────────────
def test_FC6_partial_nothing_and_usage(tmp_path):
    w = world(tmp_path, gates={"full-gate-20261214-023005.log": clean([NAV])})
    (w[0] / fc.UNIT_LOG).write_text("{not json")
    rc, out = run(tmp_path, ["--file", "nav-overflow"], w)
    print(f"[FC-6] {out}")
    assert rc == 0 and "unreadable" in out and "PARTIAL" in out and NAV in out
    empty = tmp_path / "empty"
    empty.mkdir()
    out = io.StringIO()
    assert fc.main([], archive=empty / "a", logs_dir=empty / "l", repos_yaml=empty / "none.yaml", out=out) == 1
    assert run(tmp_path, ["--since", "12/01"], w)[0] == 2
    assert run(tmp_path, ["--bogus"], w)[0] == 2


# ── FC-7 · read-only ────────────────────────────────────────────────────────
def test_FC7_nothing_is_written(tmp_path):
    led = {"version": 1, "repos": {"clinical-mp": {B: [{"at": "2026-12-01T09:00:00", "route": "r-1"}]}}}
    w = world(tmp_path, units=[unit("2026-12-01T09:00:00", "r-1", [B])], ledger=led,
              gates={"full-gate-20261214-023005.log": clean([NAV])})
    files = [p for p in tmp_path.rglob("*") if p.is_file()]
    before = {p: (p.read_bytes(), os.stat(p).st_mtime_ns) for p in files}
    for argv in ([], ["--json"], ["--twice"], ["--file", "nav"]):
        run(tmp_path, argv, w)
    after = {p: (p.read_bytes(), os.stat(p).st_mtime_ns) for p in tmp_path.rglob("*") if p.is_file()}
    assert after == before


# ── FC-8 · the gate's constants ─────────────────────────────────────────────
def test_FC8_constants_match_the_gate():
    import orchestrator
    assert fc.FLAKE_REPEAT_AT == orchestrator.FLAKE_REPEAT_AT
    assert fc.LEDGER == orchestrator.FLAKE_LEDGER_FILE
    assert fc.FULL_GATE_GLOB == orchestrator.FULL_GATE_PREFIX + "*.log"
