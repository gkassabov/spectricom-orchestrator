# filename: tests/test_finish_preview_author_lines_1.py
"""[FINISH-PREVIEW-AUTHOR-LINES-1] S7-CORE-92 Lane OE5 (dream DR-2026-12-21-1; D-S7CORE91-07 E-3): finish_route step 0
stops on the lines only the author can write, before any leg. A fake world (test_finish_route_early_checks_1's): no leg,
prefire, kanban_write or queue_daemon runs.
  AL-1  SITSTR and MOUNT lines are a step-0 red naming each test; no leg, autofill or mint ran
  AL-2  CALLS stays a leg line: printed under "name these now", the route goes on
  AL-3  a text red and an author line together: one red counting both, each printed
  AL-4  FINISH_PREVIEW_AUTHOR_LINES=off: said, the lines are leg lines and the legs run, as before
  AL-5  no such line: nothing new is printed
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_finish_route_early_checks_1 import go, w  # noqa: E402,F401 — the fixture and its runner

SIT = "SITSTR ❌ PREFIRE-SIT-STRING-GREP — tests/sit/a.spec.ts holds rendered words this patch changes (x)"
MOUNT = "MOUNT ❌ PREFIRE-MOUNT-READ-PIN — src/b.test.tsx names searchResources, counts calls"
CALLS = "CALLS ❌ PREFIRE-CALLS — tests/c.test.ts calls foo"
PIN = "PIN ❌ x — tests/d.test.ts"
TEXT = "ASK ❌ no recommendation"


@pytest.fixture(autouse=True)
def _on(monkeypatch):
    monkeypatch.delenv("FINISH_PREVIEW_AUTHOR_LINES", raising=False)


def report(*lines):
    return 1, "=== b: DRAFT ⛔ %d problem(s)\n" % len(lines) + "".join("  • %s\n" % l for l in lines)


def test_al1_author_lines_stop_step_0(w):  # noqa: F811
    tmp, env = w
    env.h["preview"] = report(SIT, MOUNT, PIN)
    rc, out = go(tmp, env)
    assert rc == 1, out
    assert "2 line(s) only the author can write — SITSTR 1, MOUNT 1" in out
    assert "tests/sit/a.spec.ts" in out and "src/b.test.tsx" in out
    assert "✗ step 0 preview: 2 author-only line(s)" in out and "FINISH-PREVIEW-AUTHOR-LINES-1" in out
    assert "the legs and autofill must cover 1 line(s) — PIN 1" in out
    assert not {"leg", "autofill", "mint", "prefire-enqueue"} & set(env.kinds())


def test_al2_calls_is_named_now_and_goes_on(w):  # noqa: F811
    tmp, env = w
    env.h["preview"] = report(CALLS)
    rc, out = go(tmp, env, "--dry")
    assert rc == 0, out
    assert "name these now — CALLS 1" in out and "tests/c.test.ts" in out
    assert "leg" in env.kinds()


def test_al3_text_and_author_together(w):  # noqa: F811
    tmp, env = w
    env.h["preview"] = report(TEXT, SIT)
    rc, out = go(tmp, env)
    assert rc == 1 and "2 problem(s) in the brief's own words no leg can fix — ASK 1, SITSTR 1" in out, out
    assert "tests/sit/a.spec.ts" in out and "leg" not in env.kinds()


def test_al4_off(w, monkeypatch):  # noqa: F811
    monkeypatch.setenv("FINISH_PREVIEW_AUTHOR_LINES", "off")
    tmp, env = w
    env.h["preview"] = report(SIT, MOUNT)
    rc, out = go(tmp, env, "--dry")
    assert rc == 0 and "FINISH_PREVIEW_AUTHOR_LINES=off" in out and "leg" in env.kinds(), out
    assert "must cover 2 line(s) — SITSTR 1, MOUNT 1" in out


def test_al5_quiet_when_there_is_none(w):  # noqa: F811
    tmp, env = w
    env.h["preview"] = report(PIN)
    rc, out = go(tmp, env, "--dry")
    assert rc == 0 and "only the author" not in out and "name these now" not in out, out
