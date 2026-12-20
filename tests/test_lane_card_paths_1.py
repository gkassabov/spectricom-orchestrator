# filename: tests/test_lane_card_paths_1.py
"""LANE-CARD-PATHS-1 — every file `scripts/lane_card.md` names exists, and lane_bootstrap.py says one it cannot find
(S7-CORE-91 Lane OE2; Lane CN 21:2x: the card's `queue_daemon.py` read as scripts/queue_daemon.py — it is at the repo
root — and `finish_route.py` / `heavy_leg.py` were bare names of scripts/ files).
  LP-1  card_missing on the shipped card at this checkout → none; the card says queue_daemon.py is at the repo root and
        names scripts/finish_route.py and scripts/heavy_leg.py with their folder
  LP-2  card_missing: a folder path from the root; a bare name at the root, as a lane script, or written elsewhere
        with its folder; anything else is named
  LP-3  bootstrap prints one ⚠ line per missing name before the card (the card stays the last thing said)
"""
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import lane_bootstrap as lb  # noqa: E402


def test_lp1_shipped_card():
    t = lb.CARD.read_text(encoding="utf-8")
    assert lb.card_missing(t, ROOT) == []
    assert "`python3 queue_daemon.py status --json` (repo root, not scripts/)" in t
    assert (ROOT / "queue_daemon.py").exists() and not (ROOT / "scripts" / "queue_daemon.py").exists()
    assert "`scripts/finish_route.py`" in t and "`scripts/heavy_leg.py`" in t
    assert len(t.encode()) <= 3500


def test_lp2_rules(tmp_path):
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "a_tool.py").write_text("")
    (tmp_path / "root_tool.py").write_text("")
    card = ("run `scripts/a_tool.py`, then `a_tool.py` again, `root_tool.py`, `leg.sh`, `finish.sh`, route.json, "
            "`scripts/queue_daemon.py`, `b_tool.py`, `missing/thing.yaml` and ~/_eos (not a file)")
    assert lb.card_missing(card, tmp_path) == ["b_tool.py", "missing/thing.yaml", "scripts/queue_daemon.py"]


def test_lp3_bootstrap_warns(tmp_path, monkeypatch):
    card = tmp_path / "card.md"
    card.write_text("# card\nrun `scripts/nope_tool.py` and `leg.sh`\n")
    monkeypatch.setattr(lb, "CARD", card)
    r = tmp_path / "repo"
    r.mkdir()
    subprocess.run(["git", "-C", str(r), "init", "-q", "-b", "main"], check=True)
    cfg = tmp_path / "repos.yaml"
    cfg.write_text(yaml.safe_dump({"repos": {"demo": {"project_dir": str(r)}}}))
    orch = tmp_path / "orch"
    orch.mkdir()
    out = []
    kw = dict(root=tmp_path / "eos", config=cfg, heavy_lock="/l", orch_dir=orch, copies=False, say=out.append)
    assert lb.bootstrap("s7core91", "QZ", "demo", **kw) == 0
    assert [s for s in out if s.startswith("⚠ lane card names")] == [
        f"⚠ lane card names scripts/nope_tool.py — not found under {orch} (nor a lane script)"]
    assert out[-1].strip() == card.read_text(encoding="utf-8").strip()
