# filename: tests/test_stricter_checks_1.py
"""STRICTER-CHECKS-BUNDLE-1 (S7-CORE-99 Lane OR101; Kanban 2635, 2636, 2651, 2655). Each only adds a refusal or a line.

  AB (A0-TRUE-AT-BASE-1)        the `contains` form, `git grep -c`, a second command and "nothing" are run at the merge target; a
                                "nothing there" line nobody could run is refused; a pattern too wide is called so; a stacked brief
                                is read once what it stands on is merged
  RR (RED-BY-ASSERTION-1)       a RED leg counts by the tests that ran and failed on an assertion, vitest and pytest
  PD (PIN-DOC-TEXT-1)           a changed document is a term of the pin list
  RS (AFTER-MERGE-RESEED-1)     a changed cadence table or baseline template needs its reseed line
  TW (T2-PROMPT-WAYS-1)         the agreed list from the transcript, http and the menus only, a send with no confirmation is a FAIL
  RM (RED-MAIN-FIX-LINE-SAID-1) a tests-only P0 / P1 brief without its fix line is named while main is red
Every path is under tmp_path; no store, no network."""
import base64
import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(1, str(ROOT / "tests"))
sys.path.append(str(ROOT / "scripts"))
import finish_route as fr  # noqa: E402
import prefire  # noqa: E402
import queue_daemon  # noqa: E402
import t2_prompt_check as t2  # noqa: E402
from test_brief_self_consistency_1 import brief, repo  # noqa: E402,F401
from test_finish_route_preview_drywhen_1 import go, w  # noqa: E402,F401


# ── AB · the premise lines ───────────────────────────────────────────────────────────────────────────────────────────
def a0(tmp_path, *items, more=""):
    text = more + "## A0 · as built\n" + "".join("%d. %s\n" % (i, t) for i, t in enumerate(items, 1)) + "\n## STOP\n(a) x\n"
    return prefire.a0check_problems(brief(tmp_path, text))


@pytest.mark.parametrize("item", [
    "`orchestrator.py` contains `x = 1` → 1.", "`orchestrator.py` contains `x = 1` → 1 and `def run_unit_gate():` → 1",
    "`orchestrator.py` contains ``x = 1`` → 1 (OR1)", "`gone.py` contains `x` → 0",
    "`git grep -c -F 'x = 1' -- orchestrator.py` → `orchestrator.py:1`.", "`git grep -c 'x\\|def' -- orchestrator.py` → 2",
    "`git grep -n -F 'x = 1' -- orchestrator.py` → one line; `git grep -n 'zzz' -- orchestrator.py` → no output.",
    "`git grep -n 'zzz' -- orchestrator.py` → nothing.", "`git grep -n -F '| P84 | \\`/x\\` |' -- orchestrator.py` → no output",
    "`git ls-files orchestrator.py tests/live.py` → both names", "the daemon runs at main", "`orchestrator.py` holds the gate"])
def test_ab1_true_or_not_read(tmp_path, repo, item):  # noqa: F811
    assert a0(tmp_path, item) == []


@pytest.mark.parametrize("item, said", [
    ("`orchestrator.py` contains `x = 1` → 2", "holds `x = 1` 1 time(s) at main"),
    ("`orchestrator.py` contains `x = 1` → 1 and `def run_unit_gate():` → 3", "holds `def run_unit_gate():` 1 time(s)"),
    ("`gone.py` contains `x` → 1", "(the file is not there); the brief expects 1"),
    ("`git grep -c -F 'x = 1' -- orchestrator.py` → `orchestrator.py:4`", "gives 1 hit(s) at main"),
    ("`git grep -n 'zzz' -- orchestrator.py` → no output; `git grep -n 'x' -- orchestrator.py` → no output", "`git grep -n 'x' -- orch"),
    ("`git grep -n 'x = 1' -- orchestrator.py` → nothing", "the brief expects 0"),
    ("`git grep -n 'x = 1' orchestrator.py` → no output", "a line nobody could run was not run"),
    ("`git grep -n 'x' -- orchestrator.py | grep y` → no output", "a line nobody could run was not run"),
    ("`git ls-files` of the three new files → no output", "a line nobody could run was not run"),
    ("`grep -rn x src` → no output", "a line nobody could run was not run")])
