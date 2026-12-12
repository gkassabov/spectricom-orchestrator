"""[ASK-LINT-1] Kanban 1506 (backlog 1494) — retro 12-04→12-11 §13, rule #5, L-767 / L-772; RA-3.

Every ask to George carries the call and its one-line reason (`Rec: <call> — <why>`); one without is refused before it
goes out. Code sees asks in briefs (refused at enqueue: `prefire.py --enqueue` and the daemon's enqueue) and in any
file Gemma runs `ask_lint.py` on (a handback's OPEN ITEMS, an ask file).
  A-1  an OPEN ITEMS item without `Rec:` ⇒ refused; `Rec: keep.` (no reason) ⇒ refused; with a reason ⇒ clean
  A-2  an "Ask George" item anywhere needs it too; `(rec: yes) … — why` passes
  A-3  what is not an ask: a "none" item, a code fence, prose after the section's end; a sub-bullet is its item's
  A-4  prefire: enqueue_problems and check(enqueue=True) carry the ASK line; the fire (check()) does not
  A-5  the daemon's enqueue refuses it and copies nothing into queue/
  A-6  ASK_LINT=off; the CLI's exits 0 / 1 / 2
"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import ask_lint  # noqa: E402
import prefire  # noqa: E402
from tests.test_control_scope import Daemon  # noqa: E402

BAD = """# brief

## OPEN ITEMS (decided, flagged)
- 1. The drop-in is installed only with George's go.
- 2. Three briefs in one route. Rec: keep.
- 3. The listen worker stays out. Rec: keep out — its 90 s start timeout would fail a night.
"""


class TestA1OpenItems:
    def test_items_without_a_rec_and_its_reason_are_refused(self):
        out = ask_lint.problems(BAD, "b.md")
        assert len(out) == 2
        assert out[0].startswith("ASK ❌ ASK-LINT — b.md:4 an ask without a recommendation and its reason (no `Rec:`)")
        assert "b.md:5" in out[1] and "`Rec:` with no reason (1 word after it" in out[1]

    def test_a_rec_with_its_reason_is_clean(self):
        assert ask_lint.problems(BAD.replace("go.\n", "go. Rec: install after merge — the hold only works once in.\n")
                                 .replace("Rec: keep.", "Rec: keep — the ruled trio, one route."), "b.md") == []


class TestA2AskGeorge:
    def test_an_ask_george_item_outside_a_section(self):
        text = ("## AFTER MERGE\n- **Ask George (rec: yes)** to install the drop-in — it touches the MiniG cron.\n"
                "- **Ask George** to add pkill to blockedCommands.\n- Gemma restarts the daemon.\n")
        out = ask_lint.problems(text, "b.md")
        assert len(out) == 1 and "b.md:3" in out[0]


class TestA3NotAsks:
    def test_none_fences_section_end_and_sub_bullets(self):
        text = ("## OPEN ITEMS\n- none\n\n```\n- an ask in a fence, no rec\n```\n"
                "- Keep the re-pin?\n  - Rec: keep — it adds the transitive check.\n"
                "## RUN COMMAND\n- run it, no rec here\n")
        assert ask_lint.asks(text)[0][1].startswith("Keep the re-pin?") and len(ask_lint.asks(text)) == 1
        assert ask_lint.problems(text) == []

    def test_a_title_holding_the_word_asks_is_not_a_section(self):
        text = "# BUNDLE-1 — asks without a rec refused\n\n## CRITICAL CONTEXT\n- **Why:** the 12-10 stop.\n"
        assert ask_lint.asks(text) == []
        assert [t for _, t in ask_lint.asks("## 2. Open questions\n- Ship it?\n")] == ["Ship it?"]

    def test_a_subsection_stays_inside(self):
        text = "## OPEN ITEMS\n### 1\n- Ship it?\n## NEXT\n- x\n"
        assert [t for _, t in ask_lint.asks(text)] == ["Ship it?"]


@pytest.fixture
def brief(tmp_path):
    p = tmp_path / "00000x1-ask.md"
    p.write_text("#!queue model=m effort=e repo=orchestrator\n\n# X\n\n" + BAD.split("\n", 2)[2])
    return p


class TestA4Prefire:
    def test_enqueue_problems_carry_it(self, brief):
        assert [l for l in prefire.enqueue_problems(brief) if l.startswith("ASK ❌")] != []

    def test_check_at_enqueue_carries_it_the_fire_does_not(self, brief, monkeypatch):
        monkeypatch.setattr(prefire, "check_kanban", lambda p: ("A1 KANBAN — stubbed", None))
        monkeypatch.setattr(prefire, "refire_problems", lambda p: [])
        assert [l for l in prefire.check(brief, enqueue=True) if l.startswith("ASK ❌")] != []
        assert [l for l in prefire.check(brief) if l.startswith("ASK ❌")] == []


class TestA5DaemonEnqueue:
    def test_the_daemon_refuses_and_copies_nothing(self, tmp_path, monkeypatch, brief):
        w = Daemon(tmp_path, monkeypatch)
        res = w.d.enqueue(str(brief))
        assert res["ok"] is False and "ASK ❌ ASK-LINT" in res["error"]
        assert not (w.queue / brief.name).exists()


class TestA6OffAndCli:
    def test_off(self, brief, monkeypatch, capsys):
        monkeypatch.setenv("ASK_LINT", "off")
        assert ask_lint.brief_problems(brief) == []
        assert ask_lint.main([str(brief)]) == 0 and "ask lint off" in capsys.readouterr().out

    def test_cli_exits(self, brief, tmp_path, monkeypatch, capsys):
        monkeypatch.delenv("ASK_LINT", raising=False)
        good = tmp_path / "good.md"
        good.write_text("## ASKS\n- Restart now? Rec: yes — nothing is running and the queue is empty.\n")
        assert ask_lint.main([str(good)]) == 0
        assert ask_lint.main([str(brief)]) == 1
        assert ask_lint.main([str(tmp_path / "missing.md")]) == 2
        assert ask_lint.main([]) == 2
