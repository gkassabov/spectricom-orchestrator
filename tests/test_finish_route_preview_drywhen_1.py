"""[FINISH-PREVIEW-1] [FINISH-DRYWHEN-AUTOLEG-1] [FINISH-DRAFT-ALL-1] S7-CORE-87 (dream DR-2026-12-17-1; RA-3: only
adds checks). On 12-16 11 of 12 routes went red at the finisher's step 4 after their legs had run (26 finisher reds):
OPX-1 / ASK-LINT reasons and a SMOKE P-4 line no leg can fix, DRYWHEN runs the legs did not show, and the ✗ line named
only the first six problems. A fake world (no real leg, prefire, kanban_write or queue_daemon) for the finisher; temp
repos.yaml / briefs / patches for prefire's one DRYWHEN predicate.
  FP-1  spec preview: prefire --draft runs on the work copy BEFORE any leg; a text-class problem is a step-0 red
        saying every such line; no leg runs
  FP-2  preview with only leg-class lines (DRY, DRYWHEN, PIN): listed for the legs, not a red; the route finishes
  FP-3  --preview alone: step 0 only — no leg, autofill, mint or enqueue; "preview PASS" staged
  FP-4  FINISH_PREVIEW=off skips step 0, said
  FP-5  a preview with no prefire report is a red
  FP-6  no preview in the spec: no preview call (as before)
  FP-7  helpers: problem_class / preview_split / class_counts
  DW-1  run_leg: a due DRYWHEN run not shown is run on the matching test files only; its result line is written into
        the DRY RUN block of the enqueued brief and the files join the ran list
  DW-2  a due run already shown, or no due run: no ls-files, no run
  DW-3  a due run with no matching test file is a step-2 red; nothing minted
  DW-4  a failing run_leg is a step-2 red naming the run
  DW-5  a DRYWHEN config error from prefire is a step-2 red
  DW-6  no run_leg in the spec: prefire --drywhen-due is never asked (as before)
  DW-7  with_dry_lines: end of the first unfenced DRY RUN block, before the next # / ## heading; ### stays inside;
        no block → None
  PR-1  prefire.dry_required_when_due: due / shown / problems / errors; dry_required_when_problems == its problems
  PR-2  the finisher's written line satisfies prefire's own DRYWHEN judge (one predicate)
  PR-3  prefire.py --drywhen-due prints the JSON and exits 0 (1 on a config error, 2 on usage)
  DA-1  a step-4 red says every problem line and the full report path; the ✗ line is as before
  DA-2  a step-7 red says every problem line too
"""
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT))
import finish_route as fr  # noqa: E402
import prefire  # noqa: E402

SHA = "cd" * 32
DRAFT = """#!queue repo=orchestrator model=claude-opus-5-5
# Toni Batch — TEST
## Repo: orchestrator
## Kanban: {ROW1}
## Estimated runtime: 30-45 min
## DRY RUN (pasted)
- patch `~/_eos/sx/patches/own.patch` sha256 `{SHA}` at `{BASE7}`
- GREEN: {LEG:green}

## STOP
(a) x
"""
ROW = "| NEW | `X-1` (test; sha {SHA8}) | what | `~/_eos/sx/briefs/00000t2-x.md` | READY (dry {LEG:green}) | m | t |\n"
CLEAN = "=== b: DRAFT ✅ ready to mint — 0 problems; 1 expected before mint (A1 1)"
DUE = {"name": "agent-gate tests (agent-write-gate-1)", "pattern": r"agent-write-gate-1\b",
       "why": ["src/lib/tasks/task-crud.ts"], "shown": False}
LISTING = "src/lib/a.ts\nsrc/daemon/__tests__/agent-write-gate-1.test.ts\nsrc/daemon/agent-write-gate-1.ts\n" \
          "src/daemon/__tests__/agent-write-gate-10.test.ts\ntests/test_x.py\n"


