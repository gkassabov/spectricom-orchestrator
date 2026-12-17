"""[PREFIRE-UI-FLOW-T1-DRIVER-1] L-848 (clinical-mp f0720a86, K4 c 2026-12-12, made a proposal's Dismiss two-step; the
pilot T1 driver still pressed Dismiss once and the pilot refresh rolled back 4x 12-14..12-16 until PPS1 orchestrator
933cd20); George 2026-12-16 21:41 ET "agree with all recs"; RA-3 (a change that only adds a refusal).

At enqueue prefire derives the words and selectors the pilot T1 journey (scripts/pilot_t1.py, read by ast) hands its
browser driver (scripts/pilot_t1_driver.mjs), per STEPS step, and refuses READY a brief whose patch adds or removes a
non-test source line holding one — unless a '## T1 driver:' line names one of the hit steps or says "no T1 step
touched". A 'T1WATCH ⚠' warn line names every hit either way.
  T1-1  terms derived per step: op dicts' text / label / sel (testid, has-text), helpers the step calls, module op tables
        it reads, and the driver ops it issues (their testids, prefixes, button-name lists); never an uncalled helper or
        a template part
  T1-2  a words-file change to a watched label (the K4 c shape) ⇒ "T1WATCH ⚠ …" + "Refused READY" naming the step
  T1-3  '## T1 driver: sign — …' ⇒ no problem; the ⚠ warn line is said with the line's text
  T1-4  '## T1 driver: no T1 step touched — …' ⇒ no problem
  T1-5  a '## T1 driver:' line naming only a step the patch does not hit ⇒ still refused
  T1-6  a short term counts only quoted or between JSX tags; a test file and a non-source file are not read
  T1-7  a prefix testid (`sign-proposal-${id}`) and a removed line hit too
  T1-8  min_chars and no-letter terms are not watched
  T1-9  fails closed (journey unreadable, malformed key); PREFIRE_T1_DRIVER_WATCH=off skips; no patch ⇒ not judged, said
  T1-10 check() runs it only with enqueue=True
  T1-11 the shipped config and the shipped journey + driver: the K4 c words are watched on the sign step
"""
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import prefire  # noqa: E402

JOURNEY = '''
STEPS = ["request", "sign"]
SIGN_SEL = '[data-testid="encounter-sign-button"]'
REASON = "Reason for dismissing"
FORMS = {"F": [{"op": "check", "label": "Missed 3+ doses"}, {"op": "check", "label": "Add"},
               {"op": "check", "label": "5-6"}]}


class Journey:
    def request(self):
        self.do({"op": "click", "text": "Ask to join the programme"})
        for op in FORMS["F"]:
            self.do(op)

    def sign(self):
        self.do({"op": "click", "text": "Sign and submit →"})
        self.answer()

    def answer(self):
        self.do({"op": "click", "text": "Dismiss", "within": row})
        self.do({"op": "fill", "label": REASON})
        self.do({"op": "waitsel", "sel": SIGN_SEL + ":not([disabled])"})
        self.do({"op": "confirmloop"})
        self.do({"op": "signstate"})
        self.do({"op": "check", "sel": 'div:has-text("Download visit summary (PDF)")'})

    def never_called(self):
        self.do({"op": "click", "text": "Never called"})
'''
DRIVER = """
async function run(c) {
  switch (c.op) {
    case 'click': { return 1; }
    case 'confirmloop': {
      for (const name of ['Confirm', 'Remove']) { }
      return 2;
    }
    case 'signstate': return q('[data-testid="sign-icd-warning"]') + all('[data-testid^="sign-proposal-"]') + q(`[data-testid="${id}"]`);
    case 'unused': return q('[data-testid="never-issued"]');
  }
}
"""


def patch(path: str, plus: list = (), minus: list = ()) -> str:
    body = "".join(" ctx\n" for _ in range(1)) + "".join("-%s\n" % m for m in minus) + "".join("+%s\n" % p for p in plus)
    return f"diff --git a/{path} b/{path}\n--- a/{path}\n+++ b/{path}\n@@ -1,{1 + len(minus)} +1,{1 + len(plus)} @@\n{body}"


WORDS = patch("src/components/encounter-compose/proposal-dismiss-words.json",
              plus=['  "dismiss": "Dismiss",', '  "confirm": "Confirm dismiss",'])


