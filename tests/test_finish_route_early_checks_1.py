# filename: tests/test_finish_route_early_checks_1.py
"""[FINISH-LEG-SET-EARLY-1] [FINISH-KANBAN-LINE-PRECHECK-1] [FINISH-RERENDER-SAME-ROWS-1] S7-CORE-91 Lane OE3b
(Q-91-3; RA-3: two refusals moved before the mint, one narrowly identical re-render allowed — prefire --enqueue still
judges the new text). SIM6 12-20 14:40 ({LEG:agentgate} after the mint), KB 22:05 (KROWS row 644 after the mint) and
KB 22:09 (attempt 1's own render refused attempt 2). A fake world: no real leg, kanban_write or queue_daemon; prefire's
own Kanban-line reader runs on the work copy.
  LS-1  a {LEG:x} in the draft the spec has no leg for is a step-0 red (after prefire's text reds), before any
        leg runs; nothing minted
  LS-2  preview off, a --rows run: the same red at step 1, before any leg; nothing minted or written
  LS-3  a {LEG:x} in a row file only stays step 5's red, before the mint, as before (FR-15)
  LS-4  every {LEG:x} has its leg: the route finishes; FINISH_LEG_SET=off: said, and step 7 refuses as before
  KP-1  the Kanban line naming a row this run does not mint is a step-0 red naming it, before any leg; nothing
        minted
  KP-2  preview off: the same red at step 2, before the mint
  KP-3  only {ROWn} rows, plus a `backlog row N`: finishes; the --rows rows written literally pass a --rows run
  KP-4  FINISH_KANBAN_PRECHECK=off: said, and the run mints as before
  RR-1  a --rows re-run replaces this finisher's own unedited render of the same rows (said); the new text enqueued
  RR-2  other rows, a hand-edited render, an enqueued brief, no render record, a run without --rows, or
        FINISH_RERENDER=off: the red it was ("exists with other text — a re-cut gets its own name") with its reason
"""
import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT))
import finish_route as fr  # noqa: E402

SHA = "ef" * 32
RENDERED = "rendered.json"            # == fr.RENDERED_NAME
CLEAN = "=== b: DRAFT ✅ ready to mint — 0 problems; 1 expected before mint (A1 1)"
DRAFT = """#!queue repo=orchestrator model=claude-opus-5-5
# Toni Batch — TEST
## Repo: orchestrator
## Kanban: SCP_Kanban row {ROW1} X-1 (bundled with SCP_Kanban row {ROW2} X-2)
## Estimated runtime: 30-45 min
## DRY RUN (pasted)
- patch `~/_eos/sx/patches/own.patch` sha256 `{SHA}` at `{BASE7}`
- GREEN: {LEG:green}
"""
ROW = "| NEW | `X-{N}` (test; sha {SHA8}) | what | `~/_eos/sx/briefs/00000t3-x.md` | READY (dry {LEG:green}) | m | t |\n"


class Fake(fr.Env):
    def __init__(self):
        self.t = 3_000_000.0
        self.calls, self.sleeps, self.enq, self.bump = [], [], {}, 0.0
        self.h = {"leg": (0, "5 passed in 0.1s"), "sha": (0, SHA + "  own.patch"), "git": (0, "c" * 40 + "\n"),
                  "apply-check": (0, ""), "autofill": (1, "· DRAFT ✅\nNOT ready — 1 item(s) left"),
                  "draft": (0, CLEAN), "preview": (0, CLEAN), "mint": self.mint,
                  "prefire-enqueue": (0, "ALL PASS"), "enqueue": (0, '{"ok": true}')}

    def mint(self, argv):
        self.bump = self.t
        return 0, "ok SCP_Kanban_v0-9: row(s) 1700, 1701 minted READY after the highest row"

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
        return {}

    def enqueued(self, orch):
        return {k: datetime.fromtimestamp(v).isoformat() for k, v in self.enq.items()}

    def newest_bump(self, kdir):
        return self.bump

    def is_file(self, path):
        return True

    def kinds(self):
        return [k for k, _, _ in self.calls]


