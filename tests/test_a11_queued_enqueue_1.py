# filename: tests/test_a11_queued_enqueue_1.py
"""A11-QUEUED-ENQUEUE-1 — an A11 chain is enqueued at once; the daemon's own depends-on wait orders it (BUNDLE-AS-ROUTE).

LESSONS L-756 / L-748 (George 2026-12-09 19:18 ET "Yes to P1–P5"): the daemon already waits on a brief whose
`## Depends-on:` route is still in queue/ and fires it after that route merges (ORCH-DEPENDS-ON-1 D4) — but prefire's
A11 refused it at enqueue, so every chain needed a session waiter (1e3a → 1e3b idle 44 min). `prefire.py --enqueue`
reads A11 as the daemon does: a dependency whose brief sits in queue/ itself is a wait, not a refusal. At the fire
(no --enqueue) A11 is unchanged; a dependency in failed/ or held/ or nowhere is refused either way.

  AQ-1  dependency in queue/: --enqueue passes A11 and says ⏳ + the BUNDLE note (same repo); the fire still refuses
  AQ-2  dependency in queue/failed/, queue/held/…, nowhere → refused with --enqueue too
  AQ-3  dependency merged → passes either way, no ⏳ line
  AQ-4  the daemon then fires the dependency first and the brief after it merges (D4, unchanged)
  AQ-5  the CLI reads --enqueue (one flag, not a brief)
"""
from pathlib import Path

import pytest

from tests.test_depends_on import World, _route, a11, prefire, w  # noqa: F401  (w is a fixture)

ROOT = Path(__file__).resolve().parents[1]


def test_aq1_a_queued_dependency_is_a_wait_at_enqueue(w, capsys):
    w.brief("400a-first")
    b = w.brief("400b-second", "400a-first")
    assert a11(prefire.check(b, enqueue=True)) == []
    assert len(a11(prefire.check(b))) == 1, "the fire's A11 is unchanged"
    assert prefire.report(b, enqueue=True) is True
    out = capsys.readouterr().out
    assert "A11 ⏳ enqueued to wait: 400a-first (not merged on testrepo/main; queue/)" in out, out
    assert "BUNDLE ⚠ an A11 chain of 1-brief routes on repo testrepo is not a bundle" in out


def test_aq1_another_repo_gets_no_bundle_note(w, capsys):
    w.brief("400a-first", repo="otherrepo")
    b = w.brief("400b-second", "400a-first@otherrepo")
    assert prefire.report(b, enqueue=True) is True
    out = capsys.readouterr().out
    assert "A11 ⏳" in out and "BUNDLE" not in out


@pytest.mark.parametrize("tray", ["failed", "held/s7x", "done", None])
def test_aq2_a_dependency_the_queue_cannot_merge_is_refused_at_enqueue_too(w, tray):
    if tray is not None:
        w.brief("400a-first", tray=tray)
    b = w.brief("400b-second", "400a-first")
    (fail,) = a11(prefire.check(b, enqueue=True))
    assert "400a-first" in fail and "not merged" in fail


def test_aq3_a_merged_dependency_passes_with_no_wait_line(w, capsys):
    _route(w.repo, "orch-t-400a-first")
    b = w.brief("400b-second", "400a-first")
    assert a11(prefire.check(b, enqueue=True)) == [] and a11(prefire.check(b)) == []
    assert prefire.report(b, enqueue=True) is True and "A11 ⏳" not in capsys.readouterr().out
    assert prefire.a11_queued_waits(b) == []


def test_aq4_the_daemon_fires_the_dependency_first(w):
    b = w.brief("400b-second", "400a-first")
    w.brief("400a-first")
    assert a11(prefire.check(b, enqueue=True)) == []
    w.merges["400a-first"] = w.repo
    w.run_until_idle()
    w.d.status = "running"
    w.run_until_idle()
    assert w.fired[:2] == ["400a-first.md", "400b-second.md"], w.fired


def test_aq5_the_cli_reads_the_enqueue_flag():
    src = (ROOT / "prefire.py").read_text(encoding="utf-8")
    assert 'enqueue = "--enqueue" in sys.argv[1:]' in src
    assert 'for arg in [a for a in sys.argv[1:] if a != "--enqueue"]:' in src
