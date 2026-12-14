# filename: tests/test_bug_census_closed_reads_1.py
"""BUG-CENSUS-CLOSED-READS-1 — `scripts/bug_census.py` no longer lists a row closed by design, or a flaky row whose test
file a merged route changed, as open (S7-CORE-84 Lane B: the live census listed SCA-T2B-R5-CRITICAL-ACK-CONTACT-TASK-1,
closed by design, as waiting on Dr K, and SCA-FLAKY-SIG-DOSE-TRUTH-1, fixed by HB-9 `7588260b`, as buildable).
Scratch registry, config and git repo under tmp_path.
  BR-1  `<ID> stays CLOSED by design` / `remains FIXED` is closed; `stays OPEN` stays open (control)
  BR-2  a Status cell's `was:` is history: `**CLOSED — BY DESIGN** (…) · was: OPEN — needs a ruling` is closed;
        a cell whose current state is OPEN keeps its waiting words from before `was:` only
  BR-3  an open SCA-FLAKY-… row naming its test file is "fix landed" when a merge-target commit changed the file after
        the day of the row's block; the words name the commit; the render lists it under "fix landed"
  BR-4  controls: a change on or before the row's day, a row naming no file, a non-FLAKY row naming a file, and
        --no-git-check each leave the row buildable
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import bug_census as bc  # noqa: E402

REG = """# SCA Bug Registry
## v1-30 — S7-CORE-90 Lane X (2026-12-10 09:00 ET; bug_registry_write.bump) — adjudication
- **B2 FAIL — Acknowledge moved the task:** NEW row SCA-NEWER-1 (below). SCA-STAY-1 stays CLOSED by design (D-1 is the intended behaviour); its observation was a misread.
- SCA-REMAIN-1 remains **FIXED** at `abc1234`. SCA-KEEP-1 stays OPEN (still seen).
## v1-20 — S7-CORE-80 Lane Y (2026-12-05 10:00 ET) — rule #17 rows
  - **NEW SCA-FLAKY-LATE-FIX-1 (P4 candidate)** — `src/a/__tests__/late-fix-1.test.tsx`.
  - **NEW SCA-FLAKY-EARLY-FIX-1 (P4 candidate)** — `src/a/__tests__/early-fix-1.test.tsx`.
  - **NEW SCA-FLAKY-NO-FILE-1 (P4 candidate)** — named by the nightly only.
  - **NEW SCA-OTHER-FILE-1 (P3)** — `src/a/__tests__/late-fix-1.test.tsx` reads the wrong band.

| ID | Symptom | Severity | Status |
|---|---|---|---|
| SCA-STAY-1 | the contact task stays open | P2 | OPEN — needs a ruling |
| SCA-CELL-1 | the task stays open | P2 (proposed) | **CLOSED — BY DESIGN** (D-1, George adopting the rec; Dr K confirms) · was: OPEN — needs a ruling. Gemma rec: not a bug |
| SCA-CELL-2 | the band reads wrong | P3 | OPEN · was: OPEN — pending Dr K |
| SCA-CELL-3 | the label is long | P3 | OPEN — pending Dr K |
"""


def _git(d, *a, date=None):
    env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t",
           "HOME": str(d), "PATH": "/usr/bin:/bin"}
    if date:
        env.update(GIT_AUTHOR_DATE=date, GIT_COMMITTER_DATE=date)
    subprocess.run(["git", "-C", str(d), *a], check=True, capture_output=True, env=env)


@pytest.fixture
def world(tmp_path):
    k = tmp_path / "canon"
    k.mkdir()
    (k / "SCA_Bug_Registry_v1-30.md").write_text(REG, encoding="utf-8")
    r = tmp_path / "repo"
    (r / "src" / "a" / "__tests__").mkdir(parents=True)
    _git(r, "init", "-q", "-b", "main")
    for f in ("late-fix-1", "early-fix-1"):
        (r / "src" / "a" / "__tests__" / f"{f}.test.tsx").write_text("// 1\n")
    _git(r, "add", "-A")
    _git(r, "commit", "-q", "-m", "the tests", date="2026-11-01T10:00:00")
    (r / "src" / "a" / "__tests__" / "early-fix-1.test.tsx").write_text("// budget\n")
    _git(r, "commit", "-q", "-am", "HARNESS-FLAKES-BUNDLE-1: early-fix-1 budget", date="2026-12-05T20:00:00")
    (r / "src" / "a" / "__tests__" / "late-fix-1.test.tsx").write_text("// budget\n")
    _git(r, "commit", "-q", "-am", "HARNESS-FLAKES-BUNDLE-9: late-fix-1 budget", date="2026-12-11T10:00:00")
    cfg = tmp_path / "repos.yaml"
    cfg.write_text(yaml.safe_dump({"kanban_dir": str(k),
                                   "repos": {"clinical-mp": {"project_dir": str(r), "merge_target": "main"}}}))
    return {"k": k, "cfg": cfg}


def _census(w, *extra, capsys):
    rc = bc.main(["--kanban-dir", str(w["k"]), "--config", str(w["cfg"]), "--no-board-check", "--product", "sca", "--json", *extra])
    assert rc == 0
    c = json.loads(capsys.readouterr().out)
    return {r["id"]: (g, r.get("wait")) for g in ("buildable", "named", "board", "verify", "waiting") for r in c[g]}


def test_br1_stays_and_remains():
    recs = bc.parse(REG)
    assert (recs["SCA-STAY-1"]["state"], recs["SCA-STAY-1"]["cls"], recs["SCA-STAY-1"]["line"]) == ("CLOSED", "closed", 3)
    assert recs["SCA-REMAIN-1"]["cls"] == "closed"
    assert (recs["SCA-KEEP-1"]["state"], recs["SCA-KEEP-1"]["cls"]) == ("OPEN", "open")


def test_br2_status_cell_history():
    recs = bc.parse(REG)
    assert (recs["SCA-CELL-1"]["state"], recs["SCA-CELL-1"]["cls"]) == ("CLOSED", "closed")
    assert recs["SCA-CELL-2"]["cls"] == "open" and recs["SCA-CELL-2"]["wait_kind"] is None
    assert recs["SCA-CELL-3"]["cls"] == "open" and recs["SCA-CELL-3"]["wait_kind"] == "waiting"


def test_br3_flaky_file_changed_after_the_row(world, capsys):
    g = _census(world, capsys=capsys)
    kind, words = g["SCA-FLAKY-LATE-FIX-1"]
    assert kind == "verify"
    assert "clinical-mp" in words and "HARNESS-FLAKES-BUNDLE-9" in words
    assert "SCA-STAY-1" not in g and "SCA-CELL-1" not in g
    rc = bc.main(["--kanban-dir", str(world["k"]), "--config", str(world["cfg"]), "--no-board-check", "--product", "sca"])
    out = capsys.readouterr().out
    assert rc == 0
    tail = out.split("fix landed, registry still open — re-check and close:")[1].split("waiting on a person")[0]
    assert "SCA-FLAKY-LATE-FIX-1" in tail and "its test file changed at clinical-mp" in tail


def test_br4_controls(world, capsys):
    g = _census(world, capsys=capsys)
    assert g["SCA-FLAKY-EARLY-FIX-1"] == ("buildable", None)       # changed on the row's own day: not after it
    assert g["SCA-FLAKY-NO-FILE-1"] == ("buildable", None)         # names no file
    assert g["SCA-OTHER-FILE-1"] == ("buildable", None)            # not a flaky row
    g2 = _census(world, "--no-git-check", capsys=capsys)
    assert g2["SCA-FLAKY-LATE-FIX-1"] == ("buildable", None)       # no git read