@pytest.fixture
def w(tmp_path, monkeypatch):
    for v in ("FINISH_LEG_SET", "FINISH_KANBAN_PRECHECK", "FINISH_RERENDER", "FINISH_PREVIEW", "FINISH_STAGES"):
        monkeypatch.delenv(v, raising=False)
    (tmp_path / "orch" / "queue" / "done").mkdir(parents=True)
    (tmp_path / "briefs").mkdir()
    (tmp_path / "draft.md").write_text(DRAFT)
    rows = []
    for i in (1, 2):
        p = tmp_path / ("row-%d.txt" % i)
        p.write_text(ROW.replace("{N}", str(i)))
        rows.append(str(p))
    spec = {"brief": "00000t3-x.md", "draft": str(tmp_path / "draft.md"), "rows": rows,
            "patch": "~/_eos/sx/patches/own.patch", "briefs_dir": str(tmp_path / "briefs"), "by": "test",
            "work": str(tmp_path / "work"), "orch_dir": str(tmp_path / "orch"), "repo_dir": str(tmp_path / "repo"),
            "kanban_dir": str(tmp_path / "k"), "preview": True,
            "legs": [{"name": "red", "cmd": "false", "expect": "fail"}, {"name": "green", "cmd": "true"}]}
    (tmp_path / "spec.json").write_text(json.dumps(spec))
    env = Fake()
    env.h["leg"] = lambda argv: (1, "3 failed in 0.1s") if argv[2] == "false" else (0, "5 passed in 0.1s")
    return tmp_path, env


def go(tmp_path, env, *args, **spec_over):
    s = json.loads((tmp_path / "spec.json").read_text())
    s.update(spec_over)
    s = {k: v for k, v in s.items() if v is not None}
    (tmp_path / "spec.json").write_text(json.dumps(s))
    out = []
    rows = args[args.index("--rows") + 1].split(",") if "--rows" in args else None
    rc = fr.Finisher(fr.load_spec(tmp_path / "spec.json"), env, dry="--dry" in args, no_legs="--no-legs" in args,
                     rows=rows, say=out.append).run()
    return rc, "\n".join(out)


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def brief(tmp):
    return tmp / "briefs" / "00000t3-x.md"


# -- FINISH-LEG-SET-EARLY-1 -------------------------------------------------------------------------------------------
def test_ls1_missing_leg_is_a_step0_red(w):
    tmp, env = w
    (tmp / "draft.md").write_text(DRAFT + "- agent-gate tests (agent-write-gate-1) → {LEG:agentgate}\n")
    rc, out = go(tmp, env)
    assert rc == 1, out
    assert "✗ step 0 preview: the draft names {LEG:agentgate}, but the spec has no leg agentgate" in out
    assert "FINISH-LEG-SET-EARLY-1" in out
    assert "preview" in env.kinds()
    assert not {"leg", "autofill", "mint", "prefire-enqueue"} & set(env.kinds())
    assert not brief(tmp).exists()


def test_ls2_preview_off_rows_rerun_red_at_step1(w):
    tmp, env = w
    (tmp / "draft.md").write_text(DRAFT + "- agentgate → {LEG:agentgate} · other {LEG:smoke}\n")
    rc, out = go(tmp, env, "--rows", "1700,1701", preview=None)
    assert rc == 1, out
    assert "✗ step 1 legs: the draft names {LEG:agentgate}, {LEG:smoke}, but the spec has no leg " \
           "agentgate, smoke" in out
    assert not {"leg", "autofill", "mint", "prefire-enqueue", "enqueue"} & set(env.kinds())
    assert not brief(tmp).exists()