def test_ab2_false_or_not_run(tmp_path, repo, item, said):  # noqa: F811
    assert_refused(tmp_path, item, said)


@pytest.mark.parametrize("item, said", [
    ("`git grep -c . -- orchestrator.py` → three lines", "gives 1 line(s) at main"), ("`git grep -c . -- orchestrator.py` → 3 lines", "gives 1 line(s)"),
    ("`git grep -c 'x = 1' -- orchestrator.py` → no output", "the brief expects 0"), ("`git grep -hc 'x = 1' -- orchestrator.py` → 4", "gives 1 hit(s)"),
    ("`git grep -f pats.txt -- orchestrator.py` → 3 lines", "uses an option"), ("`git grep -nf pats.txt -- orchestrator.py` → one line", "uses an option"),
    ("`git grep --file=pats.txt -- orchestrator.py` → one line", "uses an option"), ("`git grep -f pats.txt -- orchestrator.py` → no output", "uses an option"),
    ("`git grep --no-index x -- orchestrator.py` → one line", "uses an option"), ("`git grep -nOvi x -- orchestrator.py` → one line", "uses an option")])
def test_ab6_what_main_refuses_stays_refused(tmp_path, repo, item, said):  # noqa: F811
    assert_refused(tmp_path, item, said)


def test_ab6_the_same_forms_when_true(tmp_path, repo):  # noqa: F811
    for item in ("`git grep -c . -- orchestrator.py` → one line", "`git grep -c . -- orchestrator.py` → 3", "`git grep -hc . -- orchestrator.py` → 3",
                 "`git grep -c . -- orchestrator.py` → `orchestrator.py:3`", "`git grep -n -F 'x = 1' -- orchestrator.py` → one line",
                 "`git grep -nF -e '-f' -- orchestrator.py` → no output"):
        assert a0(tmp_path, item) == [], item


def test_ab7_a_judge_that_breaks_refuses_with_a_reason(tmp_path, repo, monkeypatch):  # noqa: F811
    monkeypatch.setattr(prefire, "_a0_claims", lambda t: 1 / 0)
    got = a0(tmp_path, "`orchestrator.py` contains `x` → 1")
    assert len(got) == 1 and got[0].startswith("A0CHECK ❌ the premise lines could not be judged (ZeroDivisionError") and "fails closed" in got[0]


def assert_refused(tmp_path, item, said):
    got = a0(tmp_path, item)
    assert len(got) == 1 and got[0].startswith("A0CHECK ❌ A0 1 ") and said in got[0], got


def test_ab3_a_pattern_that_hits_only_files_the_brief_does_not_name(tmp_path, repo):  # noqa: F811
    item = "`git grep -n 'x = 1' -- .` → no output"
    own = "## ALLOWED FILES\n**Edited (1):** `%s`\n\n"
    assert "the pattern is too wide" in a0(tmp_path, item, more=own % "other/thing.py")[0]
    got = a0(tmp_path, item, more=own % "orchestrator.py")[0]
    assert "found in orchestrator.py" in got and "too wide" not in got


def test_ab4_nothing_is_run_but_git_s_two_readers(tmp_path, repo):  # noqa: F811
    mark = tmp_path / "ran"
    for item in ("`git grep -Otouch 'x' -- orchestrator.py` → no output", "`git grep x -- orchestrator.py; touch %s` → no output" % mark,
                 "`git grep $(touch %s) -- orchestrator.py` → no output" % mark, "`git grep x -- orchestrator.py > %s` → no output" % mark):
        got = a0(tmp_path, item)[0]
        assert "a line nobody could run" in got or "uses an option" in got, item
    assert not mark.exists()


