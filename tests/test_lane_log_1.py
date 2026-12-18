"""[LANE-LOG-STAMP-1] [LANE-LOG-LINT-1] S7-CORE-88 Lane OR (rule #2; RA-3: a new lane tool and a read-only lint).
Measured 12-18: Lane GT stamped four lines "15:3x" / "15:4x"; Lane PT's 13:50-13:57 stamps ran ~7 min ahead of the
clock; the session log carries "15:0x". Temp files only.
  LL-1  add appends `- YYYY-MM-DD HH:MM:SS <TZ> — words` from the clock, making the file
  LL-2  estimated: a guessed digit (15:3x) or a ~ before the stamp, bold allowed; a time in the body is not judged
  LL-3  out-of-order: more than the tolerance before the latest stamp above (said with it); within it is fine;
        23:55 → 00:05 is a new day; a dated line on a new date starts the order again
  LL-4  ahead: the last stamped line later than the file's mtime by more than the tolerance
  LL-5  CLI: exit 0 clean / 1 findings / 2 unreadable or bad tolerance; the summary line counts each kind
  LL-6  replay: lines as Lane GT / Lane PT wrote them on 12-18 give the measured findings
"""
import os
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import lane_log as ll  # noqa: E402


def kinds(lines, mtime=None, tol=5.0):
    return [(n, k) for n, k, _ in ll.lint_text(lines, mtime, tol)]


def test_ll1_add_stamps_from_the_clock(tmp_path):
    p = tmp_path / "lane-X" / "lane-log.md"
    when = datetime(2026, 1, 2, 17, 4, 5).astimezone()
    line = ll.add(str(p), "Measured: a thing", now=when)
    assert line.startswith("- 2026-01-02 17:04:05 ") and line.endswith(" — Measured: a thing")
    assert p.read_text() == line + "\n"
    ll.add(str(p), "second")
    assert len(p.read_text().splitlines()) == 2
    assert ll.lint_text(p.read_text().splitlines(), None) == []


def test_ll2_estimated():
    lines = ["# header", "- 15:3x ET guessed", "- ~16:10 ET roughly", "- **15:0x** ET bold guess",
             "- 15:31 ET body says 12:2x and ~09:00", "- SLIP (mine) 14:22: not a leading stamp"]
    assert kinds(lines) == [(2, "estimated"), (3, "estimated"), (4, "estimated")]


def test_ll3_out_of_order():
    found = ll.lint_text(["- 13:57 ET a", "- 13:49:33 ET b", "- 13:55 ET c within 5", "- 14:00 ET d"], None, 5.0)
    assert [(n, k, s) for n, k, s in found] == [(2, "out-of-order", "13:49:33 after 13:57")]
    assert kinds(["- 23:55 ET late", "- 00:05 ET next day"]) == []
    assert kinds(["- 2026-12-17 23:00:00 EST — a", "- 2026-12-18 09:00:00 EST — b"]) == []
    assert kinds(["- 12:00 ET a", "- 11:58 ET b"], tol=1.0) == [(2, "out-of-order")]


def test_ll4_ahead_of_the_mtime():
    mtime = datetime(2026, 12, 18, 13, 48, 9)
    assert kinds(["- 13:40 ET a", "- 13:57 ET b"], mtime) == [(2, "ahead")]
    assert kinds(["- 13:40 ET a", "- 13:50 ET b"], mtime) == []
    assert kinds(["- 2026-12-17 23:00:00 EST — a"], mtime) == []


def test_ll5_cli(tmp_path, capsys):
    good = tmp_path / "good.md"
    good.write_text("- 10:00 ET a\n- 10:01 ET b\n")
    os.utime(good, (datetime(2026, 12, 18, 10, 2).timestamp(),) * 2)
    bad = tmp_path / "bad.md"
    bad.write_text("- 15:3x ET a\n- 15:40 ET b\n- 15:20 ET c\n")
    os.utime(bad, (datetime(2026, 12, 18, 15, 45).timestamp(),) * 2)
    assert ll.main(["lint", str(good)]) == 0
    out = capsys.readouterr().out
    assert out.strip().endswith("lane_log lint: 0 finding(s) in 1 file(s) (estimated 0, out-of-order 0, ahead 0)")
    assert ll.main(["lint", str(good), str(bad)]) == 1
    out = capsys.readouterr().out
    assert "%s:1: estimated — 15:3x" % bad in out and "%s:3: out-of-order — 15:20 after 15:40" % bad in out
    assert "2 finding(s) in 2 file(s) (estimated 1, out-of-order 1, ahead 0)" in out
    assert ll.main(["lint", str(tmp_path / "none.md")]) == 2
    assert ll.main(["lint", str(good), "--tolerance-min", "-1"]) == 2
    assert ll.main([]) == 2


def test_ll6_replay_measured_lines():
    gt = ["- 15:05 ET lane GT back", "- 15:3x ET Measured: PT2 merged", "- 15:3x ET Leak classification",
          "- 15:4x ET Bug rows filed", "- 15:4x ET Route files", "- 15:29:51 EST Slip (mine): the four lines above"]
    assert [k for _, k in kinds(gt)] == ["estimated"] * 4
    pt = ["- 13:42 ET start", "- 13:50 ET pre-check", "- 13:57 ET patch b6d038e5",
          "- SLIP (mine): the 13:50-13:57 stamps above ran ~7 min ahead", "- 13:49:33 ET PSV4D re-cut",
          "- 13:50:41 ET PSV4D preview", "- 14:07 ET LR1 attempt 1 RED"]
    assert kinds(pt) == [(5, "out-of-order"), (6, "out-of-order")]
