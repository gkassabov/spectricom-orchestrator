# filename: tests/test_bug_auto_close_1.py
"""BUG-AUTO-CLOSE-1 (backlog 1497; rule #15, L-787; retro 12-04→12-11 §13 GUARDS-CLOSE; George 2026-12-11 "agree with
recom"; RA-3) — a merged route closes the Bug Registry rows its brief names, as the Kanban auto-close (1378) does.

  BC-1  a merged route whose brief names two Bug rows: one additive block in v1-(N+1) under the first two lines, each
        row → FIXED at the merge commit; the entry and the log line say so; v1-N → Old/
  BC-2  a route not merged (exit 0 with no merge, a red route) → nothing written
  BC-3  a row not in the registry, or already → FIXED, is said and left; none closable → nothing written
  BC-4  a brief naming no Bug row: no line, no `bugs` key — the daemon as before; ORCH_BUG_AUTO_CLOSE=off → nothing
  BC-5  bug_ids reads `## Bug rows:` (and `## Bug Registry rows:` / `## Bug row:`) only, once each, in order
  BC-6  the CLI: a held lock → exit 2, nothing written; a bad sha → exit 2
The daemon runs its real run_loop over tests/test_kanban_auto_close_1.py's scratch queue (routes really merge with
git); the registry is a scratch copy under tmp_path.
"""
import fcntl
import subprocess
import sys

import pytest

from tests.test_kanban_auto_close_1 import K, git, queue_daemon  # noqa: F401
from tests.test_queue_park_red import PRODUCT

ROOT = queue_daemon.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import bug_registry_write as brw  # noqa: E402

REG = ("## v1-610 — pinned close-out block\n- **SCA-OLD-1 (P2) → FIXED** at `11111111`\n"
       "## v1-9 — new rows\n- **NEW SCA-ALPHA-1 (P2) → OPEN** first\n- **NEW SCA-BETA-2 (P3) → OPEN** second\n"
       "- **NEW SCA-GAMMA-1 (P4) → OPEN** third\n\n# SCA Bug Registry\n| ID | What |\n")


class B(K):
    def __init__(self, tmp_path, monkeypatch):
        super().__init__(tmp_path, monkeypatch)
        (self.canon / "SCA_Bug_Registry_v1-9.md").write_text(REG)
        monkeypatch.delenv(queue_daemon.BUG_CLOSE_ENV, raising=False)

    def registry(self):
        files = sorted(self.canon.glob("SCA_Bug_Registry_v1-*.md"), key=lambda p: int(p.stem.rsplit("-", 1)[1]))
        return files[-1].name, files[-1].read_text()


@pytest.fixture
def b(tmp_path, monkeypatch):
    return B(tmp_path, monkeypatch)


BUGS = "## Kanban: SCP_Kanban row 801 X-801\n## Bug rows: SCA-ALPHA-1, SCA-BETA-2\n"


def test_bc1_a_merged_route_closes_its_bug_rows(b, capsys):
    b.brief("801-x-1", ["src/a.ts"], extra=BUGS)
    d = b.run()
    sha = git(b.repo, "rev-parse", "main")
    name, text = b.registry()
    assert name == "SCA_Bug_Registry_v1-10.md" and (b.canon / "Old" / "SCA_Bug_Registry_v1-9.md").exists()
    lines = text.split("\n")
    assert lines[:2] == REG.split("\n")[:2] and lines[2].startswith("## v1-10 — queue daemon (")
    assert "BUG-AUTO-CLOSE-1" in lines[2] and f"`{sha[:8]}`" in lines[2]
    assert lines[3] == (f"- **SCA-ALPHA-1 → FIXED** at `{sha[:8]}` (auto-close by queue daemon; route 801-x-1; "
                        f"Kanban 801; rule #15 handback read owed).")
    assert lines[4].startswith("- **SCA-BETA-2 → FIXED**") and lines[5] == ""
    assert "\n".join(lines[6:]) == "\n".join(REG.split("\n")[2:])           # every other line untouched
    said = d.completed[-1]["bugs"]
    assert said.startswith("closed in SCA_Bug_Registry_v1-10.md: SCA-ALPHA-1, SCA-BETA-2 → FIXED"), said
    assert "🐞 Bug Registry: 801-x-1.md: closed in SCA_Bug_Registry_v1-10.md" in capsys.readouterr().out
    assert d.completed[-1]["kanban"].startswith("closed in SCP_Kanban_v0-6.md")      # the Kanban close as before