@pytest.mark.parametrize("merged, read", [([None], False), (["ab [m]", None], False), (["ab [m]"], True)])
def test_ab5_a_stacked_brief_once_it_stands_on_main(tmp_path, repo, monkeypatch, merged, read):  # noqa: F811
    deps = [prefire.Dependency("00000x-1", "r/main", m) for m in merged]
    monkeypatch.setattr(prefire, "dependency_status", lambda *a, **k: (deps, None))
    got = a0(tmp_path, "`orchestrator.py` contains `x = 1` → 9", more="## Depends-on: 00000x-1\n")
    assert bool(got) is read


# ── RR · why it failed ───────────────────────────────────────────────────────────────────────────────────────────────
V = "src/a/__tests__/a-1.test.ts"
V_ASSERT = " \x1b[31mFAIL\x1b[0m  app  %s > A > [a] says it\nAssertionError: expected 1 to be 2 // Object.is equality\n\n - Expected\n" % V
V_TYPE = " FAIL  app  %s > A > [b] reads it\nTypeError: readIt is not a function\n ❯ x\n" % V
V_RTL = " FAIL  %s > A > shows\nTestingLibraryElementError: Unable to find an element with the text: x\n" % V
V_DOM = " FAIL  |app| %s > A > shows 2\nError: expect(element).toBeInTheDocument()\n" % V
V_TWO = " FAIL  %s > A > c\n FAIL  %s > A > d\nAssertionError: expected x\n" % (V, V)
V_LOAD = " FAIL  app  src/b/b-1.test.ts [ src/b/b-1.test.ts ]\nError: Failed to resolve import \"../b\" from \"src/b/b-1.test.ts\"\n"
V_TIME = " FAIL  %s > A > slow\nError: Test timed out in 5000ms.\n" % V
P_LOAD = ("==== ERRORS ====\n____ ERROR collecting tests/test_n.py ____\nE   ModuleNotFoundError: No module named 'n'\n"
          "==== short test summary info ====\nERROR tests/test_n.py\n1 error in 0.1s\n")


def pytest_log(err, name="test_a", why=None):
    return ("==== FAILURES ====\n____ %s ____\n    def %s():\n>       x\nE       %s\ntests/test_a.py:3: X\n==== short test summary info ====\n"
            "FAILED tests/test_a.py::%s - %s\n1 failed in 0.1s\n" % (name, name, err, name, (why or err)[:9] + "..."))


@pytest.mark.parametrize("log, asserted, other, not_run", [
    (V_ASSERT, 1, 0, 0), (V_TYPE.replace("TypeError: readIt is not a function", "Error: Snapshot `A > b 1` mismatched"), 1, 0, 0),
    (V_TYPE.replace("TypeError: readIt is not a function", "Error: Property failed after 3 tests"), 1, 0, 0), (V_TYPE, 0, 1, 0), (V_RTL, 1, 0, 0), (V_DOM, 1, 0, 0), (V_TWO, 2, 0, 0), (V_LOAD, 0, 0, 1), (V_TIME, 0, 1, 0),
    (V_ASSERT + V_TYPE + V_LOAD, 1, 1, 1), (V_ASSERT + V_ASSERT, 1, 0, 0), (P_LOAD, 0, 0, 1), (pytest_log("assert 1 == 2"), 1, 0, 0),
    (pytest_log("AssertionError: no"), 1, 0, 0), (pytest_log("assert 1 == 2", "test_a[HOLD - v1.2 of it]"), 1, 0, 0),
    (pytest_log("KeyError: 'x'", "TestA.test_a[a b]").replace("::TestA.", "::TestA::"), 0, 1, 0),
    (pytest_log("assert 1 == 2", "test_a[%s]" % ("y" * 90)).replace("____ test_a", "_ test_a").replace("] ____", "] _"), 1, 0, 0),
    ("____ ERROR at setup of test_a ____\nE       KeyError: 'x'\n_ _ _ _ _\n==== short test summary info ====\nERROR tests/test_a.py::test_a - KeyError\n", 0, 1, 0), (pytest_log("Failed: DID NOT RAISE <class 'X'>"), 1, 0, 0),
    (pytest_log("AttributeError: module 'x' has no attribute 'y'"), 0, 1, 0), (pytest_log("assert 1 == 2", "test_a[x-1]"), 1, 0, 0),
    ("FAILED tests/test_a.py::test_a - assert 1 == 2\n1 failed\n", 1, 0, 0), ("FAILED tests/test_a.py::test_a - KeyError: 'x'\n", 0, 1, 0)])
