# filename: tests/test_claude_md_working_rules_1.py
"""[KARPATHY-FOLD-1] CLAUDE.md carries the four working rules and the orphan-only deletion line (D-S7CORE81-06).

The file is read by the executor at every fire; this pins that the section stays, so a later edit cannot drop it
unnoticed. Nothing here reads a live checkout beyond this repo's own CLAUDE.md.
"""
from pathlib import Path

TEXT = (Path(__file__).resolve().parent.parent / 'CLAUDE.md').read_text(encoding='utf-8')


def _section() -> str:
    head = '## WORKING RULES (D-S7CORE81-06)'
    assert head in TEXT, 'the WORKING RULES section is missing from CLAUDE.md'
    return TEXT.split(head, 1)[1].split('\n---', 1)[0]


def test_four_rules_present():
    s = _section().lower()
    for key in ('think before coding', 'simplicity first', 'surgical changes', 'goal-driven'):
        assert key in s, key


def test_orphan_only_line_present():
    assert 'remove only what your change orphaned' in _section().lower()


def test_no_unrequested_configurability_rule():
    # D-S7CORE7-01 asks for config switches; that Karpathy rule is deliberately not folded.
    assert 'configurab' not in _section().lower()


def test_existing_rules_kept():
    assert 'Prefer editing 5 lines over rewriting 200 lines' in TEXT
    assert '## Test scope' in TEXT
