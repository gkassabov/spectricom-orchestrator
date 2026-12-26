# filename: tests/test_short_path_1.py
"""[FINISH-SHORT-PATH-1] S7-CORE-94 Lane ORC (George 2026-12-22 18:09 ET "all recs", D-S7CORE93-02): a route runs the type
check and its own new tests before the queue and names its older tests for the gate. Since George 2026-12-25 09:57 ET "q98-15
yes" (D-S7CORE98-09) that holds for a safety or privacy route too, and no source guard runs before the queue.
The fake world of test_finish_route_early_checks_1; no real leg, prefire or mint.
  PQ-1  the judge: ordinary files short; a safety, privacy, access or gate file, word, header or row short too, said, and first
  PQ-2  the judge: an unreadable or empty patch, an unknown repo, a forced full set, the switch, an error: full
  SP-1  short: only the compile leg and the route's own tests run; the rest is named in three places, and none is said to have run
  SP-2  a safety or privacy patch takes the same path, and the brief says what it is
  SP-3  a spec without the key, or with another value, runs every leg
  SP-4  no list of older tests: red, nothing else ran; a named test absent from the tree: red; a red new test: red
  SP-5  --no-legs after a short dry: short again goes on to the enqueue; full now is a red, nothing minted
  SP-6  a hit first seen at step 3 is named for the gate; pin_leg is never called
  SP-7  the spec lane_bootstrap.py writes asks for the short path
  SP-8  a spec without a pin_leg takes it too: nothing older runs
  SP-10 a route with the type check alone still has a result that prefire reads in its DRY RUN block
  SP-9  a safety route still never waits for another lane's normal one (patch_overlap.py)
  SP-11 --no-legs after a later dry run that was red, killed or out of time: red, nothing minted, on the short and on the full path
  SP-12 --no-legs with other legs, another command, expectation, patch, base patch or path, or a record that is cut off or does not hold: red
  SP-13 the brief's words come from the record of the legs that ran, not from their logs or the spec
  SP-14 the agentgate leg is left to the gate; the run prefire demands (DRYWHEN) runs as before, and the line says so
  SP-15 lists and logs an earlier run left behind: no older test counts as run, and no old line is quoted
  SP-16 a dry run made before there was a record (the mark alone): BLOCKED, exit 3, nothing minted, and finish.sh counts no try
"""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_finish_route_early_checks_1 import DRAFT, fr, go, w  # noqa: E402,F401
from test_slot_and_tries_1 import full, world  # noqa: E402,F401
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
def test_pq1_a_safety_or_privacy_file_is_short_and_said(tmp_path, f):
    p = [patch(tmp_path, "src/components/Box.tsx", f)]
    short, why = pre_queue.verdict("clinical-mp", p, [TEXT])
    assert short and "a safety, privacy, access or agent route: " in why and f in why, why
    assert pre_queue.goes_first("clinical-mp", p, [TEXT])


@pytest.mark.parametrize("f", ["orchestrator.py", "prefire.py", "queue_daemon.py", "executor/hooks/a.py", "config/repos.yaml",
                               "scripts/finish_route.py", "scripts/pre_queue.py", "scripts/leg_env.py"])
def test_pq1_the_gate_and_the_guards_are_short_and_first(tmp_path, f):
    assert pre_queue.verdict("orchestrator", [patch(tmp_path, f)], [TEXT])[0]
    assert pre_queue.goes_first("orchestrator", [patch(tmp_path, f)], [TEXT])


@pytest.mark.parametrize("line", ["if (crisis) show();", "// allergies were not read", "releaseToPatient(x)", "AccessPolicy",
                                  "call 988 now", "redact(name)"])
def test_pq1_a_changed_line_is_said(tmp_path, line):
    p = [patch(tmp_path, "src/components/Box.tsx", line=line)]
    short, why = pre_queue.verdict("clinical-mp", p, [TEXT])
    assert short and "Box.tsx changes a line with" in why and pre_queue.goes_first("clinical-mp", p, [TEXT])


@pytest.mark.parametrize("text", ["# T (SAFETY tier)\n", "<!-- a privacy fix -->\n# T\n", "# T\n## Bug rows: SCA-1 P1\n",
                                  "| NEW | `X-1` (safety; test) | what |"])
