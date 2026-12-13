# filename: tests/test_ask_lint_pool_blocked_1.py
"""ASK-LINT-POOL-BLOCKED-1 — ask_lint refuses a line that reports the pool as waiting on George (L-800; D-S7CORE82-02
ENGRAVED, George 2026-12-13 06:34 / 06:36 ET). A line saying blocked / waiting / held / stuck on George that names the
pool, or names no single item, is refused with the census command; naming the one item is clean.
  PB-1  pool lines refused: "everything else is blocked on George", "the queue is waiting on George", no item named
  PB-2  clean: one named item (a Kanban row or an ID) without a pool word; a negated or quoted citation; a code fence
  PB-3  the refusal names the file:line, the census command and the rule; the ASK lines are unchanged
  PB-4  prefire at enqueue carries it (POOL ❌), the fire does not; ASK_LINT_POOL=off and ASK_LINT=off skip it
  PB-5  the CLI counts pool lines apart and exits 1
"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import ask_lint  # noqa: E402
import prefire  # noqa: E402

POOL = [
    "Everything else from the RM is blocked on George.",
    "- The queue is waiting on George until Monday.",
    "All remaining work is held for George.",
    "Status: blocked on George.",
    "The rest waits on George (TEN-8 first).",
]
CLEAN = [
    "TEN-8 apply waits on George (Mon review).",
    "- Row 1460 is blocked on George: his named go for the delete.",
    "Never report the pool as blocked on George.",
    "Rule: the pool is not `waiting on George` while rows are authorable.",
    'He said "everything is blocked on George" at 06:28.',
    "The timer install is George's step.",
]


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.delenv("ASK_LINT_POOL", raising=False)
    monkeypatch.delenv("ASK_LINT", raising=False)


@pytest.mark.parametrize("line", POOL)
def test_pb1_pool_lines_are_refused(line):
    assert [l for _, l in ask_lint.pool_blocked("# x\n\n" + line + "\n")] == [line]


@pytest.mark.parametrize("line", CLEAN)
def test_pb2_one_named_item_and_citations_are_clean(line):
    assert ask_lint.pool_blocked(line) == []


def test_pb2_code_fence_is_not_read():
    assert ask_lint.pool_blocked("```\nEverything is blocked on George.\n```\n") == []


def test_pb3_the_refusal_names_line_census_and_rule():
    out = ask_lint.problems("# s\n\nok\nEverything else is blocked on George.\n", "s.md")
    assert len(out) == 1
    assert out[0].startswith("POOL ❌ ASK-LINT-POOL — s.md:4 reports the pool as waiting on George")
    assert ask_lint.CENSUS_CMD in out[0] and "ASK-LINT-POOL-BLOCKED-1" in out[0] and "ASK_LINT_POOL=off" in out[0]
    asks = "## OPEN ITEMS\n- 1. Ship it?\n"
    assert ask_lint.problems(asks, "a.md")[0].startswith("ASK ❌ ASK-LINT — a.md:2")


@pytest.fixture
def brief(tmp_path):
    p = tmp_path / "00000x2-pool.md"
    p.write_text("#!queue model=m effort=e repo=orchestrator\n\n# X\n\n## CRITICAL CONTEXT\n- Everything else is "
                 "blocked on George.\n")
    return p


def test_pb4_prefire_at_enqueue_only_and_off(brief, monkeypatch):
    monkeypatch.setattr(prefire, "check_kanban", lambda p: ("A1 KANBAN — stubbed", None))
    monkeypatch.setattr(prefire, "refire_problems", lambda p: [])
    monkeypatch.setattr(prefire, "kanban_line_problems", lambda p: [], raising=False)
    assert [l for l in prefire.check(brief, enqueue=True) if l.startswith("POOL ❌")] != []
    assert [l for l in prefire.check(brief) if l.startswith("POOL ❌")] == []
    monkeypatch.setenv("ASK_LINT_POOL", "off")
    assert ask_lint.brief_problems(brief) == []
    monkeypatch.delenv("ASK_LINT_POOL")
    monkeypatch.setenv("ASK_LINT", "off")
    assert ask_lint.brief_problems(brief) == []


def test_pb5_cli(brief, capsys):
    assert ask_lint.main([str(brief)]) == 1
    out = capsys.readouterr().out
    assert "POOL ❌" in out and "0 ask(s), 0 without a rec, 1 pool line(s)" in out
