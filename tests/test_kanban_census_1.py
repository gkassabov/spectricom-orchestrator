# filename: tests/test_kanban_census_1.py
"""KANBAN-CENSUS-1 — `scripts/kanban_census.py`: what on the Kanban can be authored or enqueued now, read-only (L-800;
D-S7CORE82-02 ENGRAVED: never report the pool as waiting on George while the board holds authorable work). Scratch board
and a scratch queue under tmp_path.
  KC-1  classes: queued / parked / fired / enqueue (READY) and author / authored / hold (backlog), tier and repo read
  KC-2  the next row: enqueue before author, then by tier (SAFETY > L > ORCH > … > rest), then row number
  KC-3  nothing to take → the "next: none" line; hold and owner-step rows never count
  KC-4  --repo / --tier / --from-row filter; --json carries the rows and the next one; exit 2 on no board
  KC-5  read-only: the board and the queue are byte-identical after a run
"""
import json
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import kanban_census as kc  # noqa: E402

HEAD = "| # | Item | Why | Brief | State | Executor | Gate notes |\n|---|---|---|---|---|---|---|\n"
ROWS = [
    "| 901 | `Q-1` (ORCH tier; repo orchestrator) | w | `~/_eos/s/briefs/00000q1-x.md` | READY (a) | `m` | t |",
    "| 902 | `P-1` (L tier; repo clinical-mp) | w | `~/_eos/s/briefs/000000p1-x.md` | READY (a) | `m` | t |",
    "| 903 | `F-1` (O tier; repo clinical-mp) | w | `~/_eos/s/briefs/00f1-x.md` | READY (a) | `m` | t |",
    "| 904 | `E-1` (ORCH tier; repo orchestrator; brief file 00000e1-x) | w | not yet | READY (a) | `m` | t |",
    "| 905 | `A-1` (S tier; repo clinical-mp) | w | not authored | backlog (x) | - | - |",
    "| 906 | `A-2` (ORCH tier; repo orchestrator) | w | not authored | backlog (x) | - | - |",
    "| 907 | `D-1` (authors backlog row 906; ORCH tier) | w | `b.md` | merged `abc12345` (x) · was READY | `m` | t |",
    "| 908 | `H-1` (ORCH tier) | w | not authored | backlog — hold for George's step | - | - |",
    "| 909 | `O-1` (owner step on synthetic :8103) | w | not authored | backlog (George E-1 go) | - | - |",
    "| 910 | `M-1` (L tier) | w | `z.md` | merged `def67890` (x) · was READY | `m` | t |",
]


@pytest.fixture
def world(tmp_path):
    k = tmp_path / "canon"
    k.mkdir()
    (k / "SCP_Kanban_v0-5.md").write_text("# SCP Kanban\n\n" + HEAD + "\n".join(ROWS) + "\n")
    q = tmp_path / "queue"
    for d in ("held/parked", "done", "failed"):
        (q / d).mkdir(parents=True)
    (q / "00000q1-x.md").write_text("x")
    (q / "held" / "parked" / "000000p1-x.md").write_text("x")
    (q / "done" / "00f1-x.md").write_text("x")
    cfg = tmp_path / "repos.yaml"
    cfg.write_text(yaml.safe_dump({"kanban_dir": str(k)}))
    return k, q, cfg


def recs(world, **kw):
    k, q, _ = world
    return kc.census((k / "SCP_Kanban_v0-5.md").read_text().split("\n"), q, **kw)


def test_kc1_classes(world):
    by = {r["row"]: r for r in recs(world)}
    assert {n: r["cls"] for n, r in by.items()} == {901: "queued", 902: "parked", 903: "fired", 904: "enqueue",
                                                    905: "author", 906: "authored", 908: "hold", 909: "hold"}
    assert by[904]["brief"] == "00000e1-x.md" and by[901]["tier"] == "ORCH" and by[902]["repo"] == "clinical-mp"
    assert by[906]["by"] == ["907 merged"]


def test_kc2_next_row_order(world):
    assert kc.next_row(recs(world))["row"] == 904                     # enqueue before author
    rs = [r for r in recs(world) if r["row"] != 904]
    assert kc.next_row(rs)["row"] == 905
    rs = [dict(r, cls="author") if r["row"] in (905, 906) else r for r in rs]
    assert kc.next_row(rs)["row"] == 906                              # ORCH before S


def test_kc3_nothing_to_take(world, capsys):
    rs = [r for r in recs(world) if r["cls"] not in ("enqueue", "author")]
    assert kc.next_row(rs) is None
    assert kc.render(rs).split("\n")[-1].startswith("next: none — the board holds nothing to author or enqueue")


def test_kc4_filters_json_and_exits(world, capsys, tmp_path):
    k, q, cfg = world
    assert [r["row"] for r in recs(world, repo="orchestrator")] == [901, 904, 906]
    assert [r["row"] for r in recs(world, tier="L")] == [902]
    assert [r["row"] for r in recs(world, from_row=906)] == [906, 908, 909]
    assert kc.main(["--json", "--config", str(cfg), "--queue-dir", str(q)]) == 0
    j = json.loads(capsys.readouterr().out)
    assert j["board"] == "SCP_Kanban_v0-5.md" and j["next"]["row"] == 904 and len(j["rows"]) == 8
    assert kc.main(["--quiet", "--config", str(cfg), "--queue-dir", str(q)]) == 0
    out = capsys.readouterr().out
    assert "enqueue: 1" in out and out.rstrip().endswith("next: row 904 `E-1` (ORCH tier, repo orchestrator) — enqueue")
    empty = tmp_path / "empty"
    empty.mkdir()
    assert kc.main(["--kanban-dir", str(empty), "--queue-dir", str(q)]) == 2


def test_kc5_read_only(world):
    k, q, cfg = world
    before = {p: p.read_bytes() for p in list(k.rglob("*")) + list(q.rglob("*")) if p.is_file()}
    assert kc.main(["--config", str(cfg), "--queue-dir", str(q)]) == 0
    after = {p: p.read_bytes() for p in list(k.rglob("*")) + list(q.rglob("*")) if p.is_file()}
    assert before == after