def test_pq1_the_words_of_the_brief_or_a_row_are_said(tmp_path, text):
    p = [patch(tmp_path, "src/a.ts")]
    short, why = pre_queue.verdict("clinical-mp", p, [text])
    assert short and "the brief or a row says" in why and pre_queue.goes_first("clinical-mp", p, [text])
    plain = ["# T\n## Operability & safety\n"]
    assert "none on a safety" in pre_queue.verdict("clinical-mp", p, plain)[1] and not pre_queue.goes_first("clinical-mp", p, plain)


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
        assert pre_queue.goes_first(repo, patches, [], forced), "not judged is never made to wait"
    monkeypatch.setattr(pre_queue, "path_reason", lambda *a: 1 / 0)
    assert v("clinical-mp", [ok], []) == (False, "not judged (ZeroDivisionError: division by zero)")
    monkeypatch.undo()
    monkeypatch.setenv("FINISH_SHORT_PATH", "off")
    assert v("clinical-mp", [ok], [])[0] is False


def test_sp1_short_runs_the_types_and_the_own_tests_and_names_the_rest(s):
    tmp, env, over = s
    over["legs"] = LEGS + [{"name": "pinset", "cmd": "old tests"}]
    (tmp / "pinset.txt").write_text("src/a/__tests__/own.test.ts\n")
    rc, out = go(tmp, env, "--dry", ran=str(tmp / "pinset.txt"), **over)
    assert rc == 0, out
    assert "· pre-queue path: SHORT" in out and "left to the route gate: pinset" in out
    assert legs_run(env) == ["true", "false", "true"] and not {"pin-leg", "guards"} & set(env.kinds())
    text = (tmp / "work" / "pf" / "00000t3-x.md").read_text()
    later = ["src/a/__tests__/%s" % f for f in ("pin.test.ts", "walk.test.ts", "calls.test.ts", "mount.test.tsx", "own.test.ts")]
    assert text.split(fr.GATE_TESTS_HEAD + "\n")[1] == "".join("- `%s`\n" % f for f in later)
    rule8 = text.split("## RULE #8\n")[1].split("\n## ")[0]
    dry = text.split("## DRY RUN (pasted)\n")[1].split("\n## ")[0]
    for f in later:
        assert "- `%s` — for the route gate: it runs there" % f in rule8 and "`%s`" % f in dry
    assert "- RED: 3 failed" in dry and "- compile: 5 passed" in dry and "D-S7CORE98-09" in dry
    assert (tmp / "work" / "ran.txt").read_text().split() == [], "no older test is said to have run"
    argv = next(a for k, a, _ in env.calls if k == "autofill")
    assert argv[argv.index("--leg") + 1] == "source-guard"


@pytest.mark.parametrize("f", ["src/lib/cds/rules.ts", "server/fhir-proxy.ts", "src/lib/release/release-to-patient.ts",
                               "src/components/x/crisis-lines.ts"])
def test_sp2_a_safety_or_privacy_route_takes_it_too(s, f):
    tmp, env, over = s
    over["patch"] = patch(tmp, "src/components/layout/Box.tsx", f)
    rc, out = go(tmp, env, "--dry", **over)
    assert rc == 0, out
    assert "· pre-queue path: SHORT" in out and "a safety, privacy, access or agent route: " + f in out
    assert legs_run(env) == ["true", "false", "true"] and "guards" not in env.kinds()
    text = (tmp / "work" / "pf" / "00000t3-x.md").read_text()
    assert f in text and text.count("— for the route gate: it runs there") == 4


@pytest.mark.parametrize("asked", [None, "SHORT", True, "none"])
def test_sp3_not_asked_is_the_full_set(s, asked):
    tmp, env, over = s
    rc, out = go(tmp, env, "--dry", **dict(over, pre_queue=asked))
    assert rc == 0 and legs_run(env) == ["true", "false", "true"], out
    assert ("pre-queue path" in out) == (asked is not None)


def test_sp4_the_names_and_the_new_tests_are_not_optional(s, monkeypatch):
    tmp, env, over = s
    env.h["pins"] = (2, "boom")
    rc, out = go(tmp, env, "--dry", **over)
    assert rc == 1 and "✗ step 0 preview: the short path names its other tests" in out and not legs_run(env)
    env.h.update(pins=(1, PINS))
    env.is_file = lambda p: not p.endswith("calls.test.ts")
    rc, out = go(tmp, env, "--dry", **over)
    assert rc == 1 and "1 test file(s) named for the gate are not in /tree: src/a/__tests__/calls.test.ts" in out
    env.is_file = lambda p: True
    rc, out = go(tmp, env, "--dry", **dict(over, legs=[LEGS[0], LEGS[1], {"name": "green", "cmd": "true", "expect": "fail"}]))
    assert rc == 1 and "✗ step 1 legs: leg green" in out
    rc, out = go(tmp, env, "--dry", **dict(over, legs=LEGS[1:]))
    assert "pre-queue path: FULL — the spec has no `compile` leg" in out
    monkeypatch.setenv("FINISH_PREVIEW", "off")
    assert "pre-queue path: FULL — FINISH_PREVIEW is off" in go(tmp, env, "--dry", **over)[1]


