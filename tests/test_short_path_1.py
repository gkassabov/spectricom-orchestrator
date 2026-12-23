# filename: tests/test_short_path_1.py
"""[FINISH-SHORT-PATH-1] S7-CORE-94 Lane ORC (George 2026-12-22 18:09 ET "all recs", D-S7CORE93-02): a normal route runs the
type check and the source check before the queue and names its other tests for the gate; a safety or privacy route cannot.
The fake world of test_finish_route_early_checks_1; no real leg, prefire or mint.
  PQ-1  the judge: ordinary files short; every safety, privacy, access or gate file, word, header or row full
  PQ-2  the judge: an unreadable or empty patch, an unknown repo, a forced full set, the switch, an error: full
  SP-1  short: only the compile leg and the source guards run; the rest is named in three places, and none is said to have run
  SP-2  a safety or privacy patch whose spec asks for short runs every leg, with no word of the short path in the brief
  SP-3  a spec without the key, or with another value, runs every leg
  SP-4  no list of guards, or a red guard: red, nothing else ran; a named test absent from the tree: red
  SP-5  --no-legs after a short dry: short again goes on to the enqueue; full now is a red, nothing minted
  SP-6  a hit first seen at step 3 is named for the gate; pin_leg is never called
  SP-7  the spec lane_bootstrap.py writes asks for the short path
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_finish_route_early_checks_1 import DRAFT, fr, go, w  # noqa: E402,F401
import lane_bootstrap  # noqa: E402
import pre_queue  # noqa: E402

PIN_LEG = {"cmd": "legs pins {FILES}", "cwd": "/tree"}
LEGS = [{"name": "compile", "cmd": "true"}, {"name": "red", "cmd": "false", "expect": "fail"}, {"name": "green", "cmd": "true"}]
TEXT = DRAFT.replace("~/_eos/sx/patches/own.patch", "own").replace("- GREEN:", "- RED: {LEG:red}\n- compile: {LEG:compile}\n- GREEN:") + "## RULE #8\nnone\n## END\nx\n"
PINS = """=== b: 1 PIN problem(s), 4 floor problem(s)
  • PIN ❌ PREFIRE-PIN-GREP — src/a/__tests__/pin.test.ts holds what this route's patch changes (x)
  • GUARD ❌ PREFIRE-PIN-GREP-SCAN-CALLS — src/a/__tests__/walk.test.ts reads source text and walks src
  • CALLS ❌ PREFIRE-PIN-GREP-SCAN-CALLS — src/a/__tests__/calls.test.ts counts calls, names foo
  • MOUNT ❌ PREFIRE-MOUNT-READ-PIN — src/a/__tests__/mount.test.tsx names X, counts calls
