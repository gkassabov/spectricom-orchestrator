"""[BUG-CENSUS-STATUS-NEXT-1] S7-CORE-89 Lane OC2 — Lane PP 2026-12-18: SCA-RFV-02 listed buildable though its own row
says **CLOSED** `58d64197`. The registry's 14 tables headed `| ID | Finding | Evidence | Sev | Status / Next |` were read
as prose (the status column had to be exactly status / now / state): RFV-02 took OPEN from the RFV-01 row's words and
198 IDs had no state line. Fixtures are the registry's own forms (v1-731 lines 2529, 2764, 2886, 2920, 2921, 3419).
  SN-1  a "Status / Next" table is a status table: the RFV rows read CLOSED from their own Status cell
  SN-2  an open state from a `#` block title yields to the ID's own closed table row below it; a closed title keeps
        its state over an open row (a title never re-opens a closed row; a row never re-opens a closed title)
  SN-3  a status cell: OPEN + an arrow to a Kanban row / a route number is ROUTED; "→ next data route" stays OPEN;
        after `was:` is still history
  SN-4  exact "Status" tables and non-status headers read as before
  SN-5  census(): RFV-02 leaves the buildable list; the counts move as measured (no state line → closed)
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import bug_census as bc  # noqa: E402

HEAD = "| ID | Finding | Evidence | Sev | Status / Next |\n|---|---|---|---|---|\n"
RFV1 = ("| SCA-RFV-01 | Only the whole-note draft keeps the Reason for visit (`useEncounterCompose.ts:524`) — fix proposed "
        "with SCA-RFV-02 | George T0 10-23 12:25 | P2 | **CLOSED** `58d64197` — one helper for all four Subjective "
        "writers · was: **OPEN** — fix proposed with SCA-RFV-02 |")
RFV2 = ("| SCA-RFV-02 | With no booked reason, Reason for visit stays empty after a whole-note draft | George T0 10-23 "
        "12:18 | P2 | **CLOSED** `58d64197` — AI proposes RFV marked Please confirm when none booked or typed · was: "
        "**OPEN** — proposal: AI proposes one marked \"Please confirm\" only when none |")
TITLE = ("## §0 · v1-199 — S7-CORE-33 (10-23 12:3x) — SCA-RFV-01/-02 OPEN (Reason for visit: three paths drop it; empty "
         "when none booked)")


def parse(*blocks):
    return bc.parse("\n".join(blocks))


def test_sn1_status_next_table_is_read():
    r = parse("# SCA Bug Registry", "", HEAD + RFV1 + "\n" + RFV2)
    assert r["SCA-RFV-02"]["cls"] == "closed" and r["SCA-RFV-02"]["state"] == "CLOSED"
    assert r["SCA-RFV-01"]["cls"] == "closed"
    assert bc._status_col(["id", "finding", "evidence", "sev", "status / next"]) == 4


def test_sn2_title_yields_to_own_row_only_when_it_closes():
    r = parse(TITLE, "", HEAD + RFV1 + "\n" + RFV2)
    assert r["SCA-RFV-01"]["state"] == "CLOSED" and r["SCA-RFV-01"]["line"] == 5      # its row, not the title
    closed_title = "## §0 · v1-138 — sweep: **closed 36 items** (SCA-AAA-1 CLOSED `abc12345`)"
    row = "| SCA-AAA-1 | x | y | P2 | **OPEN — unchanged** |"
    r = parse(closed_title, "", HEAD + row)
    assert r["SCA-AAA-1"]["cls"] == "closed" and r["SCA-AAA-1"]["line"] == 1
    prose = "- **SCA-AAA-1 → OPEN** — reopened by a new sighting"                      # prose above a row: as today
    r = parse(prose, "", HEAD + "| SCA-AAA-1 | x | y | P2 | **CLOSED** `abc12345` |")
    assert r["SCA-AAA-1"]["cls"] == "open" and r["SCA-AAA-1"]["line"] == 1


def test_sn3_cell_arrows():
    cell = lambda st: bc._cell_state(st)  # noqa: E731
    assert cell("**OPEN → Kanban 352** (AI-DRAFT-FLAG-1, D-S7CORE32-03; closes only per D-S7CORE32-01)") == "ROUTED"
    assert cell("OPEN → 226; report upstream") == "ROUTED"
    assert cell("OPEN → next data route (dry/apply by id at §8) — dropped from 258a for size") == "OPEN"
    assert cell("OPEN — George (saved)") == "OPEN"
    assert cell("**CLOSED** `58d64197` — one helper") == "CLOSED"
    assert cell("**OPEN → Kanban 321 PROTOCOL-STATE-1b** · **MERGED `8e2d9078` (Kanban 321)**") == "MERGED"
    assert cell("no state words here") is None
    row = "| SCA-WND-13 | x | y | P2 | **OPEN → Kanban 352** (AI-DRAFT-FLAG-1) · was: **OPEN → George ruling (349 R-1)** |"
    r = parse(HEAD + row)
    assert r["SCA-WND-13"]["cls"] == "routed"


def test_sn4_other_headers_as_before():
    r = parse("| ID | Finding | Status |\n|---|---|---|\n| SCA-X-1 | f | **CLOSED** `abc1234` |\n"
              "| SCA-X-2 | f | OPEN — needs Dr. K |")
    assert r["SCA-X-1"]["cls"] == "closed" and r["SCA-X-2"]["cls"] == "open"
    assert bc._status_col(["id", "stature", "statuses"]) is None
    assert bc._status_col(["id", "now"]) == 1 and bc._status_col(["#", "state", "status"]) == 1
    r = parse("| ID | Note |\n|---|---|\n| SCA-Y-1 | → FIXED at `abc12345` |")              # no status column: prose
    assert r["SCA-Y-1"]["cls"] == "closed"


def test_sn5_census_drops_rfv02_from_buildable():
    text = "\n".join([TITLE, "", HEAD + RFV1 + "\n" + RFV2, "",
                      "| ID | Finding | Evidence | Sev | Status / Next |", "|---|---|---|---|---|",
                      "| SCA-250-2 | Visits carry class PRENC | 250 handback R-2 | P3 | OPEN → next data route |"])
    c = bc.census([("sca", "SCA_Bug_Registry_v1-9.md", text)], None, {})
    ids = [r["id"] for r in c["buildable"]]
    assert "SCA-RFV-02" not in ids and "SCA-RFV-01" not in ids and ids == ["SCA-250-2"]
    assert c["counts"]["closed"] == 2 and c["counts"]["none"] == 0