def test_sp8_a_lean_spec_without_a_pin_leg_takes_it(s):
    tmp, env, over = s
    over.pop("pin_leg")
    rc, out = go(tmp, env, "--dry", **over)
    assert rc == 0 and "· pre-queue path: SHORT" in out and legs_run(env) == ["true", "false", "true"], out


def test_sp10_the_type_check_alone_is_a_result(s):
    import prefire
    tmp, env, over = s
    for f in (tmp / "draft.md", tmp / "row-1.txt", tmp / "row-2.txt"):
        f.write_text(f.read_text().replace("{LEG:red}", "none").replace("{LEG:green}", "none"))
    env.h["leg"] = (0, "py_compile rc=0")
    rc, out = go(tmp, env, "--dry", **dict(over, legs=LEGS[:1]))
    assert rc == 0, out
    copy = tmp / "work" / "pf" / "00000t3-x.md"
    assert "ran, no older test (compile exit 0" in copy.read_text() and prefire.dry_run_problems(copy) == []
    copy.write_text(copy.read_text().replace("compile exit 0", "compile"))
    assert "the block holds no run result" in prefire.dry_run_problems(copy)[0], "this line is the only result in the block"


MY = [{"name": "compile", "cmd": "types"}, {"name": "red", "cmd": "false", "expect": "fail"}, {"name": "green", "cmd": "own"}]
WALK = "src/a/__tests__/walk.test.ts"


def says(**by):
    """A leg by its command: (exit, output); every other passes, `false` fails."""
    return lambda argv: by.get(argv[2], (1, "3 failed in 0.1s") if argv[2] == "false" else (0, "5 passed in 0.1s"))


def refused(tmp, env, over, words):
    env.calls.clear()
    rc, out = go(tmp, env, "--no-legs", **over)
    assert rc == 1 and "✗ step 1 legs: --no-legs, but" in out and words in out, out
    assert not {"leg", "mint", "enqueue"} & set(env.kinds()) and not (tmp / "briefs" / "00000t3-x.md").exists()


@pytest.mark.parametrize("asked", ["short", None])
@pytest.mark.parametrize("f", ["src/components/layout/Box.tsx", "src/lib/cds/rules.ts"])
@pytest.mark.parametrize("second", [dict(own=(1, "2 failed, 3 passed in 0.1s")), dict(own=(-9, "")), dict(own=(124, "tests/a.py ....\n")),
                                    dict(types=(2, "src/a.ts(3,1): error TS2322: x")), dict(false=(0, "3 passed in 0.1s"))])
def test_sp11_a_later_dry_that_did_not_pass_is_never_minted_on(s, asked, f, second):
    tmp, env, over = s
    over.update(legs=MY, patch=patch(tmp, f), pre_queue=asked)
    env.h["leg"] = says()
    assert go(tmp, env, "--dry", **over)[0] == 0
    env.h["leg"] = says(**second)
    assert go(tmp, env, "--dry", **over)[0] in (1, 3)
    refused(tmp, env, over, "records no leg run")


def test_sp11_a_finisher_killed_between_two_legs(s):
    tmp, env, over = s
    over["legs"] = MY
    env.h["leg"] = says()
    assert go(tmp, env, "--dry", **over)[0] == 0
    env.h["leg"] = lambda argv: (_ for _ in ()).throw(KeyboardInterrupt()) if argv[2] == "own" else says()(argv)
    with pytest.raises(KeyboardInterrupt):
        go(tmp, env, "--dry", **over)
    rec = json.loads((tmp / "work" / "legs" / fr.LEGS_RAN).read_text())
    assert rec["ended"] is False and [(r["name"], r["cmd"], r["exit"]) for r in rec["ran"]] == [("compile", "types", 0), ("red", "false", 1)]
    refused(tmp, env, over, "records no leg run")