class Fake(fr.Env):
    """A fake world on a fake clock. `h[kind]` answers a run: a (rc, out) or a callable(argv) -> (rc, out)."""

    def __init__(self):
        self.t = 2_000_000.0
        self.calls = []
        self.sleeps = []
        self.bump = 0.0
        self.h = {"leg": (0, "5 passed in 0.1s"), "sha": (0, SHA + "  own.patch"), "git": (0, "e" * 40 + "\n"),
                  "apply-check": (0, ""), "autofill": (1, "· DRAFT ✅\nNOT ready — 1 item(s) left"),
                  "draft": (0, CLEAN), "preview": (0, CLEAN), "mint": self.mint,
                  "prefire-enqueue": (0, "ALL PASS"), "enqueue": (0, '{"ok": true}'),
                  "drywhen-due": (0, json.dumps({"due": [], "problems": [], "errors": []})),
                  "ls-files": (0, LISTING), "drywhen-leg": (0, "Tests  12 passed (12)")}
        self.minted = 0

    def mint(self, argv):
        self.bump = self.t
        self.minted += 1
        return 0, "ok SCP_Kanban_v0-9: row(s) 1900 minted READY after the highest row"

    def run(self, kind, argv, cwd=None, timeout=None, log=None):
        self.calls.append((kind, argv, self.t))
        h = self.h[kind]
        rc, out = h(argv) if callable(h) else h
        if log:
            log.parent.mkdir(parents=True, exist_ok=True)
            log.write_text(out)
        return rc, out

    def now(self):
        return self.t

    def sleep(self, s):
        self.sleeps.append(s)
        self.t += s

    def status(self, orch):
        return {"current_batch": None}

    def enqueued(self, orch):
        return {}

    def newest_bump(self, kdir):
        return self.bump

    def is_file(self, path):
        return True

    def exists(self, path):
        return False

    def kinds(self):
        return [k for k, _, _ in self.calls]


@pytest.fixture
def w(tmp_path, monkeypatch):
    monkeypatch.delenv("FINISH_PREVIEW", raising=False)
    monkeypatch.setenv("FINISH_STAGES", "off")
    (tmp_path / "orch" / "queue" / "done").mkdir(parents=True)
    (tmp_path / "briefs").mkdir()
    (tmp_path / "draft.md").write_text(DRAFT)
    (tmp_path / "row-1.txt").write_text(ROW)
    (tmp_path / "ran.txt").write_text("tests/test_a.py\n")
    spec = {"brief": "00000t2-x.md", "draft": str(tmp_path / "draft.md"), "rows": [str(tmp_path / "row-1.txt")],
            "patch": "~/_eos/sx/patches/own.patch", "briefs_dir": str(tmp_path / "briefs"), "by": "test",
            "work": str(tmp_path / "work"), "orch_dir": str(tmp_path / "orch"), "repo_dir": str(tmp_path / "repo"),
            "kanban_dir": str(tmp_path / "k"), "ran": str(tmp_path / "ran.txt"),
            "legs": [{"name": "red", "cmd": "false", "expect": "fail"}, {"name": "green", "cmd": "true"},
                     {"name": "pinset", "cmd": "true"}]}
    (tmp_path / "spec.json").write_text(json.dumps(spec))
    env = Fake()
    env.h["leg"] = lambda argv: (1, "3 failed in 0.1s") if argv[2] == "false" else (0, "5 passed in 0.1s")
    return tmp_path, env


def go(tmp_path, env, *args, **spec_over):
    s = json.loads((tmp_path / "spec.json").read_text())
    s.update(spec_over)
    (tmp_path / "spec.json").write_text(json.dumps(s))
    out = []
    spec = fr.load_spec(tmp_path / "spec.json")
    rc = fr.Finisher(spec, env, dry="--dry" in args, no_legs="--no-legs" in args, rows=None,
                     say=out.append, preview_only="--preview" in args).run()
    return rc, "\n".join(out)


TEXT_PROBLEMS = ("=== b: DRAFT ⛔ 4 problem(s) — OPX-1 1, ASK 1, DRY 1, SMOKE 1\n"
                 "  • OPX-1 ❌ OPERABILITY — row 99991 ≥ 393 and the brief has no Telemetry reason\n"
                 "  • ASK ❌ ASK-LINT — an ask without a rec reason\n"
                 "  • DRY ❌ DRY RUN — GREEN shows no result\n"
                 "  • SMOKE ❌ `scripts/x.py` talks to a live store (:8103) and no '- **P-4:**' line runs it\n")


