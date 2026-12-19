# filename: tests/test_bug_row_head_only_1.py
"""BUG-ROW-HEAD-ONLY-1 (S7-CORE-89 Lane L; L-883) — the daemon closes only an ID the registry carries as a row of its own.
  RH-1  row forms the registry writes are rows (first on the line, a state word right before, its own severity after)
  RH-2  an ID only mentioned inside other rows is not a row (AI-USER-001, TEN-1, CD-12 as the registry carried them)
  RH-3  close_edit says such an ID and leaves it; with no other row closable nothing is written (Refused)
  RH-4  close_edit closes a no-number row (BUG-S7CORE8-HRT-GU-ORACLE) and keeps its unknown / closed words as before
"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import bug_registry_write as brw  # noqa: E402

REG = [
    "# SCA Bug Registry",
    "## v1-9 — block",
    "- **BUG-S7CORE8-HRT-GU-ORACLE (P2, Dr K's) — AI-USER-001 declared red (`unit-baseline.declared.ts:17-24`):** her "
    "question",
    "- **NEW SCA-ALPHA-1 (P2) → OPEN** first",
    "- **SCA-OLD-1 (P2) → FIXED** at `11111111`",
    "back · trigger = clinician without a practice role after the TEN-1 d3 resolver change",
    "- **CORRECTION SCA-T2G-TIMELINE-OLD-ABNORMAL-1 (CD-12) → P2, widened, OPEN",
    "",
]


@pytest.mark.parametrize("line, bug", [
    ("- **NEW SCA-X-1 (P2) → OPEN** first", "SCA-X-1"),
    ("- **SCA-X-1 → FIXED** at `abcdef12`", "SCA-X-1"),
    ("  - **SCA-X-1 → FIXED** at `abcdef12`", "SCA-X-1"),
    ("| **NEW — `BUG-S7CORE8-HRT-GU-ORACLE`** | **P2** | **OPEN — needs Dr. K** |", "BUG-S7CORE8-HRT-GU-ORACLE"),
    ("| SCA-591-R1-EXPORT-1 | 591 handback R-1 (member export scope) |", "SCA-591-R1-EXPORT-1"),
    ("- **NEW (P3):** SCA-341N13B-F2-FOLLOWUP-DRAFT-1 — a draft raised on a follow-up", "SCA-341N13B-F2-FOLLOWUP-DRAFT-1"),
    ("drops an order. Same family: SCA-341N16-F2-MEDSPAGE-READERS-1 (P3 — `MedicationsPage.tsx:46`",
     "SCA-341N16-F2-MEDSPAGE-READERS-1"),
    ("- **NEW SCA-A-1 (P4) · NEW SCA-B-2 (P4) → OPEN → ROUTED**", "SCA-B-2"),
    ("- **WIDEN SCA-582R-R2-TASK-COMPLETE-NO-AUDIT-1 (P2 as registered, stays OPEN)", "SCA-582R-R2-TASK-COMPLETE-NO-AUDIT-1"),
])
def test_rh1_row_forms(line, bug):
    assert brw.row_head([line], bug)


@pytest.mark.parametrize("bug", ["AI-USER-001", "TEN-1", "CD-12"])
def test_rh2_mentions_inside_other_rows(bug):
    assert brw._mentions(REG, bug) and not brw.row_head(REG, bug)


def test_rh3_close_edit_leaves_a_word():
    said = []
    with pytest.raises(brw.Refused) as e:
        brw.close_edit(["AI-USER-001"], "abcdef12", "r", "t", [], said)(list(REG), 9)
    assert "AI-USER-001: named only inside other rows, never a row of its own — left" in str(e.value)
    said = []
    body, words = brw.close_edit(["SCA-ALPHA-1", "TEN-1"], "abcdef12", "r", "t", [], said)(list(REG), 9)
    assert "- **SCA-ALPHA-1 → FIXED** at `abcdef12`" in "\n".join(body) and "TEN-1 → FIXED" not in "\n".join(body)
    assert said == ["TEN-1: named only inside other rows, never a row of its own — left"]


def test_rh4_no_number_row_closes_and_old_words_stay():
    said = []
    body, words = brw.close_edit(["BUG-S7CORE8-HRT-GU-ORACLE", "SCA-NOPE-1", "SCA-OLD-1"], "abcdef12", "r", "t",
                                 ["2016"], said)(list(REG), 9)
    assert body[:2] == REG[:2] and body[2].startswith("## v1-10 — t (")
    assert body[3] == ("- **BUG-S7CORE8-HRT-GU-ORACLE → FIXED** at `abcdef12` (auto-close by t; route r; Kanban 2016; "
                       "rule #15 handback read owed).")
    assert body[4] == "" and body[5:] == REG[2:]
    assert said == ["SCA-NOPE-1: not in the registry — left", "SCA-OLD-1: its newest line already says closed — left"]
    assert words == "BUG-S7CORE8-HRT-GU-ORACLE → FIXED at `abcdef12` (route r)"
