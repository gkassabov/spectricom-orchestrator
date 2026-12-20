# filename: tests/test_bug_census_stale_1.py
"""BUG-CENSUS-STALE-1 — `scripts/bug_census.py --bundle` lists a row whose fix is merged under "close these" and never
offers it (S7-CORE-91 Lane OE2; Lane CN 21:03 ET: SCA-GATE-PIN-REACH-1 offered though orchestrator 9c40c509 /
Kanban 1487-1488 merged its fix). Scratch registry, Kanban and config under tmp_path; no git read.
  SS-1  id_phrases: the ID's own 2+-word runs, prefix / source tags / trailing number dropped, 7+ chars, longest first
  SS-2  kanban_merged: MERGED / DONE / CLOSED rows (any case) only
  SS-3  a buildable row a merged Kanban row's Item names by its ID words is stale (repo said); a flaky row never is
  SS-4  an on-the-Kanban row whose every naming row is merged is stale; one with an open row is not
  SS-5  CLI --bundle: the pick skips it, "close these" names it with its Kanban rows; without --bundle unchanged
"""
import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import bug_census as bc  # noqa: E402

HEAD = "| # | Item | Scope | Brief | State | Exec | Notes |\n|---|---|---|---|---|---|---|\n"


def krow(n, item, state):
    return f"| {n} | {item} | scope | brief | {state} | x | y |"


def test_ss1_id_phrases():
    assert bc.id_phrases("SCA-GATE-PIN-REACH-1") == ["GATE-PIN-REACH", "PIN-REACH", "GATE-PIN"]
    assert bc.id_phrases("SCA-T3-266-F2") == []
    assert "NEEDS-INPUT" in bc.id_phrases("SCA-T3-NEEDS-INPUT-ORANGE-1")
    assert all(len(p) >= 7 for p in bc.id_phrases("SCA-AB-CD-1")) and bc.id_phrases("SCA-AB-CD-1") == []


def test_ss2_kanban_merged():
    lines = [krow(1487, "`PREFIRE-PIN-GREP-1` (§13 PIN-REACH; repo orchestrator)", "merged `9c40c509`"),
             krow(1500, "`OTHER-1`", "DONE"), krow(1501, "`OPEN-1`", "READY"), krow(1502, "`X-1`", "PROPOSED · brief owed"),
             "| 1503 | broken row"]
    m = bc.kanban_merged(lines)
    assert [(n, st) for n, st, _ in m] == [("1487", "merged"), ("1500", "DONE")]


def _c(rows, board=None):
    b = [dict(id=i, text=t, sev=3, product="sca", line=n, board=bd) for n, (i, t, bd) in enumerate(rows, 1)]
    return {"buildable": [r for r in b if not r["board"]], "board": [r for r in b if r["board"]]}


def test_ss3_phrase_stale():
    merged = [("1487", "merged", "`PREFIRE-PIN-GREP-1` (§13 PIN-REACH; repo orchestrator)")]
    c = _c([("SCA-GATE-PIN-REACH-1", "add the guards to the related set", None),
            ("SCA-FLAKY-PIN-REACH-GUARD-1", "a flaky guard", None),
            ("SCA-WIDGET-ONE-1", "a widget", None)])
    out = bc.stale(c, merged)
    assert [r["id"] for r in out] == ["SCA-GATE-PIN-REACH-1"]
    assert out[0]["stale"] == "Kanban 1487 merged name PIN-REACH (repo orchestrator)"
    assert [r["id"] for r in c["buildable"]] == ["SCA-FLAKY-PIN-REACH-GUARD-1", "SCA-WIDGET-ONE-1"]
    c = _c([("SCA-GATE-PIN-REACH-1", "x", None)])
    assert bc.stale(c, [("9", "merged", "`PINREACH-1` pin reach")]) == [] and len(c["buildable"]) == 1


def test_ss4_board_all_merged():
    c = _c([("SCA-A-DONE-1", "x", ["2096 merged", "2097 MERGED"]), ("SCA-B-HALF-1", "y", ["2098 merged", "2099 READY"])])
    out = bc.stale(c, [])
    assert [r["id"] for r in out] == ["SCA-A-DONE-1"] and "every row naming it is merged" in out[0]["stale"]
    assert [r["id"] for r in c["board"]] == ["SCA-B-HALF-1"]


def _world(tmp_path):
    k = tmp_path / "kanban"
    k.mkdir()
    rows = [("SCA-MED-A-1", "P3", "the MedicationRequest sig is wrong"), ("SCA-MED-B-1", "P2", "a medication dose row"),
            ("SCA-MED-C-1", "P4", "prescribing note"), ("SCA-GATE-PIN-REACH-1", "P3", "a medication guard reach")]
    (k / "SCA_Bug_Registry_v1-3.md").write_text("# SCA Bug Registry\n## v1-3 — rows (2026-12-19)\n" + "".join(
        f"- **NEW {i} ({s}) → OPEN.** {t}\n" for i, s, t in rows))
    (k / "SCP_Kanban_v0-9.md").write_text("# Kanban\n" + HEAD + krow(1487, "`PREFIRE-PIN-GREP-1` (PIN-REACH; repo "
                                                                      "orchestrator)", "merged") + "\n")
    (tmp_path / "bug_areas.yaml").write_text(yaml.safe_dump({"areas": [
        {"name": "medication-orders", "pattern": r"\bMedicationRequest\b|\bmedication\b|\bprescrib"}]}))
    (tmp_path / "repos.yaml").write_text(yaml.safe_dump({"repos": {}}))
    (tmp_path / "queue").mkdir()
    return ["--product", "sca", "--no-git-check", "--kanban-dir", str(k), "--config", str(tmp_path / "repos.yaml"),
            "--areas-file", str(tmp_path / "bug_areas.yaml"), "--probes-file", str(tmp_path / "none.yaml"),
            "--queue-dir", str(tmp_path / "queue"), "--flake-ledger", str(tmp_path / "none.json")]


def test_ss5_cli(tmp_path, capsys):
    args = _world(tmp_path)
    assert bc.main(args) == 0
    plain = capsys.readouterr().out
    assert "close these" not in plain and "SCA-GATE-PIN-REACH-1" in plain
    assert bc.main(args + ["--bundle"]) == 0
    out = capsys.readouterr().out
    lines = out.split("\n")
    assert lines[:2] == plain.split("\n")[:2]
    assert lines[2].startswith("next bundle: CLINICAL `00` → clinical-mp · area medication-orders · 3 row(s)")
    block = out.split("close these")[0]
    assert "SCA-GATE-PIN-REACH-1" not in block
    assert ("close these — fix merged, registry still open (verify, then close; not offered):\n"
            "  SCA-GATE-PIN-REACH-1 (sca line 6) — Kanban 1487 merged name PIN-REACH (repo orchestrator)") in out
    assert bc.main(args + ["--bundle", "--json"]) == 0
    d = json.loads(capsys.readouterr().out)
    assert [r["id"] for r in d["stale"]] == ["SCA-GATE-PIN-REACH-1"] and d["skipped"] == []
