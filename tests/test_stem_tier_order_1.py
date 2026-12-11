# filename: tests/test_stem_tier_order_1.py
"""STEM-TIER-ORDER-1 (Kanban 1429) — the queue fires by a declared tier, not by leading zeros alone.

Retro S7-CORE-78 fix 7, LESSONS L-765 (George 2026-12-10 15:55 ET "G1-5 Aligned", G-1): 12-09 the L stems "0000l…" /
"0000h…" sorted after ORCH "00000…"; L priority was lost until 6-zero stems (up to 0.5 h displaced).
  ST-1  no `tier=` anywhere → the order is exactly today's file-name order (a real queue's stems)
  ST-2  `tier=L` / `tier=HRT` on a 4-zero stem fires before the ORCH 5-zero stems (the 12-09 case); SAFETY stays first
  ST-3  within a tier, file name decides; the tier word is read in any case
  ST-4  _next_brief takes the first brief in tier order
  ST-5  an unknown `tier=` is ordered by its stem, and QHDR refuses it at enqueue
  ST-6  `tier=SAFETY` needs the 7-zero stem; a 7-zero stem may not declare another tier; tier=SAFETY on it passes
  ST-7  queue_tier says why (declared or stem zeros)
Every path is under tmp_path (tests.test_control_scope.Daemon).
"""
import pytest

import prefire
import queue_daemon
from tests.test_control_scope import Daemon


@pytest.fixture
def daemon(tmp_path, monkeypatch):
    return Daemon(tmp_path, monkeypatch)


def put(daemon, stem, tier=None):
    daemon.queue.mkdir(parents=True, exist_ok=True)
    p = daemon.queue / f"{stem}.md"
    p.write_text(f"#!queue repo=r{' tier=' + tier if tier else ''}\n\n# {stem}\n")
    return p


def order(daemon):
    return [f.name[:-3] for f in daemon.d._scan_queue()]


REAL = ["0000000sf1-hrt-regimen", "000000t3r3-l-meds-chip", "000001381-orch-opx5", "00000rq1-orch-recheck",
        "0000pr-member-reactivate", "0000te5-ten2-stamp", "000spw-sim-plausibility", "00obs-o-tier", "1300g-fix",
        "a-no-zeros"]


class TestST1Unchanged:
    def test_no_tier_keeps_file_name_order(self, daemon):
        for s in reversed(REAL):
            put(daemon, s)
        assert order(daemon) == sorted(REAL) == REAL


class TestST2Declared:
    def test_a_declared_l_tier_fires_before_orch(self, daemon):
        for s in ("00000rq1-orch", "000001381-orch-opx5", "0000pr-member"):
            put(daemon, s)
        put(daemon, "0000l2-longevity", tier="L")
        put(daemon, "0000h1-hrt-mht", tier="HRT")
        put(daemon, "0000000sf2-safety")
        assert order(daemon) == ["0000000sf2-safety", "0000h1-hrt-mht", "0000l2-longevity", "000001381-orch-opx5",
                                 "00000rq1-orch", "0000pr-member"]

    def test_a_declared_lower_tier_fires_later(self, daemon):
        put(daemon, "000000x-l-by-stem")
        put(daemon, "000000y-really-o", tier="O")
        put(daemon, "000spw-sim")
        assert order(daemon) == ["000000x-l-by-stem", "000spw-sim", "000000y-really-o"]


class TestST3Ties:
    def test_name_decides_within_a_tier_and_case_is_ignored(self, daemon):
        put(daemon, "0000b-pp", tier="pp")
        put(daemon, "0000a-pp")
        put(daemon, "00zz-o", tier="Pp")
        assert order(daemon) == ["0000a-pp", "0000b-pp", "00zz-o"]


class TestST4NextBrief:
    def test_next_brief_is_the_first_in_tier_order(self, daemon):
        put(daemon, "00000rq1-orch")
        put(daemon, "0000l2-longevity", tier="L")
        assert daemon.d._next_brief(daemon.d._scan_queue()).name == "0000l2-longevity.md"


class TestST5Unknown:
    def test_an_unknown_tier_is_ordered_by_stem_and_refused_at_enqueue(self, daemon):
        put(daemon, "00000rq1-orch")
        bad = put(daemon, "0000l2-longevity", tier="LONGEVITY")
        assert order(daemon) == ["00000rq1-orch", "0000l2-longevity"]
        (f,) = prefire.queue_header_problems(bad)
        assert f.startswith("QHDR ❌ `tier=LONGEVITY` on the `#!queue` header is not a queue tier") and "L-765" in f

    def test_no_tier_is_not_judged(self, daemon):
        assert prefire.queue_header_problems(put(daemon, "0000pr-member")) == []


class TestST6Safety:
    def test_tier_safety_needs_the_seven_zero_stem(self, daemon):
        (f,) = prefire.queue_header_problems(put(daemon, "0000x-claims-safety", tier="SAFETY"))
        assert "needs the 7-zero stem" in f

    def test_a_seven_zero_stem_may_not_declare_another_tier(self, daemon):
        (f,) = prefire.queue_header_problems(put(daemon, "0000000x-safety", tier="ORCH"))
        assert "on a 7-zero (SAFETY) stem" in f

    def test_a_seven_zero_stem_declaring_safety_passes(self, daemon):
        assert prefire.queue_header_problems(put(daemon, "0000000x-safety", tier="SAFETY")) == []


class TestST7Why:
    def test_queue_tier_says_why(self, daemon):
        assert prefire.queue_tier(put(daemon, "0000l2-x", tier="L")) == (1, "tier=L")
        assert prefire.queue_tier(put(daemon, "00000rq1-x")) == (2, "stem 5 zero(s)")
        assert prefire.queue_tier(put(daemon, "00000000eight-x")) == (0, "stem 8 zero(s)")
        assert prefire.queue_tier(put(daemon, "9-x")) == (prefire.QUEUE_TIER_UNRANKED, "stem 0 zero(s)")
        assert queue_daemon.prefire is prefire