def test_rr1_what_counts(log, asserted, other, not_run):
    import red_reason
    got = red_reason.read([log])
    assert (got["read"], got["asserted"], len(got["other"]), len(got["not_run"])) == (True, asserted, other, not_run), got


def test_rr2_the_command(tmp_path, capsys):
    import red_reason
    for text, rc in ((V_ASSERT, 0), (V_LOAD, 1), ("3 passed", 2)):
        (tmp_path / "a.log").write_text(text)
        assert red_reason.main([str(tmp_path / "a.log")]) == rc
    assert red_reason.main([str(tmp_path / "gone.log")]) == 2 and "counts 0: src/b/b-1.test.ts" in capsys.readouterr().out


def legs(env, red):
    env.h["leg"] = lambda argv: (1, red) if argv[2] == "false" else (0, "5 passed in 0.1s")


def test_rr3_a_red_leg_that_shows_nothing_is_a_red(w):  # noqa: F811
    tmp, env = w
    legs(env, V_LOAD + V_TYPE)
    rc, out = go(tmp, env, "--dry")
    assert rc == 1 and "✗ step 1 legs: leg red failed, but no test of it ran and failed on an assertion" in out, out
    assert "readIt is not a function" in out and "Failed to resolve import" in out and env.kinds().count("leg") == 1


def test_rr3_one_assertion_is_enough_and_the_empty_file_is_named(w):  # noqa: F811
    tmp, env = w
    legs(env, V_ASSERT + V_LOAD)
    rc, out = go(tmp, env, "--dry")
    assert rc == 0 and "red failed for the right reason: 1 test(s) on an assertion" in out and "counts 0: src/b/b-1.test.ts" in out, out


def test_rr3_the_lanes_own_log_is_read_an_old_one_is_not(w):  # noqa: F811
    import os
    tmp, env = w
    (tmp / "legs").mkdir()
    old, new = tmp / "legs" / "red.log", tmp / "legs" / "redsrv.log"
    old.write_text(V_ASSERT)
    os.utime(old, (1, 1))

    def leg(argv):
        if argv[2] == "false":
            new.write_text(V_LOAD)
            return 1, "Test Files  1 failed"
        return 0, "5 passed in 0.1s"
    env.h["leg"] = leg
    rc, out = go(tmp, env, "--dry")
    assert rc == 1 and "0 test(s) on an assertion" in out, out


def test_rr4_said_and_as_before(w, monkeypatch):  # noqa: F811
    tmp, env = w
    rc, out = go(tmp, env, "--dry")                                  # "3 failed in 0.1s": no words to read
    assert rc == 0 and "cannot be read from its logs, said" in out
    legs(env, V_LOAD)
    rc, out = go(tmp, env, "--dry", red_ok="the module is new as a whole")
    assert rc == 0 and "goes on, the spec's red_ok: the module is new as a whole" in out
    monkeypatch.setenv("FINISH_RED_REASON", "off")
    rc, out = go(tmp, env, "--dry", red_ok="")
    assert rc == 0 and "FINISH_RED_REASON=off" in out


