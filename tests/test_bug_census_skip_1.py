# filename: tests/test_bug_census_skip_1.py
"""BUG-CENSUS-SKIP-1 — `scripts/bug_census.py --bundle` skips rows that are not buildable though they read OPEN, one
line each with its reason (S7-CORE-91 Lane OE2; Lane CN 21:03 ET dropped all three offered rows by hand). Scratch
registry, config, areas and flake ledger under tmp_path; no git read, no board read.
  SK-1  accepted ("named edge, accepted") is skipped; "not accepted" is not
  SK-2  waits on an enqueue: "George enqueues", "<x>-enqueued", "→ next data route", "→ data, next seed-coherence pass"
  SK-3  owned by a config flag: an `owners` pattern + the flag true on a repo; flag off or absent ⇒ offered
  SK-4  a flaky row that says "next sighting": skipped with no ledger sighting in 14 days; offered with one; offered
        when the ledger cannot be read
  SK-5  row_text: a table row reads its whole row; a bare separator ("and") reads the rest of its line
  SK-6  CLI --bundle prints "skipped — not offered:" with one line per row and its reason; --json "skipped"
"""
import json
import sys
from datetime import date
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import bug_census as bc  # noqa: E402

TODAY = date(2026, 12, 19)


def why(i, text, owners=(), flags=None, files=()):
    return bc.skip_reason({"id": i}, text, list(owners), flags or {}, None if files is None else list(files))


def test_sk1_accepted():
    assert why("SCA-266-F2", "OPEN — named edge, accepted (S7-CORE-29)") == "accepted — its row says so"
    assert why("SCA-266-F9", "OPEN — not accepted by Dr K yet") is None


def test_sk2_enqueue():
    for t, w in (("OPEN → RM-I-061 Inc D (data route, George enqueues)", "George enqueues"),
                 ("OPEN — George-enqueued data routes", "George-enqueued"),
                 ("OPEN → next data route (dry/apply by id)", "→ next data route"),
                 ("OPEN → data, next seed-coherence pass", "→ data, next seed-coherence pass")):
        assert why("SCA-250-2", t) == f'waits on an enqueue — "{w}"', t
    assert why("SCA-250-2", "the next route is wrong") is None


def test_sk3_owner_flag(tmp_path):
    p = tmp_path / "bug_areas.yaml"
    p.write_text(yaml.safe_dump({"owners": [{"pattern": r"\boverload", "flag": "overload_rerun"}]}))
    owners = bc.load_owners(p)
    assert [f for _, f in owners] == ["overload_rerun"] and bc.load_owners(tmp_path / "none.yaml") == []
    cfg = tmp_path / "repos.yaml"
    cfg.write_text(yaml.safe_dump({"repos": {"clinical-mp": {"overload_rerun": True, "x": 1},
                                             "yorsie": {"overload_rerun": False}}}))
    flags = bc.repo_flags(cfg)
    assert flags == {"overload_rerun": "clinical-mp"}
    t = "load only — its fix row is the overload work"
    assert why("SCA-FLAKY-AI-DRAFTS-2", t, owners, flags) == "owned by config — repos.yaml clinical-mp overload_rerun: true"
    assert why("SCA-FLAKY-AI-DRAFTS-2", t, owners, {}) is None
    assert bc.repo_flags(tmp_path / "missing.yaml") == {} and bc.repo_flags(None) == {}


def test_sk4_flaky_window(tmp_path):
    led = tmp_path / "flake-ledger.json"
    led.write_text(json.dumps({"repos": {"clinical-mp": {
        "src/x/__tests__/prescribe-checks-reach-1.test.tsx": [{"at": "2026-12-01T10:00:00", "route": "r1"}],
        "src/y/__tests__/fresh-one.test.tsx": [{"at": "2026-12-15T10:00:00", "route": "r2"}]}}}))
    files = bc.flake_files(led, TODAY)
    assert files == ["src/y/__tests__/fresh-one.test.tsx"]
    t = "(no error text yet; FEC1 archives it at the next sighting, which routes them)"
    w = why("SCA-FLAKY-PRESCRIBE-CHECKS-REACH-1-ALLERGY-1", t, files=files)
    assert w.startswith("flaky, no sighting in the last 14 days")
    assert why("SCA-FLAKY-FRESH-ONE-ALLERGY-1", t, files=files) is None
    assert why("SCA-FLAKY-FRESH-ONE-1", t, files=files) is None
    assert why("SCA-FLAKY-OLD-1", "a flake, error text archived", files=files) is None
    assert bc.flake_files(tmp_path / "none.json", TODAY) is None
    assert why("SCA-FLAKY-OLD-1", t, files=None) is None
    assert len(bc.flake_files(led, date(2026, 12, 10))) == 2


def test_sk5_row_text():
    lines = ["| SCA-266-F2 | Two entries | 266 handback | P3 | OPEN — named edge, accepted |",
             "- **still OPEN:** SCA-FLAKY-A-ONE-1 and SCA-FLAKY-B-TWO-1 (it waits for the next sighting)."]
    assert "accepted" in bc.row_text({"id": "SCA-266-F2", "text": "Two entries", "line": 1}, lines)
    assert bc.row_text({"id": "SCA-FLAKY-A-ONE-1", "text": "and", "line": 2}, lines).startswith(" and SCA-FLAKY-B-TWO-1")
    assert bc.row_text({"id": "SCA-X-1", "text": "own words here", "line": 2}, lines) == "own words here"
    assert bc.row_text({"id": "SCA-X-1", "text": "and", "line": 9}, lines) == "and"


def test_sk6_cli(tmp_path, capsys):
    k = tmp_path / "kanban"
    k.mkdir()
    (k / "SCA_Bug_Registry_v1-3.md").write_text(
        "# SCA Bug Registry\n## v1-3 — rows (2026-12-19)\n"
        "| ID | Finding | Evidence | Sev | Status |\n|---|---|---|---|---|\n"
        "| SCA-MED-A-1 | the MedicationRequest sig is wrong | h | P3 | OPEN |\n"
        "| SCA-MED-B-1 | a medication dose row | h | P3 | OPEN |\n"
        "| SCA-MED-C-1 | a prescribing note | h | P3 | OPEN |\n"
        "| SCA-MED-D-1 | a medication edge | h | P3 | OPEN — named edge, accepted |\n")
    (tmp_path / "bug_areas.yaml").write_text(yaml.safe_dump({"areas": [
        {"name": "medication-orders", "pattern": r"\bMedicationRequest\b|\bmedication\b|\bprescrib"}]}))
    (tmp_path / "repos.yaml").write_text(yaml.safe_dump({"repos": {}}))
    (tmp_path / "queue").mkdir()
    args = ["--product", "sca", "--no-git-check", "--no-board-check", "--kanban-dir", str(k),
            "--config", str(tmp_path / "repos.yaml"), "--areas-file", str(tmp_path / "bug_areas.yaml"),
            "--probes-file", str(tmp_path / "none.yaml"), "--queue-dir", str(tmp_path / "queue"),
            "--flake-ledger", str(tmp_path / "none.json"), "--bundle"]
    assert bc.main(args) == 0
    out = capsys.readouterr().out
    assert "area medication-orders · 3 row(s)" in out and "SCA-MED-D-1" not in out.split("skipped")[0]
    assert "skipped — not offered:\n  SCA-MED-D-1 (sca line 8) — accepted — its row says so" in out
    assert bc.main(args + ["--json"]) == 0
    d = json.loads(capsys.readouterr().out)
    assert [(r["id"], r["skip"]) for r in d["skipped"]] == [("SCA-MED-D-1", "accepted — its row says so")]