def test_fp1_text_problem_is_a_step0_red_before_any_leg(w):
    tmp, env = w
    env.h["preview"] = (1, TEXT_PROBLEMS)
    rc, out = go(tmp, env, preview=True)
    assert rc == 1, out
    assert env.kinds()[:2] == ["sha", "preview"] and "leg" not in env.kinds()
    assert "✗ step 0 preview: 3 problem(s) in the brief's own words no leg can fix — OPX-1 1, ASK 1, SMOKE 1" in out
    for word in ("OPX-1 ❌ OPERABILITY", "ASK ❌ ASK-LINT", "SMOKE ❌ `scripts/x.py`"):
        assert "    • %s" % word in out
    assert "    · DRY ❌ DRY RUN" in out and "must cover 1 line(s) — DRY 1" in out
    assert "preview.out" in out and env.minted == 0
    pv = [a for k, a, _ in env.calls if k == "preview"][0]
    assert pv[-2] == "--draft" and pv[-1].endswith("00000t2-x.md")


def test_fp2_leg_class_lines_are_listed_not_red(w):
    tmp, env = w
    env.h["preview"] = (1, "=== b: DRAFT ⛔ 3 problem(s) — DRY 1, DRYWHEN 1, PIN 1\n  • DRY ❌ a\n"
                           "  • DRYWHEN ❌ PREFIRE-AGENT-GATE-RUN — b\n  • PIN ❌ c\n")
    rc, out = go(tmp, env, preview=True)
    assert rc == 0, out
    assert "step 0 preview: the legs and autofill must cover 3 line(s) — DRY 1, DRYWHEN 1, PIN 1" in out
    assert "step 0 preview: ok — no problem in the brief's own words; 3 line(s) for the legs" in out
    k = env.kinds()
    assert k.index("preview") < k.index("leg") and "enqueue" in k and env.minted == 1


def test_fp3_preview_only(w):
    tmp, env = w
    rc, out = go(tmp, env, "--preview")
    assert rc == 0, out
    assert "preview" in env.kinds()
    assert not {"leg", "autofill", "apply-check", "draft", "mint", "prefire-enqueue", "enqueue"} & set(env.kinds())
    assert "PREVIEW: nothing run, minted, written or enqueued" in out and list((tmp / "briefs").iterdir()) == []


def test_fp4_off_switch(w, monkeypatch):
    tmp, env = w
    monkeypatch.setenv("FINISH_PREVIEW", "off")
    env.h["preview"] = (1, TEXT_PROBLEMS)
    rc, out = go(tmp, env, preview=True)
    assert rc == 0, out
    assert "preview" not in env.kinds() and "step 0 preview: skipped (FINISH_PREVIEW=off), said" in out


def test_fp5_no_report_is_red(w):
    tmp, env = w
    env.h["preview"] = (1, "Traceback (most recent call last):\n  ImportError: x")
    rc, out = go(tmp, env, preview=True)
    assert rc == 1 and "✗ step 0 preview: prefire --draft gave no report (exit 1)" in out
    assert "leg" not in env.kinds()


def test_fp6_no_preview_in_spec_as_before(w):
    tmp, env = w
    rc, out = go(tmp, env)
    assert rc == 0, out
    assert "preview" not in env.kinds() and "step 0 preview" not in out


def test_fp7_helpers():
    assert fr.problem_class("OPX-1 ❌ OPERABILITY") == "OPX-1"
    assert fr.problem_class("A2 SIZING — x") == "A2" and fr.problem_class("A11 DEPENDS-ON — y") == "A11"
    assert fr.problem_class("DRYWHEN ❌ z") == "DRYWHEN" and fr.problem_class("— odd") == "OTHER"
    text, legs = fr.preview_split(TEXT_PROBLEMS + "  · expected before mint: A1 KANBAN — row missing\n")
    assert [fr.problem_class(t) for t in text] == ["OPX-1", "ASK", "SMOKE"]
    assert [fr.problem_class(t) for t in legs] == ["DRY"]
    assert fr.class_counts(text + text[:1]) == "OPX-1 2, ASK 1, SMOKE 1"
    for c in ("A2", "HDR", "OPX-1", "ASK", "SMOKE", "SELFCOUNT", "A0CHECK", "T1WATCH", "P2SCOPE"):
        assert c in fr.PREVIEW_TEXT
    for c in ("DRY", "PIN", "DRYWHEN", "DRYREQ", "SCANLIT", "FLOOR", "MPSWEEP", "A1", "KROWS", "INPUTS"):
        assert c not in fr.PREVIEW_TEXT