# ── PD · a changed document ──────────────────────────────────────────────────────────────────────────────────────────
def test_pd1_a_changed_document_is_a_term():
    ch = {"kind": "changed", "minus": ["a line of sixteen and more"], "bodies": []}
    words, fixed = prefire.pin_terms({"docs/release-writers.md": ch, "docs/new.md": dict(ch, kind="added"), "a/data.csv": ch})
    assert words == {} and list(fixed) == ["release-writers.md"] and "document changed" in fixed["release-writers.md"]


def test_pd2_the_test_that_reads_it_is_named(tmp_path, monkeypatch):
    r = tmp_path / "r"
    (r / "docs").mkdir(parents=True)
    (r / "tests").mkdir()
    (r / "docs" / "writers.md").write_text("one\ntwo\n")
    (r / "tests" / "test_hold.py").write_text("TEXT = open('docs/writers.md')\n")
    (r / "tests" / "test_other.py").write_text("x = 1\n")
    for c in (["init", "-q", "-b", "main"], ["add", "-A"], ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "b"]):
        subprocess.run(["git", "-C", str(r), *c], check=True, capture_output=True)
    (r / "docs" / "writers.md").write_text("one\ntwo\nthree\n")
    patch = subprocess.run(["git", "-C", str(r), "diff"], capture_output=True, text=True).stdout
    cfg = tmp_path / "repos.yaml"
    cfg.write_text(yaml.safe_dump({"repos": {"demo": {"project_dir": str(r), "merge_target": "main", "pin_grep_roots": ["tests"]}}}))
    monkeypatch.setattr(prefire, "REPOS_CONFIG", cfg)
    monkeypatch.setattr(prefire, "_pin_patch_texts", lambda f: [patch])
    monkeypatch.delenv(prefire.PIN_ENV, raising=False)
    b = tmp_path / "00a.md"
    b.write_text("#!queue model=m effort=e repo=demo\n\n# a\n")
    got = prefire._pin_judge(b)[0]
    assert len(got) == 1 and "tests/test_hold.py holds" in got[0] and "docs/writers.md: document changed" in got[0], got


# ── RS · the reseed line ─────────────────────────────────────────────────────────────────────────────────────────────
CADENCE = "src/lib/clinical/longevity/cadence.ts"


@pytest.mark.parametrize("path, text, ok", [
    (CADENCE, "", False), (CADENCE, "**AFTER MERGE reseed:** `npx tsx scripts/seed-x.ts` on :8103", True), (CADENCE, "AFTER MERGE reseed: none", False),
    (CADENCE, "AFTER MERGE reseed: none (only a comment changes)", True), (CADENCE, "```\nAFTER MERGE reseed: x y z\n```", False),
    (CADENCE, "## AFTER MERGE (Gemma)\nRun the reseed of the baseline on the test store.", True),
    (CADENCE, "## AFTER MERGE (Gemma)\nRows close. No reseed.", False), (CADENCE, "We think about a reseed.", False),
    ("src/lib/clinical/longevity/baseline-v1-template.ts", "", False), ("src/lib/clinical/longevity/other.ts", "", True)])
def test_rs1_the_line(tmp_path, monkeypatch, path, text, ok):
    monkeypatch.delenv(prefire.RESEED_ENV, raising=False)
    b = tmp_path / "00a.md"
    b.write_text("#!queue model=m effort=e repo=clinical-mp\n\n## ALLOWED FILES\n**Edited (1):** `%s`\n\n## X\n%s\n" % (path, text))
    got = prefire.reseed_problems(b)
    assert (got == []) is ok and all(g.startswith("RESEED ❌ ") for g in got), got
    assert (got == []) or any(l.startswith("RESEED ❌") for l in prefire.check(b, enqueue=True))
    monkeypatch.setenv(prefire.RESEED_ENV, "off")
    assert prefire.reseed_problems(b) == []


