# filename: tests/test_refire_cap_2.py
"""REFIRE-CAP-2 (H-2; George 2026-12-10 23:49 ET "h2 2 failed attempts") — a brief whose Kanban row(s) already carry 2
failed attempts is refused at enqueue and at the fire; Gemma takes it to George alone with the evidence.

An attempt = another brief naming the same row that sits in queue/held/parked/, or in queue/failed/ with its newest route
log's last FINAL STATUS saying FAIL(product). Not counted: BLOCKED(environment), a re-gate, a prefire set-aside.
  RC-1  two product reds on row 1416 (t3r1 failed, t3r1r parked) → the third brief (t3r1r2) is refused, naming both
  RC-2  one product red → allowed (the cap is 2)
  RC-3  environment reds and re-gates do not count; a newer log decides (an environment re-check after a product red)
  RC-4  per row: a bundle is refused when any one of its rows is over; other rows' failures do not count
  RC-5  PREFIRE_REFIRE_CAP=off → allowed; a brief with no Kanban line → not judged
  RC-6  wiring: prefire.check() carries it (the fire); the daemon's enqueue refuses it and copies nothing into queue/
Every path is under tmp_path.
"""
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import prefire  # noqa: E402

PRODUCT_LOG = "20:45:15 [INFO   ] 🏁 FINAL STATUS: failed | gate: FAIL(product) — unit: regression\n"
ENV_LOG = "02:10:00 [INFO   ] 🏁 FINAL STATUS: blocked | gate: BLOCKED(environment) — build: timeout\n"


class World:
    def __init__(self, tmp_path, monkeypatch):
        self.tmp = tmp_path
        self.queue = tmp_path / "queue"
        self.logs = tmp_path / "logs"
        for d in ("failed", "held/parked", "held/prefire"):
            (self.queue / d).mkdir(parents=True)
        cfg = tmp_path / "repos.yaml"
        cfg.write_text(yaml.safe_dump({"repos": {"clinical-mp": {"project_dir": str(tmp_path), "log_subdir": "clinical-mp"}}}))
        monkeypatch.setattr(prefire, "REPOS_CONFIG", cfg)
        monkeypatch.setattr(prefire, "QUEUE_DIR", self.queue)
        monkeypatch.setattr(prefire, "LOGS_DIR", self.logs)
        monkeypatch.delenv(prefire.REFIRE_ENV, raising=False)

    def brief(self, where, stem, rows, extra=""):
        line = "## Kanban: " + " (bundled with ".join(f"SCP_Kanban row {r} X-{r}" for r in rows) + ")" * (len(rows) - 1) \
            if rows else ""
        d = self.queue / where if where else self.tmp / "briefs"
        d.mkdir(parents=True, exist_ok=True)
        p = d / f"{stem}.md"
        p.write_text(f"#!queue model=m effort=e repo=clinical-mp\n\n# {stem}\n{line}\n{extra}\n## HANDBACK\nx\n")
        return p

    def log(self, stem, stamp, text):
        d = self.logs / "clinical-mp"
        d.mkdir(parents=True, exist_ok=True)
        (d / f"orch-{stem}-{stamp}.log").write_text("route output\n" + text)


@pytest.fixture
def w(tmp_path, monkeypatch):
    return World(tmp_path, monkeypatch)


def refire(fails):
    return [f for f in fails if f.startswith("REFIRE")]


def test_rc1_two_product_reds_refuse_the_third(w):
    w.brief("failed", "000000t3r1-l-t3r-fixes-bundle-1", ["1416", "1417"])
    w.log("000000t3r1-l-t3r-fixes-bundle-1", "20261210-193927", PRODUCT_LOG)
    w.brief("held/parked", "000000t3r1r-l-t3r-fixes-1r", ["1416"])
    (f,) = prefire.refire_problems(w.brief(None, "000000t3r1r2-l-t3r-fixes-1r2", ["1416"]))
    assert f.startswith("REFIRE ❌ Kanban row(s) 1416 already have 2 failed attempts")
    assert "000000t3r1-l-t3r-fixes-bundle-1 (FAIL(product), orch-000000t3r1-l-t3r-fixes-bundle-1-20261210-193927.log)" in f
    assert "000000t3r1r-l-t3r-fixes-1r (parked red, queue/held/parked/)" in f and "George" in f and "H-2" in f


