"""[BUG-CENSUS-GEORGE-WAIT-1] + [BUG-CENSUS-SUMMARY-LABEL-1] S7-CORE-89 Lane OF — Lane OC2's hand check: two rows that
say "OPEN — George" (no apostrophe) were listed buildable, and OCT2's replay named BUG-S6S33-CONDSEARCH-NO-RESULTS the P0
`next` from a summary line (`**Open bug count post-S6S36**: 3 P0 (<ID> + 2 carried) …`). Fixtures are the registry's own
forms (SCA_Bug_Registry v1-731 lines 3286, 4760, 5031, 5310, 5349, 5362).
  GS-1  "OPEN — George" / "OPEN — George (saved)" / "OPEN — needs George" in a status cell wait on George, not buildable
  GS-2  George named otherwise stays as it was: "ruled George … go" is not waiting; "George's" still is
  GS-3  a bold label naming a count or a summary gives no state; "Open (3):" / "Not closed:" / "FIXED (10):" still do
  GS-4  the CONDSEARCH block as written: no state line, so not buildable and never `next`
  GS-5  census(): the three IDs leave the buildable list; an ordinary open row stays buildable
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import bug_census as bc  # noqa: E402

UIR = ("| ID | Finding | Evidence | Sev | Status / Next |\n|---|---|---|---|---|\n"
       "| SCA-UIR-24 | Research-register rows show in the Labs grid | screen 07 | P3 | OPEN — George (saved) |")
GROQ = ("| Bug | Severity | Status | Note |\n|---|---|---|---|\n"
        "| `BUG-S7CORE9-GROQ-KEY-CLIENT-EXPOSED` | P2 | **OPEN — George** | `VITE_`-prefixed ⇒ in the client bundle. "
        "Rotation is his |")
NEEDS = ("| Bug | Severity | Status | Note |\n|---|---|---|---|\n"
         "| **NEW — `BUG-S7CORE9-ZZZ-NEEDS`** | P2 | **OPEN — needs George** | rotation is George's action |")
COND = "\n".join([
    "### BUG-S6S33-CONDSEARCH-NO-RESULTS — Still OPEN P0",
    "",
    "Not addressed in S6S36. P0 carry. Blocks gate (d). Recon needed for S6S37.",
    "- (d) 0 P0 open — 🔴 NOT CLEARED — BUG-S6S33-CONDSEARCH-NO-RESULTS still open",
    "- **Open bug count post-S6S36**: 3 P0 (BUG-S6S33-CONDSEARCH-NO-RESULTS + 2 carried) + ~12 P1 + 5 P2 + 4 P3",
])
PLAIN = ("| ID | Finding | Evidence | Sev | Status / Next |\n|---|---|---|---|---|\n"
         "| SCA-ZZZ-9 | A plain open defect | x.ts:1 | P2 | OPEN |")


def test_gs1_open_dash_george_waits():
    for text, i in ((UIR, "SCA-UIR-24"), (GROQ, "BUG-S7CORE9-GROQ-KEY-CLIENT-EXPOSED"), (NEEDS, "BUG-S7CORE9-ZZZ-NEEDS")):
        r = bc.parse(text)[i]
        assert r["cls"] == "open" and r["wait_kind"] == "waiting", (i, r)
    assert bc._wait("OPEN — George (saved)") == ("waiting", "OPEN — George")
    assert bc._wait("OPEN - George") == ("waiting", "OPEN - George")
    assert bc._wait("OPEN — needs George") == ("waiting", "needs George")


def test_gs2_other_george_words_unchanged():
    assert bc._wait("OPEN → Roadmap §4BW.9, ruled George 2026-11-16 21:04 \"go\"")[1] == "→ Roadmap"
    assert bc._wait("OPEN, ruled George 2026-11-16 21:04 go — build it") is None
    assert bc._wait("OPEN — George's call") == ("waiting", "George's")
    assert bc._wait("OPEN — Georgette's fixture") is None


def test_gs3_summary_labels_give_no_state():
    assert bc._label_state("Open bug count post-S6S36") is None
    assert bc._label_state("Open items total") is None
    assert bc._label_state("Closed this session — summary") is None
    assert bc._label_state("Open (3):") == "OPEN"
    assert bc._label_state("Not closed (2):") == "OPEN"
    assert bc._label_state("FIXED (10):") == "CLOSED"
    assert bc._label_state("Lane R2 checked, no defect → CLOSED (3):") == "CLOSED"


def test_gs4_condsearch_block_has_no_state_line():
    r = bc.parse(COND)["BUG-S6S33-CONDSEARCH-NO-RESULTS"]
    assert r["cls"] == "none" and r["state"] is None, r
    listed = "- **Open (2):** BUG-S6S33-CONDSEARCH-NO-RESULTS · SCA-ZZZ-9"       # a real state label still reads
    assert bc.parse(listed)["BUG-S6S33-CONDSEARCH-NO-RESULTS"]["cls"] == "open"


def test_gs5_census_buildable_list():
    text = "\n\n".join([UIR, GROQ, COND, PLAIN])
    c = bc.census([("sca", "SCA_Bug_Registry_v1-9.md", text)], None, {})
    ids = [r["id"] for r in c["buildable"]]
    assert ids == ["SCA-ZZZ-9"], ids
    assert sorted(r["id"] for r in c["waiting"]) == ["BUG-S7CORE9-GROQ-KEY-CLIENT-EXPOSED", "SCA-UIR-24"]
    assert c["counts"]["none"] == 1 and c["counts"]["buildable"] == 1
