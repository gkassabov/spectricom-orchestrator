# filename: tests/test_gate_named_tests_1.py
"""[GATE-NAMED-TESTS-1] [CLOCK-ALERT-HOURLY-1] S7-CORE-94 Lane ORC.
  GN-1  the section is read to the next heading; only "- `<path>`" lines count
  GN-2  the files the branch's own brief names join the set; a brief the branch does not change, and a handback, are not read
  GN-3  no section: the set as before, nothing said; a missing file: one warning; the switch: said, nothing added
  GN-4  both related sets ask for it, and the set only grows
  CH-1  many steps in one hour: one alert, every step recorded; the next hour: a second alert
"""
import inspect
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import orchestrator  # noqa: E402
import queue_daemon  # noqa: E402

BRIEF = """# T
- `src/not-this.test.ts`
## GATE TESTS (named by the author for the route gate; short path, D-S7CORE93-02)
- `src/a.test.ts`
- `sit/integration/b.integration.test.ts`
- not a path
text `src/c.test.ts`
## AFTER
- `src/d.test.ts`
"""
SUITE = {"src/a.test.ts", "src/d.test.ts", "src/x.test.ts"}


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.setattr(orchestrator, "ACTIVE_REPO_CONFIG", {"briefs_subdir": "briefs"})
    monkeypatch.delenv(orchestrator.GATE_NAMED_VAR, raising=False)
    for f in ("src/a.test.ts", "sit/integration/b.integration.test.ts", "src/d.test.ts"):
        (tmp_path / f).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / f).write_text("x")
    (tmp_path / "briefs").mkdir()
    (tmp_path / "briefs" / "r.md").write_text(BRIEF)
    return tmp_path


def named(repo, changed=("briefs/r.md", "src/y.ts"), suite=SUITE, chosen=(), leg="Unit"):
    return orchestrator._gate_named_tests(repo, set(changed), set(suite), set(chosen), leg)


def test_gn1_the_section():
    assert orchestrator._gate_named_in(BRIEF) == ["src/a.test.ts", "sit/integration/b.integration.test.ts"]


def test_gn2_the_branchs_own_brief(repo):
    add, said = named(repo)
    assert add == {"src/a.test.ts"} and said == ", + 1 named by the brief for the gate (1 of 2 in this suite)"
    assert named(repo, chosen={"src/a.test.ts"})[0] == set()
    assert named(repo, suite={"sit/integration/b.integration.test.ts"}, leg="SIT")[0] == {"sit/integration/b.integration.test.ts"}
    assert named(repo, changed=("src/y.ts",)) == (set(), "")
    (repo / "briefs" / "r.handback.md").write_text(BRIEF)
    assert named(repo, changed=("briefs/r.handback.md",)) == (set(), "")


def test_gn3_nothing_named_missing_off(repo, monkeypatch):
    warned = []
    monkeypatch.setattr(orchestrator.log, "warning", warned.append)
    (repo / "src" / "a.test.ts").unlink()
    named(repo)
    assert len(warned) == 1 and "src/a.test.ts" in warned[0]
    monkeypatch.setenv(orchestrator.GATE_NAMED_VAR, "off")
    assert named(repo) == (set(), ", ORCH_GATE_NAMED=off: 2 test(s) the brief names not added")
    (repo / "briefs" / "r.md").write_text("# T\n## RULE #8\n- `src/a.test.ts`\n")
    assert named(repo) == (set(), "")


def test_gn4_both_sets_ask():
    for f in (orchestrator._unit_related_files, orchestrator._sit_related_files):
        src = inspect.getsource(f)
        assert "_gate_named_tests(repo_path, changed," in src and "chosen |= named" in src and "+ named_said" in src


def test_ch1_one_alert_an_hour(tmp_path, monkeypatch):
    monkeypatch.setattr(queue_daemon, "ORCH_DIR", tmp_path)
    monkeypatch.setenv("OWNER_ALERT_DIR", str(tmp_path / "alerts"))
    monkeypatch.delenv("OWNER_ALERT", raising=False)
    for at in ("2026-12-22T20:59:50.000", "2026-12-22T21:00:21.000", "2026-12-22T21:00:52.000", "2026-12-22T21:59:59.000"):
        queue_daemon.record_clock_step({"at": at, "back_s": 0.455})
    steps = json.loads((tmp_path / "state" / queue_daemon.CLOCK_STEPS_NAME).read_text())
    assert len(steps) == 4
    alerts = [json.loads(p.read_text()) for p in (tmp_path / "alerts").glob("*.json")]
    assert len(alerts) == 2 and all("One alert an hour" in a["text"] for a in alerts)