def due(*runs, errors=()):
    return 0 if not errors else 1, json.dumps({"due": list(runs), "problems": [], "errors": list(errors)})


def test_dw1_due_run_is_run_and_written(w):
    tmp, env = w
    env.h["drywhen-due"] = due(DUE)
    rc, out = go(tmp, env, run_leg={"cmd": "leg.sh {FILES}", "cwd": str(tmp / "dry")})
    assert rc == 0, out
    ls = [a for k, a, _ in env.calls if k == "ls-files"][0]
    assert ls[:3] == ["git", "-C", str(tmp / "dry")] and "--others" in ls
    run = [a for k, a, _ in env.calls if k == "drywhen-leg"]
    assert len(run) == 1 and run[0][2] == "leg.sh src/daemon/__tests__/agent-write-gate-1.test.ts"
    brief = (tmp / "briefs" / "00000t2-x.md").read_text()
    line = ("- DRYWHEN `agent-gate tests (agent-write-gate-1)` (finish_route run_leg on "
            "src/daemon/__tests__/agent-write-gate-1.test.ts): Tests  12 passed (12) — exit 0")
    assert line in brief and brief.index(line) < brief.index("## STOP")
    assert brief.index("- GREEN:") < brief.index(line)
    assert "src/daemon/__tests__/agent-write-gate-1.test.ts" in (tmp / "work" / "ran.txt").read_text()
    k = env.kinds()
    assert k.index("drywhen-due") < k.index("autofill") and "DRYWHEN `agent-gate tests (agent-write-gate-1)` due" in out


def test_dw2_shown_or_none_due_runs_nothing(w):
    tmp, env = w
    env.h["drywhen-due"] = due(dict(DUE, shown=True))
    rc, out = go(tmp, env, run_leg={"cmd": "leg.sh {FILES}", "cwd": str(tmp / "dry")})
    assert rc == 0, out
    assert "drywhen-due" in env.kinds() and not {"ls-files", "drywhen-leg"} & set(env.kinds())
    env2 = Fake()
    env2.h["leg"] = env.h["leg"]
    (tmp / "briefs" / "00000t2-x.md").unlink()
    rc, out = go(tmp, env2, run_leg={"cmd": "leg.sh {FILES}", "cwd": str(tmp / "dry")})
    assert rc == 0, out
    assert "drywhen-due" in env2.kinds() and not {"ls-files", "drywhen-leg"} & set(env2.kinds())


def test_dw3_no_matching_test_file_is_red(w):
    tmp, env = w
    env.h["drywhen-due"] = due(dict(DUE, pattern=r"no-such-gate\b"))
    rc, out = go(tmp, env, run_leg={"cmd": "leg.sh {FILES}", "cwd": str(tmp / "dry")})
    assert rc == 1 and "✗ step 2 autofill: DRYWHEN run `agent-gate tests (agent-write-gate-1)` is due" in out
    assert "/no-such-gate\\b/" in out and "drywhen-leg" not in env.kinds() and env.minted == 0


def test_dw4_failing_run_leg_is_red(w):
    tmp, env = w
    env.h["drywhen-due"] = due(DUE)
    env.h["drywhen-leg"] = (1, "Tests  1 failed | 11 passed (12)")
    rc, out = go(tmp, env, run_leg={"cmd": "leg.sh {FILES}", "cwd": str(tmp / "dry")})
    assert rc == 1 and "✗ step 2 autofill: run_leg for DRYWHEN `agent-gate tests (agent-write-gate-1)` exit 1" in out
    assert "autofill" not in env.kinds() and env.minted == 0


def test_dw5_config_error_is_red(w):
    tmp, env = w
    env.h["drywhen-due"] = due(errors=["DRYWHEN ❌ PREFIRE-AGENT-GATE-RUN — repos.yaml pattern does not compile"])
    rc, out = go(tmp, env, run_leg={"cmd": "leg.sh {FILES}", "cwd": str(tmp / "dry")})
    assert rc == 1 and "✗ step 2 autofill: DRYWHEN config — DRYWHEN ❌" in out
    env2 = Fake()
    env2.h["leg"] = env.h["leg"]
    env2.h["drywhen-due"] = (1, "Traceback: boom")
    rc, out = go(tmp, env2, run_leg={"cmd": "leg.sh {FILES}", "cwd": str(tmp / "dry")})
    assert rc == 1 and "prefire --drywhen-due gave no answer (exit 1)" in out


