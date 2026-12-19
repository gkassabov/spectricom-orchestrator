# filename: tests/test_bug_rows_own_list_1.py
"""BUG-ROWS-OWN-LIST-1 (S7-CORE-89 Lane L; L-883) — the daemon's `## Bug rows:` reader reads the line's own list.
HRTO1's line `BUG-S7CORE8-HRT-GU-ORACLE (P2; AI-USER-001 only since 19ba8ed4)` closed AI-USER-001 and missed the real
row (SCA_Bug_Registry v1-729); TEN-1, E-2 and CD-12 were closed the same way from `(…)` / `none (…)` notes.
  OL-1  HRTO1's line reads BUG-S7CORE8-HRT-GU-ORACLE only (an ID with no trailing number is an ID)
  OL-2  `none …` lines read no ID, whatever their note names
  OL-3  every `(…)` span is dropped, nested ones too; the rest of the list is read in order, once each
  OL-4  the forms the daemon read before still read the same; bug_line gives the raw text or None
"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import bug_registry_write as brw  # noqa: E402


def brief(tmp_path, line, name="x.md"):
    p = tmp_path / name
    p.write_text("#!queue model=m effort=e repo=clinical-mp\n\n# X\n\n" + line + "\n")
    return p


def test_ol1_hrto1_line_reads_the_real_row(tmp_path):
    p = brief(tmp_path, "## Bug rows: BUG-S7CORE8-HRT-GU-ORACLE (P2; AI-USER-001 only since 19ba8ed4)")
    assert brw.bug_ids(p) == ["BUG-S7CORE8-HRT-GU-ORACLE"]
    assert brw.ids_in("BUG-S7CORE11-NO-VERSION-UPGRADE-PATH") == ["BUG-S7CORE11-NO-VERSION-UPGRADE-PATH"]


@pytest.mark.parametrize("text", [
    "none (TLR1's QC-TEN-1 list names these readers as owed slices)",
    "none (TEN-1 slice c, planned in the SDLC)",
    "none (AR1's SCA-AGENT-ROUTING-NO-RECORD-1 closed at its merge; this is its OPEN ITEMS 2)",
    "none", "None — a carried OPEN ITEM (E-2)", "`none`", "",
])
def test_ol2_none_reads_no_id(tmp_path, text):
    assert brw.ids_in(text) == []
    assert brw.bug_ids(brief(tmp_path, "## Bug rows: " + text)) == []


def test_ol3_parentheses_are_notes(tmp_path):
    assert brw.ids_in("SCA-A-1 (P2; see (CD-12) and E-2), SCA-B-2") == ["SCA-A-1", "SCA-B-2"]
    assert brw.ids_in("SCA-T2G-TIMELINE-OLD-ABNORMAL-1 (CD-12), SCA-T2G-TIMELINE-OLD-ABNORMAL-1") == \
        ["SCA-T2G-TIMELINE-OLD-ABNORMAL-1"]
    assert brw.own_list("A-1 (x (y) z) B-2") .split() == ["A-1", "B-2"]


def test_ol4_old_forms_and_bug_line(tmp_path):
    p = brief(tmp_path, "## Bug Registry rows: `SCA-A-1` · SCA-B-RED-2, SCA-A-1 (P2)")
    assert brw.bug_ids(p) == ["SCA-A-1", "SCA-B-RED-2"]
    assert brw.bug_line(p).strip() == "`SCA-A-1` · SCA-B-RED-2, SCA-A-1 (P2)"
    p = brief(tmp_path, "## Bug row: SCA-T3R-AVS-UNFLAGGED-PLAN-LINE-1")
    assert brw.bug_ids(p) == ["SCA-T3R-AVS-UNFLAGGED-PLAN-LINE-1"]
    p = brief(tmp_path, "## Kanban: SCP_Kanban row 1\nBody names SCA-C-1 but no header does.")
    assert brw.bug_line(p) is None and brw.bug_ids(p) == [] and brw.bug_line(tmp_path / "absent.md") is None
