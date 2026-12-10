# filename: tests/test_sf23_hashed_answer_map_1.py
"""SF23-HASHED-ANSWER-MAP-1 — a route that edits a label inside a hashed answer runs SMALL-FIXES-23.

LESSONS L-745 (5th instance of L-719; George 2026-12-09 19:18 ET "Yes to P1–P5"): SMALL-FIXES-23 due-context pins two
sha256 hashes of the whole Longevity programme answer, which carries the cadence table's due labels. A hash holds no
literal, so neither the import graph nor the literal expansion relates it: 1306r changed DEXA's label in cadence.ts →
SF23 red on main 17:02 → 22:19 (P0 1310). clinical-mp's `unit_related_extra` now declares the edge.

  SF-1  the real clinical-mp entry: a diff to cadence.ts adds the SF23 due-context test to the unit related set
  SF-2  controls: another path adds nothing; the test already chosen is not added twice; the read-map rule unchanged
  SF-3  its own key `unit_hashed_answers` (the read-map list stays as written); a malformed one is a warning
"""
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import orchestrator  # noqa: E402

SF23 = "src/lib/cds/care-gaps/__tests__/small-fixes-23-due-context.test.ts"
CADENCE = "src/lib/clinical/longevity/cadence.ts"
PIN = "scripts/__tests__/gen-member-allowlist.test.ts"


def real(monkeypatch):
    entry = yaml.safe_load((ROOT / "config" / "repos.yaml").read_text(encoding="utf-8"))["repos"]["clinical-mp"]
    monkeypatch.setattr(orchestrator, "ACTIVE_REPO_CONFIG",
                        {k: entry[k] for k in ("unit_related_extra", "unit_hashed_answers") if k in entry})
    return entry


def test_sf1_a_cadence_change_runs_sf23(tmp_path, monkeypatch):
    real(monkeypatch)
    added, said = orchestrator._unit_related_extra(tmp_path, {CADENCE}, {SF23, PIN, "src/x.test.ts"}, set())
    assert added == {SF23}, added
    assert f"{CADENCE} → {SF23}" in said and f"touched {CADENCE}" in said, said


def test_sf2_controls(tmp_path, monkeypatch):
    real(monkeypatch)
    assert orchestrator._unit_related_extra(tmp_path, {"src/lib/other.ts"}, {SF23, PIN}, set())[0] == set()
    assert orchestrator._unit_related_extra(tmp_path, {CADENCE}, {SF23, PIN}, {SF23})[0] == set()
    assert orchestrator._unit_related_extra(tmp_path, {"docs/portal-read-map.md"}, {SF23, PIN}, set())[0] == {PIN}


def test_sf3_its_own_key(tmp_path, monkeypatch):
    entry = real(monkeypatch)
    assert entry["unit_related_extra"] == [{"when": ["docs/portal-read-map.md"], "when_named_in": "docs/portal-read-map.md",
                                            "add": [PIN]}]
    assert entry[orchestrator.UNIT_HASHED_ANSWERS_KEY] == [{"when": [CADENCE], "add": [SF23]}]
    monkeypatch.setattr(orchestrator, "ACTIVE_REPO_CONFIG", {orchestrator.UNIT_HASHED_ANSWERS_KEY: "x"})
    assert orchestrator._unit_related_extra(tmp_path, {CADENCE}, {SF23}, set()) == (set(), "")
