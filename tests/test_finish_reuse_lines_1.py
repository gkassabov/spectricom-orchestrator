# filename: tests/test_finish_reuse_lines_1.py
"""[FINISH-REUSE-LINES-1] S7-CORE-92 Lane OE7: a leg result that scripts/leg_reuse.py reused is said in the brief's DRY RUN
block with the run it came from. The fake world of test_finish_route_early_checks_1; no real leg.
  RL-1  a leg that reused: its line is in the DRY RUN block of the enqueued brief, once, and printed
  RL-2  --no-legs after a dry run: the lines come from the dry run's leg logs
  RL-3  a leg that ran in full, or LEG_REUSE=off: the brief gets nothing new
  RL-4  FINISH_REUSE_LINES=off: said, nothing written
  RL-5  the finisher and leg_reuse.py agree on the line's first words
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_finish_route_early_checks_1 import fr, go, w  # noqa: E402,F401 — the fixture and its runner
import leg_reuse as lr  # noqa: E402

BODY = "`pinset` 25 of 25 file(s) passed before on this tree and not run again — from pinapp3 22:20:41 (25), main " \
       "cccccccc, patch efefefef, same command"
LINE = lr.SAID + BODY


@pytest.fixture(autouse=True)
def _on(monkeypatch):
    monkeypatch.delenv(fr.REUSE_VAR, raising=False)


def legs(env, green):
    """The RED leg fails as it must; the green one prints `green`."""
    red = env.h["leg"]

    def play(argv):
        rc, out = red(argv) if callable(red) else red
        return (1, "3 failed in 0.1s") if argv[-1] == "false" else (0, green)
    env.h["leg"] = play


def copy(tmp):
    return next(p for p in tmp.rglob("pf/*.md")).read_text()


def test_rl1_and_rl2_written_once_from_the_logs(w):  # noqa: F811
    tmp, env = w
    legs(env, "%s\n%s\n Test Files  25 passed (25) reused" % (LINE, LINE))
    rc, out = go(tmp, env, "--dry")
    assert rc == 0, out
    assert "1 reused leg result(s) written into the DRY RUN block" in out
    text = copy(tmp)
    assert text.count("- Reused, not run again (leg green): " + BODY) == 1
    assert text.index("## DRY RUN (pasted)") < text.index(BODY)
    n = env.kinds().count("leg")
    rc, out = go(tmp, env, "--no-legs")
    assert rc == 0, out
    assert env.kinds().count("leg") == n and copy(tmp).count(BODY) == 1


@pytest.mark.parametrize("said", ["5 passed in 0.1s", lr.SAID + "LEG_REUSE=off — `green` runs in full, said\n5 passed"])
def test_rl3_a_full_run_adds_nothing(w, said):  # noqa: F811
    tmp, env = w
    legs(env, said)
    rc, out = go(tmp, env, "--dry")
    assert rc == 0, out
    assert "Reused, not run again" not in copy(tmp) and "reused leg result" not in out


def test_rl4_off(w, monkeypatch):  # noqa: F811
    tmp, env = w
    monkeypatch.setenv(fr.REUSE_VAR, "off")
    legs(env, LINE + "\n5 passed")
    rc, out = go(tmp, env, "--dry")
    assert rc == 0 and "FINISH_REUSE_LINES=off — 1 reused leg result(s) not written" in out, out
    assert BODY not in copy(tmp)


def test_rl5_one_prefix():
    assert fr.REUSE_SAID == lr.SAID
