# filename: tests/test_cause_lint_1.py
"""CAUSE-LABEL-LINT-1 — `scripts/cause_lint.py`: a cause stated in a report line carries `Measured:` or `Hypothesis:`;
a fix or ask resting only on a Hypothesis is said. Report-only (rule #3; STATUS-TRUTH remainder). Scratch files only.
  CL-1  an unlabelled cause line is a CAUSE finding; Measured: / Hypothesis: / "Measured cause:" / "Measured —" label it
  CL-2  because / due to is a cause only when its own sentence names a problem before it
  CL-3  headings, table rows, quotes, fenced code, backtick and quoted text are not read
  CL-4  HYPO: a Hypothesis with a fix / ask marker and no Measured
  CL-5  the CLI: exit 0 with findings (report-only), --strict 1, unreadable / no file 2, CAUSE_LINT=off
  CL-6  --json lists the findings
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import cause_lint as cl  # noqa: E402


def kinds(text):
    return [(n, k) for n, k, _ in cl.findings(text)]


def test_cl1_label():
    assert kinds("- 10:51 dry #1 red cause: my new helper shadowed an old one") == [(1, "CAUSE")]
    for lab in ("Measured: ", "Hypothesis: ", "Measured cause: ", "CAUSE Measured — ", "**Measured:** "):
        assert kinds("- 10:51 dry #1 red cause: %smy new helper shadowed an old one" % lab) == [], lab


def test_cl2_because_needs_a_problem_in_its_sentence():
    assert kinds("The gate failed because the path is absent.") == [(1, "CAUSE")]
    assert kinds("The route stalled due to a held lock.") == [(1, "CAUSE")]
    assert kinds("No restart is needed, because nothing in the fire path changed.") == []
    assert kinds("A flake was seen. I fixed it, because P6 needs a green suite.") == []
    assert kinds("The likely cause: a stale tree; GREEN after.") == []        # a cause phrase, but no problem named
    assert kinds("The likely cause of the red: a stale tree.") == [(1, "CAUSE")]


def test_cl3_not_read():
    text = ("# The red failed because of X\n"
            "| row | failed because of X |\n"
            "> it failed because of X\n"
            "```\n"
            "it failed because of X\n"
            "```\n"
            "- the note says `failed because of X` and \"red because of Y\"\n")
    assert kinds(text) == []


def test_cl4_hypo():
    assert kinds("- Hypothesis: the cache is stale. Rec: re-cut the route at main.") == [(1, "HYPO")]
    assert kinds("- Hypothesis: stale cache; author a fix brief now") == [(1, "HYPO")]
    assert kinds("- Hypothesis: the cache is stale. Measured: 3 of 3 runs. Rec: re-cut.") == []
    assert kinds("- Hypothesis: the cache is stale; measuring next.") == []


def test_cl5_cli(tmp_path, monkeypatch, capsys):
    bad = tmp_path / "lane-log.md"
    bad.write_text("- 10:00 the leg failed because the tree was stale\n- Hypothesis: x. Rec: fix it by y\n")
    good = tmp_path / "good.md"
    good.write_text("- 10:00 Measured: the leg failed because the tree was stale\n")
    monkeypatch.delenv("CAUSE_LINT", raising=False)
    assert cl.main([str(bad)]) == 0
    out = capsys.readouterr().out
    assert "CAUSE ⚠ %s:1" % bad in out and "HYPO ⚠ %s:2" % bad in out
    assert "cause_lint: 1 unlabelled cause line(s), 1 hypothesis-only fix/ask line(s) in 1 file(s) (report-only)" in out
    assert cl.main([str(bad), "--strict"]) == 1
    assert cl.main([str(good), "--strict"]) == 0
    assert cl.main([str(tmp_path / "missing.md")]) == 2
    assert cl.main([]) == 2
    capsys.readouterr()
    monkeypatch.setenv("CAUSE_LINT", "off")
    assert cl.main([str(bad), "--strict"]) == 0 and "cause lint off" in capsys.readouterr().out


def test_cl6_json(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("CAUSE_LINT", raising=False)
    f = tmp_path / "s.md"
    f.write_text("ok line\n- the nightly went red because a port was taken\n")
    assert cl.main([str(f), "--json"]) == 0
    body = capsys.readouterr().out.rsplit("\ncause_lint:", 1)[0]
    assert json.loads(body) == [{"file": str(f), "line": 2, "kind": "CAUSE",
                                 "text": "- the nightly went red because a port was taken"}]
