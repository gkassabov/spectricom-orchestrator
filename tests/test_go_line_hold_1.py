# filename: tests/test_go_line_hold_1.py
"""[GO-LINE-HOLD-1] (list row 136; George 2026-12-26 17:33 ET, D-S7CORE100-04; S7-CORE-99 Lane OR101, S7-CORE-102 Lane WV108): a build whose
approval line says hold is refused, whatever files it edits, in capitals and in small letters. It only adds a refusal: every go line
that passes here passed before, and a sentence about a hold does."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import prefire  # noqa: E402

GO = 'George 2026-11-28 10:13 ET "yes on ra 1-8" (D-S7CORE57-01)'
PLAIN, GUARDED = ["src/components/tasks/TaskRow.tsx"], ["src/lib/clinical/labs/acknowledge-result.ts"]
HELD = ["HOLD — D-S7CORE93-14 is not built before Dr K has answered", "**HOLD** until D-S7CORE95-50", "HELD (D-S7CORE95-50)",
        "D-S7CORE95-50, ON HOLD", "on hold, see D-S7CORE95-50", "Hold: D-S7CORE95-50", "held until his answer, D-S7CORE95-50",
        "D-S7CORE95-50 · On hold since 12-23", GO + " — HOLD", GO + "; hold", GO + " — hold", GO + " — hold until Dr K answers",
        GO + ". Hold until Dr K answers", GO + " — held for Dr K", GO + ", held until T3", GO + " — put on hold 12-23",
        GO + " — now on hold", GO + " — this is on hold", GO + " — on-hold", GO + " — ON-HOLD", GO + " — hold!", GO + ", but on hold",
        GO + " (hold)", GO + ". HOLDING for T3", GO + " - hold, his answer first"]
SPOKEN = ["the E1 standing go — %s. A hold on Sign is added; none is loosened" % GO,
          "the E1 standing go — %s: every slice only adds a check, a line or a hold" % GO,
          '%s. The ruling it carries out: D-S7CORE54-27 (“a HOLD covers the whole result”)' % GO, "%s for `HOLD-MAIN`" % GO,
          "%s. The scores calculated from a value on hold wait too" % GO, "LAB-HOLD-1: %s" % GO, "%s, LAB-HOLD-1" % GO,
          "%s. The threshold stays; the household list too" % GO, 'George 22:10 ET "hold nothing, go"', "%s. The hold is lifted" % GO,
          "%s; results on hold stay on hold" % GO]


def brief(tmp_path, head, name="b.md"):
    b = tmp_path / name
    b.write_text("#!queue repo=clinical-mp model=m effort=e\n\n%s\n\n## CRITICAL CONTEXT\n- HOLD — a word in the text of the brief\n" % head)
    return b


@pytest.mark.parametrize("paths", [PLAIN, GUARDED, [], None], ids=["plain", "guarded", "no-files", "unreadable"])
@pytest.mark.parametrize("text", HELD)
def test_gh1_a_held_line_refuses_every_build(tmp_path, text, paths):
    v = prefire.check_george_go(brief(tmp_path, "## George go: " + text), paths)
    assert not v.ok and "GO-LINE-HOLD" in v.line and "D-S7CORE100-04" in v.line, v.line
    why = prefire._go_text_problem(text)
    assert why and why.startswith("it says '"), why
    b = brief(tmp_path, "## George go: " + text, "c.md")
    assert prefire.george_go(b) is None and "it says" in prefire.george_go_verdict(b)[1]


@pytest.mark.parametrize("paths", [PLAIN, GUARDED], ids=["plain", "guarded"])
@pytest.mark.parametrize("text", SPOKEN)
def test_gh2_a_go_that_speaks_of_a_hold_stays_one(tmp_path, text, paths):
    assert prefire._go_text_problem(text) is None
    assert prefire.check_george_go(brief(tmp_path, "## George go: " + text), paths).ok


@pytest.mark.parametrize("text", ["PENDING: a question", "", "OWED"])
def test_gh3_the_older_refusals_stand_and_a_plain_build_is_not_asked_for_more(tmp_path, text):
    assert prefire._go_text_problem(text)
    b = brief(tmp_path, "## George go: " + text)
    assert not prefire.check_george_go(b, GUARDED).ok
    assert prefire.check_george_go(b, PLAIN).ok             # as before: only a hold is new for a build without a protected path


def test_gh4_any_of_several_lines_and_the_older_form_of_the_line(tmp_path):
    two = brief(tmp_path, "## George go: %s\n## George go: %s — hold" % (GO, GO))
    assert "GO-LINE-HOLD" in prefire.check_george_go(two, PLAIN).line
    old = brief(tmp_path, "## Briefs: George 10:13 ET go on all — on hold until T3; the rest stands", "old.md")
    assert "GO-LINE-HOLD" in prefire.check_george_go(old, PLAIN).line
    later = brief(tmp_path, "## Briefs: George 10:13 ET go on all; the second brief — on hold", "later.md")
    assert prefire.check_george_go(later, PLAIN).ok         # another clause than the one that is read as his go
    none = brief(tmp_path, "## Status: HOLD", "none.md")
    assert prefire.check_george_go(none, PLAIN).ok          # not the approval line; George said the approval line


def test_gh5_the_refusal_reaches_the_verdicts_a_brief_is_queued_by(tmp_path):
    said = []
    for end in ("", " — hold"):
        b = brief(tmp_path, "## George go: %s%s\n\n## ALLOWED FILES\n- `%s`" % (GO, end, PLAIN[0]), "b%d.md" % len(end))
        said.append([v.line for v in prefire.check_opex(b) if not v.ok and "GO-LINE-HOLD" in v.line])
    assert said[0] == [] and len(said[1]) == 1 and GO[:20] in said[1][0]
