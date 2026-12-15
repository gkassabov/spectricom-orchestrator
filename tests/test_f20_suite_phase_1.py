"""[F20-SUITE-PHASE-1] S7-CORE-85 Lane ORCH (Gemma's order; evidence ~/_eos/s7core85/laneRED/lane-log.md lines 5–10): the
12-15 full gate's SIT red was said "1 file(s) down at setup" — it was the file's afterAll `expect(left).toEqual([])`
(observability-member-none :196). Rule 1 of _classify_gate_failure now names a suite hook's assertion; the verdict
(BLOCKED(environment), signal no-failed-assertions) is unchanged. RA-3; pure function calls, no gate runs.
  FP-1  the 12-15 output (its Failed Suites block, verbatim shape): the detail and the log line name the hook
        assertion and the file, not "down at setup"; outcome and signal unchanged
  FP-2  the RM-I-028 shape (an Error under the suite FAIL) still says "down at setup", word for word
  FP-3  a test-level FAIL line (`FAIL file > suite > test`) is not a suite block; an `expected … to` line counts
  FP-4  _suite_hook_assertions: two blocks, one hook assertion and one setup error → only the first, normalised
"""
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
import orchestrator  # noqa: E402

REPO = Path("/tmp/repo")
ENV = orchestrator.GateOutcome.BLOCKED_ENV
F = "sit/integration/observability-member-none.integration.test.ts"

TODAY = ("\n\n⎯⎯⎯⎯⎯⎯ Failed Suites 1 ⎯⎯⎯⎯⎯⎯⎯\n\n"
         " FAIL  %s [ %s ]\n"
         "AssertionError: expected [ …(2) ] to deeply equal []\n\n- Expected\n+ Received\n\n- []\n+ [\n"
         '+   "ProjectMembership/8dba7cd6-da72-43ff-aa98-cccec23c85dc",\n+   "User/d4a4bfa5-a178-47a3-a39e-5eeda6f28457",\n'
         "+ ]\n\n ❯ %s:196:16\n\n⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯[1/1]⎯\n" % (F, F, F))

SETUP = (" FAIL  sit/integration/a.integration.test.ts [ sit/integration/a.integration.test.ts ]\n"
         "Error: Encounter PUT failed: unknown\n"
         " Test Files  1 failed | 14 passed (15)\n      Tests  45 passed | 1 skipped (46)\n")


def _classify(text, **kw):
    return orchestrator._classify_gate_failure("sit", text, REPO, 1, **kw)


def test_fp1_todays_afterall_assertion_is_named(caplog):
    with caplog.at_level(logging.INFO, logger="orch"):
        v = _classify(TODAY, tests_failed=0, files_failed=1)
    assert (v.outcome, v.signal) == (ENV, "no-failed-assertions")
    assert ("0 failed assertions and 1 file(s) red outside a test: %s — a suite hook's assertion "
            "(beforeAll/afterAll), not setup: %s" % (F, F)) in v.detail
    assert "down at setup" not in v.detail and "down at setup" not in caplog.text
    assert "a suite hook's assertion (beforeAll/afterAll)" in caplog.text


def test_fp2_a_setup_error_still_says_down_at_setup():
    v = _classify(SETUP, tests_failed=0, files_failed=1)
    assert "0 failed assertions and 1 file(s) down at setup: sit/integration/a.integration.test.ts" in v.detail
    assert "suite hook" not in v.detail


def test_fp3_only_suite_blocks_and_expected_lines():
    test_level = " FAIL  sit/integration/b.integration.test.ts > member > sees nothing\nAssertionError: expected 1 to be 2\n"
    assert orchestrator._suite_hook_assertions(test_level) == []
    plain = " FAIL  sit/b.test.ts [ sit/b.test.ts ]\n\nexpected 'x' to be 'y' // Object.is equality\n"
    assert orchestrator._suite_hook_assertions(plain) == ["sit/b.test.ts"]


def test_fp4_mixed_blocks():
    text = TODAY + "\n" + SETUP
    assert orchestrator._suite_hook_assertions(text) == [F]
    v = _classify(text, tests_failed=0, files_failed=2)
    assert "2 file(s) red outside a test" in v.detail and v.detail.endswith(
        "not setup: %s — environment by construction [ORCH-11]" % F)