def test_rs2_a_config_that_is_no_list_refuses_and_no_key_is_silent(tmp_path, monkeypatch):
    b = tmp_path / "00a.md"
    b.write_text("#!queue model=m effort=e repo=demo\n\n## ALLOWED FILES\n**Edited (1):** `a.ts`\n")
    for value, n in (("a.ts", 1), ([], 1), (["b.ts"], 0), (["a.ts"], 1), (None, 0)):
        cfg = tmp_path / "repos.yaml"
        cfg.write_text(yaml.safe_dump({"repos": {"demo": {"project_dir": str(tmp_path), **({"after_merge_reseed": value} if value is not None else {})}}}))
        monkeypatch.setattr(prefire, "REPOS_CONFIG", cfg)
        assert len(prefire.reseed_problems(b)) == n, value


# ── TW · the tester's prompt ─────────────────────────────────────────────────────────────────────────────────────────
PAT, DOC = "Patient/c0d3dd09-08a6", "DocumentReference/a8d92ac8-ccdd"
AGREED = "We agreed: he joins the programme today; he stops lisinopril (dry cough). After that we looked at the screen.\n"
SAYS = "Doctor: let us stop the lisinopril then. Patient: yes. Doctor: and you join the Programme today."


class Store:
    label = "a test store"

    def __init__(self, subject=PAT, inline=True):
        att = {"data": base64.b64encode(SAYS.encode()).decode()} if inline else {"url": "http://localhost:8103/fhir/R4/Binary/b-1"}
        self.docs = {DOC: {"resourceType": "DocumentReference", "subject": {"reference": subject}, "content": [{"attachment": att}]},
                     "Binary/b-1": {"resourceType": "Binary", "data": base64.b64encode(SAYS.encode()).decode()}}

    def get(self, ref):
        return self.docs.get(ref)


def ways(rest, *agreed, store=None):
    section = "- fact: %s\n" % PAT + "".join("- agreed: %s\n" % a for a in agreed)
    entries, problems = t2.parse_entries(section)
    assert problems == []
    return t2.judge_ways(rest, entries, store or Store())


JOINS, STOPS = '"he joins the programme today" = %s "you join the programme today"' % DOC, '"he stops lisinopril" = %s "stop the lisinopril"' % DOC


@pytest.mark.parametrize("inline", [True, False])
def test_tw1_every_agreed_part_is_read_from_the_transcript(inline):
    out, bad, nj = ways(AGREED, JOINS, STOPS, store=Store(inline=inline))
    assert (bad, nj) == (0, 0) and sum(l.startswith("✅ AGREED") for l in out) == 2, out


@pytest.mark.parametrize("entries, store, said", [
    ((JOINS,), None, "he stops lisinopril (dry cough)"), ((JOINS, STOPS.replace("stop the", "raise the")), None, "does not hold the words"),
    ((JOINS, STOPS), Store(subject="Patient/other-1"), "not a record of a patient of this prompt"),
    ((JOINS, STOPS, STOPS.replace("he stops lisinopril", "he starts a statin")), None, "does not say it was agreed"),
    ((JOINS, STOPS.replace(DOC, "DocumentReference/none")), None, "not found"), ((JOINS, "he stops lisinopril"), None, "AGREED line is not"),
    ((JOINS, STOPS.replace('"stop the lisinopril"', '"lisinopril"')), None, "does not hold the words")])
def test_tw2_what_is_refused(entries, store, said):
    out, bad, _ = ways(AGREED, *entries, store=store)
    assert bad >= 1 and any(l.startswith("❌ AGREED") and said in l for l in out), out


@pytest.mark.parametrize("rest, bad", [
    ("Open http://localhost:3006 and sign in at http://localhost:3006/signin.", 0),
    ("In the address bar type http://localhost:3006/build-info.json and read the sha.", 0), ("Never open https://x.y/z.", 0),
    ("Only http:// addresses, never https://.", 0), ("Open https://localhost:3006/signin.", 1),
    ("Open http://localhost:3006/patients/12/labs and read it.", 1), ("Do not open http://localhost:3002/home.", 0)])
def test_tw3_http_and_the_menus_only(rest, bad):
    assert ways(rest)[1] == bad, ways(rest)