def test_dw6_no_run_leg_no_question(w):
    tmp, env = w
    env.h["drywhen-due"] = due(DUE)
    rc, out = go(tmp, env)
    assert rc == 0, out
    assert not {"drywhen-due", "ls-files", "drywhen-leg"} & set(env.kinds())


def test_dw7_with_dry_lines():
    t = "# T\n## DRY RUN (pasted)\n- a\n### sub\n- b\n\n\n## STOP\nx\n"
    assert fr.with_dry_lines(t, ["- new"]) == "# T\n## DRY RUN (pasted)\n- a\n### sub\n- b\n- new\n\n\n## STOP\nx\n"
    fenced = "```\n## DRY RUN (pasted)\n```\n## DRY RUN (pasted)\n- a\n"
    assert fr.with_dry_lines(fenced, ["- new"]) == fenced + "- new\n"
    assert fr.with_dry_lines("# T\n## STOP\n", ["- new"]) is None
    assert fr.with_dry_lines("## DRY RUN (pasted)\n", ["- n"]) == "## DRY RUN (pasted)\n- n\n"


RUN = {"name": "agent-gate tests (agent-write-gate-1)", "pattern": r"agent-write-gate-1\b",
       "paths": ["src/lib/**", "src/daemon/**", "server/**"]}


def patch(*paths):
    return "".join("diff --git a/%s b/%s\n--- a/%s\n+++ b/%s\n@@ -1,1 +1,1 @@\n-a\n+b\n" % (p, p, p, p) for p in paths)


@pytest.fixture
def ag(tmp_path, monkeypatch):
    cfg = tmp_path / "repos.yaml"

    def config(runs=RUN):
        entry = {"project_dir": str(tmp_path), "merge_target": "main"}
        if runs is not None:
            entry["dry_required_runs_when"] = [runs] if isinstance(runs, dict) else runs
        cfg.write_text(yaml.safe_dump({"repos": {"clinical-mp": entry}}))
    config()
    monkeypatch.setattr(prefire, "REPOS_CONFIG", cfg)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("PREFIRE_DRY_REQUIRED", raising=False)
    monkeypatch.delenv("PREFIRE_AGENT_GATE_RUN", raising=False)
    (tmp_path / "_eos").mkdir()
    n = [0]

    def brief(text, dry="- nothing"):
        n[0] += 1
        ref = "(no patch)"
        if text is not None:
            (tmp_path / "_eos" / ("p%d.patch" % n[0])).write_text(text)
            ref = "`~/_eos/p%d.patch`" % n[0]
        b = tmp_path / ("b%d.md" % n[0])
        b.write_text("#!queue model=m effort=high repo=clinical-mp\n\n# T\n\n## G-LINES\n- apply %s\n\n"
                     "## DRY RUN (pasted)\n%s\n\n## STOP\n(a) x\n" % (ref, dry))
        return b
    return brief, config, cfg, tmp_path


def test_pr1_due_shown_problems_errors(ag):
    brief, config, _, _ = ag
    b = brief(patch("src/lib/tasks/task-crud.ts", "src/components/Card.tsx"))
    d, problems, errors = prefire.dry_required_when_due(b)
    assert d == [{"name": RUN["name"], "pattern": RUN["pattern"], "why": ["src/lib/tasks/task-crud.ts"],
                  "shown": False}]
    assert len(problems) == 1 and errors == [] and problems == prefire.dry_required_when_problems(b)
    ok = "- `vitest run src/daemon/__tests__/agent-write-gate-1.test.ts` → exit 0 (52 passed)"
    b2 = brief(patch("src/lib/tasks/task-crud.ts"), ok)
    d2, p2, e2 = prefire.dry_required_when_due(b2)
    assert d2[0]["shown"] is True and p2 == [] and e2 == []
    assert prefire.dry_required_when_due(brief(patch("src/components/Card.tsx"))) == ([], [], [])
    assert prefire.dry_required_when_due(brief(None)) == ([], [], [])
    config(dict(RUN, pattern="(unclosed"))
    d3, p3, e3 = prefire.dry_required_when_due(brief(patch("src/lib/a.ts")))
    assert d3 == [] and p3 == e3 and len(e3) == 1 and "does not compile" in e3[0]
    config([{"name": "x"}])
    d4, p4, e4 = prefire.dry_required_when_due(brief(patch("src/lib/a.ts")))
    assert d4 == [] and p4 == e4 and "is not a list of {name, pattern, paths}" in e4[0]