def test_ls3_row_file_placeholder(w):
    tmp, env = w
    Path(json.loads((tmp / "spec.json").read_text())["rows"][1]).write_text(ROW.replace("{N}", "2").replace(
        "{LEG:green}", "{LEG:agentgate}"))
    rc, out = go(tmp, env)
    assert rc == 1 and "✗ step 5 mint: row file" in out and "keeps {LEG:agentgate}" in out
    assert "FINISH-LEG-SET-EARLY-1" not in out and "mint" not in env.kinds()


def test_ls4_leg_present_finishes_and_off_switch(w, monkeypatch):
    tmp, env = w
    (tmp / "draft.md").write_text(DRAFT + "- agentgate → {LEG:agentgate}\n")
    legs = [{"name": "red", "cmd": "false", "expect": "fail"}, {"name": "green", "cmd": "true"},
            {"name": "agentgate", "cmd": "true"}]
    rc, out = go(tmp, env, legs=legs)
    assert rc == 0, out
    assert "agentgate → 5 passed in 0.1s" in brief(tmp).read_text()
    brief(tmp).unlink()
    (tmp / "work" / RENDERED).unlink()
    env2 = Fake()
    env2.h["leg"] = env.h["leg"]
    monkeypatch.setenv("FINISH_LEG_SET", "off")
    rc, out = go(tmp, env2, legs=legs[:2])
    assert rc == 1 and "FINISH_LEG_SET=off — the {LEG:<name>} set is not checked, said" in out
    assert "✗ step 7 enqueue: the brief keeps {LEG:agentgate} after the mint" in out and "mint" in env2.kinds()


# -- FINISH-KANBAN-LINE-PRECHECK-1 ------------------------------------------------------------------------------------
KB_LINE = "## Kanban: SCP_Kanban row {ROW1} X-1 (bundled with SCP_Kanban row {ROW2} X-2; parent SCP_Kanban row 644)"


def test_kp1_foreign_row_is_a_step0_red(w):
    tmp, env = w
    (tmp / "draft.md").write_text(DRAFT.replace(DRAFT.splitlines()[3], KB_LINE))
    rc, out = go(tmp, env)
    assert rc == 1, out
    assert "✗ step 0 preview: the '## Kanban:' line names row(s) 644, which this run does not mint (it mints " \
           "{ROW1}…{ROW2})" in out and "FINISH-KANBAN-LINE-PRECHECK-1" in out
    assert not {"leg", "mint", "prefire-enqueue"} & set(env.kinds())


def test_kp2_preview_off_red_at_step2(w):
    tmp, env = w
    (tmp / "draft.md").write_text(DRAFT.replace(DRAFT.splitlines()[3], KB_LINE))
    rc, out = go(tmp, env, preview=None)
    assert rc == 1 and "✗ step 2 autofill: the '## Kanban:' line names row(s) 644" in out
    assert "autofill" not in env.kinds() and "mint" not in env.kinds()


def test_kp3_own_rows_backlog_and_rows_rerun_pass(w):
    tmp, env = w
    line = "## Kanban: SCP_Kanban row {ROW1} X-1 (bundled with SCP_Kanban row {ROW2} X-2 and backlog row 1650)"
    (tmp / "draft.md").write_text(DRAFT.replace(DRAFT.splitlines()[3], line))
    rc, out = go(tmp, env)
    assert rc == 0, out
    brief(tmp).unlink()
    (tmp / "work" / RENDERED).unlink()
    line = "## Kanban: SCP_Kanban row 1700 X-1 (bundled with SCP_Kanban row 1701 X-2)"
    (tmp / "draft.md").write_text(DRAFT.replace(DRAFT.splitlines()[3], line))
    env2 = Fake()
    env2.h["leg"] = env.h["leg"]
    rc, out = go(tmp, env2, "--rows", "1700,1701")
    assert rc == 0, out
    assert "mint" not in env2.kinds()


