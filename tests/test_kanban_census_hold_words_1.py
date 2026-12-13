# filename: tests/test_kanban_census_hold_words_1.py
"""KANBAN-CENSUS-HOLD-WORDS-1 — a backlog row that waits on a George ruling, on Dr K, or on the pre-patient-#1 gate is
"hold", not "author". SCP_Kanban_v0-2150 rows 149 / 151 / 170 (copied below) read as "author" and the census named row
149 next (L-800: never report held work as authorable, never the other way round).
  HW-1  the three real rows → hold; next_row skips them
  HW-2  a plain backlog row → author, as before; the words may sit in the State, the Item or the Brief cell
"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import kanban_census as kc  # noqa: E402

HEAD = "| # | Item | Why | Brief | State | Executor | Gate notes |\n|---|---|---|---|---|---|---|\n"
REAL = [
    "| 149 | `TAG-BACKFILL-1` (93/99 FL) | historic AI artifacts get the authorship tag so the server gate covers them | "
    "to author | `BACKLOG` — **George ruling** (live synth data) | same | dry-run first; by id |",
    "| 151 | `BINARY-ACCESS-1` (**pre-patient-#1**, 93 FL4, 99 FL7) | Binary cannot be restricted on Medplum 5.1.10 | "
    "design first | `BACKLOG` | — | — |",
    "| 170 | `REGISTER-WORDING-1` (**D-S7CORE19-13**; 115 handback §1.6) | the nine ruling texts | to author | "
    "`BACKLOG` — **Dr K confirms the wording at her review first** | same | — |",
]
PLAIN = "| 171 | `PLAIN-1` (ORCH tier) | w | not authored | backlog (x) | - | - |"


def recs(lines, tmp_path):
    q = tmp_path / "queue"
    q.mkdir(exist_ok=True)
    return {r["row"]: r for r in kc.census(("# K\n\n" + HEAD + "\n".join(lines) + "\n").split("\n"), q)}


def test_hw1_real_rows_hold(tmp_path):
    by = recs(REAL + [PLAIN], tmp_path)
    assert {n: by[n]["cls"] for n in (149, 151, 170)} == {149: "hold", 151: "hold", 170: "hold"}
    assert kc.next_row(list(by.values()))["row"] == 171


@pytest.mark.parametrize("cell, where", [("George's ruling first", "state"), ("Dr K review", "item"),
                                         ("design first", "brief")])
def test_hw2_plain_is_author_words_anywhere(tmp_path, cell, where):
    assert recs([PLAIN], tmp_path)[171]["cls"] == "author"
    row = {"state": PLAIN.replace("backlog (x)", f"backlog ({cell})"),
           "item": PLAIN.replace("(ORCH tier)", f"(ORCH tier; {cell})"),
           "brief": PLAIN.replace("not authored", cell)}[where]
    assert recs([row], tmp_path)[171]["cls"] == "hold"