@pytest.fixture
def tw(tmp_path, monkeypatch):
    orch = tmp_path / "orch"
    (orch / "scripts").mkdir(parents=True)
    (orch / "scripts" / "pilot_t1.py").write_text(JOURNEY)
    (orch / "scripts" / "pilot_t1_driver.mjs").write_text(DRIVER)
    monkeypatch.setattr(prefire, "ORCH_ROOT", orch)
    prefire._t1_cache.clear()
    cfg = tmp_path / "repos.yaml"

    def config(watch={"journey": "scripts/pilot_t1.py", "driver": "scripts/pilot_t1_driver.mjs", "min_chars": 4}):
        entry = {"project_dir": str(tmp_path / "cmp"), "merge_target": "main"}
        if watch is not None:
            entry["t1_driver_watch"] = watch
        cfg.write_text(yaml.safe_dump({"repos": {"clinical-mp": entry}}))
    config()
    monkeypatch.setattr(prefire, "REPOS_CONFIG", cfg)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("PREFIRE_T1_DRIVER_WATCH", raising=False)
    (tmp_path / "_eos").mkdir()
    n = [0]

    def brief(text: str, t1: str = "") -> Path:
        n[0] += 1
        pp = tmp_path / "_eos" / f"p{n[0]}.patch"
        pp.write_text(text)
        b = tmp_path / f"b{n[0]}.md"
        b.write_text(f"#!queue model=m effort=high repo=clinical-mp\n\n# T\n{t1}\n## G-LINES\n- apply `~/_eos/p{n[0]}.patch`\n"
                     f"\n## DRY RUN (pasted)\n- nothing\n")
        return b
    return brief, config, orch


def test_t1_1_terms_derived_per_step(tw):
    _, _, orch = tw
    terms = prefire.t1_watch_terms(orch / "scripts" / "pilot_t1.py", orch / "scripts" / "pilot_t1_driver.mjs")
    steps = {t: sorted(e["steps"]) for t, e in terms.items()}
    print("[T1-1]", steps)
    assert steps["Ask to join the programme"] == ["request"] and steps["Missed 3+ doses"] == ["request"]
    for t in ("Sign and submit", "Dismiss", "Reason for dismissing", "encounter-sign-button", "Confirm", "Remove",
              "sign-icd-warning", "sign-proposal-", "Download visit summary (PDF)"):
        assert steps.get(t) == ["sign"], (t, steps)
    assert terms["sign-proposal-"]["prefix"] and not terms["sign-icd-warning"]["prefix"]
    assert "Never called" not in terms and "never-issued" not in terms
    assert not any("$" in t or "{" in t for t in terms)


def test_t1_2_watched_label_change_refuses(tw):
    brief, _, _ = tw
    problems, said = prefire.t1_driver_judge(brief(WORDS))
    print("[T1-2]", problems)
    assert said is None and len(problems) == 1
    p = problems[0]
    assert p.startswith("T1WATCH ⚠ PREFIRE-UI-FLOW-T1-DRIVER") and "Refused READY" in p
    assert "'Dismiss' (sign)" in p and "'Confirm dismiss'" not in p and "one of: sign" in p
    assert "proposal-dismiss-words.json" in p


def test_t1_3_t1_driver_line_naming_the_step(tw):
    brief, _, _ = tw
    problems, said = prefire.t1_driver_judge(brief(WORDS, "## T1 driver: sign — answer_proposals presses the two-step Dismiss\n"))
    assert problems == [], problems
    assert said.startswith("T1WATCH ⚠") and "'Dismiss' (sign)" in said and "answer_proposals" in said


def test_t1_4_no_step_touched(tw):
    brief, _, _ = tw
    problems, said = prefire.t1_driver_judge(brief(WORDS, "## T1 driver: no T1 step touched — the button keeps its name\n"))
    assert problems == [] and "no T1 step touched" in said


def test_t1_5_wrong_step_still_refused(tw):
    brief, _, _ = tw
    problems, _ = prefire.t1_driver_judge(brief(WORDS, "## T1 driver: request\n"))
    assert len(problems) == 1 and "Refused READY" in problems[0]


def test_t1_6_short_terms_quoted_only_and_sources_only(tw):
    brief, _, _ = tw
    code = patch("src/pages/x/FinalizePage.tsx", plus=["  const onDismiss = () => Dismiss;", "  handleProposalDismiss();"])
    assert prefire.t1_driver_judge(brief(code)) == ([], None)
    jsx = patch("src/pages/x/FinalizePage.tsx", plus=["        <Button>Dismiss</Button>"])
    assert prefire.t1_driver_judge(brief(jsx))[0], "JSX text between tags is a hit"
    test = patch("src/pages/x/__tests__/Finalize.test.tsx", plus=["  click('Dismiss');"])
    doc = patch("docs/flows.md", plus=["- 'Dismiss' opens a reason"])
    assert prefire.t1_driver_judge(brief(test + doc)) == ([], None)


