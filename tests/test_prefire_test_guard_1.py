"""[PREFIRE-TEST-GUARD-1] HX-3 — a brief whose readable patch removes an assertion from an existing test file (a widened
matcher is said with it), adds a skip / todo / only / xfail to one, or deletes one, is refused unless a re-pin under
'## RULE #8' covers that file: a rule8_grants GRANT (GRANT + 'Granted: George') OR a declared re-pin line naming it
(testguard_declared; George 2026-12-14 20:09 ET "all recs"). A 'not affected' / 'unchanged' line, a bare mention or a
GRANT still PENDING does not cover it — only an undeclared loosening is refused. A new test file, a moved assertion, a comment, a non-test path and a brief with no readable patch
are not judged."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import prefire  # noqa: E402
from test_opex_prefire import brief, canon  # noqa: E402,F401  (canon: the autouse scratch canon)

T = "src/lib/x/__tests__/thing-1.test.ts"
PY = "tests/test_thing_1.py"
GO = 'Granted: George 2026-11-28 10:13 ET "yes on ra 1-8" (E1 standing go, D-S7CORE57-01)'


def patch(path, minus=(), plus=(), kind=""):
    head = "diff --git a/%s b/%s\n" % (path, path)
    if kind == "added":
        head += "new file mode 100644\n--- /dev/null\n+++ b/%s\n" % path
    elif kind == "deleted":
        head += "deleted file mode 100644\n--- a/%s\n+++ /dev/null\n" % path
    else:
        head += "--- a/%s\n+++ b/%s\n" % (path, path)
    body = "@@ -1,%d +1,%d @@\n" % (len(minus) or 1, len(plus) or 1)
    return head + body + "".join("-%s\n" % l for l in minus) + "".join("+%s\n" % l for l in plus)


def guard(fails):
    return [f for f in fails if f.startswith("TESTGUARD")]


def judged(tmp_path, monkeypatch, text, rule8=""):
    b = brief(tmp_path, allowed="`src/x.ts`")
    if rule8:
        b.write_text(b.read_text(encoding="utf-8") + "\n## RULE #8\n" + rule8 + "\n", encoding="utf-8")
    monkeypatch.setattr(prefire, "_pin_patch_texts", lambda f: [text])
    return b


# ── TG-1 · the passing brief fixture, with no readable patch, is unaffected ─────────────────────────────────────────
def test_TG1_no_patch_is_not_judged(tmp_path):
    b = brief(tmp_path, allowed="`prefire.py`, `tests/test_opex_prefire.py`")
    assert prefire.testguard_findings(b) == []
    assert prefire.check(b) == []


# ── TG-2 · a removed (or changed) assertion in an existing test file is refused, naming the file and the line ───────
@pytest.mark.parametrize("path,line", [
    (T, "    expect(total).toBe(3);"),
    (T, "expect.assertions(2);"),
    (T, "      .toEqual({ a: 1 });"),                       # a matcher on its own line (a multi-line expect)
    (T, "  .not.toHaveBeenCalled();"),
    (PY, "    assert got == 3, got"),
    (PY, "        self.assertEqual(a, b)"),
    (PY, "    with pytest.raises(ValueError):"),
    (PY, "    m.assert_called_once_with(1)"),
])
def test_TG2_a_removed_assertion_is_refused(tmp_path, monkeypatch, path, line):
    b = judged(tmp_path, monkeypatch, patch(path, minus=[line], plus=["    pass_through();"]))
    fails = prefire.check(b)
    got = guard(fails)
    assert len(got) == 1, fails
    assert got[0].startswith("TESTGUARD ❌ PREFIRE-TEST-GUARD-1 — the patch removes 1 assertion line(s), first `%s` "
                             "in the existing test %s" % (line.strip(), path))
    assert "(HX-3: an undeclared loosening)" in got[0] and "- GRANT `%s`" % path in got[0] and fails == got, "nothing else changes"
    assert "'- `%s` — MOVED: <old> → <new>, <why>'" % path in got[0], "the declared form is offered as the fix"


# ── TG-3 · a widened matcher is a removed assertion, said as widened ────────────────────────────────────────────────
@pytest.mark.parametrize("old,new", [
    ("expect(r).toEqual({ a: 1, b: 2 });", "expect(r).toMatchObject({ a: 1 });"),
    ("expect(fn).toHaveBeenCalledWith('x', 2);", "expect(fn).toHaveBeenCalledWith(expect.anything(), 2);"),
    ("expect(fn).toHaveBeenCalledTimes(1);", "expect(fn).toHaveBeenCalled();"),
    ("expect(v).toBe('ok');", "expect(v).toBeTruthy();"),
    ("expect(o).toEqual(full);", "expect(o).toEqual(expect.objectContaining({ id: 1 }));"),
])
def test_TG3_a_widened_matcher_is_refused_and_said(tmp_path, monkeypatch, old, new):
    got = guard(prefire.check(judged(tmp_path, monkeypatch, patch(T, minus=[old], plus=[new]))))
    assert len(got) == 1
    assert "removes 1 assertion line(s), first `%s`; widens a matcher, first `%s`" % (old, new) in got[0]


def test_TG3_a_new_loose_assertion_alone_is_an_addition(tmp_path, monkeypatch):
    b = judged(tmp_path, monkeypatch, patch(T, minus=["const a = 1;"], plus=["const a = 1;", "expect(a).toBeDefined();"]))
    assert prefire.testguard_findings(b) == [] and guard(prefire.check(b)) == []


# ── TG-4 · an added skip / todo / only / xfail, or a deleted test file, is refused ──────────────────────────────────
@pytest.mark.parametrize("path,line", [
    (T, "it.skip('works', () => {"), (T, "test.todo('later');"), (T, "xit('works', () => {"),
    (T, "describe.skipIf(ci)('suite', () => {"), (T, "it.only('this one', () => {"),
    (T, "describe.only('suite', () => {"), (T, "fit('focused', () => {"), (T, "test.fails('known', () => {"),
    (PY, "@pytest.mark.xfail(reason='flaky')"), (PY, "@pytest.mark.skip"), (PY, "    pytest.skip('later')"),
    (PY, "@unittest.skip('later')"), (PY, "        self.skipTest('later')"),
])
def test_TG4_an_added_skip_or_only_is_refused(tmp_path, monkeypatch, path, line):
    got = guard(prefire.check(judged(tmp_path, monkeypatch, patch(path, minus=["// old"], plus=[line]))))
    assert len(got) == 1 and "adds 1 skip / only line(s), first `%s`" % line.strip() in got[0]


def test_TG4_a_deleted_test_file_is_refused(tmp_path, monkeypatch):
    got = guard(prefire.check(judged(tmp_path, monkeypatch, patch(T, minus=["const a = 1;"], kind="deleted"))))
    assert len(got) == 1 and "the patch deletes it in the existing test %s" % T in got[0]


# ── TG-5 · a re-pin GRANT covering the file clears it; a 'not affected' line, a bare mention or an ungiven GRANT not ─
@pytest.mark.parametrize("rule8", [
    "- GRANT HX-G1 `%s` — toBe(1) → toBe(2): the count moves with the new row. %s" % (T, GO),
    "- GRANT `thing-1.test.ts` — re-pinned by file name. %s" % GO,
    "- GRANT `src/lib/x/__tests__/` — the folder's pins move. %s" % GO,
])
def test_TG5_a_repin_grant_clears_it(tmp_path, monkeypatch, rule8):
    b = judged(tmp_path, monkeypatch, patch(T, minus=["expect(a).toBe(1);"], plus=["expect(a).toBe(2);"]), rule8)
    assert prefire.testguard_named(T, b) is True
    assert guard(prefire.check(b)) == []


# ── TG-10 · a declared re-pin line naming the file clears it too (George 2026-12-14 20:09 ET "all recs") ─────────────
@pytest.mark.parametrize("rule8", [
    "`%s` — MOVED (one test): the 80-cut expects become the whole-line expects. Why: the cut was the defect." % T,
    "**Named grant K6-G1** (George 2026-12-12 16:43 ET — Dr K's rulings change pinned words): re-pins exactly — `%s`." % T,
    "Access pins that MOVE (stricter): `%s` :34 (toEqual → with the constraint). Nothing in them is loosened." % T,
    "- GRANT DM1-G1 `%s:175` — the over-match expect is dropped (no Granted line)." % T,
    "- `thing-1.test.ts` P2: the sha256 pin `576899bc…` → `2783c710…`; every other pin unchanged.",
    "- `%s`, `src/lib/x/__tests__/other-1.test.ts`: the fixtures carry the new reason; one K4-G1 comment line each." % T,
])
def test_TG10_a_declared_repin_line_clears_it(tmp_path, monkeypatch, rule8):
    b = judged(tmp_path, monkeypatch, patch(T, minus=["expect(a).toBe(1);"], plus=["x();"]), rule8)
    assert prefire.rule8_grants(b)[0] == [] or T not in prefire.rule8_grants(b)[0], "cover (b), not (a)"
    assert prefire.testguard_declared(T, b) == rule8.strip()
    assert prefire.testguard_named(T, b) is True
    assert guard(prefire.check(b)) == []


@pytest.mark.parametrize("rule8", [
    "- `%s` — not affected: ran unedited on the patched tree in the pinset leg" % T,
    "- `%s` — unchanged; the fixture → its new name." % T,                             # unchanged, said at the file
    "- `%s` — no assertion moves." % T,                                                 # a negated re-pin word
    "- `%s` — ran in the pinset leg (747 passed)." % T,                                 # a bare mention
    "- GRANT `%s` — re-pin. Granted: PENDING George's go" % T,                          # a GRANT not given
    "- `%s` — MOVED: toBe(1) → toBe(2); grant pending." % T,                            # a re-pin not given
    "- GRANT `src/lib/x/__tests__/other-1.test.ts` — another file. %s" % GO,            # covers another file
    "- `other-thing-1.test.ts` — MOVED: toBe(1) → toBe(2).",                            # another file's name
    "```\n- `%s` — MOVED: toBe(1) → toBe(2).\n```" % T,                               # inside a code fence
    "    - `%s` — MOVED: toBe(1) → toBe(2)." % T,                                       # an indented code block
])
def test_TG5_without_a_covering_grant_it_is_refused(tmp_path, monkeypatch, rule8):
    b = judged(tmp_path, monkeypatch, patch(T, minus=["expect(a).toBe(1);"], plus=["x();"]), rule8)
    assert prefire.testguard_named(T, b) is False
    got = guard(prefire.check(b))
    assert len(got) == 1 and "no re-pin under '## RULE #8' declares it (HX-3: an undeclared loosening)" in got[0]


def test_TG10_a_declared_line_outside_rule8_does_not_clear_it(tmp_path, monkeypatch):
    b = judged(tmp_path, monkeypatch, patch(T, minus=["expect(a).toBe(1);"], plus=["x();"]))
    b.write_text(b.read_text(encoding="utf-8") + "\n## Notes\n- `%s` — MOVED: toBe(1) → toBe(2).\n" % T,
                 encoding="utf-8")
    assert prefire.testguard_declared(T, b) is None and len(guard(prefire.check(b))) == 1


# ── TG-6 · not judged: a new test file, a moved assertion, a comment line, a non-test file, a skip kept ─────────────
@pytest.mark.parametrize("text", [
    patch(T, plus=["it.skip('new', () => {});", "expect(a).toBe(1);"], kind="added"),
    patch(T, minus=["  expect(a).toBe(1);"], plus=["expect(a).toBe(1);   "]),          # a move / re-indent
    patch(T, minus=["// expect(a).toBe(1);"], plus=["// reworded comment"]),
    patch("src/lib/x/thing.ts", minus=["assert(ok);"], plus=["it.skip('x')"]),          # not a test path
    patch(T, minus=["it.skip('old', () => {"], plus=["it.skip('old', () => {"]),         # a skip already there
    patch(T, minus=["await findByTestId('x', undefined, { timeout: 5000 });"],           # a harness edit, no assert
          plus=["await findByTestId('x');"]),
])
def test_TG6_not_judged(tmp_path, monkeypatch, text):
    b = judged(tmp_path, monkeypatch, text)
    assert prefire.testguard_findings(b) == []
    assert guard(prefire.check(b)) == []


# ── TG-7 · one refusal per file, every half said; PREFIRE_TESTGUARD=off skips it and report() says so ───────────────
def test_TG7_one_line_per_file_and_the_off_switch(tmp_path, monkeypatch, capsys):
    text = (patch(T, minus=["expect(a).toBe(1);", "expect(b).toBe(2);"], plus=["it.skip('x', () => {"])
            + patch(PY, minus=["assert x"], plus=["pass"]))
    b = judged(tmp_path, monkeypatch, text)
    got = guard(prefire.check(b))
    assert len(got) == 2
    assert "removes 2 assertion line(s), first `expect(a).toBe(1);`; adds 1 skip / only line(s)" in got[0]
    assert "in the existing test %s" % T in got[0] and "in the existing test %s" % PY in got[1]
    monkeypatch.setenv(prefire.TESTGUARD_ENV, "off")
    assert guard(prefire.check(b)) == []
    prefire.report(b)
    assert "PREFIRE_TESTGUARD=off — TESTGUARD (PREFIRE-TEST-GUARD-1" in capsys.readouterr().out


# ── TG-8 · a rename's old path counts as deleted ────────────────────────────────────────────────────────────────────
def test_TG8_a_rename_away_is_a_deletion(tmp_path, monkeypatch):
    text = ("diff --git a/%s b/src/lib/x/__tests__/renamed.test.ts\nsimilarity index 100%%\nrename from %s\n"
            "rename to src/lib/x/__tests__/renamed.test.ts\n" % (T, T))
    found = prefire.testguard_findings(judged(tmp_path, monkeypatch, text))
    assert [(p, k) for p, k, *_ in found] == [(T, "deleted")]


# ── TG-9 · the --draft check runs it too ────────────────────────────────────────────────────────────────────────────
def test_TG9_draft_check_runs_it(tmp_path, monkeypatch):
    b = judged(tmp_path, monkeypatch, patch(T, minus=["expect(a).toBe(1);"], plus=["x();"]))
    assert len(guard(prefire.check(b, draft=True))) == 1