def test_bc2_nothing_merged_or_red_writes_nothing(b):
    b.merge = False
    b.brief("801-x-1", ["src/a.ts"], extra=BUGS)
    d = b.run()
    assert b.registry()[0] == "SCA_Bug_Registry_v1-9.md" and d.completed[-1]["bugs"].startswith("not closed")
    b.d.status = "running"
    b.merge = True
    b.brief("803-y-1", ["src/b.ts"], extra="## Bug rows: SCA-GAMMA-1\n")
    b.script["803-y-1.md"] = PRODUCT
    b.run()
    assert b.registry()[0] == "SCA_Bug_Registry_v1-9.md"


def test_bc3_unknown_and_closed_rows_are_said_and_left(b):
    b.brief("801-x-1", ["src/a.ts"], extra="## Bug rows: SCA-ALPHA-1, SCA-NOPE-1, SCA-OLD-1\n")
    d = b.run()
    said = d.completed[-1]["bugs"]
    assert "SCA-NOPE-1: not in the registry — left" in said and "SCA-OLD-1: its newest line already says closed" in said
    assert "SCA-ALPHA-1 → FIXED" in b.registry()[1] and "SCA-OLD-1 → FIXED" not in b.registry()[1]
    code, words = brw.close_bugs(["SCA-ALPHA-1"], "abcdef12", "r", "t", config=b.cfg, lock_wait_s=0.3)
    assert code == 1 and "already says closed" in words and b.registry()[0] == "SCA_Bug_Registry_v1-10.md"


def test_bc4_no_bug_row_is_the_daemon_as_before_and_the_switch_off(b, monkeypatch, capsys):
    b.brief("801-x-1", ["src/a.ts"], extra="## Kanban: SCP_Kanban row 801 X-801\n")
    d = b.run()
    assert "bugs" not in d.completed[-1] and "Bug Registry" not in capsys.readouterr().out
    assert b.registry()[0] == "SCA_Bug_Registry_v1-9.md"
    monkeypatch.setenv(queue_daemon.BUG_CLOSE_ENV, "off")
    b.d.status = "running"
    b.brief("803-y-1", ["src/b.ts"], extra="## Bug rows: SCA-GAMMA-1\n")
    d = b.run()
    assert d.completed[-1]["bugs"].startswith("bug auto-close off") and b.registry()[0] == "SCA_Bug_Registry_v1-9.md"


def test_bc5_bug_ids_reads_the_header_line_only(tmp_path):
    p = tmp_path / "x.md"
    p.write_text("#!queue repo=cmp\n## Bug Registry rows: `SCA-A-1` · SCA-B-RED-2, SCA-A-1 (P2)\n"
                 "Body names SCA-C-1 but no header does.\n")
    assert brw.bug_ids(p) == ["SCA-A-1", "SCA-B-RED-2"]
    p.write_text("## Bug row: SCA-T3R-AVS-UNFLAGGED-PLAN-LINE-1\n")
    assert brw.bug_ids(p) == ["SCA-T3R-AVS-UNFLAGGED-PLAN-LINE-1"]
    p.write_text("<!-- Bug Registry v1-654 SCA-X-1 -->\n## Kanban: SCP_Kanban row 1\n")
    assert brw.bug_ids(p) == [] and brw.bug_ids(tmp_path / "absent.md") == []


def test_bc6_the_cli_a_held_lock_and_a_bad_sha(b):
    def cli(*args):
        return subprocess.run([sys.executable, str(ROOT / "scripts" / "bug_registry_write.py"), "close", *args,
                               "--config", str(b.cfg), "--lock-wait", "0.3"], capture_output=True, text=True,
                              timeout=60)
    with open(b.tmp / "k.lock", "a") as f:
        fcntl.flock(f.fileno(), fcntl.LOCK_EX)
        r = cli("--bug", "SCA-ALPHA-1", "--sha", "abcdef12", "--route", "r", "--by", "t")
    assert r.returncode == 2 and "not taken within" in r.stderr and b.registry()[0] == "SCA_Bug_Registry_v1-9.md"
    assert cli("--bug", "SCA-ALPHA-1", "--sha", "nope", "--route", "r", "--by", "t").returncode == 2
    r = cli("--bug", "SCA-ALPHA-1", "--sha", "abcdef12", "--route", "r", "--by", "t", "--row", "9")
    assert r.returncode == 0 and r.stdout.startswith("ok SCA_Bug_Registry_v1-10.md: SCA-ALPHA-1 → FIXED"), r
    assert "Kanban 9;" in b.registry()[1]
