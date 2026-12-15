"""[FINISH-STOP-MARKER-1] + [FINISH-NO-LEGS-SAME-PATCH-1] S7-CORE-85 Lane ORCH (rule #32: a STOP marker is read before every
enqueue; L-713 — lanes read it only before starting; a --no-legs real run read the --dry run's leg logs whatever patch
they ran on). RA-3: the finisher only adds refusals. The fake world of tests/test_finish_route_1.py; nothing real runs.
  SM-1  a STOP marker present at the start: red at step 0, no leg runs
  SM-2  a marker that appears before the mint: red at step 5, nothing minted
  SM-3  a marker that appears after the mint: red at step 7, nothing enqueued (the rows stay READY)
  SM-4  the default marker is <briefs_dir>/../STOP; the spec's stop_markers replace it
  NL-1  the legs record the patch's sha256; a --no-legs run on the same patch goes on
  NL-2  --no-legs with no recorded leg run is red at step 1; nothing minted
  NL-3  --no-legs after the patch changed is red at step 1, naming both shas
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
import finish_route as fr  # noqa: E402
from tests.test_finish_route_1 import SHA, go, w  # noqa: E402,F401  (w: the shared fixture)


def test_sm1_stop_at_start(w):
    tmp, env = w
    (tmp / "STOP").write_text("stand down\n")
    rc, out = go(tmp, env)
    assert rc == 1 and "✗ step 0 stop: STOP marker %s is present" % (tmp / "STOP") in out
    assert env.kinds() == []


def test_sm2_stop_before_the_mint(w):
    tmp, env = w
    ok = env.h["draft"]

    def draft(argv):
        (tmp / "STOP").write_text("x\n")
        return ok
    env.h["draft"] = draft
    rc, out = go(tmp, env)
    assert rc == 1 and "✗ step 5 mint: STOP marker" in out
    assert "mint" not in env.kinds() and "enqueue" not in env.kinds()


def test_sm3_stop_after_the_mint(w):
    tmp, env = w
    mint = env.h["mint"]

    def minting(argv):
        (tmp / "STOP").write_text("x\n")
        return mint(argv)
    env.h["mint"] = minting
    rc, out = go(tmp, env)
    assert rc == 1 and "✗ step 7 enqueue: STOP marker" in out and env.minted == 1
    assert not {"prefire-enqueue", "enqueue"} & set(env.kinds())
    assert not (tmp / "briefs" / "00000t1-x.md").exists()


def test_sm4_default_and_spec_markers(w):
    tmp, env = w
    spec = fr.load_spec(tmp / "spec.json")
    assert spec["stop_markers"] == [str(tmp / "STOP")]
    (tmp / "STOP").write_text("x\n")
    rc, out = go(tmp, env, stop_markers=[str(tmp / "other-STOP")])
    assert rc == 0, out
    (tmp / "other-STOP").write_text("x\n")
    rc, out = go(tmp, env, "--dry", stop_markers=[str(tmp / "other-STOP")])
    assert rc == 1 and "other-STOP is present" in out


def test_nl1_same_patch_goes_on(w):
    tmp, env = w
    rc, out = go(tmp, env, "--dry")
    assert rc == 0, out
    assert (tmp / "work" / "legs" / "patch.sha256").read_text().strip() == SHA
    legs = env.kinds().count("leg")
    rc, out = go(tmp, env, "--dry", "--no-legs")
    assert rc == 0, out
    assert env.kinds().count("leg") == legs and "GREEN: 5 passed in 0.1s" in (tmp / "work" / "pf" / "00000t1-x.md").read_text()


def test_nl2_no_recorded_leg_run(w):
    tmp, env = w
    rc, out = go(tmp, env, "--no-legs")
    assert rc == 1 and "✗ step 1 legs: --no-legs, but" in out and "records no leg run" in out
    assert not {"autofill", "mint"} & set(env.kinds())


def test_nl3_patch_changed_after_the_legs(w):
    tmp, env = w
    assert go(tmp, env, "--dry")[0] == 0
    env.h["sha"] = (0, "cd" * 32 + "  own.patch")
    rc, out = go(tmp, env, "--no-legs")
    assert rc == 1 and "the legs ran on patch abababab and the patch is now cdcdcdcd" in out
    assert "mint" not in env.kinds()
