# filename: tests/test_unit_cache_daily_expiry_1.py
"""Tests for ORCH-UNIT-CACHE-DAILY-EXPIRY-1 (Kanban 1125; LSW-3; L-412; George 2026-11-30 18:28 ET "agree with all recs").

A cached unit baseline was keyed by repo + content key + command and never by age, so a date-dependent test that flipped
at midnight was read against yesterday's green baseline (592's false FAIL, 2026-11-12). The route gate's baseline lookup
now treats an entry measured on an earlier LOCAL day than the gate's as a miss and re-measures it, in one log line:

  DE-1  measured today → a hit, as before (no baseline run)
  DE-2  measured yesterday → a miss: measured again, one "expired" line naming the day; the new entry is today's
  DE-3  no measured_at → a miss
  DE-4  the rule itself (pure, the clock injected): 23:59 yesterday is stale at 00:01; earlier today is not; unreadable is
        stale, said

Harness: tests.test_gate_cost's `tree` (a real repo, the baseline leg stubbed and counted, the archive under tmp_path).
"""

import json
import logging
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import orchestrator  # noqa: E402
from tests.test_gate_cost import _entries, _msgs, _reuse, tree  # noqa: E402,F401


def _set_measured_at(archive: Path, value) -> None:
    f = archive / orchestrator.UNIT_BASELINE_CACHE_FILE
    data = json.loads(f.read_text())
    for e in data["entries"].values():
        if value is None:
            e.pop("measured_at", None)
        else:
            e["measured_at"] = value
    f.write_text(json.dumps(data))


def test_DE1_measured_today_is_a_hit(tree, caplog):
    _reuse(tree, tree.a)
    with caplog.at_level(logging.INFO, logger="orch"):
        _, source, _ = _reuse(tree, tree.b)
    assert (source, tree.measured) == ("cache", [tree.a])
    assert not any("expired" in m for m in _msgs(caplog))


def test_DE2_measured_yesterday_is_a_miss_and_is_re_measured(tree, caplog):
    _reuse(tree, tree.a)
    yesterday = datetime.now() - timedelta(days=1)
    _set_measured_at(tree.archive, yesterday.isoformat())
    with caplog.at_level(logging.INFO, logger="orch"):
        _, source, _ = _reuse(tree, tree.b)
    lines = [m for m in _msgs(caplog) if "expired" in m]
    print(lines)
    assert (source, tree.measured) == ("measured", [tree.a, tree.b])
    assert len(lines) == 1
    assert f"it was measured on {yesterday.date().isoformat()}, an earlier local day than the gate's" in lines[0]
    assert "(L-412)" in lines[0]
    # the measurement replaces it: today's entry
    assert all(datetime.fromisoformat(e["measured_at"]).date() == datetime.now().date() for e in _entries(tree.archive).values())


def test_DE3_no_measured_at_is_a_miss(tree, caplog):
    _reuse(tree, tree.a)
    _set_measured_at(tree.archive, None)
    with caplog.at_level(logging.INFO, logger="orch"):
        _, source, _ = _reuse(tree, tree.b)
    assert (source, tree.measured) == ("measured", [tree.a, tree.b])
    assert any("expired — it has no measured_at" in m for m in _msgs(caplog))


def test_DE4_the_rule_with_the_clock_injected():
    now = datetime(2026, 11, 30, 0, 1)
    stale = orchestrator._unit_cache_stale_day
    assert stale({"measured_at": "2026-11-29T23:59:00"}, now) == (
        "it was measured on 2026-11-29, an earlier local day than the gate's (2026-11-30)")
    assert stale({"measured_at": "2026-11-30T00:00:30"}, now) is None
    assert stale({"measured_at": "2026-11-30T00:00:30"}, datetime(2026, 11, 30, 23, 59)) is None
    assert stale({}, now) == "it has no measured_at"
    assert stale({"measured_at": "t"}, now) == "its measured_at 't' cannot be read"
