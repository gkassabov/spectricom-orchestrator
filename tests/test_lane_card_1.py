# filename: tests/test_lane_card_1.py
"""LANE-CARD-1 — `scripts/lane_card.md` (D-S7CORE90-03; L-899): the ~3 KB card that is the only rule text an authoring
lane must read, shipped beside scripts/lane_bootstrap.py and printed by it.
  LC-1  size: 1.5–3.5 KB (a card, not a second boot card)
  LC-2  it carries each ruled rule: the DC dollar-sign rule, path-scoped greps, measure-first, the BUNDLE RULE with
        the census, legs via leg.sh, finish_route only (dry then one full), the two-attempt stop, the report format
  LC-3  lane_bootstrap.py prints it whole; a missing card is one warning line, not a failure
"""
import os
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import lane_bootstrap as lb  # noqa: E402

CARD = ROOT / "scripts" / "lane_card.md"


def test_lc1_size():
    n = len(CARD.read_bytes())
    assert 1500 <= n <= 3500, n


def test_lc2_rules():
    t = CARD.read_text(encoding="utf-8")
    for words in ("No `$` or backtick in a desktop-commander command", "`bash <script>`", "Path-scoped greps only",
                  "Measure first", "BUNDLE RULE", "3–6 briefs of one feature area, one repo",
                  "bug_census.py --bundle", "`leg.sh`", "Finish only via `finish_route.py`", "finish.sh dry",
                  "finish.sh full", "Two failed attempts → stop", "Report (≤150 words)",
                  "daemon_status + queue_count", "one-line recommendation", "Never print `.env`"):
        assert words in t, words


def test_lc3_printed(tmp_path, monkeypatch):
    r = tmp_path / "repo"
    r.mkdir()
    subprocess.run(["git", "-C", str(r), "init", "-q", "-b", "main"], check=True)
    cfg = tmp_path / "repos.yaml"
    cfg.write_text(yaml.safe_dump({"repos": {"demo": {"project_dir": str(r)}}}))
    out = []
    kw = dict(root=tmp_path / "eos", config=cfg, heavy_lock="/l", orch_dir=tmp_path, copies=False, say=out.append)
    assert lb.bootstrap("s7core91", "QX", "demo", **kw) == 0
    assert out[-1].strip() == CARD.read_text(encoding="utf-8").strip()
    monkeypatch.setattr(lb, "CARD", tmp_path / "missing.md")
    out.clear()
    assert lb.bootstrap("s7core91", "QY", "demo", **kw) == 0
    assert out[-1].startswith("⚠ lane card unreadable")
    assert os.path.exists(tmp_path / "eos" / "s7core91" / "lane-QY" / "finish.sh")
