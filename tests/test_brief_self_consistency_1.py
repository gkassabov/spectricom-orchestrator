# filename: tests/test_brief_self_consistency_1.py
"""BRIEF-SELF-CONSISTENCY-1 — S7-CORE-85 Lane ORCH4 (dream DR-2026-12-15-5; George 2026-12-16 09:42 ET "agree with the
rest of the recs"; RA-3). LGN1's P-1 said 14 tests, its saved patch had 15; OG1's A0-3 line differed from HEAD. At
enqueue / --draft prefire reads the numbers and the A0 anchors from the source. Briefs, patches and a scratch git repo
under tmp_path; the patch text is given through prefire._pin_patch_texts (as tests/test_prefire_test_guard_1.py does).

  SC-1  patch_test_cases counts `def test_` / `it(` / `test(` on added lines of test files only
  SC-2  "15 new tests" with a 15-case patch → clean; "14 new tests" → SELFCOUNT ❌ naming the claim and 15
  SC-3  the P-1 line's "<N> tests" is judged when it states no result; "… → 14 passed" is not a claim;
        "4 new test files" is not a test count
  SC-4  no readable patch / PREFIRE_SELF_CONSISTENCY=off → not judged
  SC-5  A0 `git grep -n -F '…' -- f` → one line / `git ls-files new` → no output, run at the merge target: true lines
        are clean, a line expecting the wrong count is A0CHECK ❌ with what it got
  SC-6  A0 is not judged with a `## Depends-on:` (stacked base), an unknown repo, or a command it does not read
  SC-7  check(enqueue=True) carries SELFCOUNT and A0CHECK lines; check() without enqueue does not
"""
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import prefire  # noqa: E402
from canon_assert import QueueRepo  # noqa: E402


def patch(py_cases=0, js_cases=0, src_defs=1):
    out = ["diff --git a/orchestrator.py b/orchestrator.py", "--- a/orchestrator.py", "+++ b/orchestrator.py",
           "@@ -1,1 +1,%d @@" % (src_defs + 1), " x = 1"] + ["+def test_not_a_test_file_%d():" % i for i in range(src_defs)]
    if py_cases:
        out += ["diff --git a/tests/test_new_1.py b/tests/test_new_1.py", "new file mode 100644", "--- /dev/null",
                "+++ b/tests/test_new_1.py", "@@ -0,0 +1,%d @@" % (py_cases * 2)]
        for i in range(py_cases):
            out += ["+def test_case_%d(tmp_path):" % i, "+    assert True"]
    if js_cases:
        out += ["diff --git a/src/a/__tests__/x.test.ts b/src/a/__tests__/x.test.ts", "new file mode 100644",
                "--- /dev/null", "+++ b/src/a/__tests__/x.test.ts", "@@ -0,0 +1,%d @@" % (js_cases + 1),
                "+describe('x', () => {"]
        out += ["+  it('does %d', () => {});" % i if i % 2 else "+  test('does %d', () => {});" % i
                for i in range(js_cases - 1)] + ["+  it.each([1])('e', () => {});"]
    return "\n".join(out) + "\n"


BRIEF = """#!queue model=claude-opus-5-5 effort=high repo=orchestrator
# T
## Test scope: targeted (D-S7CORE30-05)
{body}
"""


def brief(tmp_path, body):
    p = tmp_path / "00000t1-x.md"
    p.write_text(BRIEF.format(body=body))
    return p


@pytest.fixture(autouse=True)
def on(monkeypatch):
    monkeypatch.delenv(prefire.SELFC_ENV, raising=False)


def test_sc1_counts_added_cases_of_test_files_only():
    assert prefire.patch_test_cases(patch(py_cases=3)) == 3
    assert prefire.patch_test_cases(patch(js_cases=4)) == 4
    assert prefire.patch_test_cases(patch(src_defs=5)) == 0
    assert prefire.is_test_file("tests/test_x.py") and prefire.is_test_file("src/a/b.test.tsx")
    assert prefire.is_test_file("src/a/__tests__/c.ts") and not prefire.is_test_file("scripts/tests.py")


def test_sc2_new_tests_claim_against_the_patch(tmp_path, monkeypatch):
    monkeypatch.setattr(prefire, "_pin_patch_texts", lambda f: [patch(py_cases=15)])
    assert prefire.selfcount_problems(brief(tmp_path, "New tests: 15 new tests in `tests/test_new_1.py`.")) == []
    got = prefire.selfcount_problems(brief(tmp_path, "CRITICAL CONTEXT: 14 new tests."))
    assert len(got) == 1 and got[0].startswith("SELFCOUNT ❌") and "'14 new tests'" in got[0] and "adds 15" in got[0]