def test_pr2_finisher_line_satisfies_prefire(ag):
    brief, _, _, _ = ag
    b = brief(patch("src/lib/tasks/task-crud.ts"))
    assert len(prefire.dry_required_when_problems(b)) == 1
    line = ("- DRYWHEN `%s` (finish_route run_leg on src/daemon/__tests__/agent-write-gate-1.test.ts): "
            "Tests  12 passed (12) — exit 0" % RUN["name"])
    b.write_text(fr.with_dry_lines(b.read_text(), [line]))
    assert prefire.dry_required_when_problems(b) == [] and prefire.dry_required_when_due(b)[0][0]["shown"] is True


def test_pr3_cli(ag, tmp_path):
    brief, config, cfg, home = ag
    b = brief(patch("src/lib/tasks/task-crud.ts"))
    code = ("import sys, runpy; sys.path.insert(0, %r); import prefire; from pathlib import Path; "
            "prefire.REPOS_CONFIG = Path(%r); sys.argv = ['prefire.py'] + sys.argv[1:]; "
            "src = open(%r).read(); ns = dict(prefire.__dict__); ns['__name__'] = '__main__'; "
            "exec(compile(src[src.index('if __name__ == \"__main__\":'):], 'prefire-main', 'exec'), ns)"
            % (str(ROOT), str(cfg), str(ROOT / "prefire.py")))
    env = {"HOME": str(home), "PATH": "/usr/bin:/bin"}
    p = subprocess.run([sys.executable, "-c", code, "--drywhen-due", str(b)], capture_output=True, text=True, env=env,
                       cwd=str(ROOT))
    assert p.returncode == 0, p.stdout + p.stderr
    got = json.loads(p.stdout[p.stdout.index("{"):])
    assert got["due"][0]["name"] == RUN["name"] and got["due"][0]["shown"] is False and got["errors"] == []
    p = subprocess.run([sys.executable, "-c", code, "--drywhen-due"], capture_output=True, text=True, env=env,
                       cwd=str(ROOT))
    assert p.returncode == 2 and "usage: prefire.py --drywhen-due <brief>" in p.stdout
    config(dict(RUN, pattern="(unclosed"))
    p = subprocess.run([sys.executable, "-c", code, "--drywhen-due", str(brief(patch("src/lib/a.ts")))],
                       capture_output=True, text=True, env=env, cwd=str(ROOT))
    assert p.returncode == 1 and "does not compile" in p.stdout


DRAFT_RED = "=== b: DRAFT ⛔ 8 problem(s) — DRYWHEN 1, PIN 7\n  • DRYWHEN ❌ PREFIRE-AGENT-GATE-RUN — awg\n" + "".join(
    "  • PIN ❌ tests/test_p%d.py pins a changed line\n" % i for i in range(7))


def test_da1_step4_says_every_problem(w):
    tmp, env = w
    env.h["draft"] = (1, DRAFT_RED)
    rc, out = go(tmp, env)
    assert rc == 1 and "✗ step 4 draft: === b: DRAFT ⛔ 8 problem(s) — DRYWHEN 1, PIN 7 — DRYWHEN ❌" in out
    assert "· step 4 draft: 8 problem(s) — DRYWHEN 1, PIN 7 (full report %s)" % (tmp / "work" / "draft.out") in out
    for i in range(7):
        assert "    • PIN ❌ tests/test_p%d.py pins a changed line" % i in out
    assert out.index("    • PIN ❌ tests/test_p6.py") < out.index("✗ step 4 draft")


def test_da2_step7_says_every_problem(w):
    tmp, env = w
    env.h["prefire-enqueue"] = (1, "".join("  • A0CHECK ❌ A0 %d gives 2 lines\n" % i for i in range(8)))
    rc, out = go(tmp, env)
    assert rc == 1 and "✗ step 7 enqueue: prefire --enqueue exit 1 — A0CHECK ❌ A0 0" in out
    assert "· step 7 enqueue: 8 problem(s) — A0CHECK 8 (full report %s)" % (tmp / "work" / "prefire.out") in out
    assert "    • A0CHECK ❌ A0 7 gives 2 lines" in out and "re-run with --rows 1900" in out