RULE = "A click with no on-screen confirmation (a banner, a status change) is FAIL."


@pytest.mark.parametrize("rest, bad", [
    ('Press "Send message".', 1), ('Press "Send message". ' + RULE, 0), ("Then send the reply to her.", 1),
    ("Then send the reply. No confirmation on the screen = FAIL.", 0), ("Send no message to a patient.", 0),
    ("Never send the note.", 0), ('Press "Send". There is no confirmation needed.', 1), ('Press "Sign and submit".', 0)])
def test_tw4_a_send_says_when_it_failed(rest, bad):
    assert ways(rest)[1] == bad, ways(rest)


def test_tw5_it_is_part_of_the_check_and_off_is_said(tmp_path):
    text = 'Open https://localhost:3006/x.\n\n## BUILD CHECK\n- typed: "x"\n'
    code, lines = t2.check(text, None, Store(), ways_rule=True)
    assert code == t2.EXIT_NOT_READY and any(l.startswith("❌ WAYS") for l in lines)
    assert not any("WAYS" in l for l in t2.check(text, None, Store())[1])
    src = (ROOT / "scripts" / "t2_prompt_check.py").read_text()
    assert "walk, ways_rule)" in src and "not judged (%s=off)\" % WAYS_VAR" in src


# ── RM · main is red ─────────────────────────────────────────────────────────────────────────────────────────────────
RED = {"brief": "0000x.md", "repo": "clinical-mp", "error": "red at main: src/a.test.ts"}


def queued(tmp_path, allowed="`src/a.test.ts`", trigger="P0-infra — main is red", fix="", repo="clinical-mp"):
    b = tmp_path / "0000fix.md"
    b.write_text("#!queue model=m effort=e repo=%s\n\n# fix\n## Micro-fire trigger: %s\n%s\n## ALLOWED FILES\n**Edited (1):** %s\n"
                 "**Handback:** `briefs/0000fix.handback.md`\n" % (repo, trigger, fix, allowed))
    return b


@pytest.mark.parametrize("over, named", [
    ({}, True), ({"fix": "## Red-on-main fix: src/a.test.ts"}, False), ({"allowed": "`src/a.ts`"}, False), ({"trigger": "none"}, False),
    ({"repo": "orchestrator"}, False)])
def test_rm1_named_only_when_the_line_is_all_that_lacks(tmp_path, over, named, monkeypatch):
    monkeypatch.delenv(queue_daemon.RED_LANE_ENV, raising=False)
    b = queued(tmp_path, **over)
    assert queue_daemon.red_main_unsaid([b], "red-on-main:0000x.md", RED) == (["0000fix.md"] if named else [])
    assert queue_daemon.red_main_unsaid([b], "manual", RED) == [] == queue_daemon.red_main_unsaid([b], None, None)


def test_rm2_the_status_and_the_log_say_it_and_nothing_fires(tmp_path, monkeypatch, capsys):
    from test_queue_pause import Daemon
    x = Daemon(tmp_path, monkeypatch)
    x.queue.mkdir(parents=True, exist_ok=True)
    queued(x.queue)
    x.d.status, x.d.paused_reason, x.d.red_on_main = "paused", "red-on-main:0000x.md", RED
    x.d._red_lane_said = {}
    assert x.d._red_lane_step() is False and x.d._red_lane_step() is False
    assert capsys.readouterr().out.count("waits for want of its line `## Red-on-main fix:") == 1
    st = json.loads(queue_daemon.QUEUE_STATE.read_text()) if queue_daemon.QUEUE_STATE.exists() else {}
    queue_daemon.QUEUE_STATE.write_text(json.dumps(dict(st, daemon_status="paused", paused_reason="red-on-main:0000x.md", red_on_main=RED)))
    queue_daemon.main(["status"])
    assert capsys.readouterr().out.splitlines()[0].startswith("⚠ main is red and 0000fix.md (tests only, P0 / P1) waits")