def test_sc3_p1_line_and_non_claims(tmp_path, monkeypatch):
    monkeypatch.setattr(prefire, "_pin_patch_texts", lambda f: [patch(py_cases=15)])
    got = prefire.selfcount_problems(brief(tmp_path, "## PREDICATES\n- **P-1:** `pytest -q tests/test_new_1.py` (14 tests)"))
    assert len(got) == 1 and "P-1: 14 tests" in got[0]
    assert prefire.selfcount_problems(brief(tmp_path, "- **P-1:** `pytest -q tests/test_new_1.py` → 14 passed")) == []
    assert prefire.selfcount_problems(brief(tmp_path, "Adds 4 new test files and 2 new test ids.")) == []


def test_sc4_not_judged(tmp_path, monkeypatch):
    monkeypatch.setattr(prefire, "_pin_patch_texts", lambda f: [])
    assert prefire.selfcount_problems(brief(tmp_path, "14 new tests")) == []
    monkeypatch.setattr(prefire, "_pin_patch_texts", lambda f: [patch(py_cases=15)])
    monkeypatch.setenv(prefire.SELFC_ENV, "off")
    assert prefire.selfcount_problems(brief(tmp_path, "14 new tests")) == []


@pytest.fixture
def repo(tmp_path, monkeypatch):
    r = tmp_path / "repo"
    r.mkdir()
    (r / "orchestrator.py").write_text("x = 1\ndef run_unit_gate():\n    pass\n")
    for c in (["init", "-q", "-b", "main"], ["add", "-A"],
              ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "base"]):
        subprocess.run(["git", "-C", str(r), *c], check=True, capture_output=True)
    monkeypatch.setattr(prefire, "queue_repo", lambda name: QueueRepo(name=name, path=r, merge_target="main",
                                                                         branch_prefix="orch") if name else None)
    return r


A0 = """## A0 · as built (paste each at HEAD BEFORE any edit)
1. `git ls-files tests/test_new_1.py` → no output.
2. `git grep -n -F 'def run_unit_gate():' -- orchestrator.py` → one line.
3. `git grep -n -F 'x = 1' -- orchestrator.py` → {n}.
"""


def test_sc5_a0_lines_run_at_the_merge_target(tmp_path, repo):
    assert prefire.a0check_problems(brief(tmp_path, A0.format(n="one line"))) == []
    got = prefire.a0check_problems(brief(tmp_path, A0.format(n="2 lines")))
    assert len(got) == 1 and got[0].startswith("A0CHECK ❌ A0 3 `git grep -n -F 'x = 1' -- orchestrator.py` gives 1 "
                                               "line(s) at main") and "expects 2" in got[0]
    got = prefire.a0check_problems(brief(tmp_path, A0.replace("tests/test_new_1.py", "orchestrator.py")
                                         .format(n="one line")))
    assert len(got) == 1 and got[0].startswith("A0CHECK ❌ A0 1 ") and "expects 0" in got[0]


def test_sc6_a0_not_judged(tmp_path, repo, monkeypatch):
    bad = A0.format(n="5 lines")
    assert prefire.a0check_problems(brief(tmp_path, "## Depends-on: 00000other-1\n" + bad)) == []
    assert prefire.a0check_problems(brief(tmp_path, bad.replace(" -- orchestrator.py", " orchestrator.py"))) == []
    assert prefire.a0check_problems(brief(tmp_path, bad.replace("` → 5", " | wc -l` → 5"))) == []
    monkeypatch.setattr(prefire, "queue_repo", lambda name: None)
    assert prefire.a0check_problems(brief(tmp_path, bad)) == []
    monkeypatch.setenv(prefire.SELFC_ENV, "off")
    assert prefire.a0check_problems(brief(tmp_path, bad)) == []


def test_sc7_check_carries_them_at_enqueue(tmp_path, repo, monkeypatch):
    monkeypatch.setattr(prefire, "_pin_patch_texts", lambda f: [patch(py_cases=15)])
    b = brief(tmp_path, "14 new tests\n" + A0.format(n="3 lines"))
    enq = prefire.check(b, enqueue=True)
    assert any(f.startswith("SELFCOUNT ❌") for f in enq) and any(f.startswith("A0CHECK ❌") for f in enq)
    plain = prefire.check(b)
    assert not any(f.startswith(("SELFCOUNT", "A0CHECK")) for f in plain)