def test_names_match_the_module():
    assert (fr.LEG_SET_VAR, fr.KLINE_VAR, fr.RERENDER_VAR, fr.RENDERED_NAME) == (
        "FINISH_LEG_SET", "FINISH_KANBAN_PRECHECK", "FINISH_RERENDER", RENDERED)
    assert fr._sha256_text("x") == _sha("x")


def test_kp4_off_switch(w, monkeypatch):
    tmp, env = w
    monkeypatch.setenv("FINISH_KANBAN_PRECHECK", "off")
    (tmp / "draft.md").write_text(DRAFT.replace(DRAFT.splitlines()[3], KB_LINE))
    rc, out = go(tmp, env)
    assert rc == 0, out
    assert "FINISH_KANBAN_PRECHECK=off — the Kanban line's rows are not checked before the mint, said" in out
    assert "mint" in env.kinds()


# -- FINISH-RERENDER-SAME-ROWS-1 --------------------------------------------------------------------------------------
def _first_render_red(tmp, env):
    """Attempt 1: minted 1700, 1701, rendered, prefire --enqueue refused."""
    env.h["prefire-enqueue"] = (1, "  • KROWS ❌ KANBAN-LINE-EVERY-ROW-1 — row 644 is PROPOSED")
    rc, out = go(tmp, env)
    assert rc == 1 and "✗ step 7 enqueue: prefire --enqueue exit 1" in out, out
    rec = json.loads((tmp / "work" / RENDERED).read_text())
    assert rec["rows"] == ["1700", "1701"] and rec["path"] == str(brief(tmp))
    assert rec["sha256"] == _sha(brief(tmp).read_text())
    (tmp / "draft.md").write_text(DRAFT.replace("# Toni Batch — TEST", "# Toni Batch — TEST (fixed)"))
    env2 = Fake()
    env2.h["leg"] = env.h["leg"]
    return env2


def test_rr1_rows_rerun_replaces_own_render(w):
    tmp, env = w
    env2 = _first_render_red(tmp, env)
    rc, out = go(tmp, env2, "--rows", "1700,1701")
    assert rc == 0, out
    assert "replacing this finisher's own earlier render of %s (same brief, rows 1700, 1701" % brief(tmp) in out
    assert "(fixed)" in brief(tmp).read_text()
    assert [k for k in env2.kinds() if k in ("mint", "prefire-enqueue", "enqueue")] == ["prefire-enqueue", "enqueue"]
    assert json.loads((tmp / "work" / RENDERED).read_text())["sha256"] == \
        _sha(brief(tmp).read_text())


@pytest.mark.parametrize("case,why", [
    ("other-rows", " (the recorded render is"),
    ("edited", " (the file changed since this finisher wrote it)"),
    ("enqueued", " (00000t3-x.md is already enqueued)"),
    ("no-record", " (no render of this finisher recorded in"),
    ("no-rows", ""),
    ("off", " (FINISH_RERENDER=off)"),
])
def test_rr2_anything_else_stays_refused(w, monkeypatch, case, why):
    tmp, env = w
    env2 = _first_render_red(tmp, env)
    rows = "1700,1701"
    if case == "other-rows":
        rows = "1800,1801"
    elif case == "edited":
        brief(tmp).write_text(brief(tmp).read_text() + "hand edit\n")
    elif case == "enqueued":
        env2.enq["00000t3-x.md"] = env2.t
    elif case == "no-record":
        (tmp / "work" / RENDERED).unlink()
    elif case == "off":
        monkeypatch.setenv("FINISH_RERENDER", "off")
    before = brief(tmp).read_text()
    rc, out = go(tmp, env2) if case == "no-rows" else go(tmp, env2, "--rows", rows)
    assert rc == 1, out
    assert "✗ step 7 enqueue: %s exists with other text — a re-cut gets its own name%s" % (brief(tmp), why) in out
    assert brief(tmp).read_text() == before
    assert "prefire-enqueue" not in env2.kinds() and "enqueue" not in env2.kinds()