@pytest.mark.parametrize("change, words", [
    (dict(legs=MY + [{"name": "agentgate", "cmd": "gate"}]), "are not the spec's legs"), (dict(legs=MY[:2]), "are not the spec's legs"),
    (dict(legs=MY[:2] + [dict(MY[2], cmd="own2")]), "are not the spec's legs"), (dict(legs=[MY[0], dict(MY[1], expect="pass"), MY[2]]), "are not the spec's legs"),
    (dict(legs=MY[:2] + [dict(MY[2], cwd="/other")]), "are not the spec's legs"), (dict(base_patches=["b.patch"]), "the patch or a base patch is not the one")])
@pytest.mark.parametrize("asked", ["short", None])
def test_sp12_another_set_of_legs_or_patches_is_a_red(s, asked, change, words):
    tmp, env, over = s
    for f in (tmp / "draft.md", tmp / "row-1.txt", tmp / "row-2.txt"):
        f.write_text(f.read_text().replace("{LEG:green}", "none"))
    over.update(legs=MY, pre_queue=asked)
    env.h["leg"] = says()
    assert go(tmp, env, "--dry", **over)[0] == 0
    if "base_patches" in change:
        (tmp / "b.patch").write_text(Path(over["patch"]).read_text())
        change = {"base_patches": [str(tmp / "b.patch")]}
    refused(tmp, env, dict(over, **change), words)


def test_sp12_a_changed_base_patch_and_the_other_path(s, monkeypatch):
    tmp, env, over = s
    base = tmp / "base.patch"
    base.write_text(Path(over["patch"]).read_text())
    over.update(legs=MY, base_patches=[str(base)])
    env.h["leg"] = says()
    monkeypatch.setenv("FINISH_SHORT_PATH", "off")
    assert go(tmp, env, "--dry", **over)[0] == 0
    monkeypatch.delenv("FINISH_SHORT_PATH")
    refused(tmp, env, over, "the dry run took the full path and this run takes the short one")
    assert go(tmp, env, "--dry", **over)[0] == 0
    base.write_text(base.read_text() + "\n")
    refused(tmp, env, over, "the patch or a base patch is not the one")


@pytest.mark.parametrize("harm, words", [
    (lambda r: "{", "does not say which legs ran"), (lambda r: "[]", "does not say which legs ran"),
    (lambda r: dict(r, ended=False), "cut off or did not end as expected"), (lambda r: dict(r, ran=[dict(r["ran"][0], exit=2), *r["ran"][1:]]), "did not end as expected"),
    (lambda r: dict(r, ran=[dict(r["ran"][0], exit=None), *r["ran"][1:]]), "did not end as expected"), (lambda r: dict(r, ran=r["ran"][:2]), "does not hold every leg")])
def test_sp12_a_record_that_does_not_hold(s, harm, words):
    tmp, env, over = s
    over["legs"] = MY
    env.h["leg"] = says()
    assert go(tmp, env, "--dry", **over)[0] == 0
    f = tmp / "work" / "legs" / "legs.ran.json"
    new = harm(json.loads(f.read_text()))
    f.write_text(new if isinstance(new, str) else json.dumps(new))
    refused(tmp, env, over, words)


def test_sp13_the_line_is_what_ran(s):
    tmp, env, over = s
    over["legs"] = MY + [{"name": "pinset", "cmd": "old tests"}]
    env.h["leg"] = says(own=(0, "7 passed in 0.2s"))
    rc, out = go(tmp, env, "--dry", **over)
    want = "(compile exit 0 — 5 passed in 0.1s; red exit 1, as it must — 3 failed in 0.1s; green exit 0 — 7 passed in 0.2s)"
    assert rc == 0 and want in (tmp / "work" / "pf" / "00000t3-x.md").read_text(), out
    for n in ("green", "red"):
        (tmp / "work" / "legs" / (n + ".log")).unlink()
    (tmp / "work" / "legs" / "compile.log").write_text("9 failed in 9s")
    rc, out = go(tmp, env, "--no-legs", **over)
    text = (tmp / "briefs" / "00000t3-x.md").read_text()
    assert rc == 0 and want in text and "- GREEN: 7 passed in 0.2s" in text and "9 failed" not in text, out


GATE = "src/daemon/__tests__/agent-write-gate-1.test.ts"
RUN_LEG = {"cmd": "leg.sh pins {FILES}", "cwd": "/tree"}
FOUR = MY + [{"name": "agentgate", "cmd": "leg.sh pins " + GATE}]


