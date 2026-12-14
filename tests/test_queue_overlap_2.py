"""QUEUE-OVERLAP-REPORT-WORDING-1 + QUEUE-OVERLAP-REPORT-NAMED-1 + QUEUE-OVERLAP-REPORT-SUMMARY-1 (S7-CORE-83 Lane B;
RA-3 — a read-only report sharpened; George 2026-11-28 10:13 ET "yes on ra 1-8").

`prefire.py --queue-overlap` printed "00phcc1 — after 00phrd1" while 00phcc1 fires FIRST: the tag was the other brief's
position, read as this brief's (Lane B run 9, live queue 2026-12-13 22:23 ET).
  QW-1  each overlap reads from this brief's side: '<other> fires before|after it (<paths>; …)'
  QN-1  a pair is 'named' on both lines when either brief names the other on '## Depends-on:'
  QN-2  … or on a '## Queue overlap' line with >= 3 words; fewer words ⇒ 'not named'
  QS-1  summary: each pair once, not-named pairs, stacks that do NOT apply; queue_overlap_main exits 1 then
  QS-2  empty queue ⇒ '0 overlap pair(s), 0 not named; 0 stack(s) do NOT apply', exit 0; a not-judged brief counts nothing
The fixture is test_queue_overlap_1's (imported, unchanged).
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import prefire  # noqa: E402
from tests.test_queue_overlap_1 import edit, q  # noqa: E402,F401  (q is the shared fixture)


def test_qw1_reads_from_this_briefs_side(q):
    q("00aa-first.md", edit("src/a.ts", 2, "two"), where=q.qd)
    q("00mm-second.md", edit("src/a.ts", 9, "nine"), where=q.qd)
    lines, clean = prefire.queue_overlap_report()
    assert "— 00mm-second.md fires after it (src/a.ts; not named);" in lines[0]
    assert "— 00aa-first.md fires before it (src/a.ts; not named);" in lines[1]
    assert not any(" — after " in ln or " — before " in ln for ln in lines)
    assert clean is True


def test_qn1_depends_on_names_the_pair_on_both_lines(q):
    q("00aa-first.md", edit("src/a.ts", 2, "two"), where=q.qd)
    q("00mm-second.md", edit("src/a.ts", 9, "nine"), extra="\n## Depends-on: 00aa-first\n", where=q.qd)
    lines, _ = prefire.queue_overlap_report()
    assert "00mm-second.md fires after it (src/a.ts; named)" in lines[0]
    assert "00aa-first.md fires before it (src/a.ts; named)" in lines[1]


def test_qn2_queue_overlap_section_names_it_with_three_words(q):
    q("00aa-first.md", edit("src/a.ts", 2, "two"),
      extra="\n## Queue overlap\n- 00mm-second — its hunk is line 9, ours line 2\n", where=q.qd)
    q("00mm-second.md", edit("src/a.ts", 9, "nine"), where=q.qd)
    q("00zz-third.md", edit("src/a.ts", 5, "five"), extra="\n## Queue overlap\n- 00aa-first fine\n", where=q.qd)
    rows = prefire.queue_overlap_rows()
    first = {n: named for n, _s, _w, named in rows[0]["overlaps"]}
    assert first == {"00mm-second.md": True, "00zz-third.md": False}


def test_qs1_summary_counts_each_pair_once_and_exit(q, capsys):
    q("00aa-first.md", edit("src/a.ts", 2, "two"), where=q.qd)
    q("00mm-second.md", edit("src/a.ts", 2, "TWO"), extra="\n## Depends-on: 00aa-first\n", where=q.qd)
    q("00zz-third.md", edit("src/b.ts", 5, "five"), where=q.qd)
    q("00zz-z4.md", edit("src/b.ts", 6, "six"), where=q.qd)
    rows = prefire.queue_overlap_rows()
    assert prefire.queue_overlap_summary(rows) == "2 overlap pair(s), 1 not named; 1 stack(s) do NOT apply"
    assert prefire.queue_overlap_main() == 1
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "=== queue overlap: 4 queued brief(s)"
    assert out[-1] == "=== 2 overlap pair(s), 1 not named; 1 stack(s) do NOT apply"


def test_qs2_empty_and_not_judged(q, capsys):
    assert prefire.queue_overlap_main() == 0
    assert capsys.readouterr().out.splitlines()[-1] == "=== 0 overlap pair(s), 0 not named; 0 stack(s) do NOT apply"
    q("00aa-bare.md", None, where=q.qd)
    q("00bb-one.md", edit("src/a.ts", 2, "two"), where=q.qd)
    rows = prefire.queue_overlap_rows()
    assert rows[0]["why"] and rows[0]["overlaps"] == []
    assert prefire.queue_overlap_summary(rows) == "0 overlap pair(s), 0 not named; 0 stack(s) do NOT apply"
