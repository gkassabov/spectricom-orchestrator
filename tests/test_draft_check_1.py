"""[DRAFT-CHECK-1] S7-CORE-83 Lane B (RA-3: only adds a check). `prefire.py --draft` runs the enqueue's checks on an
unminted draft — DRY / LIVE / CLAIM included although A1 fails — and splits the lines into problems and "expected before
mint"; brief_autofill says the same (DRAFT-AUTOFILL-1). `check` without `draft` is unchanged (DC-2).

Evidence: tonight's lanes met DRYWHEN (twice), OPX-1, A2, PIN and SCANLIT refusals only after minting rows READY.
DC-1 split · DC-2 check draft vs not · DC-3 classes/summary (DRAFT-CHECK-CLASSES-1) · DC-4 CLI · DC-5 autofill.
"""
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import prefire  # noqa: E402
import brief_autofill as af  # noqa: E402

A1_MISSING = "A1 KANBAN — SCP_Kanban row 9991 is missing from SCP_Kanban_v0-2203.md, not READY"
KROWS_NOT_READY = "KROWS ❌ KANBAN-LINE-EVERY-ROW-1 — SCP_Kanban row 9992 is backlog, not READY (every row …)"


@pytest.fixture
def brief(tmp_path):
    b = tmp_path / "00000x-draft.md"
    b.write_text("#!queue model=m effort=high repo=orchestrator\n\n# X\n\n## Estimated runtime: 30-45 min\n")
    return b


class TestDC1Split:
    def test_DC1_row_state_and_own_copy_are_expected_everything_else_is_a_problem(self, brief):
        own = "INPUTS ❌ — '~/_eos/s/briefs/00000x-draft.md' (line 9) does not exist (retro fix 6, L-404)"
        other = "INPUTS ❌ — '~/_eos/s/patches/p.patch' (line 3) does not exist (retro fix 6, L-404)"
        fails = [A1_MISSING, KROWS_NOT_READY, own, other, "DRY ❌ no block", "A1 KANBAN — no '## Kanban: <SCP> row <N>' header",
                 "A1 KANBAN — SCP_Kanban row 5 is unreadable (x), not READY"]
        problems, expected = prefire.draft_split(fails, brief)
        assert expected == [A1_MISSING, KROWS_NOT_READY, own]
        assert problems == [other, "DRY ❌ no block", "A1 KANBAN — no '## Kanban: <SCP> row <N>' header",
                            "A1 KANBAN — SCP_Kanban row 5 is unreadable (x), not READY"]


class TestDC2Check:
    def test_DC2_draft_runs_the_dry_family_when_A1_fails_and_plain_check_does_not(self, brief, monkeypatch):
        monkeypatch.setattr(prefire, "check_kanban", lambda f: (A1_MISSING, ""))
        monkeypatch.setattr(prefire, "dry_run_problems", lambda f: ["DRY ❌ sentinel"])
        monkeypatch.setattr(prefire, "live_run_problems", lambda f: ["LIVE ❌ sentinel"])
        monkeypatch.setattr(prefire, "claim_problems", lambda f: [])
        monkeypatch.delenv("PREFIRE_DRYRUN", raising=False)
        plain = prefire.check(brief)
        assert A1_MISSING in plain and "DRY ❌ sentinel" not in plain and "LIVE ❌ sentinel" not in plain
        drafted = prefire.check(brief, draft=True)
        assert A1_MISSING in drafted and "DRY ❌ sentinel" in drafted and "LIVE ❌ sentinel" in drafted
        monkeypatch.setattr(prefire, "check_kanban", lambda f: ("", "row ok"))   # A1 passes: both run it, as before
        assert "DRY ❌ sentinel" in prefire.check(brief) and "DRY ❌ sentinel" in prefire.check(brief, draft=True)
        monkeypatch.setenv("PREFIRE_DRYRUN", "off")
        assert "DRY ❌ sentinel" not in prefire.check(brief, draft=True)

    def test_DC2b_draft_check_splits(self, brief, monkeypatch):
        monkeypatch.setattr(prefire, "check", lambda f, enqueue=False, draft=False:
                            [A1_MISSING, "DRY ❌ x"] if (enqueue and draft) else ["wrong call"])
        assert prefire.draft_check(brief) == (["DRY ❌ x"], [A1_MISSING])


class TestDC3Summary:
    def test_DC3_classes_and_summary(self):
        assert [prefire.draft_class(l) for l in (A1_MISSING, KROWS_NOT_READY, "DRY ❌ x", "OPX-1 ❌ y",
                                                 "PIN ❌ PREFIRE-PIN-GREP — z", "A2 SIZING — w", "• odd")] == \
            ["A1", "KROWS", "DRY", "OPX-1", "PIN", "A2", "OTHER"]
        assert prefire.draft_summary([], [A1_MISSING]) == "DRAFT ✅ ready to mint — 0 problems; 1 expected before mint (A1 1)"
        assert prefire.draft_summary(["PIN ❌ a", "DRY ❌ b", "PIN ❌ c"], []) == "DRAFT ⛔ 3 problem(s) — PIN 2, DRY 1"


class TestDC4Cli:
    def test_DC4_the_cli_lists_dry_although_A1_fails_and_exits_1(self, brief):
        r = subprocess.run([sys.executable, str(ROOT / "prefire.py"), "--draft", str(brief)], capture_output=True,
                           text=True, cwd=str(brief.parent), timeout=120)
        assert r.returncode == 1, r.stdout + r.stderr
        head = r.stdout.splitlines()[0]
        assert head.startswith("=== 00000x-draft.md: DRAFT ⛔ ") and "DRY " in head, head
        assert "  • A1 KANBAN — no '## Kanban:" in r.stdout and "  • DRY ❌" in r.stdout


class TestDC5Autofill:
    def test_DC5_autofill_adds_the_dry_family_and_the_summary_exit_unchanged(self, brief, monkeypatch, capsys):
        monkeypatch.setattr(af, "pin_hits", lambda b: ({}, []))
        monkeypatch.setattr(prefire, "check", lambda f, enqueue=False: [A1_MISSING])
        monkeypatch.setattr(prefire, "dry_family_problems", lambda f: ["DRY ❌ sentinel"])
        monkeypatch.delenv("PREFIRE_DRYRUN", raising=False)
        assert af.main([str(brief)]) == 1
        out = capsys.readouterr().out
        assert "✗ prefire: DRY ❌ sentinel" in out
        assert "· DRAFT ⛔ 1 problem(s) — DRY 1; 1 expected before mint (A1 1)" in out
        monkeypatch.setattr(prefire, "dry_family_problems", lambda f: [])
        assert af.main([str(brief)]) == 1                          # A1 still refuses: the exit code is unchanged
        assert "· DRAFT ✅ ready to mint — 0 problems; 1 expected before mint (A1 1)" in capsys.readouterr().out