@pytest.mark.parametrize("f", ["src/components/layout/Box.tsx", "src/lib/cds/rules.ts"])
def test_sp14_the_agent_gate_runs_only_where_prefire_demands_it(s, f):
    tmp, env, over = s
    over.update(legs=FOUR, patch=patch(tmp, f), run_leg=RUN_LEG)
    due = [{"name": "agent-gate tests (agent-write-gate-1)", "pattern": r"agent-write-gate-1\b", "why": [f], "shown": False}] if "src/lib" in f else []
    env.h.update({"leg": says(), "drywhen-due": (0, json.dumps({"due": due, "problems": [], "errors": []})), "ls-files": (0, GATE + "\nsrc/lib/a.ts\n"),
                  "drywhen-leg": (0, "Tests  12 passed (12)")})
    rc, out = go(tmp, env, "--dry", **over)
    assert rc == 0 and legs_run(env) == ["types", "false", "own"] and "left to the route gate: agentgate" in out, out
    text = (tmp / "work" / "pf" / "00000t3-x.md").read_text()
    assert env.kinds().count("drywhen-leg") == len(due)
    assert ("ran, no other older test; one older safety check ran: agent-write-gate-1 (compile exit 0" in text) == bool(due)
    assert ("ran, no older test (compile exit 0" in text) == (not due)
    if due:
        env.h["drywhen-leg"] = (1, "Tests  1 failed | 11 passed (12)")
        rc, out = go(tmp, env, "--no-legs", **over)
        assert rc == 1 and "✗ step 2 autofill: run_leg for DRYWHEN" in out and "mint" not in env.kinds()


@pytest.mark.parametrize("pin", [True, False])
def test_sp15_what_an_earlier_run_left_behind(s, pin):
    tmp, env, over = s
    d = tmp / "work" / "legs"
    d.mkdir(parents=True)
    (d / "guards.files").write_text(WALK + "\n")
    (d / "guards.log").write_text(fr.FLAKY_SAID + "old guard line\n9 passed\n")
    (d / "pinset.log").write_text(fr.REUSE_SAID + "`pinset` 9 file(s) passed before — from x 12:00\n9 passed\n")
    over["legs"] = MY + [{"name": "pinset", "cmd": "old tests"}]
    env.h["leg"] = says()
    if not pin:
        over.pop("pin_leg")
    rc, out = go(tmp, env, "--dry", **over)
    text = (tmp / "work" / "pf" / "00000t3-x.md").read_text()
    assert rc == 0 and "- `%s`\n" % WALK in text.split(fr.GATE_TESTS_HEAD)[1], out
    assert WALK not in (tmp / "work" / "ran.txt").read_text() and "old guard line" not in text and "9 file(s) passed before" not in text


@pytest.mark.parametrize("asked", ["short", None])
def test_sp16_a_dry_run_older_than_the_record_uses_no_try(s, full, asked):  # noqa: F811
    tmp, env, over = s
    over.update(legs=MY, pre_queue=asked)
    env.h["leg"] = says()
    assert go(tmp, env, "--dry", **over)[0] == 0
    (tmp / "work" / "legs" / "legs.ran.json").unlink()
    env.calls.clear()
    rc, out = go(tmp, env, "--no-legs", **over)
    assert rc == 3 and "⊘ step 1 legs: BLOCKED(environment)" in out and "run finish.sh dry; no try used" in out and "✗" not in out, out
    assert not {"leg", "mint", "enqueue"} & set(env.kinds()) and not (tmp / "briefs" / "00000t3-x.md").exists()
    assert [full(rc, out) for _ in range(3)] == [3, 3, 3]                     # the real finish.sh on these words
    assert [full(1, "✗ step 4 draft: x"), full(1, "✗ step 4 draft: x"), full(1)] == [1, 1, 23], "both tries were still there"
    assert go(tmp, env, "--dry", **over)[0] == 0 and go(tmp, env, "--no-legs", **over)[0] == 0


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
    assert text.count("— for the route gate: it runs there") == 5 and text.count("- Pre-queue path: short") == 2


def test_sp7_the_bootstrap_asks_for_it():
    v = {k: "x" for k in ("LANE_DIR", "DRY", "STEM", "PATCH", "SESSION_DIR", "SESSION", "LANE_NAME", "LANE_ID", "ORCH_DIR")}
    assert lane_bootstrap.route_spec(dict(v, KIND="node"), 1, "b")["pre_queue"] == "short"


def test_sp9_a_safety_route_still_never_waits_for_a_normal_one(tmp_path):
    import patch_overlap
    for f, first in (("src/lib/cds/rules.ts", True), ("src/components/layout/Box.tsx", False)):
        assert patch_overlap._full({"patch": patch(tmp_path, f)}, "clinical-mp", TEXT) is first, f
