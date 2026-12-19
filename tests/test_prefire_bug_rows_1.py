# filename: tests/test_prefire_bug_rows_1.py
"""BUG-ROWS-PREFIRE-1 (S7-CORE-89 Lane L; L-883; RA-3) — at enqueue (and --draft) a brief's `## Bug rows:` line must
name rows the daemon's auto-close can close, judged by the daemon's own reader and judge against the newest SCA Bug
Registry in the Kanban dir. Scratch canon under tmp_path.
  PB-1  real rows (with or without a trailing number, notes in parentheses) → clean
  PB-2  an ID named only inside other rows → refused naming it; an ID not in the registry → refused naming it
  PB-3  a line with words but no ID outside its notes → refused; `none (…)` and no line → clean
  PB-4  not judged: a repo the daemon does not close rows for, PREFIRE_BUG_ROWS=off, no registry
  PB-5  check(enqueue=True) carries BUGROWS, the fire's check() does not; finish_route reads it as a step-0 text class
"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
import prefire  # noqa: E402
import finish_route as fr  # noqa: E402

REG = ("# SCA Bug Registry\n## v1-9 — block\n"
       "- **BUG-S7CORE8-HRT-GU-ORACLE (P2, Dr K's) — AI-USER-001 declared red:** her question\n"
       "- **NEW SCA-ALPHA-1 (P2) → OPEN** first\n- **NEW SCA-BETA-2 (P3) → OPEN** second\n")


@pytest.fixture
def canon(tmp_path, monkeypatch):
    k = tmp_path / "canon"
    k.mkdir()
    (k / "SCA_Bug_Registry_v1-8.md").write_text("# old\n- **NEW SCA-GONE-1 (P2) → OPEN**\n")
    (k / "SCA_Bug_Registry_v1-9.md").write_text(REG)
    monkeypatch.setattr(prefire, "kanban_dir", lambda: k)
    monkeypatch.delenv(prefire.BUGROWS_ENV, raising=False)
    return k


def brief(tmp_path, line, repo="orchestrator", name="00000pb1-x.md"):
    p = tmp_path / name
    p.write_text(f"#!queue model=m effort=e repo={repo}\n\n# X\n\n## Repo: {repo}\n{line}\n")
    return p


@pytest.mark.parametrize("line", [
    "## Bug rows: BUG-S7CORE8-HRT-GU-ORACLE (P2; AI-USER-001 only since 19ba8ed4)",
    "## Bug rows: SCA-ALPHA-1, SCA-BETA-2",
    "## Bug row: `SCA-ALPHA-1` (P2; was CD-12)",
])
def test_pb1_real_rows_clean(canon, tmp_path, line):
    assert prefire.bug_rows_problems(brief(tmp_path, line)) == []


def test_pb2_word_and_unknown_refused(canon, tmp_path):
    out = prefire.bug_rows_problems(brief(tmp_path, "## Bug rows: AI-USER-001, SCA-ALPHA-1, SCA-GONE-1"))
    assert len(out) == 2
    assert out[0].startswith("BUGROWS ❌ 'AI-USER-001' is named only inside other rows of SCA_Bug_Registry_v1-9.md")
    assert out[1].startswith("BUGROWS ❌ 'SCA-GONE-1' is not in SCA_Bug_Registry_v1-9.md")
    assert all(l.endswith("(BUG-ROWS-PREFIRE-1, L-883)") for l in out)


def test_pb3_no_id_and_none(canon, tmp_path):
    out = prefire.bug_rows_problems(brief(tmp_path, "## Bug rows: the HRT oracle bug (Dr K's)"))
    assert len(out) == 1 and out[0].startswith("BUGROWS ❌ the `## Bug rows:` line names no Bug Registry ID")
    assert prefire.bug_rows_problems(brief(tmp_path, "## Bug rows: none (TEN-1 slice c, planned in the SDLC)")) == []
    assert prefire.bug_rows_problems(brief(tmp_path, "## Kanban: SCP_Kanban row 1 X-1")) == []


def test_pb4_not_judged(canon, tmp_path, monkeypatch):
    bad = "## Bug rows: AI-USER-001"
    assert prefire.bug_rows_problems(brief(tmp_path, bad, repo="yorsie")) == []
    monkeypatch.setenv(prefire.BUGROWS_ENV, "off")
    assert prefire.bug_rows_problems(brief(tmp_path, bad)) == []
    monkeypatch.delenv(prefire.BUGROWS_ENV)
    assert prefire.bug_rows_problems(brief(tmp_path, bad)) != []
    for f in canon.glob("SCA_Bug_Registry_v1-*.md"):
        f.unlink()
    assert prefire.bug_rows_problems(brief(tmp_path, bad)) == []


def test_pb5_enqueue_only_and_finisher_class(canon, tmp_path, monkeypatch):
    b = brief(tmp_path, "## Bug rows: AI-USER-001")
    monkeypatch.setattr(prefire, "check_kanban", lambda p: ("A1 KANBAN — stubbed", None))
    monkeypatch.setattr(prefire, "refire_problems", lambda p: [])
    monkeypatch.setattr(prefire, "ask_problems", lambda p: [])
    got = [l for l in prefire.check(b, enqueue=True) if l.startswith("BUGROWS ❌")]
    assert len(got) == 1 and "AI-USER-001" in got[0]
    assert [l for l in prefire.check(b) if l.startswith("BUGROWS ❌")] == []
    assert fr.problem_class(got[0]) == "BUGROWS" and "BUGROWS" in fr.PREVIEW_TEXT
    assert prefire.draft_class(got[0]) == "BUGROWS"