def test_t1_7_prefix_testid_and_removed_line(tw):
    brief, _, _ = tw
    pre = patch("src/pages/x/FinalizeBottomBar.tsx", plus=["  <div data-testid={`sign-proposal-${p.id}`}>"])
    p, _ = prefire.t1_driver_judge(brief(pre))
    assert p and "'sign-proposal-' (sign)" in p[0]
    gone = patch("src/pages/x/FinalizeBottomBar.tsx", minus=["          Sign and submit →"])
    p2, _ = prefire.t1_driver_judge(brief(gone))
    assert p2 and "'Sign and submit' (sign)" in p2[0]


def test_t1_8_min_chars_and_no_letter_terms(tw):
    brief, config, _ = tw
    short = patch("src/pages/x/Intake.tsx", plus=["  label: 'Add',", "  label: '5-6',"])
    assert prefire.t1_driver_judge(brief(short)) == ([], None)
    config({"journey": "scripts/pilot_t1.py", "driver": "scripts/pilot_t1_driver.mjs", "min_chars": 3})
    p, _ = prefire.t1_driver_judge(brief(short))
    assert p and "'Add' (request)" in p[0] and "'5-6'" not in p[0]


def test_t1_9_fails_closed_off_and_no_patch(tw, monkeypatch, tmp_path):
    brief, config, orch = tw
    config({"journey": "scripts/missing.py", "driver": "scripts/pilot_t1_driver.mjs", "min_chars": 4})
    p, _ = prefire.t1_driver_judge(brief(WORDS))
    assert len(p) == 1 and "fails closed" in p[0] and "missing.py" in p[0], p
    config({"journey": "scripts/pilot_t1.py"})
    p, _ = prefire.t1_driver_judge(brief(WORDS))
    assert len(p) == 1 and "fails closed" in p[0]
    config()
    monkeypatch.setenv("PREFIRE_T1_DRIVER_WATCH", "off")
    assert prefire.t1_driver_judge(brief(WORDS)) == ([], None)
    monkeypatch.delenv("PREFIRE_T1_DRIVER_WATCH")
    b = tmp_path / "nopatch.md"
    b.write_text("#!queue model=m effort=high repo=clinical-mp\n\n# T\n")
    p, said = prefire.t1_driver_judge(b)
    assert p == [] and "not judged" in said
    config(None)
    assert prefire.t1_driver_judge(brief(WORDS)) == ([], None)


def test_t1_10_check_runs_it_only_at_enqueue(tw, monkeypatch):
    brief, _, _ = tw
    b = brief(WORDS)
    monkeypatch.setattr(prefire, "t1_driver_judge", lambda f: (["T1WATCH ⚠ sentinel"], None))
    assert "T1WATCH ⚠ sentinel" not in prefire.check(b)
    assert "T1WATCH ⚠ sentinel" in prefire.check(b, enqueue=True)


def test_t1_11_shipped_config_and_journey(tw, monkeypatch):
    brief, _, _ = tw
    repos = yaml.safe_load((ROOT / "config" / "repos.yaml").read_text())["repos"]
    watch = repos["clinical-mp"]["t1_driver_watch"]
    assert watch == {"journey": "scripts/pilot_t1.py", "driver": "scripts/pilot_t1_driver.mjs", "min_chars": 4}
    assert "t1_driver_watch" not in (repos.get("orchestrator") or {})
    terms = prefire.t1_watch_terms(ROOT / watch["journey"], ROOT / watch["driver"])
    for t in ("Dismiss", "Confirm dismiss", "Reason for dismissing", "sign-icd-warning", "Sign and submit",
              "encounter-sign-button"):
        assert "sign" in terms[t]["steps"], (t, terms.get(t))
    assert "booking" in terms["Approve & book"]["steps"]
    monkeypatch.setattr(prefire, "ORCH_ROOT", ROOT)
    prefire._t1_cache.clear()
    p, _ = prefire.t1_driver_judge(brief(WORDS))
    assert p and "'Confirm dismiss' (sign)" in p[0] and "'Dismiss' (sign)" in p[0]
