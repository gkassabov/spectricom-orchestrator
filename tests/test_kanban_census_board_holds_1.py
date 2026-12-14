# filename: tests/test_kanban_census_board_holds_1.py
"""KANBAN-CENSUS-BOARD-HOLDS-1 — a row the newest EOS status block names on its "**Hold" bullet is "hold", whatever
its own State says. SCP_Kanban v0-2232: row 400 VOICE-LOCAL-EVAL-1 is READY (State "**`READY`** (2026-10-24 …)"), held
only in the S7-CORE-83 EOS block, and the census named it "enqueue" / next (CC1's live run).
  BH-1  the real block + row 400 (brief not in the queue) → hold (was enqueue); next_row skips it
  BH-2  row 400 with its brief in queue/done/ → hold (was fired)
  BH-3  only the NEWEST (first) EOS block counts; an older block's Hold line holds nothing
  BH-4  no EOS block, or a block without a Hold bullet → classes as before
  BH-5  the bullet's ids and dates are not row numbers (VOICE-LOCAL-EVAL-1, 2026-12-14, v0-2220); only board rows count
  BH-6  render() names the row under hold with "held by the EOS block (was enqueue)"; the counts say enqueue 0
  BH-7  board_holds() stops at the next section heading (a Hold bullet under a later version note is not read)
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import kanban_census as kc  # noqa: E402

HEAD = "| # | Item | Why | Brief | State | Executor | Gate notes |\n|---|---|---|---|---|---|---|\n"
NEWEST = [
    "## v0-2220 — S7-CORE-83 final EOS (Gemma EOS worker) (2026-12-14 08:47) — S7-CORE-83 final EOS status block.",
    "",
    "### S7-CORE-83 final EOS status block (Gemma EOS worker; additive — read this block as these rows' current state)",
    "- **Route rows this session 1589–1697:** every one reads `merged <sha>` on this board.",
    "- **Hold (unchanged):** 149, 151, 170, 515 (census `hold`); 400 VOICE-LOCAL-EVAL-1 (local model).",
    "",
    "## v0-2219 — queue daemon (2026-12-14 08:32) — row(s) 1692 READY → merged.",
    "",
]
OLDER = [
    "## v0-2100 — S7-CORE-70 EOS (2026-12-03) — S7-CORE-70 final EOS status block.",
    "",
    "### S7-CORE-70 final EOS status block (additive)",
    "- **Hold:** 401 (old hold, since released).",
    "",
]
ROW400 = ("| 400 | `VOICE-LOCAL-EVAL-1` (George 10-24 09:34; RM-I-115) | evaluation only, ai-foundation | "
          "`~/_eos/s7core33/voice/343-voice-local-eval-1.md` (Gemma, S7-CORE-33) — 120-180 min | "
          "**`READY`** (2026-10-24 09:5x, S7-CORE-33) | `claude-opus-5` | targeted |")
ROW401 = "| 401 | `PLAIN-READY-1` (ORCH tier) | w | `401-plain-ready-1.md` | READY (x) | - | - |"
ROW149 = ("| 149 | `TAG-BACKFILL-1` (93/99 FL) | w | to author | `BACKLOG` — **George ruling** (live synth data) | "
          "same | - |")
PLAIN = "| 171 | `PLAIN-1` (ORCH tier) | w | not authored | backlog (x) | - | - |"


def board(top, rows):
    return ("\n".join(top) + "\n# K\n\n" + HEAD + "\n".join(rows) + "\n").split("\n")


def queue(tmp_path, done=()):
    q = tmp_path / "queue"
    (q / "done").mkdir(parents=True, exist_ok=True)
    for name in done:
        (q / "done" / name).write_text("x")
    return q


def by_row(lines, q):
    return {r["row"]: r for r in kc.census(lines, q)}


def test_bh1_real_block_holds_ready_row(tmp_path):
    recs = by_row(board(NEWEST, [ROW400, ROW149, PLAIN]), queue(tmp_path))
    assert recs[400]["cls"] == "hold" and recs[400]["was"] == "enqueue"
    assert recs[149]["cls"] == "hold" and "was" not in recs[149]
    assert kc.next_row(list(recs.values()))["row"] == 171


def test_bh2_fired_row_is_hold_too(tmp_path):
    recs = by_row(board(NEWEST, [ROW400]), queue(tmp_path, done=["343-voice-local-eval-1.md"]))
    assert (recs[400]["cls"], recs[400]["was"]) == ("hold", "fired")


def test_bh3_only_the_newest_block_counts(tmp_path):
    recs = by_row(board(NEWEST + OLDER, [ROW400, ROW401]), queue(tmp_path))
    assert recs[400]["cls"] == "hold"
    assert recs[401]["cls"] == "enqueue"
    recs = by_row(board(OLDER + NEWEST, [ROW400, ROW401]), queue(tmp_path))
    assert recs[401]["cls"] == "hold" and recs[400]["cls"] == "enqueue"


def test_bh4_no_block_or_no_bullet_is_unchanged(tmp_path):
    assert by_row(board([], [ROW400, PLAIN]), queue(tmp_path))[400]["cls"] == "enqueue"
    nobullet = [l for l in NEWEST if "**Hold" not in l]
    recs = by_row(board(nobullet, [ROW400, PLAIN]), queue(tmp_path))
    assert recs[400]["cls"] == "enqueue" and recs[171]["cls"] == "author"


def test_bh5_ids_and_dates_are_not_rows(tmp_path):
    top = NEWEST[:4] + ["- **Hold:** 400 VOICE-LOCAL-EVAL-1 (2026-12-14, v0-2220, D-S7CORE83-09, 12345)."] + NEWEST[5:]
    assert kc.board_holds(top) == {400, 12345}
    recs = by_row(board(top, [ROW400, ROW401]), queue(tmp_path))
    assert recs[400]["cls"] == "hold" and recs[401]["cls"] == "enqueue"


def test_bh6_render_names_it_held(tmp_path):
    out = kc.render(kc.census(board(NEWEST, [ROW400, PLAIN]), queue(tmp_path)))
    assert "enqueue: 0" in out and "hold: 1" in out
    assert "400 `VOICE-LOCAL-EVAL-1`" in out and "held by the EOS block (was enqueue)" in out
    assert "next: row 171" in out


def test_bh7_stops_at_next_section():
    top = NEWEST[:4] + ["## v0-2219 — later note", "- **Hold:** 401"]
    assert kc.board_holds(top) == set()
    assert kc.board_holds(NEWEST) == {149, 151, 170, 515, 400}