"""


def patch(tmp, *files, line="const width = 12;"):
    p = tmp / "own.patch"
    p.write_text("".join("diff --git a/%s b/%s\n--- a/%s\n+++ b/%s\n@@ -1 +1 @@\n-old\n+%s\n" % (f, f, f, f, line) for f in files))
    return str(p)


@pytest.fixture(autouse=True)
def _on(monkeypatch):
    for v in ("FINISH_GUARDS_FIRST", "FINISH_PREVIEW_AUTHOR_LINES", "FINISH_SHORT_PATH", "FINISH_REUSE_LINES"):
        monkeypatch.delenv(v, raising=False)


@pytest.fixture
def s(w):  # noqa: F811
    tmp, env = w
    (tmp / "draft.md").write_text(TEXT.replace("repo=orchestrator", "repo=clinical-mp"))
    env.h.update(pins=(1, PINS), guards=(0, "1 passed in 0.1s"), autofill=(0, "ok"))
    env.h["pin-leg"] = (0, "9 passed")
    over = {"pin_leg": PIN_LEG, "legs": LEGS, "pre_queue": "short", "patch": patch(tmp, "src/components/layout/Box.tsx")}
    return tmp, env, over


def legs_run(env):
    return [a[2] for k, a, _ in env.calls if k == "leg"]


def test_pq1_what_is_short(tmp_path):
    for f in ("src/components/layout/Box.tsx", "src/pages/simulation/Compare.tsx", "src/lib/simulation/threshold.ts",
              "server/simulation/run-pipeline.ts", "src/lib/visits/__tests__/note-current-guard-1.test.ts"):
        assert pre_queue.verdict("clinical-mp", [patch(tmp_path, f)], [TEXT])[0], f
    assert pre_queue.verdict("orchestrator", [patch(tmp_path, "scripts/t2_walk.py")], [TEXT])[0]


@pytest.mark.parametrize("f", [
    "src/lib/cds/rules.ts", "src/lib/clinical/refill.ts", "src/lib/pros/phq.ts", "src/lib/llm/draft-grounding.ts",
    "src/daemon/run.ts", "src/lib/auth/permissions.ts", "server/fhir-proxy.ts", "server/allowlist.writes.ts",
    "server/member-patient-guard.ts", "src/lib/release/release-to-patient.ts", "src/lib/tenancy/patient-scope.ts",
    "src/components/med-reconciliation/MedRecActionPicker.tsx",
    "src/pages/patient/AllergiesPage.tsx", "src/pages/patient/tabs/ConsentTab.tsx", "src/components/chart/HardStopBanner.tsx",
    "src/components/x/crisis-lines.ts", "src/components/labs/lab-hold-1.tsx", "docs/portal-read-map.md", ".env.local",
    "sit/integration/member-read-map.integration.test.ts", "src/x/__tests__/critical-result-1.test.ts"])
def test_pq1_a_safety_or_privacy_file_is_full(tmp_path, f):
    short, why = pre_queue.verdict("clinical-mp", [patch(tmp_path, "src/components/Box.tsx", f)], [TEXT])
    assert not short and f in why, why


@pytest.mark.parametrize("f", ["orchestrator.py", "prefire.py", "queue_daemon.py", "executor/hooks/a.py", "config/repos.yaml",
                               "scripts/finish_route.py", "scripts/pre_queue.py", "scripts/leg_env.py"])
def test_pq1_the_gate_and_the_guards_are_full(tmp_path, f):
    assert not pre_queue.verdict("orchestrator", [patch(tmp_path, f)], [TEXT])[0]


@pytest.mark.parametrize("line", ["if (crisis) show();", "// allergies were not read", "releaseToPatient(x)", "AccessPolicy",
                                  "call 988 now", "redact(name)"])
def test_pq1_a_changed_line_is_full(tmp_path, line):
    short, why = pre_queue.verdict("clinical-mp", [patch(tmp_path, "src/components/Box.tsx", line=line)], [TEXT])
    assert not short and "Box.tsx changes a line with" in why


@pytest.mark.parametrize("text", ["# T (SAFETY tier)\n", "<!-- a privacy fix -->\n# T\n", "# T\n## Bug rows: SCA-1 P1\n",
                                  "| NEW | `X-1` (safety; test) | what |"])
def test_pq1_the_words_of_the_brief_or_a_row_are_full(tmp_path, text):
    assert not pre_queue.verdict("clinical-mp", [patch(tmp_path, "src/a.ts")], [text])[0]
    assert pre_queue.verdict("clinical-mp", [patch(tmp_path, "src/a.ts")], ["# T\n## Operability & safety\n"])[0]


def test_pq2_every_doubt_is_full(tmp_path, monkeypatch):
    ok = patch(tmp_path, "src/a.ts")
    empty = tmp_path / "e.patch"
    empty.write_text("nothing\n")
    v = pre_queue.verdict
    assert v("clinical-mp", [ok], [])[0]
    for repo, patches, forced in (("yorsie", [ok], None), (None, [ok], None), ("clinical-mp", [], None),
                                  ("clinical-mp", [str(tmp_path / "no.patch")], None), ("clinical-mp", [ok, str(empty)], None),
                                  ("clinical-mp", [ok], "the author wants it")):
        assert v(repo, patches, [], forced)[0] is False, (repo, patches, forced)
    monkeypatch.setattr(pre_queue, "path_reason", lambda *a: 1 / 0)
    assert v("clinical-mp", [ok], []) == (False, "not judged (ZeroDivisionError: division by zero)")
    monkeypatch.undo()
    monkeypatch.setenv("FINISH_SHORT_PATH", "off")
    assert v("clinical-mp", [ok], [])[0] is False


def test_sp1_short_runs_two_checks_and_names_the_rest(s):
    tmp, env, over = s
    (tmp / "pinset.txt").write_text("src/a/__tests__/own.test.ts\n")
    rc, out = go(tmp, env, "--dry", ran=str(tmp / "pinset.txt"), **over)
    assert rc == 0, out
    assert "· pre-queue path: SHORT" in out and "left to the route gate: red, green" in out
    assert legs_run(env) == ["true"] and "pin-leg" not in env.kinds()
    assert next(a for k, a, _ in env.calls if k == "guards")[-1] == "legs pins src/a/__tests__/walk.test.ts"
    text = (tmp / "work" / "pf" / "00000t3-x.md").read_text()
    later = ["src/a/__tests__/%s" % f for f in ("pin.test.ts", "calls.test.ts", "mount.test.tsx", "own.test.ts")]
    assert text.split(fr.GATE_TESTS_HEAD + "\n")[1] == "".join("- `%s`\n" % f for f in later)
    rule8 = text.split("## RULE #8\n")[1].split("\n## ")[0]
    dry = text.split("## DRY RUN (pasted)\n")[1].split("\n## ")[0]
    for f in later:
        assert "- `%s` — for the route gate: it runs there" % f in rule8 and "`%s`" % f in dry
    assert "- RED: not run before the queue (short path, D-S7CORE93-02)" in dry and "- compile: 5 passed" in dry
    assert (tmp / "work" / "ran.txt").read_text().split() == ["src/a/__tests__/walk.test.ts"], "only what ran is said to have run"
    argv = next(a for k, a, _ in env.calls if k == "autofill")
    assert argv[argv.index("--leg") + 1] == "source-guard"


@pytest.mark.parametrize("f", ["src/lib/cds/rules.ts", "server/fhir-proxy.ts", "src/lib/release/release-to-patient.ts",
                               "src/components/x/crisis-lines.ts"])
def test_sp2_a_safety_or_privacy_route_cannot_take_it(s, f):
    tmp, env, over = s
    over["patch"] = patch(tmp, "src/components/layout/Box.tsx", f)
    env.h["preview"] = (0, "=== b: DRAFT ✅")
    rc, out = go(tmp, env, "--dry", **over)
    assert rc == 0, out
    assert "· pre-queue path: FULL — " + f in out
    assert legs_run(env) == ["true", "false", "true"]
    assert "short" not in (tmp / "work" / "pf" / "00000t3-x.md").read_text()


@pytest.mark.parametrize("asked", [None, "SHORT", True, "none"])
def test_sp3_not_asked_is_the_full_set(s, asked):
    tmp, env, over = s
    rc, out = go(tmp, env, "--dry", **dict(over, pre_queue=asked))
    assert rc == 0 and legs_run(env) == ["true", "false", "true"], out
    assert ("pre-queue path" in out) == (asked is not None)


def test_sp4_the_source_check_is_not_optional(s, monkeypatch):
    tmp, env, over = s
    env.h["guards"] = (1, "FAILED walk")
    rc, out = go(tmp, env, "--dry", **over)
    assert rc == 1 and "✗ step 1 legs: source guards first" in out and not legs_run(env)
    env.h["pins"] = (2, "boom")
    rc, out = go(tmp, env, "--dry", **over)
    assert rc == 1 and "✗ step 0 preview: the short path names its other tests" in out and not legs_run(env)
    env.h.update(pins=(1, PINS), guards=(0, "1 passed"))
    env.is_file = lambda p: not p.endswith("calls.test.ts")
    rc, out = go(tmp, env, "--dry", **over)
    assert rc == 1 and "1 test file(s) named for the gate are not in /tree: src/a/__tests__/calls.test.ts" in out
    monkeypatch.setenv("FINISH_GUARDS_FIRST", "off")
    env.is_file = lambda p: True
    rc, out = go(tmp, env, "--dry", **over)
    assert rc == 0 and "pre-queue path: FULL" in out and len(legs_run(env)) == 3


def test_sp5_no_legs_after_a_short_dry(s, monkeypatch):
    tmp, env, over = s
    assert go(tmp, env, "--dry", **over)[0] == 0
    rc, out = go(tmp, env, "--no-legs", **over)
    assert rc == 0 and "FINISHED" in out, out
    assert fr.GATE_TESTS_HEAD in (tmp / "briefs" / "00000t3-x.md").read_text()
    env.calls.clear()
    monkeypatch.setenv("FINISH_SHORT_PATH", "off")
    rc, out = go(tmp, env, "--no-legs", **over)
    assert rc == 1 and "the dry run took the short path and this route needs the full set (FINISH_SHORT_PATH=off)" in out
    assert "mint" not in env.kinds()


def test_sp6_a_late_hit_goes_to_the_gate(s):
    tmp, env, over = s
    seen = []

    def autofill(argv):
        seen.append(1)
        return (1, "TO REVIEW: src/a/__tests__/late.test.ts — x\n") if len(seen) == 2 else (0, "ok")
    env.h["autofill"] = autofill
    rc, out = go(tmp, env, "--dry", **over)
    assert rc == 0, out
    assert "pin-leg" not in env.kinds()
    text = (tmp / "work" / "pf" / "00000t3-x.md").read_text()
    assert text.count("- `src/a/__tests__/late.test.ts`\n") == 1 and text.count(fr.GATE_TESTS_HEAD) == 1
    assert text.count("— for the route gate: it runs there") == 4 and text.count("- Pre-queue path: short") == 2


def test_sp7_the_bootstrap_asks_for_it():
    v = {k: "x" for k in ("LANE_DIR", "DRY", "STEM", "PATCH", "SESSION_DIR", "SESSION", "LANE_NAME", "LANE_ID", "ORCH_DIR")}
    assert lane_bootstrap.route_spec(dict(v, KIND="node"), 1, "b")["pre_queue"] == "short"
