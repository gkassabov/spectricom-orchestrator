"""[KANBAN-CENSUS-BUGS-1] S7-CORE-89 Lane OC2 — L-543 / D-S7CORE62-24 ("below 5 READY, scan both [Kanban and Bug
Registry] and author"), L-823 ("census = board + … + Bug Registry — CANDIDATE (census code)"): the census said
"authorable 0" from Kanban rows alone (2026-12-19 03:0x: enqueue 0, author 0) while bug_census --product sca listed 7
buildable rows. When the board holds nothing to author or enqueue, the plain / --quiet output adds one `bugs:` line.
  KB-1  empty board + a buildable registry row → one `bugs: 1 buildable on SCA_Bug_Registry_v1-3.md …` line after
        `next: none`; the enqueue / author counts and the next line are unchanged
  KB-2  a board with work to take → no bugs line (output as today); --json never carries it
  KB-3  a bug a Kanban row carries is not counted; no registry → no line; KANBAN_CENSUS_BUGS=off → no line
  KB-4  --cache: a registry bump re-runs the census (the registry name is in the key)
  KB-5  read-only (board, registry, queue byte-identical); BUG_FAMILY == bug_census.FAMILIES["sca"]
Scratch board, registry, queue and config under tmp_path; --no-merge-check (no git read).
"""
import json
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import kanban_census as kc  # noqa: E402
import bug_census  # noqa: E402

HEAD = "| # | Item | Why | Brief | State | Executor | Gate notes |\n|---|---|---|---|---|---|---|\n"
HOLD = "| 908 | `H-1` (ORCH tier) | w | not authored | backlog — hold for George's step | - | - |"
CARRY = "| 912 | `SCA-YYY-1` (ORCH tier; repo clinical-mp) | w | not authored | backlog — hold for George's step | - | - |"
ENQ = "| 904 | `E-1` (ORCH tier; repo orchestrator; brief file 00000e1-x) | w | not yet | READY (a) | `m` | t |"
REG = ("# SCA Bug Registry\n\n## v1-3 — test (2026-12-19 03:00 ET)\n"
       "- **NEW SCA-ZZZ-1 (P2) → OPEN** — the visit list drops a row\n"
       "- **NEW SCA-YYY-1 (P3) → OPEN** — carried by a Kanban row\n")


@pytest.fixture
def world(tmp_path):
    k = tmp_path / "canon"
    k.mkdir()
    (k / "SCP_Kanban_v0-5.md").write_text("# SCP Kanban\n\n" + HEAD + "\n".join([HOLD, CARRY]) + "\n")
    (k / "SCA_Bug_Registry_v1-3.md").write_text(REG)
    q = tmp_path / "queue"
    for d in ("held/parked", "done", "failed"):
        (q / d).mkdir(parents=True)
    cfg = tmp_path / "repos.yaml"
    cfg.write_text(yaml.safe_dump({"kanban_dir": str(k), "repos": {}}))
    return k, q, cfg


def run(world, capsys, *extra):
    k, q, cfg = world
    rc = kc.main(["--quiet", "--no-merge-check", "--config", str(cfg), "--kanban-dir", str(k), "--queue-dir", str(q)]
                 + list(extra))
    return rc, capsys.readouterr().out


def test_kb1_line_after_next_none(world, capsys):
    rc, out = run(world, capsys)
    lines = out.rstrip("\n").split("\n")
    assert rc == 0 and lines[-2].startswith("next: none — the board holds nothing to author or enqueue")
    assert lines[-1].startswith("bugs: 1 buildable on SCA_Bug_Registry_v1-3.md — not Kanban rows, not counted above; "
                                "next SCA-ZZZ-1 (P2)")
    assert "enqueue: 0" in lines and "author: 0" in lines and sum(l.startswith("bugs:") for l in lines) == 1


def test_kb2_board_with_work_or_json_has_no_line(world, capsys):
    k, q, cfg = world
    (k / "SCP_Kanban_v0-6.md").write_text("# SCP Kanban\n\n" + HEAD + "\n".join([HOLD, ENQ]) + "\n")
    rc, out = run(world, capsys)
    assert rc == 0 and "bugs:" not in out and out.rstrip("\n").split("\n")[-1].startswith("next: row 904 `E-1`")
    (k / "SCP_Kanban_v0-6.md").unlink()
    rc, out = run(world, capsys, "--json")
    assert rc == 0 and "bugs:" not in out and json.loads(out)["next"] is None


def test_kb3_carried_none_and_off(world, capsys, monkeypatch):
    rc, out = run(world, capsys)
    assert "SCA-YYY-1" not in out.split("bugs:", 1)[1]
    k, q, cfg = world
    assert kc.bugs_line(k, (k / "SCP_Kanban_v0-5.md").read_text().split("\n"), None).startswith("bugs: 1 buildable")
    monkeypatch.setenv(kc.BUGS_VAR, "off")
    rc, out = run(world, capsys)
    assert rc == 0 and "bugs:" not in out
    monkeypatch.delenv(kc.BUGS_VAR)
    (k / "SCA_Bug_Registry_v1-3.md").unlink()
    rc, out = run(world, capsys)
    assert rc == 0 and "bugs:" not in out and kc.bug_registry(k) is None


def test_kb4_cache_key_has_the_registry(world, capsys, tmp_path):
    cache = str(tmp_path / "cache.json")
    rc, out1 = run(world, capsys, "--cache", "--cache-file", cache)
    rc, out2 = run(world, capsys, "--cache", "--cache-file", cache)
    assert out2.startswith("cached ") and "bugs: 1 buildable" in out2
    k, q, cfg = world
    (k / "SCA_Bug_Registry_v1-4.md").write_text(REG.replace("v1-3", "v1-4") + "- **NEW SCA-XXX-1 (P1) → OPEN** — x\n")
    rc, out3 = run(world, capsys, "--cache", "--cache-file", cache)
    assert not out3.startswith("cached ") and "bugs: 2 buildable on SCA_Bug_Registry_v1-4.md" in out3


def test_kb5_read_only_and_family(world, capsys):
    k, q, cfg = world
    before = {p: p.read_bytes() for p in k.iterdir()}
    run(world, capsys)
    assert {p: p.read_bytes() for p in k.iterdir()} == before and not any(q.rglob("*.md"))
    assert kc.BUG_FAMILY == bug_census.FAMILIES["sca"]
