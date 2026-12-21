"""[LANE-DC-DOLLAR-GUARD-1] S7-CORE-91 Lane OE4 (Measured: ~12 lanes self-reported a `$` / `$( )` / `$?` in a
desktop-commander command despite the lane card's rule 1; scripts/dc_slip_census.py counts 83 of 1887 start_process
commands 12-19 17:45 → 12-21 08:40 ET, but no report read it; RA-3: a new count in a read-only report).
The EOS §9 OPX-5 row (scripts/opx5.py) cell 4 now carries dc_slip_census's count for the session window.
  DG-1  policy_cell with dc_log: 'DC slips <n> of <m> start_process (<lane> <k>, …; rule 1 $ / backtick; wide
        searches <w>; dc_slip_census)' — only the window's commands, never a command's text
  DG-2  no dc_log / no log file ⇒ the cell exactly as before (never a 0 for an unread log)
  DG-3  opx5 main(--dc-log <file>) prints the count in the row (7 cells); --dc-log '' reads nothing
  DG-4  log_files with `until`: rotated files after the first one rotated on a UTC day after until's — and the live
        log — are not read (a month of logs is ~180 MB / ~27 s); without until, as before
Tmp files only; never the live desktop-commander log."""
import io
import json
import sys
from contextlib import redirect_stdout
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import dc_slip_census as dc  # noqa: E402
import opx5  # noqa: E402

SINCE = datetime(2026, 12, 21, 10, 0, tzinfo=timezone.utc)
UNTIL = datetime(2026, 12, 21, 11, 0, tzinfo=timezone.utc)
TOKEN = "sk-secret-token-123"


def line(at: str, cmd: str, tool: str = "start_process") -> str:
    return f"{at} | {tool} | Arguments: {json.dumps({'command': cmd, 'timeout_ms': 1000})}\n"


def dclog(tmp_path) -> Path:
    log = tmp_path / "dc" / "claude_tool_call.log"
    log.parent.mkdir(parents=True)
    log.write_text(
        line("2026-12-21T09:59:00.000Z", "echo $HOME")                                        # before the window
        + line("2026-12-21T10:01:00.000Z", "bash /home/u/_eos/s91/lane-SIM11/x.sh $(date)")  # lane-SIM11 $(
        + line("2026-12-21T10:02:00.000Z", "cd ~/spectricom-orchestrator && echo $? " + TOKEN)  # gemma/other $var
        + line("2026-12-21T10:03:00.000Z", "ls /home/u/_eos/s91/lane-RM1")                    # clean
        + line("2026-12-21T10:04:00.000Z", "x", tool="read_file")                             # not start_process
        + line("2026-12-21T11:30:00.000Z", "echo `date`"))                                    # after the window
    return log


def test_dg1_the_policy_cell_carries_the_window_count(tmp_path):
    cell = opx5.policy_cell(tmp_path, SINCE, UNTIL, dc_log=str(dclog(tmp_path)))
    assert "DC slips 2 of 3 start_process (lane-SIM11 1, gemma/other 1; rule 1 $ / backtick; wide searches 0; " \
           "dc_slip_census)" in cell, cell
    assert TOKEN not in cell and "date" not in cell
    assert cell.startswith("policy violations not measured — prefire A12–A14 refusals")


def test_dg2_no_log_is_the_cell_as_before(tmp_path):
    before = opx5.policy_cell(tmp_path, SINCE, UNTIL)
    assert "DC slips" not in before
    assert opx5.policy_cell(tmp_path, SINCE, UNTIL, dc_log=str(tmp_path / "none.log")) == before
    assert opx5.policy_cell(tmp_path, SINCE, UNTIL, dc_log=None) == before


def test_dg3_main_prints_the_count_in_the_row(tmp_path):
    log = dclog(tmp_path)
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = opx5.main(["--session", "S7-CORE-X", "--since", "2026-12-21T10:00:00Z", "--until", "2026-12-21T11:00:00Z",
                        "--orch-dir", str(tmp_path), "--stages", str(tmp_path / "none.jsonl"), "--dc-log", str(log)])
    out = buf.getvalue().strip()
    assert rc == 0 and out.count(" | ") == 6 and "DC slips 2 of 3 start_process" in out, out
    buf = io.StringIO()
    with redirect_stdout(buf):
        opx5.main(["--session", "S7-CORE-X", "--since", "2026-12-21T10:00:00Z", "--until", "2026-12-21T11:00:00Z",
                   "--orch-dir", str(tmp_path), "--stages", str(tmp_path / "none.jsonl"), "--dc-log", ""])
    assert "DC slips" not in buf.getvalue()


def test_dg4_log_files_stops_after_until(tmp_path):
    d = tmp_path / "dc"
    d.mkdir()
    live = d / "claude_tool_call.log"
    names = ["claude_tool_call_2026-12-10_01-00-00.log", "claude_tool_call_2026-12-13_01-00-00.log",
             "claude_tool_call_2026-12-17_01-00-00.log", "claude_tool_call_2026-12-19_01-00-00.log"]
    for n in names + [live.name]:
        (d / n).write_text("")
    since, until = datetime(2026, 12, 11, tzinfo=timezone.utc), datetime(2026, 12, 14, 5, tzinfo=timezone.utc)
    got = [Path(f).name for f in dc.log_files(str(live), since, until)]
    assert got == names[1:3], got        # 12-17 is the first rotated after until's day: it may hold until's lines
    assert [Path(f).name for f in dc.log_files(str(live), since)] == names[1:] + [live.name]
    late = datetime(2026, 12, 20, tzinfo=timezone.utc)
    assert [Path(f).name for f in dc.log_files(str(live), since, late)] == names[1:] + [live.name]
