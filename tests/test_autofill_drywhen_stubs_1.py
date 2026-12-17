"""[AUTOFILL-DRYWHEN-1] [AUTOFILL-SCAN-ALL-1] [AUTOFILL-REASON-STUBS-1] [PREFIRE-REASON-STUB-1] [FINISH-STUB-HINT-1]
S7-CORE-87 (dream DR-2026-12-17-1 (a)/(b); George 2026-12-17 09:55 ET "yes to all five"; RA-3: only adds checks).
On 12-16 11 of 12 finisher routes went red at step 4 after their legs: DRYWHEN agent-gate lines (HMW1, TLR1, K9), 68
GUARD scan files unnamed (K9 — the SCAN pass saw 10 a pass), OPX-1 / ASK / SMOKE reasons (HMW1, PST1, PPS1). A scratch
git repo + temp repos.yaml for prefire's own DRYWHEN predicate; prefire.check / the PIN judge replaced where named.
  AD-1  a due DRYWHEN run whose matching test files the leg ran → its passing line in the DRY RUN block; prefire's own
        DRYWHEN judge then passes the brief (one predicate)
  AD-2  a matching file no leg ran → TO REVIEW naming it (the finisher reads the file name off the line); not written
  AD-3  a test file the patch adds that matches the pattern is a candidate too
  AD-4  a due run with no matching test file → a ✗ line, exit 1
  AD-5  a run already shown, or AUTOFILL_DRYWHEN=off → nothing written, nothing said
  AD-6  no DRY RUN block → a ✗ line; add_dry_lines places lines at the end of the first unfenced block
  AA-1  the SCAN pass names every GUARD file in one pass (12, past prefire's 10-line cap); the cap is restored after
  AA-2  check_all restores the cap when prefire.check raises
  ST-1  --stubs, no Operability section → the section with 5 TODO-REASON lines, before STOP; prefire's STUB refuses it
  ST-2  --stubs, a bare 'none new.' answer gets TODO-REASON; missing labels are added at the section's end
  ST-3  --stubs, an ask with no Rec gets 'Rec: TODO-REASON'; ask_lint refuses a stub Rec; filled, it is clean
  ST-4  --stubs, a SMOKE script → one P-4 stub line after the last P-line
  ST-5  without --stubs no stub; without --write nothing is written
  PS-1  prefire STUB: unfenced TODO-REASON refused (at the fire too); a fence or a `code span` cites it; off switch
  FH-1  the finisher's preview red on OPX-1 / ASK / SMOKE names the stub writer; on other classes it does not;
        STUB and OWNER are text classes
"""
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT))
import ask_lint  # noqa: E402
import brief_autofill as af  # noqa: E402
import finish_route as fr  # noqa: E402
import prefire  # noqa: E402
from tests.test_finish_route_1 import Fake, go  # noqa: E402

RUN = {"name": "agent-gate tests (agent-write-gate-1)", "pattern": r"agent-write-gate-1\b",
       "paths": ["src/lib/**", "src/daemon/**", "server/**"]}
GATE = "src/daemon/__tests__/agent-write-gate-1.test.ts"
NEW_GATE = "src/daemon/__tests__/agent-write-gate-1.extra.test.ts"


