"""[ROUTE-FINISHER-IN-REPO-1] dream DR-2026-12-14-2 (George 2026-12-14 08:18 ET "4 approve"). Fixtures and a fake
world only: nothing here runs a real leg, prefire, kanban_write or queue_daemon, mints or enqueues.
  FR-1  the seven steps run in order: legs → autofill → PIN refresh → draft → mint → wait → enqueue
  FR-2  a leg that must pass and fails stops at step 1; nothing after it runs
  FR-3  the RED leg passing (exit 0) is a red too
  FR-4  a PIN hit no leg ran stops at step 2 when the spec has no pin_leg
  FR-5  a PIN hit new at mint time is run by pin_leg, added to the ran list and written
  FR-6  the patch not applying at live main stops at step 3
  FR-7  another route's patch named by path stops before autofill naming its stem; depends_on is written as Depends-on
  FR-8  a prefire --draft problem stops at step 4; nothing minted
  FR-9  --dry mints nothing, writes nothing to briefs/, enqueues nothing
  FR-10 the mint waits for 60 s after the last enqueue; the enqueue for 60 s after the newest Kanban bump (anyone's)
  FR-11 a busy Kanban lock is retried, never forced; a refused mint stops at step 5
  FR-12 a prefire --enqueue refusal stops at step 7 with the --rows re-run named; nothing enqueued
  FR-13 --rows skips the mint and fills the brief with those rows
  FR-14 an enqueue landing while steps 3-4 ran makes them run again before the mint
  FR-15 min_gap_s below 60 is raised to 60; a row file placeholder left is a step-5 red
  FR-16 helpers: Depends-on merged into an existing line; the own patch (~ or /home spelling) is not "another"; a
        patch path in prose that names no file is not "another" (prefire reads only readable patches)
"""
import json
import sys
from datetime import datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import finish_route as fr  # noqa: E402

SHA = "ab" * 32
DRAFT = """#!queue repo=orchestrator model=claude-opus-5-5
# Toni Batch — TEST
## Repo: orchestrator
## Kanban: {ROW1}, {ROW2}
## Estimated runtime: 30-45 min
## DRY RUN (pasted)
- patch `~/_eos/sx/patches/own.patch` sha256 `{SHA}` at `{BASE7}`
- GREEN: {LEG:green}
"""
ROW = "| NEW | `X-{N}` (test; sha {SHA8}) | what | `~/_eos/sx/briefs/00000t1-x.md` | READY (dry {LEG:green}) | m | t |\n"


class Fake(fr.Env):
    """A fake world on a fake clock. `h[kind]` answers a run: a (rc, out) or a callable(argv) -> (rc, out)."""

    def __init__(self):
        self.t = 1_000_000.0
        self.calls = []                 # (kind, argv, t)
        self.sleeps = []
        self.enq = {}                   # name -> epoch
        self.fire = 0.0
        self.bump = 0.0
        self.h = {"leg": (0, "5 passed in 0.1s"), "sha": (0, SHA + "  own.patch"), "git": (0, "c" * 40 + "\n"),
                  "apply-check": (0, ""), "autofill": (1, "· DRAFT ✅\nNOT ready — 1 item(s) left"),
                  "draft": (0, "=== b: DRAFT ✅ ready to mint — 0 problems; 1 expected before mint (A1 1)"),
                  "mint": self.mint, "prefire-enqueue": (0, "ALL PASS"), "enqueue": (0, '{"ok": true}'),
                  "pin-leg": (0, "2 passed in 0.2s")}
        self.minted = 0

    def mint(self, argv):
        self.bump = self.t
        self.minted += 1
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
        return {"current_batch": {"started_at": datetime.fromtimestamp(self.fire).isoformat()} if self.fire else None}

    def enqueued(self, orch):
        return {k: datetime.fromtimestamp(v).isoformat() for k, v in self.enq.items()}

    def newest_bump(self, kdir):
        return self.bump

    def is_file(self, path):
        return True

    def kinds(self):
        return [k for k, _, _ in self.calls]


