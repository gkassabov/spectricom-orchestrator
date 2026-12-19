# filename: tests/test_ask_lint_plain_1.py
"""ASK-LINT-PLAIN-1 — `ask_lint.py`: an ask gives a plain description beside every internal ID (L-809, boot card §1);
report-only — never refused, never in problems() / prefire. Scratch files only.
  AP-1  a bare label ("mt2", "Kanban 2018", "TEN-8") in an ask is named
  AP-2  described forms: `ID (words)`, `ID — words`, `ID: words`, `ID's words`, `words words (ID)`
  AP-3  cites (D-S7CORE…, L-NNN, S7-CORE-N) and common technical / clinical words are not judged
  AP-4  a group joined by `,` `/` `and` shares one description; an ID described once is described everywhere
  AP-5  report-only: problems() and brief_problems() carry no PLAIN line; the CLI prints it, counts it, keeps exit 0
  AP-6  ASK_LINT_PLAIN=off skips it
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import ask_lint  # noqa: E402

GOOD_REC = " Rec: yes — it unblocks the member home page."


def test_ap1_bare():
    assert ask_lint.plain_missing("Ask George: fire mt2 now." + GOOD_REC) == ["mt2"]
    assert ask_lint.plain_missing("Mint Kanban 2018 and close TEN-8." + GOOD_REC) == ["Kanban 2018", "TEN-8"]
    assert ask_lint.plain_missing("Fire `mt2` now." + GOOD_REC) == ["mt2"]


def test_ap2_described():
    for s in ("Fire mt2 (the member trends route) now.", "Fire mt2 — the member trends route.",
              "Fire mt2: the member trends route.", "Fold mt2's member trends work in.",
              "Fire the member trends route (mt2) now."):
        assert ask_lint.plain_missing(s + GOOD_REC) == [], s


def test_ap3_not_judged():
    s = ("Per D-S7CORE57-01, L-809 and S7-CORE-89, check the sha256, the HbA1c and ICD-10 codes, HL7 feeds, PHQ-9 "
         "scores and the T2 pass." + GOOD_REC)
    assert ask_lint.plain_missing(s) == []


def test_ap4_groups_and_once():
    assert ask_lint.plain_missing("Dark theme (VL-8, PP-R-79 both themes) is off." + GOOD_REC) == []
    assert ask_lint.plain_missing("Follow-up row 687 HARDSTOP-CLONE-PATHS-1 (re-check the hard stop)." + GOOD_REC) == []
    assert ask_lint.plain_missing("Fire mt2 (the member trends route); then mt2 merges." + GOOD_REC) == []
    assert ask_lint.plain_missing("Fire mt2 (the member trends route) and psv5c." + GOOD_REC) == ["psv5c"]


BRIEF = """# brief

## OPEN ITEMS (decided, flagged)
1. **Fire mt2 after BRT1.** Rec: yes — it unblocks the member home page.
"""


def test_ap5_report_only(tmp_path, monkeypatch, capsys):
    for v in ("ASK_LINT", "ASK_LINT_PLAIN", "ASK_LINT_POOL", "OWNER_READY"):
        monkeypatch.delenv(v, raising=False)
    b = tmp_path / "b.md"
    b.write_text(BRIEF)
    assert ask_lint.problems(BRIEF, "b.md") == []
    assert ask_lint.brief_problems(b) == []
    lines = ask_lint.plain_problems(BRIEF, "b.md")
    assert len(lines) == 1 and lines[0].startswith("PLAIN ⚠ ASK-LINT-PLAIN — b.md:4 an ask names mt2, BRT1 ")
    assert ask_lint.main([str(b)]) == 0
    out = capsys.readouterr().out
    assert "PLAIN ⚠ ASK-LINT-PLAIN" in out and "1 ask(s), 0 without a rec, 1 plain-name warning(s) (report-only)" in out


def test_ap6_off(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("ASK_LINT", raising=False)
    monkeypatch.setenv("ASK_LINT_PLAIN", "off")
    b = tmp_path / "b.md"
    b.write_text(BRIEF)
    assert ask_lint.plain_problems(BRIEF) == []
    assert ask_lint.main([str(b)]) == 0
    assert "PLAIN" not in capsys.readouterr().out
