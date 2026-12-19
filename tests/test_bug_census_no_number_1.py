# filename: tests/test_bug_census_no_number_1.py
"""BUG-CENSUS-NO-NUMBER-1 — `scripts/bug_census.py` reads Bug Registry IDs with no trailing number (L-883: HRTO1's row
BUG-S7CORE8-HRT-GU-ORACLE was invisible to the census; 129 such IDs in SCA_Bug_Registry v1-730). Scratch text only.
  NN-1  the ID pattern reads `BUG-S7CORE8-HRT-GU-ORACLE` and `SCA-T2-24-70`, not `SCA-FLAKY`, `SCA-FLAKY-…`, lower case
        or a longer token
  NN-2  the topmost state line wins for an un-numbered ID, its severity from an older line
  NN-3  an open un-numbered row is buildable with its severity; it ends the text of the ID before it
  NN-4  a Status / Severity table row gives an un-numbered ID its state and severity
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import bug_census as bc  # noqa: E402


def test_nn1_pattern():
    line = ("BUG-S7CORE8-HRT-GU-ORACLE and SCA-T2-24-70 · SCA-FLAKY family · SCA-FLAKY-… rows · bug-s7core8-x-y · "
            "XBUG-S7CORE8-A-B · BUG-S7CORE11-NO-VERSION-UPGRADE-PATH.")
    assert bc._ID.findall(line) == ["BUG-S7CORE8-HRT-GU-ORACLE", "SCA-T2-24-70",
                                    "BUG-S7CORE11-NO-VERSION-UPGRADE-PATH"]


def test_nn2_topmost_state_and_older_severity():
    text = ("# SCA Bug Registry\n"
            "## v1-730 — S7-CORE-88 EOS\n"
            "- BUG-S7CORE8-HRT-GU-ORACLE → CLOSED by hand (the auto-close named another word)\n"
            "## v1-100 — older\n"
            "- NEW BUG-S7CORE8-HRT-GU-ORACLE (P2) — the oracle asserts the unsafe outcome\n")
    r = bc.parse(text)["BUG-S7CORE8-HRT-GU-ORACLE"]
    assert (r["cls"], r["state"], r["line"], r["sev"]) == ("closed", "CLOSED", 3, 2)


def test_nn3_open_row_buildable_and_ends_previous_text():
    text = ("# SCA Bug Registry\n"
            "## v1-9 — sweep\n"
            "- NEW BUG-S7CORE7-AGE-DISAGREE (P2) — two ages disagree on one page\n"
            "- SCA-DR2-01 closed here; BUG-S7CORE7-SYNTH-SEED-RED → Kanban 900\n")
    recs = bc.parse(text)
    assert recs["BUG-S7CORE7-AGE-DISAGREE"]["cls"] == "open"
    assert recs["BUG-S7CORE7-SYNTH-SEED-RED"]["cls"] == "routed"
    assert recs["SCA-DR2-01"]["cls"] == "none"          # the arrow after the next ID is that ID's, not SCA-DR2-01's
    c = bc.census([("sca", "SCA_Bug_Registry_v1-9.md", text)])
    assert [(x["id"], x["sev"]) for x in c["buildable"]] == [("BUG-S7CORE7-AGE-DISAGREE", 2)]
    assert c["counts"]["open"] == 1 and c["counts"]["routed"] == 1


def test_nn4_status_table_row():
    text = ("# SCA Bug Registry\n"
            "## v1-50 — table\n"
            "| ID | Severity | Status |\n"
            "|---|---|---|\n"
            "| BUG-S7CORE7-CMP-CBC-RANGE | P2 | OPEN — needs a range |\n"
            "| BUG-S7CORE9-SUITE-NEVER-TERMINATES | P1 | CLOSED — e1c424e |\n")
    recs = bc.parse(text)
    assert (recs["BUG-S7CORE7-CMP-CBC-RANGE"]["cls"], recs["BUG-S7CORE7-CMP-CBC-RANGE"]["sev"]) == ("open", 2)
    assert recs["BUG-S7CORE9-SUITE-NEVER-TERMINATES"]["cls"] == "closed"
