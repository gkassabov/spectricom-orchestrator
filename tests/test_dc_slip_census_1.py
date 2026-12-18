"""[DC-SLIP-CENSUS-1] S7-CORE-88 Lane OR (L-796 / L-862; dream DR-2026-12-18-5; RA-3: a new read-only census).
Rule #27 slips read from desktop-commander's own tool-call log, never from lanes' self-reports. Temp logs only.
  DC-1  counts start_process commands with $(, $var or a backtick in the window; other tools and clean commands
        are not slips; each slip is put to the lane folder its command names, else gemma/other
  DC-2  no command text is printed (a token inside a slip command never reaches stdout or --json)
  DC-3  --max: exit 1 above, 0 at or below; no log → 2; a bad --since → 2
  DC-4  rotated siblings are read; one rotated before --since's day is skipped
  DC-5  --json record: start_process, slips, by_lane, by_kind, list
  DC-6  an ISO time with no zone is local time
"""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import dc_slip_census as dc  # noqa: E402

TOKEN = "sk-SECRET-123"


def entry(at, tool, args):
    return "%s | %-20s\t| Arguments: %s\n" % (at, tool, json.dumps(args))


def write_log(path, rows):
    path.write_text("".join(entry(*r) for r in rows))
    return path


ROWS = [
    ("2026-12-18T10:00:00.000Z", "start_process", {"command": "bash /home/u/_eos/s7core88/lane-PT/a.sh"}),
    ("2026-12-18T10:01:00.000Z", "start_process", {"command": "cd /home/u/_eos/s7core88/lane-PT && K=$(ls) && echo x"}),
    ("2026-12-18T10:02:00.000Z", "start_process", {"command": "for f in *; do echo $f; done"}),
    ("2026-12-18T10:03:00.000Z", "start_process", {"command": "echo `date` " + TOKEN}),
    ("2026-12-18T10:04:00.000Z", "write_file", {"path": "/x.sh", "content": "echo $HOME"}),
    ("2026-12-18T10:05:00.000Z", "start_process", {"command": "grep -c x /home/u/_eos/s7core88/lane-L/l.md"}),
    ("2026-12-17T10:00:00.000Z", "start_process", {"command": "echo $OLD"}),
]


def run(argv, capsys):
    rc = dc.main(argv)
    return rc, capsys.readouterr().out


def test_dc1_counts_and_lanes(tmp_path, capsys):
    log = write_log(tmp_path / "claude_tool_call.log", ROWS)
    rc, out = run(["--log", str(log), "--since", "2026-12-18T00:00:00Z", "--until", "2026-12-19T00:00:00Z"], capsys)
    assert rc == 0, out
    last = out.strip().splitlines()[-1]
    assert last.startswith("DC slips 2026-12-18T00:00:00Z → 2026-12-19T00:00:00Z: 3 of 5 start_process commands")
    assert "(gemma/other 2, lane-PT 1)" in last
    assert "lane-PT  $(" in out and "gemma/other  $var" in out and "gemma/other  backtick" in out
    assert dc.kinds("a $(b) $c `d`") == ["$(", "$var", "backtick"] and dc.kinds("plain") == []


def test_dc2_never_prints_command_text(tmp_path, capsys):
    log = write_log(tmp_path / "claude_tool_call.log", ROWS)
    for extra in ([], ["--json"]):
        rc, out = run(["--log", str(log), "--since", "2026-12-18T00:00:00Z"] + extra, capsys)
        assert TOKEN not in out and "date" not in out and "ls)" not in out


def test_dc3_exit_codes(tmp_path, capsys):
    log = write_log(tmp_path / "claude_tool_call.log", ROWS)
    base = ["--log", str(log), "--since", "2026-12-18T00:00:00Z", "--until", "2026-12-19T00:00:00Z"]
    assert run(base + ["--max", "2"], capsys)[0] == 1
    assert run(base + ["--max", "3"], capsys)[0] == 0
    assert dc.main(["--log", str(tmp_path / "none.log")]) == 2
    assert dc.main(["--log", str(log), "--since", "yesterday"]) == 2


def test_dc4_rotated_siblings(tmp_path, capsys):
    live = write_log(tmp_path / "claude_tool_call.log", ROWS[:1])
    write_log(tmp_path / "claude_tool_call_2026-12-18_09-00-00.log", [ROWS[2]])
    write_log(tmp_path / "claude_tool_call_2026-12-10_09-00-00.log",
              [("2026-12-18T11:00:00.000Z", "start_process", {"command": "echo $SKIPPED"})])
    files = dc.log_files(str(live), datetime(2026, 12, 18, tzinfo=timezone.utc))
    assert [Path(f).name for f in files] == ["claude_tool_call_2026-12-18_09-00-00.log", "claude_tool_call.log"]
    rc, out = run(["--log", str(live), "--since", "2026-12-18T00:00:00Z", "--until", "2026-12-19T00:00:00Z"], capsys)
    assert ": 1 of 2 start_process" in out


def test_dc5_json_record(tmp_path, capsys):
    log = write_log(tmp_path / "claude_tool_call.log", ROWS)
    rc, out = run(["--log", str(log), "--since", "2026-12-18T00:00:00Z", "--until", "2026-12-19T00:00:00Z",
                   "--json"], capsys)
    rec = json.loads(out)
    assert rec["start_process"] == 5 and rec["slips"] == 3
    assert rec["by_lane"] == {"gemma/other": 2, "lane-PT": 1}
    assert rec["by_kind"] == {"$(": 1, "$var": 1, "backtick": 1}
    assert [s["at"] for s in rec["list"]] == ["2026-12-18T10:01:00Z", "2026-12-18T10:02:00Z", "2026-12-18T10:03:00Z"]


def test_dc6_naive_time_is_local():
    naive = dc.parse_when("2026-12-18T05:00:00")
    assert naive == datetime(2026, 12, 18, 5, 0, 0).astimezone().astimezone(timezone.utc)
    assert dc.parse_when("2026-12-18T05:00:00Z") == datetime(2026, 12, 18, 5, tzinfo=timezone.utc)