@pytest.fixture
def w(tmp_path):
    (tmp_path / "orch" / "queue" / "done").mkdir(parents=True)
    (tmp_path / "briefs").mkdir()
    (tmp_path / "draft.md").write_text(DRAFT)
    rows = []
    for i in (1, 2):
        p = tmp_path / ("row-%d.txt" % i)
        p.write_text(ROW.replace("{N}", str(i)))
        rows.append(str(p))
    (tmp_path / "ran.txt").write_text("tests/test_a.py\n")
    spec = {"brief": "00000t1-x.md", "draft": str(tmp_path / "draft.md"), "rows": rows,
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
    if spec_over:
        s = json.loads((tmp_path / "spec.json").read_text())
        s.update(spec_over)
        (tmp_path / "spec.json").write_text(json.dumps(s))
    out = []
    fin_said = lambda m: out.append(m)  # noqa: E731
    spec = fr.load_spec(tmp_path / "spec.json")
    rows = None
    if "--rows" in args:
        rows = args[args.index("--rows") + 1].split(",")
    rc = fr.Finisher(spec, env, dry="--dry" in args, no_legs="--no-legs" in args, rows=rows, say=fin_said).run()
    return rc, "\n".join(out)


def test_fr1_seven_steps_in_order(w):
    tmp, env = w
    rc, out = go(tmp, env)
    assert rc == 0, out
    order = [k for k in env.kinds() if k in ("leg", "autofill", "apply-check", "draft", "mint", "prefire-enqueue",
                                             "enqueue")]
    assert order == ["leg", "leg", "leg", "autofill", "apply-check", "autofill", "draft", "mint", "prefire-enqueue",
                     "enqueue"]
    brief = (tmp / "briefs" / "00000t1-x.md").read_text()
    assert "## Kanban: 1700, 1701" in brief and "99991" not in brief and "{" not in brief
    assert SHA in brief and "GREEN: 5 passed in 0.1s" in brief and "`ccccccc`" in brief
    assert "FINISHED: 00000t1-x.md" in out
    autofill = [a for k, a, _ in env.calls if k == "autofill"][0]
    assert "--write" in autofill and autofill[autofill.index("--leg") + 1] == "pinset"


def test_fr2_failed_leg_stops_everything(w):
    tmp, env = w
    env.h["leg"] = (1, "1 failed in 0.1s")                     # RED fails as it should, then green fails
    rc, out = go(tmp, env)
    assert rc == 1 and "✗ step 1 legs: leg green exit 1, expected 0" in out
    assert not {"autofill", "mint", "enqueue", "prefire-enqueue"} & set(env.kinds())


def test_fr3_red_leg_that_passes_is_red(w):
    tmp, env = w
    env.h["leg"] = (0, "5 passed in 0.1s")
    rc, out = go(tmp, env)
    assert rc == 1 and "leg red exit 0, expected non-zero (the RED leg)" in out
    assert "mint" not in env.kinds()


def test_fr4_pin_hit_no_leg_ran_stops_at_autofill(w):
    tmp, env = w
    env.h["autofill"] = (1, "TO REVIEW: tests/test_b.py — x (re-pin, grant or run it; never written for you)")
    rc, out = go(tmp, env)
    assert rc == 1 and "✗ step 2 autofill: 1 PIN hit(s) no leg ran: tests/test_b.py" in out
    assert not {"draft", "mint"} & set(env.kinds())


def test_fr5_new_hit_at_mint_time_runs_pin_leg(w):
    tmp, env = w
    seen = []

    def autofill(argv):
        seen.append(Path(argv[argv.index("--ran") + 1]).read_text().split())
        if len(seen) == 2:                                      # step 3: a test file new on live main
            return 1, "TO REVIEW: tests/test_new.py — y (re-pin, grant or run it; never written for you)"
        return 1, "· nothing"
    env.h["autofill"] = autofill
    rc, out = go(tmp, env, pin_leg={"cmd": "pytest {FILES}"})
    assert rc == 0, out
    pin = [a for k, a, _ in env.calls if k == "pin-leg"]
    assert pin and pin[0][2] == "pytest tests/test_new.py"
    assert seen[-1] == ["tests/test_a.py", "tests/test_new.py"]
    assert "pin_leg ran 1 new hit(s)" in out


def test_fr6_patch_not_applying_at_live_main_stops(w):
    tmp, env = w
    env.h["apply-check"] = (1, "error: patch failed: x.py:3")
    rc, out = go(tmp, env)
    assert rc == 1 and "✗ step 3 pin: the patch does not apply at live main cccccccc" in out
    assert not {"draft", "mint"} & set(env.kinds())


def test_fr7_stacked_base_by_path_stops_and_depends_on_is_written(w):
    tmp, env = w
    (tmp / "draft.md").write_text(DRAFT + "- stack: applies on main + `~/_eos/sx/patches/base.patch`\n")
    (tmp / "orch" / "queue" / "00phcc1-base.md").write_text("patch `~/_eos/sx/patches/base.patch`\n")
    rc, out = go(tmp, env)
    assert rc == 1 and "✗ step 2 autofill: the brief names another route's patch by path" in out
    assert "~/_eos/sx/patches/base.patch (00phcc1-base)" in out and "`## Depends-on: <stem>`" in out
    assert not {"autofill", "draft", "mint"} & set(env.kinds())          # before the PIN judge reads that patch
    (tmp / "draft.md").write_text(DRAFT)
    env2 = Fake()
    env2.h["leg"] = w[1].h["leg"]
    rc, out = go(tmp, env2, depends_on=["00phcc1-base"])
    assert rc == 0, out
    lines = (tmp / "briefs" / "00000t1-x.md").read_text().splitlines()
    assert lines[2] == "## Repo: orchestrator" and lines[3] == "## Depends-on: 00phcc1-base"


def test_fr8_draft_problem_stops_before_mint(w):
    tmp, env = w
    env.h["draft"] = (1, "=== b: DRAFT ⛔ 1 problem(s) — DRYWHEN 1\n  • DRYWHEN ❌ PREFIRE-AGENT-GATE-RUN — awg")
    rc, out = go(tmp, env)
    assert rc == 1 and "✗ step 4 draft: === b: DRAFT ⛔ 1 problem(s) — DRYWHEN 1 — DRYWHEN ❌" in out
    assert "mint" not in env.kinds()


def test_fr9_dry_mints_writes_and_enqueues_nothing(w):
    tmp, env = w
    rc, out = go(tmp, env, "--dry")
    assert rc == 0, out
    assert not {"mint", "prefire-enqueue", "enqueue"} & set(env.kinds())
    assert list((tmp / "briefs").iterdir()) == [] and env.minted == 0 and env.sleeps == []
    assert "DRY: would mint 2 row(s)" in out and "nothing minted, written or enqueued" in out
    assert "draft" in env.kinds() and "apply-check" in env.kinds()


def test_fr10_gaps_before_mint_and_before_enqueue(w):
    tmp, env = w
    t0 = env.t
    env.enq = {"00lane-a.md": t0 - 10}                            # Lane A enqueued 10 s ago

    def mint(argv):
        env.bump = env.t
        return 0, "row(s) 1700, 1701 minted"
    env.h["mint"] = mint
    real_sleep = env.sleep

    def sleep(s):                                                 # Lane A bumps the board 30 s after our mint
        real_sleep(s)
        if env.bump and env.bump < env.t and not getattr(env, "other", False) and env.t - env.bump >= 30:
            env.other = True
            env.bump = env.t                                      # someone else's Kanban bump
    env.sleep = sleep
    rc, out = go(tmp, env)
    assert rc == 0, out
    t_mint = [t for k, _, t in env.calls if k == "mint"][0]
    t_enq = [t for k, _, t in env.calls if k == "prefire-enqueue"][0]
    assert t_mint >= t0 - 10 + 60
    assert t_enq - t_mint >= 60 + 30                              # 60 s after the newer (other lane's) bump


def test_fr11_busy_lock_retried_refusal_stops(w):
    tmp, env = w
    seq = [(2, "lock not taken"), (2, "lock not taken"), (0, "row(s) 1700, 1701 minted")]
    env.h["mint"] = lambda argv: seq.pop(0)
    rc, out = go(tmp, env)
    assert rc == 0, out
    assert env.kinds().count("mint") == 3 and env.sleeps.count(30) == 2 and "never forced" in out
    assert all("--force" not in a for k, a, _ in env.calls if k == "mint")
    env2 = Fake()
    env2.h["leg"] = w[1].h["leg"]
    env2.h["mint"] = (1, "✗ lint: 6 cells")
    (tmp / "briefs" / "00000t1-x.md").unlink()
    rc, out = go(tmp, env2)
    assert rc == 1 and "✗ step 5 mint: kanban_write exit 1" in out and "prefire-enqueue" not in env2.kinds()


def test_fr12_prefire_enqueue_refusal_stops_before_enqueue(w):
    tmp, env = w
    env.h["prefire-enqueue"] = (1, "  • A2 SIZING — declared estimate 25m is under the 30m floor")
    rc, out = go(tmp, env)
    assert rc == 1 and "✗ step 7 enqueue: prefire --enqueue exit 1 — A2 SIZING" in out
    assert "re-run with --rows 1700,1701" in out and "enqueue" not in env.kinds()


def test_fr13_rows_given_skips_the_mint(w):
    tmp, env = w
    rc, out = go(tmp, env, "--rows", "1800,1801")
    assert rc == 0, out
    assert "mint" not in env.kinds() and "already minted (--rows)" in out
    assert "## Kanban: 1800, 1801" in (tmp / "briefs" / "00000t1-x.md").read_text()


def test_fr14_enqueue_during_steps_3_4_runs_them_again(w):
    tmp, env = w
    n = []

    def draft(argv):
        n.append(1)
        if len(n) == 1:
            env.enq = {"00lane-a.md": env.t}                      # another lane enqueued while the draft ran
        return 0, "=== b: DRAFT ✅ ready to mint — 0 problems"
    env.h["draft"] = draft
    rc, out = go(tmp, env)
    assert rc == 0, out
    assert env.kinds().count("draft") == 2 and env.kinds().count("apply-check") == 2 and "again" in out
    t_mint = [t for k, _, t in env.calls if k == "mint"][0]
    assert t_mint - env.calls[[k for k, _, _ in env.calls].index("draft")][2] >= 60


def test_fr15_gap_floor_and_row_placeholder_left(w, tmp_path):
    tmp, env = w
    s = fr.load_spec(tmp / "spec.json")
    s["min_gap_s"] = 5
    (tmp / "s2.json").write_text(json.dumps(s))
    assert fr.load_spec(tmp / "s2.json")["min_gap_s"] == 60
    Path(s["rows"][1]).write_text(ROW.replace("{N}", "2").replace("what", "{LEG:nosuch}"))
    rc, out = go(tmp, env)
    assert rc == 1 and "✗ step 5 mint: row file" in out and "{LEG:nosuch}" in out and env.minted == 0


def test_fr16_helpers():
    t = "#!queue x\n## Repo: orchestrator\n## Depends-on: 00a\n"
    assert fr.with_depends(t, ["00a", "00b"]).splitlines()[2] == "## Depends-on: 00a, 00b"
    assert fr.with_depends(t, ["00a"]) == t
    home = str(Path("~").expanduser())
    text = "a `~/_eos/s/patches/p.patch` b %s/_eos/s/patches/p.patch c `~/_eos/s/patches/q.patch`" % home
    assert fr.other_patch_paths(text, "~/_eos/s/patches/p.patch", lambda p: True) == ["~/_eos/s/patches/q.patch"]
    assert fr.other_patch_paths(text + " prose `~/_eos/….patch`", "~/_eos/s/patches/p.patch",
                                lambda p: p.endswith("q.patch")) == ["~/_eos/s/patches/q.patch"]   # no file: not read
    assert fr.placeholders_left("{ROW1} {NOW} {SHA8} {VERSION}") == ["{ROW1}", "{SHA8}"]