def git(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


def patch(*paths, added=()):
    out = "".join("diff --git a/%s b/%s\n--- a/%s\n+++ b/%s\n@@ -1,1 +1,1 @@\n-a\n+b\n" % (p, p, p, p) for p in paths)
    out += "".join("diff --git a/%s b/%s\nnew file mode 100644\n--- /dev/null\n+++ b/%s\n@@ -0,0 +1,1 @@\n+it('x')\n"
                   % (p, p, p) for p in added)
    return out


BRIEF = ("#!queue model=m effort=high repo=clinical-mp\n\n# T\n\n## Kanban: SCP_Kanban row 99991 X-1\n"
         "## Estimated runtime: 30-40 min\n\n## G-LINES\n- apply `~/_eos/p.patch`\n\n%s## DRY RUN (pasted)\n%s\n\n"
         "## STOP\n(a) x\n")


@pytest.fixture
def dw(tmp_path, monkeypatch):
    repo = tmp_path / "cmp"
    for p in ("src/lib/tasks/task-crud.ts", GATE, "src/lib/__tests__/other.test.ts"):
        (repo / p).parent.mkdir(parents=True, exist_ok=True)
        (repo / p).write_text("x\n")
    git(repo, "init", "-q", "-b", "main")
    git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "add", "-A")
    git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "base")
    cfg = tmp_path / "repos.yaml"

    def config(runs=(RUN,)):
        entry = {"project_dir": str(repo), "merge_target": "main"}
        if runs is not None:
            entry["dry_required_runs_when"] = list(runs)
        cfg.write_text(yaml.safe_dump({"repos": {"clinical-mp": entry}}))
    config()
    monkeypatch.setattr(prefire, "REPOS_CONFIG", cfg)
    monkeypatch.setenv("HOME", str(tmp_path))
    for v in ("PREFIRE_DRY_REQUIRED", "PREFIRE_AGENT_GATE_RUN", af.DRYWHEN_ENV, af.SCAN_ENV, prefire.STUB_ENV,
              "PREFIRE_OPEX", "ASK_LINT", "OWNER_READY"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setattr(prefire, "check", lambda f, enqueue=False: [])
    monkeypatch.setattr(af, "pin_hits", lambda b: ({}, []))
    (tmp_path / "_eos").mkdir()

    def brief(p=patch("src/lib/tasks/task-crud.ts"), dry="- GREEN: 3 passed", extra=""):
        (tmp_path / "_eos" / "p.patch").write_text(p)
        b = tmp_path / "b.md"
        b.write_text(BRIEF % (extra, dry))
        return b
    ran = tmp_path / "ran.txt"
    return brief, ran, config


def autofill(b, ran, *more):
    return af.main([str(b), "--ran", str(ran), "--leg", "pinset", "--result", "9 passed; 0 failed", *more])


def test_ad1_ran_run_is_written_and_prefire_passes(dw, capsys):
    brief, ran, _ = dw
    b = brief()
    assert len(prefire.dry_required_when_problems(b)) == 1
    ran.write_text(GATE + "\n")
    assert autofill(b, ran, "--write") == 0, capsys.readouterr().out
    text = b.read_text()
    line = ("- DRYWHEN `%s` (brief_autofill: %s ran unedited on the patched tree in the author's pinset leg): "
            "9 passed, 0 failed — exit 0" % (RUN["name"], GATE))
    assert line in text and text.index("- GREEN: 3 passed") < text.index(line) < text.index("## STOP")
    assert prefire.dry_required_when_problems(b) == []
    assert "DRYWHEN: 1 result line(s) written into the DRY RUN block" in capsys.readouterr().out


def test_ad2_unran_file_is_to_review(dw, capsys):
    brief, ran, _ = dw
    b = brief()
    ran.write_text("src/lib/__tests__/other.test.ts\n")
    assert autofill(b, ran, "--write") == 1
    out = capsys.readouterr().out
    review = [l for l in out.splitlines() if l.startswith("TO REVIEW: ")]
    assert review == ["TO REVIEW: %s — DRYWHEN `%s` is due (the patch changes src/lib/tasks/task-crud.ts) and no leg "
                      "ran it (run it unedited on the patched tree; never written for you)" % (GATE, RUN["name"])]
    assert review[0].split(" — ")[0][len("TO REVIEW: "):] == GATE          # as finish_route reads it
    assert "DRYWHEN `" not in b.read_text()


def test_ad3_patch_added_gate_test_is_a_candidate(dw, capsys):
    brief, ran, _ = dw
    b = brief(patch("src/lib/tasks/task-crud.ts", added=(NEW_GATE,)))
    ran.write_text(GATE + "\n")
    assert autofill(b, ran, "--write") == 1
    out = capsys.readouterr().out
    assert "TO REVIEW: %s — DRYWHEN" % NEW_GATE in out and "TO REVIEW: %s —" % GATE not in out
    ran.write_text("%s\n%s\n" % (GATE, NEW_GATE))
    assert autofill(b, ran, "--write") == 0
    assert "(brief_autofill: %s, %s ran unedited" % (NEW_GATE, GATE) in b.read_text()


def test_ad4_no_matching_test_file_is_red(dw, capsys):
    brief, ran, config = dw
    config((dict(RUN, pattern=r"no-such-gate\b"),))
    b = brief()
    ran.write_text(GATE + "\n")
    assert autofill(b, ran, "--write") == 1
    out = capsys.readouterr().out
    assert "✗ DRYWHEN `%s` is due (the patch changes src/lib/tasks/task-crud.ts) and no test file at clinical-mp " \
           "main or in the patch matches /no-such-gate\\b/" % RUN["name"] in out


def test_ad5_shown_or_off_is_untouched(dw, monkeypatch, capsys):
    brief, ran, _ = dw
    b = brief(dry="- `vitest run %s` → exit 0 (12 passed)" % GATE)
    before = b.read_text()
    ran.write_text("")
    assert autofill(b, ran, "--write") == 0
    assert b.read_text() == before and "DRYWHEN" not in capsys.readouterr().out
    b = brief()
    before = b.read_text()
    monkeypatch.setenv(af.DRYWHEN_ENV, "off")
    assert autofill(b, ran, "--write") == 0
    assert b.read_text() == before and "DRYWHEN" not in capsys.readouterr().out


def test_ad6_no_dry_block_and_add_dry_lines(dw, capsys):
    brief, ran, _ = dw
    b = brief()
    b.write_text(b.read_text().replace("## DRY RUN (pasted)\n", "## NOTES\n"))
    ran.write_text(GATE + "\n")
    assert autofill(b, ran, "--write") == 1
    assert "✗ DRYWHEN runs ran, but the brief has no '## DRY RUN (pasted)' block" in capsys.readouterr().out
    t = "# T\n## DRY RUN (pasted)\n- a\n### sub\n- b\n\n\n## STOP\nx\n"
    assert af.add_dry_lines(t, ["- new"]) == "# T\n## DRY RUN (pasted)\n- a\n### sub\n- b\n- new\n\n\n## STOP\nx\n"
    fenced = "```\n## DRY RUN (pasted)\n```\n## DRY RUN (pasted)\n- a\n"
    assert af.add_dry_lines(fenced, ["- new"]) == fenced + "- new\n"
    assert af.add_dry_lines("# T\n## STOP\n", ["- new"]) is None


GUARD = ("GUARD ❌ PREFIRE-PIN-GREP-SCAN-CALLS — tests/test_g%02d.py reads source text and walks scripts, covering "
         "scripts/x.py: run it on the patched tree and name it in '## DRY RUN (pasted)' (dream DR-2026-12-14-1)")


def capped_check(seen):
    def check(f, enqueue=False):
        seen.append(prefire._PIN_ALL[0])
        lines = [GUARD % i for i in range(12)]
        if prefire._PIN_ALL[0]:
            return lines
        return lines[:10] + ["GUARD ❌ PREFIRE-PIN-GREP-SCAN-CALLS — (+2 more test file(s) the same way; `python3 "
                             "prefire.py --pins <brief>` lists every one)"]
    return check


def test_aa1_scan_pass_names_every_guard_file(dw, monkeypatch, capsys):
    brief, ran, _ = dw
    b = brief(p=patch("src/components/Card.tsx"))
    ran.write_text("\n".join("tests/test_g%02d.py" % i for i in range(12)))
    seen = []
    monkeypatch.setattr(prefire, "check", capped_check(seen))
    autofill(b, ran, "--write")
    text = b.read_text()
    for i in range(12):
        assert "- `tests/test_g%02d.py` — not affected: ran unedited on the patched tree in the author's pinset leg" % i \
            in text
    assert "SCAN: 12 RULE #8 line(s)" in capsys.readouterr().out
    assert seen[0] is True and seen[-1] is False and prefire._PIN_ALL[0] is False


def test_aa2_check_all_restores_the_cap(monkeypatch):
    def boom(f, enqueue=False):
        assert prefire._PIN_ALL[0] is True
        raise RuntimeError("x")
    monkeypatch.setattr(prefire, "check", boom)
    with pytest.raises(RuntimeError):
        af.check_all(Path("b.md"))
    assert prefire._PIN_ALL[0] is False


def test_st1_missing_operability_section(dw, capsys):
    brief, ran, _ = dw
    b = brief(p=patch("src/components/Card.tsx"))
    ran.write_text("")
    assert not prefire.check_operability(b).ok
    autofill(b, ran, "--stubs", "--write")
    text = b.read_text()
    assert text.index("## Operability & safety") < text.index("## DRY RUN") < text.index("## STOP")
    assert text.count("TODO-REASON") == 5 and set(prefire.operability_answers(b)) == set(prefire.OPEX_LABELS)
    out = capsys.readouterr().out
    assert "OPX-1: '## Operability & safety' with 5 TODO-REASON line(s)" in out
    assert "STUB: fill each TODO-REASON in place" in out
    stub = prefire.stub_problems(b)
    assert len(stub) == 1 and stub[0].startswith("STUB ❌ PREFIRE-REASON-STUB — 5 line(s) still hold a TODO-REASON")
    filled = b.read_text().replace("TODO-REASON", "the report already names each step")
    b.write_text(filled)
    assert prefire.stub_problems(b) == [] and prefire.check_operability(b).ok


def test_st2_bare_answer_and_missing_labels(dw):
    brief, ran, _ = dw
    opx = ("## Operability & safety\n- **Telemetry:** none new.\n- **Rollback / kill switch:** git revert of the "
           "route commit\n\n")
    b = brief(p=patch("src/components/Card.tsx"), extra=opx)
    ran.write_text("")
    autofill(b, ran, "--stubs", "--write")
    text = b.read_text()
    assert "- **Telemetry:** none new. — TODO-REASON (>= 3 words of reason)" in text
    assert "- **Rollback / kill switch:** git revert of the route commit\n- **Failure mode + degraded path:** " \
           "TODO-REASON" in text
    assert "Agent permissions (Rule of Two):** TODO-REASON" in text and "PHI & protected paths:** TODO-REASON" in text
    assert text.count("## Operability & safety") == 1


def test_st3_ask_without_rec_gets_a_stub(dw):
    brief, ran, _ = dw
    asks = "## OPEN ITEMS\n1. Keep the drop-in off until George's go.\n2. Three briefs. Rec: keep — one feature area.\n\n"
    b = brief(p=patch("src/components/Card.tsx"), extra=asks)
    ran.write_text("")
    autofill(b, ran, "--stubs", "--write")
    text = b.read_text()
    assert "1. Keep the drop-in off until George's go. Rec: TODO-REASON\n" in text
    assert "2. Three briefs. Rec: keep — one feature area.\n" in text
    bad = ask_lint.problems(text, "b.md")
    assert len(bad) == 1 and "`Rec:` holds a TODO-REASON stub" in bad[0]
    good = text.replace("Rec: TODO-REASON", "Rec: keep it off — the go is George's alone")
    assert ask_lint.problems(good, "b.md") == []


def test_st4_smoke_p4_stub(dw, monkeypatch):
    brief, ran, _ = dw
    preds = "## PREDICATES\n- **P-1:** pytest x → 3 passed\n- **P-4:** `git diff --stat main` → only ALLOWED\n\n"
    b = brief(p=patch("src/components/Card.tsx"), extra=preds)
    ran.write_text("")
    monkeypatch.setattr(prefire, "smoke_problems", lambda f: [
        "SMOKE ❌ `scripts/apply-x.ts` talks to a live store (MedplumClient) and no '- **P-4:**' line runs it with "
        "--dry-run against synthetic :8103 — (PREFIRE-SCRIPT-SMOKE-1)"])
    autofill(b, ran, "--stubs", "--write")
    text = b.read_text()
    stub = "- **P-4:** `apply-x.ts --dry-run` against synthetic :8103 — TODO-REASON (paste the run's result line)"
    assert stub in text and text.index("`git diff --stat main`") < text.index(stub) < text.index("## DRY RUN")


def test_st5_opt_in_and_no_write(dw):
    brief, ran, _ = dw
    b = brief(p=patch("src/components/Card.tsx"))
    ran.write_text("")
    before = b.read_text()
    autofill(b, ran, "--write")
    assert "TODO-REASON" not in b.read_text()
    b.write_text(before)
    autofill(b, ran, "--stubs")
    assert b.read_text() == before


def test_ps1_prefire_stub(tmp_path, monkeypatch):
    monkeypatch.delenv(prefire.STUB_ENV, raising=False)
    b = tmp_path / "b.md"
    b.write_text("# T\n- Telemetry: TODO-REASON\n```\nTODO-REASON in a fence\n```\n- cites `TODO-REASON` only\n")
    got = prefire.stub_problems(b)
    assert len(got) == 1 and "1 line(s)" in got[0] and 'line 2 "- Telemetry: TODO-REASON"' in got[0]
    assert prefire.draft_class(got[0]) == "STUB" and fr.problem_class(got[0]) == "STUB"
    assert got[0] in prefire.check(b)                                 # at the fire too, not only the enqueue
    b.write_text("# T\n" + "".join("- x%d: TODO-REASON\n" % i for i in range(6)))
    assert "(+2 more)" in prefire.stub_problems(b)[0]
    monkeypatch.setenv(prefire.STUB_ENV, "off")
    assert prefire.stub_problems(b) == []


def finisher_world(tmp_path, preview_out):
    from tests.test_finish_route_1 import DRAFT, ROW
    import json
    (tmp_path / "orch" / "queue" / "done").mkdir(parents=True)
    (tmp_path / "briefs").mkdir()
    (tmp_path / "draft.md").write_text(DRAFT)
    rows = []
    for i in (1, 2):
        p = tmp_path / ("row-%d.txt" % i)
        p.write_text(ROW.replace("{N}", str(i)))
        rows.append(str(p))
    spec = {"brief": "00000t1-x.md", "draft": str(tmp_path / "draft.md"), "rows": rows,
            "patch": "~/_eos/sx/patches/own.patch", "briefs_dir": str(tmp_path / "briefs"), "by": "test",
            "work": str(tmp_path / "work"), "orch_dir": str(tmp_path / "orch"), "repo_dir": str(tmp_path / "repo"),
            "kanban_dir": str(tmp_path / "k"), "legs": [], "preview": True}
    (tmp_path / "spec.json").write_text(json.dumps(spec))
    env = Fake()
    env.h["preview"] = (1, preview_out)
    return env


def test_fh1_preview_red_names_the_stub_writer(tmp_path, monkeypatch):
    monkeypatch.setenv("FINISH_STAGES", "off")
    for c in ("STUB", "OWNER", "OPX-1", "ASK", "SMOKE"):
        assert c in fr.PREVIEW_TEXT
    env = finisher_world(tmp_path, "=== b: DRAFT ⛔ 2 problem(s) — OPX-1 1, A2 1\n  • OPX-1 ❌ OPERABILITY — x\n"
                                    "  • A2 SIZING — y\n")
    rc, out = go(tmp_path, env)
    assert rc == 1 and "✗ step 0 preview: 2 problem(s)" in out
    assert "→ `python3 scripts/brief_autofill.py %s --stubs --write` writes a TODO-REASON stub" % (tmp_path / "draft.md") \
        in out
    assert out.index("→ `python3 scripts/brief_autofill.py") < out.index("✗ step 0 preview")
    tmp2 = tmp_path / "two"
    tmp2.mkdir()
    env2 = finisher_world(tmp2, "=== b: DRAFT ⛔ 1 problem(s) — A2 1\n  • A2 SIZING — y\n")
    rc, out = go(tmp2, env2)
    assert rc == 1 and "--stubs" not in out
