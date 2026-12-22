# filename: tests/test_finish_guards_calls_sit_1.py
"""[FINISH-GUARDS-FIRST-1] [FINISH-PREVIEW-CALLS-SIT-1] S7-CORE-93 Lane OE8 (dream DR-2026-12-22-1 and -4; Kanban 2246, 2249):
the cheap reds come first. The fake world of test_finish_route_early_checks_1; no real leg, prefire or mint.
  GF-1  the GUARD and SCANLIT files of the patch run before every other leg, SIT and absent files left out; the list is
        asked for a copy of the brief whose DRY RUN and RULE #8 say nothing
  GF-2  a red names the failing files; no other leg, autofill or mint ran
  GF-3  FINISH_GUARDS_FIRST=off, no pin_leg, no list, --no-legs: said or silent, the legs run as before
  GF-4  a FLAKY line of any leg is in the DRY RUN block; a brief with no such block is red
  CS-1  CALLS files the callset lacks are written there, once, and step 0 is red before any leg
  CS-2  in the callset, run by a leg and named by a hit line: no red; not named: red with the line to write
  CS-3  a SIT file pin_leg would be handed is red at step 0 only when the lane's leg.sh refuses SIT
  CS-4  FINISH_PREVIEW_AUTHOR_LINES=off: said, as before
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_finish_route_early_checks_1 import DRAFT, fr, go, w  # noqa: E402,F401
import leg_env  # noqa: E402

PINS = """=== b: 1 PIN problem(s), 4 floor problem(s)
  • PIN ❌ PREFIRE-PIN-GREP — tests/test_pin.py holds what this route's patch changes (x)
  • SCANLIT ❌ PREFIRE-SCAN-LITERAL-GREP — tests/test_lit.py reads source text and holds a name
  • GUARD ❌ PREFIRE-PIN-GREP-SCAN-CALLS — tests/test_walk.py reads source text and walks scripts
  • GUARD ❌ PREFIRE-PIN-GREP-SCAN-CALLS — sit/a.integration.test.ts reads source text and walks src
  • CALLS ❌ PREFIRE-PIN-GREP-SCAN-CALLS — tests/test_n.py counts calls, names foo