def test_rc2_one_product_red_is_allowed(w):
    w.brief("failed", "0000d3-x-1", ["1389"])
    w.log("0000d3-x-1", "20261209-230000", PRODUCT_LOG)
    b = w.brief(None, "0000d3r-x-1r", ["1389"])
    assert prefire.refire_problems(b) == []
    assert prefire.failed_attempts(b) == {"1389": ["0000d3-x-1 (FAIL(product), orch-0000d3-x-1-20261209-230000.log)"]}


def test_rc3_environment_regate_and_newer_log(w):
    w.brief("failed", "700-env-1", ["900"])
    w.log("700-env-1", "20261201-020000", ENV_LOG)
    w.brief("failed", "700-env-2", ["900"])                      # no log at all: not counted
    w.brief("failed", "700-regate-1", ["900"], extra="## Re-gate of: 700-x abcdef1\n")
    w.log("700-regate-1", "20261201-030000", PRODUCT_LOG)
    w.brief("held/prefire", "700-prefire-1", ["900"])
    w.brief("failed", "700-prod-then-env-1", ["900"])
    w.log("700-prod-then-env-1", "20261201-040000", PRODUCT_LOG)
    w.log("700-prod-then-env-1", "20261201-050000", ENV_LOG)       # the newest log decides
    w.log("700-prod-then-env-1-other", "20261201-060000", PRODUCT_LOG)   # another stem's log is not read
    assert prefire.refire_problems(w.brief(None, "700-next-1", ["900"])) == []


def test_rc4_per_row_in_a_bundle(w):
    for i, stem in enumerate(("800-a-1", "800-a-1r")):
        w.brief("failed", stem, ["1500"])
        w.log(stem, f"2026121{i}-100000", PRODUCT_LOG)
    w.brief("failed", "800-b-1", ["1502"])
    w.log("800-b-1", "20261210-110000", PRODUCT_LOG)
    (f,) = prefire.refire_problems(w.brief(None, "800-bundle-1", ["1501", "1500"]))
    assert "row(s) 1500 already" in f and "1501" not in f.split("—")[0]
    assert prefire.refire_problems(w.brief(None, "800-c-1", ["1501", "1502"])) == []


def test_rc5_switch_and_no_kanban_line(w, monkeypatch):
    for i, stem in enumerate(("810-a-1", "810-a-1r")):
        w.brief("held/parked", stem, ["1600"])
    b = w.brief(None, "810-a-1r2", ["1600"])
    assert refire(prefire.refire_problems(b))
    monkeypatch.setenv(prefire.REFIRE_ENV, "off")
    assert prefire.refire_problems(b) == []
    monkeypatch.delenv(prefire.REFIRE_ENV)
    assert prefire.refire_problems(w.brief(None, "810-none-1", [])) == []


def test_rc6_wiring_fire_and_daemon_enqueue(w, monkeypatch):
    for stem in ("820-a-1", "820-a-1r"):
        w.brief("held/parked", stem, ["1700"])
    b = w.brief(None, "820-a-1r2", ["1700"])
    monkeypatch.setattr(prefire, "check_kanban", lambda p: (None, "SCP_Kanban row 1700 READY (t)"))
    assert refire(prefire.check(b))
    import queue_daemon
    from tests.test_control_scope import Daemon
    (w.tmp / "dq").mkdir()
    d = Daemon(w.tmp / "dq", monkeypatch)
    monkeypatch.setattr(prefire, "QUEUE_DIR", w.queue)                 # the attempts stay where World put them
    res = d.d.enqueue(str(b))
    assert res["ok"] is False and "REFIRE ❌ Kanban row(s) 1700" in res["error"]
    assert not (queue_daemon.QUEUE_DIR / b.name).exists()