"""
PIN_LEG = {"cmd": "legs pins {FILES}", "cwd": "/tree"}


def report(*lines):
    return 1, "=== b: DRAFT ⛔ %d problem(s)\n" % len(lines) + "".join("  • %s\n" % l for l in lines)


@pytest.fixture(autouse=True)
def _on(monkeypatch):
    for v in ("FINISH_GUARDS_FIRST", "FINISH_PREVIEW_AUTHOR_LINES"):
        monkeypatch.delenv(v, raising=False)


@pytest.fixture
def g(w):  # noqa: F811
    tmp, env = w
    env.h.update(pins=(1, PINS), guards=(0, "2 passed in 0.1s"))
    env.h["pin-leg"] = (0, "1 passed")
    return tmp, env


def test_gf1_first_and_on_the_right_files(g):
    tmp, env = g
    env.is_file = lambda p: not p.endswith("test_lit.py")
    (tmp / "draft.md").write_text(DRAFT + "- names tests/test_walk.py\n## RULE #8\n`tests/test_walk.py` — not affected\n## END\nx\n")
    rc, out = go(tmp, env, "--dry", pin_leg=PIN_LEG)
    assert rc == 0, out
    assert env.kinds().index("guards") < env.kinds().index("leg")
    argv = next(a for k, a, _ in env.calls if k == "guards")
    assert argv[-1] == "legs pins tests/test_walk.py", "SIT, an absent file, PIN-only and CALLS-only files are not run"
    assert "· step 1 guards: 1 source-guard file(s) pass on the patched tree — 2 passed" in out
    asked = Path(next(a for k, a, _ in env.calls if k == "pins")[-1]).read_text()
    assert "test_walk" not in asked and "## RULE #8" in asked and "## END\nx" in asked


@pytest.mark.parametrize("log", ["FAILED tests/test_walk.py::t - assert 0\n1 failed, 1 passed in 0.1s",
                                 "· leg red: `pins` — failing file(s): tests/test_walk.py; not run again: a scan test"])
def test_gf2_a_red_stops_everything_else(g, log):
    tmp, env = g
    env.h["guards"] = (1, log)
    rc, out = go(tmp, env, pin_leg=PIN_LEG)
    assert rc == 1 and "✗ step 1 legs: source guards first: exit 1 on 2 file(s) — red: tests/test_walk.py; no other leg " \
        "ran" in out, out
    assert not {"leg", "autofill", "mint"} & set(env.kinds())


def test_gf2_the_names_come_from_the_lanes_own_leg_log(g):
    tmp, env = g
    (tmp / "legs").mkdir()

    def guards(argv):
        (tmp / "legs" / "pins.log").write_text("FAILED tests/test_lit.py::t - x\n1 failed in 0.1s\n")
        return 1, "1 failed in 0.1s"
    env.h["guards"] = guards
    rc, out = go(tmp, env, pin_leg=PIN_LEG)
    assert rc == 1 and "red: tests/test_lit.py;" in out, out


def test_gf3_when_it_does_not_run(g, monkeypatch):
    tmp, env = g
    rc, out = go(tmp, env, "--dry")
    assert rc == 0 and "guards" not in env.kinds(), out
    env.h["pins"] = (2, "Traceback")
    rc, out = go(tmp, env, "--dry", pin_leg=PIN_LEG)
    assert rc == 0 and "guards" not in env.kinds() and "not listed, so not run first" in out and "leg" in env.kinds()
    env.h["pins"] = (1, PINS)
    monkeypatch.setenv("FINISH_GUARDS_FIRST", "off")
    rc, out = go(tmp, env, "--dry")
    assert rc == 0 and "guards" not in env.kinds() and "FINISH_GUARDS_FIRST=off" in out
    monkeypatch.delenv("FINISH_GUARDS_FIRST")
    rc, out = go(tmp, env, "--no-legs")
    assert rc == 0 and "guards" not in env.kinds(), out


def test_gf4_flaky_is_always_said(g, monkeypatch):
    tmp, env = g
    line = "`green` tests/a.test.ts failed once and passed when run once more alone — load average 9.1 over the leg"
    red = env.h["leg"]
    env.h["leg"] = lambda argv: red(argv) if argv[2] == "false" else (0, leg_env.FLAKY_SAID + line + "\n5 passed")
    for v in ("LEG_ENV_SIGNAL", "FINISH_REUSE_LINES", "FINISH_PREVIEW_AUTHOR_LINES", "FINISH_GUARDS_FIRST"):
        monkeypatch.setenv(v, "off")
    rc, out = go(tmp, env, "--dry")
    assert rc == 0, out
    text = next(tmp.rglob("pf/*.md")).read_text()
    assert text.count("- FLAKY, run a second time (leg green): " + line) == 1
    (tmp / "draft.md").write_text(DRAFT.replace("## DRY RUN (pasted)", "## DRY"))
    rc, out = go(tmp, env, "--dry")
    assert rc == 1 and "are FLAKY, but the brief has no '## DRY RUN (pasted)' block" in out, out
    assert fr.FLAKY_SAID == leg_env.FLAKY_SAID


CALLS = "CALLS ❌ PREFIRE-PIN-GREP-SCAN-CALLS — tests/test_n.py counts calls, names foo"
PIN = "PIN ❌ PREFIRE-PIN-GREP — %s holds what this route's patch changes (x)"
CALL_LEGS = [{"name": "red", "cmd": "false", "expect": "fail"}, {"name": "green", "cmd": "true"},
             {"name": "calls", "cmd": "leg.sh callset"}]


def test_cs1_written_and_red(g):
    tmp, env = g
    env.h["preview"] = report(CALLS)
    (tmp / "callset.txt").write_text("tests/old.py\n")
    rc, out = go(tmp, env, pin_leg=PIN_LEG)
    assert rc == 1 and "✗ step 0 preview: 1 CALLS / SIT line(s) that would go red after the legs — CALLS 1" in out, out
    assert "tests/test_n.py — the callset lacked it (now written there); no spec leg runs the callset" in out
    assert (tmp / "callset.txt").read_text() == "tests/old.py\ntests/test_n.py\n"
    go(tmp, env, pin_leg=PIN_LEG)
    assert (tmp / "callset.txt").read_text().count("test_n.py") == 1
    assert not {"leg", "guards", "autofill", "mint"} & set(env.kinds())


def test_cs1_the_uncapped_list_is_read(g):
    tmp, env = g
    env.h["preview"] = report(CALLS.replace("test_n", "test_m"), "CALLS ❌ PREFIRE-X — (+1 more test file(s) the same way)")
    rc, out = go(tmp, env, pin_leg=PIN_LEG)
    assert rc == 1 and "tests/test_n.py" in (tmp / "callset.txt").read_text(), out


def test_cs2_covered_or_not_named(g):
    tmp, env = g
    (tmp / "callset.txt").write_text("tests/test_n.py\n")
    env.h["preview"] = report(CALLS)
    rc, out = go(tmp, env, "--dry", pin_leg=PIN_LEG, legs=CALL_LEGS)
    assert rc == 1 and "CALLS ❌ tests/test_n.py — name it in '## DRY RUN (pasted)'" in out, out
    env.h["preview"] = report(CALLS, PIN % "tests/test_n.py")
    rc, out = go(tmp, env, "--dry")
    assert rc == 0, out


@pytest.mark.parametrize("arm,want", [('sit/*) echo "no SIT here"; exit 3;;', 1), ('sit/*) S+=("$f");; *) exit 2;;', 0)])
def test_cs3_sit(g, arm, want):
    tmp, env = g
    (tmp / "leg.sh").write_text("for f in $@; do case $f in %s esac; done\n" % arm)
    env.h["preview"] = report(PIN % "sit/b.integration.test.ts")
    rc, out = go(tmp, env, "--dry", pin_leg={"cmd": "bash -c 'bash %s/leg.sh pins {FILES}'" % tmp, "cwd": "/tree"})
    assert rc == want and "sit/b.integration.test.ts" in out, out
    if want:
        assert "write \"`sit/b.integration.test.ts` — not affected: read, not run: <why>\"" in out
        assert "leg" not in env.kinds()
    else:
        assert "pin_leg will be handed 1 SIT file(s)" in out


def test_cs4_off(g, monkeypatch):
    tmp, env = g
    monkeypatch.setenv("FINISH_PREVIEW_AUTHOR_LINES", "off")
    env.h["preview"] = report(CALLS)
    rc, out = go(tmp, env, "--dry", pin_leg=PIN_LEG)
    assert rc == 0 and "the callset and the SIT files are not checked, said" in out, out
    assert not (tmp / "callset.txt").exists()
