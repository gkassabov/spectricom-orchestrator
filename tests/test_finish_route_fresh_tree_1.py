"""[FINISH-FRESH-TREE-1] S7-CORE-87 Lane FR1 (FR-1, George 2026-12-18 12:15 ET "yes on both"; L-861). Fixtures and a
fake world only: nothing here runs git, a leg, prefire, kanban_write or queue_daemon, mints or enqueues.
  FT-1  a worktree tree whose HEAD is live main: pin_leg runs, said; the run finishes
  FT-2  a worktree tree at an older main (PSV4T attempt 3: 8370cc15 vs 1493956b): BLOCKED(environment) "stale tree",
        exit 3, pin_leg never runs, nothing minted, stage `blocked at step 3 (environment)` — never `red at step`
  FT-3  an archive copy: its `main <sha>` commit subject is the base — at live main runs, older is BLOCKED
  FT-4  a tree HEAD not in the target repo and no `main <sha>` subject: the spec `base` decides; none → BLOCKED
        "cannot tell"
  FT-5  pin_leg with no cwd: the spec `base` decides (older → BLOCKED); no base → runs as before, said
  FT-6  no new PIN hit at step 3: the tree is not read (nothing to run there)
  FT-7  pin_leg exit 1 "No test files found" (vitest) on a PIN-named file → BLOCKED(environment), not FAIL
  FT-8  pin_leg exit 4 "file or directory not found" (pytest), or the file absent under cwd → BLOCKED(environment)
  FT-9  pin_leg exit 1 on a real assertion with the file present → a red as before (exit 1, `red at step 3`)
  FT-10 --dry: a stale tree is `dry blocked at step 3 (environment)`, exit 3
  FT-11 FINISH_FRESH_TREE=off skips the base check, said; main() returns 3 for a BLOCKED run
  FT-12 helpers: same_sha (prefix either way, >= 7 hex); the stage log line a BLOCKED run writes is not a finisher red
        to opx5 (STAGE_RED)
"""
import json
import sys
from datetime import datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import finish_route as fr  # noqa: E402
import opx5  # noqa: E402

SHA = "ab" * 32
MAIN = "1493956b3243dbd414d20ae7c14051ae01edf1bd"            # live main at PSV4T attempt 4
OLD = "8370cc1512475844f205dde7a2c10be3fd15e61f"             # dry/psv4tf, cut before 00psax1 merged
AXE = "src/pages/portal/__tests__/portal-axe-wcag22-1.test.tsx"
DRAFT = """#!queue repo=orchestrator model=claude-opus-5-5
# Toni Batch — TEST
## Repo: orchestrator
## Kanban: {ROW1}
## Estimated runtime: 30-45 min
## DRY RUN (pasted)
- patch `~/_eos/sx/patches/own.patch` sha256 `{SHA}` at `{BASE7}`
- GREEN: {LEG:green}
"""
ROW = "| NEW | `X-1` (test; sha {SHA8}) | what | `~/_eos/sx/briefs/00000ft1-x.md` | READY (dry {LEG:green}) | m | t |\n"
VITEST_NONE = "\x1b[31mNo test files found, exiting with code 1\x1b[39m\n\nfilter: " + AXE + "\n"


class Fake(fr.Env):
    """A fake world on a fake clock. `tree` = {cwd: (HEAD, subject)}; `repo_has` = shas the target repo holds."""

    def __init__(self):
        self.t = 1_000_000.0
        self.calls = []
        self.tree = {}
        self.repo_has = {MAIN, OLD}
        self.files = None                                   # None: every file exists
        self.h = {"leg": (0, "5 passed in 0.1s"), "sha": (0, SHA + "  own.patch"), "apply-check": (0, ""),
                  "autofill": self.autofill, "draft": (0, "=== b: DRAFT ✅ ready to mint — 0 problems"),
                  "mint": (0, "ok SCP_Kanban_v0-9: row(s) 1700 minted READY after the highest row"),
                  "prefire-enqueue": (0, "ALL PASS"), "enqueue": (0, '{"ok": true}'),
                  "pin-leg": (0, "Test Files  1 passed (1)\n      Tests  41 passed (41)")}
        self.n_autofill = 0
        self.hit = [AXE]

    def autofill(self, argv):
        self.n_autofill += 1
        if self.n_autofill == 2 and self.hit:                # step 3: a test file new on live main
            return 1, "".join("TO REVIEW: %s — new on main (re-pin, grant or run it)\n" % h for h in self.hit)
        return 1, "· nothing"

    def git(self, argv):
        if argv[-2:] == ["rev-parse", "main"]:
            return 0, MAIN + "\n"
        cwd = argv[2]
        if argv[3:] == ["rev-parse", "HEAD"]:
            return (0, self.tree[cwd][0] + "\n") if cwd in self.tree else (128, "fatal: not a git repository")
        if argv[3:5] == ["log", "-1"]:
            return 0, self.tree[cwd][1] + "\n"
        if argv[3:5] == ["cat-file", "-e"]:
            return (0, "") if argv[5].split("^")[0] in self.repo_has else (128, "fatal: Not a valid object name")
        raise AssertionError("unexpected git call %s" % argv)

    def run(self, kind, argv, cwd=None, timeout=None, log=None):
        self.calls.append((kind, argv, cwd))
        h = self.git if kind == "git" else self.h[kind]
        rc, out = h(argv) if callable(h) else h
        if log:
            log.parent.mkdir(parents=True, exist_ok=True)
            log.write_text(out)
        return rc, out

    def now(self):
        return self.t

    def sleep(self, s):
        self.t += s

    def status(self, orch):
        return {}

    def enqueued(self, orch):
        return {}

    def newest_bump(self, kdir):
        return 0.0

    def is_file(self, path):
        return True if self.files is None else path in self.files

    def exists(self, path):
        return False

    def kinds(self):
        return [k for k, _, _ in self.calls]


@pytest.fixture
def w(tmp_path):
    (tmp_path / "orch" / "queue" / "done").mkdir(parents=True)
    (tmp_path / "briefs").mkdir()
    (tmp_path / "draft.md").write_text(DRAFT)
    (tmp_path / "row-1.txt").write_text(ROW)
    (tmp_path / "ran.txt").write_text("src/a.test.ts\n")
    spec = {"brief": "00000ft1-x.md", "draft": str(tmp_path / "draft.md"), "rows": [str(tmp_path / "row-1.txt")],
            "patch": "~/_eos/sx/patches/own.patch", "briefs_dir": str(tmp_path / "briefs"), "by": "test",
            "work": str(tmp_path / "work"), "orch_dir": str(tmp_path / "orch"), "repo_dir": str(tmp_path / "repo"),
            "kanban_dir": str(tmp_path / "k"), "ran": str(tmp_path / "ran.txt"),
            "stage_log": str(tmp_path / "stages.jsonl"), "session_log": str(tmp_path / "session-log.md"),
            "legs": [{"name": "green", "cmd": "true"}],
            "pin_leg": {"cmd": "npx vitest run {FILES}", "cwd": str(tmp_path / "dry")}}
    (tmp_path / "spec.json").write_text(json.dumps(spec))
    return tmp_path, Fake()


def go(tmp_path, env, *args, **spec_over):
    s = json.loads((tmp_path / "spec.json").read_text())
    for k, v in spec_over.items():
        if v is None:
            s.pop(k, None)
        else:
            s[k] = v
    (tmp_path / "spec.json").write_text(json.dumps(s))
    out = []
    spec = fr.load_spec(tmp_path / "spec.json")
    rc = fr.Finisher(spec, env, dry="--dry" in args, say=out.append).run()
    return rc, "\n".join(out)


def stages(tmp):
    p = tmp / "stages.jsonl"
    return [json.loads(l)["stage"] for l in p.read_text().splitlines()] if p.exists() else []


def assert_blocked(tmp, env, rc, out, words, pre=""):
    assert rc == 3, out
    assert "⊘ step 3 pin: BLOCKED(environment) — " + words in out, out
    assert "not a product attempt, nothing minted" in out
    assert not {"mint", "prefire-enqueue", "enqueue"} & set(env.kinds())
    assert stages(tmp)[-1] == pre + "blocked at step 3 (environment)"
    assert not any("red at step" in s for s in stages(tmp))


def test_ft1_tree_at_live_main_runs_pin_leg(w):
    tmp, env = w
    env.tree[str(tmp / "dry")] = (MAIN, "fix: something")
    rc, out = go(tmp, env)
    assert rc == 0, out
    assert "pin-leg" in env.kinds() and "pin_leg's tree %s is at live main 1493956b (tree HEAD)" % (tmp / "dry") in out
    assert stages(tmp)[-1] == "enqueued"


def test_ft2_stale_worktree_is_blocked_before_pin_leg(w):
    tmp, env = w
    env.tree[str(tmp / "dry")] = (OLD, "fix: 00psv3m-portal-menu-v5-bundle-1 — 1 briefs")
    rc, out = go(tmp, env)
    assert_blocked(tmp, env, rc, out,
                   "stale tree: base 8370cc15 ≠ main 1493956b — re-cut %s at live main" % (tmp / "dry"))
    assert AXE in out and "pin-leg" not in env.kinds()
    assert "blocked at step 3 (environment)" in (tmp / "session-log.md").read_text()


def test_ft3_archive_copy_reads_its_main_subject(w):
    tmp, env = w
    env.tree[str(tmp / "dry")] = ("9aaebc104f9c578b0c04476526ee8e2bee6f9415", "main " + MAIN)
    rc, out = go(tmp, env)
    assert rc == 0 and "(tree commit 'main <sha>')" in out, out
    env = Fake()
    env.tree[str(tmp / "dry")] = ("9aaebc104f9c578b0c04476526ee8e2bee6f9415", "main " + OLD)
    rc, out = go(tmp, env)
    assert_blocked(tmp, env, rc, out, "stale tree: base 8370cc15 ≠ main 1493956b")


def test_ft4_unknown_tree_falls_back_to_spec_base(w):
    tmp, env = w
    local = "77" * 20
    env.tree[str(tmp / "dry")] = (local, "lane commit")       # not in the target repo, no `main <sha>` subject
    rc, out = go(tmp, env, base=MAIN[:8])
    assert rc == 0 and "(spec base)" in out, out
    env = Fake()
    env.tree[str(tmp / "dry")] = (local, "lane commit")
    rc, out = go(tmp, env, base=OLD)
    assert_blocked(tmp, env, rc, out, "stale tree: base 8370cc15 ≠ main 1493956b")
    env = Fake()
    env.tree[str(tmp / "dry")] = (local, "lane commit")
    rc, out = go(tmp, env, base=None)
    assert_blocked(tmp, env, rc, out, "cannot tell the base of pin_leg's tree: ")
    assert "is not a commit of" in out
    env = Fake()                                               # cwd is no git tree at all
    rc, out = go(tmp, env, base=None)
    assert_blocked(tmp, env, rc, out, "cannot tell the base of pin_leg's tree: %s is not a git tree" % (tmp / "dry"))


def test_ft5_pin_leg_without_cwd(w):
    tmp, env = w
    rc, out = go(tmp, env, pin_leg={"cmd": "cd /x && npx vitest run {FILES}"}, base=OLD)
    assert_blocked(tmp, env, rc, out, "stale tree: base 8370cc15 ≠ main 1493956b — re-cut the tree at live main")
    env = Fake()
    rc, out = go(tmp, env, pin_leg={"cmd": "cd /x && npx vitest run {FILES}"}, base=None)
    assert rc == 0, out
    assert "pin_leg names no cwd and the spec no base — its tree's base not checked, said" in out
    assert "pin-leg" in env.kinds()


def test_ft6_no_new_hit_reads_no_tree(w):
    tmp, env = w
    env.hit = []
    rc, out = go(tmp, env)
    assert rc == 0, out
    assert not [a for k, a, _ in env.calls if k == "git" and a[2] == str(tmp / "dry")]
    assert "pin-leg" not in env.kinds()


def test_ft7_no_test_files_found_is_blocked_not_fail(w, monkeypatch):
    tmp, env = w
    monkeypatch.setenv("FINISH_FRESH_TREE", "off")             # PSV4T attempt 3 as it ran: no base check
    env.h["pin-leg"] = (1, VITEST_NONE)
    rc, out = go(tmp, env)
    assert_blocked(tmp, env, rc, out, "pin_leg exit 1 found no test file for %s" % AXE)
    assert "(No test files found)" in out and "✗ step 3" not in out


def test_ft8_pytest_not_found_or_file_absent_is_blocked(w, monkeypatch):
    tmp, env = w
    env.tree[str(tmp / "dry")] = (MAIN, "x")
    env.hit = ["tests/test_new.py"]
    env.h["pin-leg"] = (4, "ERROR: file or directory not found: tests/test_new.py\n\nno tests ran in 0.01s")
    rc, out = go(tmp, env)
    assert_blocked(tmp, env, rc, out, "pin_leg exit 4 found no test file for tests/test_new.py")
    env = Fake()
    env.tree[str(tmp / "dry")] = (MAIN, "x")
    env.hit = ["tests/test_new.py", "tests/test_old.py"]
    env.files = {str(tmp / "dry" / "tests/test_old.py")}
    env.h["pin-leg"] = (1, "1 failed")
    rc, out = go(tmp, env)
    assert_blocked(tmp, env, rc, out, "pin_leg exit 1 found no test file for tests/test_new.py in %s (absent under "
                                      "cwd)" % (tmp / "dry"))


def test_ft9_a_real_failure_stays_a_red(w):
    tmp, env = w
    env.tree[str(tmp / "dry")] = (MAIN, "x")
    env.h["pin-leg"] = (1, " FAIL  " + AXE + " > AX-3\nAssertionError: expected 1 violation\n Tests  1 failed | 40 passed")
    rc, out = go(tmp, env)
    assert rc == 1, out
    assert "✗ step 3 pin: pin_leg exit 1 on %s" % AXE in out and "BLOCKED" not in out
    assert stages(tmp)[-1] == "red at step 3"


def test_ft10_dry_run_stale_tree(w):
    tmp, env = w
    env.tree[str(tmp / "dry")] = (OLD, "x")
    rc, out = go(tmp, env, "--dry")
    assert_blocked(tmp, env, rc, out, "stale tree: base 8370cc15 ≠ main 1493956b", pre="dry ")


def test_ft11_kill_switch_and_main_exit_code(w, monkeypatch):
    tmp, env = w
    env.tree[str(tmp / "dry")] = (OLD, "x")
    monkeypatch.setenv("FINISH_FRESH_TREE", "off")
    rc, out = go(tmp, env)
    assert rc == 0 and "FINISH_FRESH_TREE=off — pin_leg's tree base not checked, said" in out, out
    monkeypatch.delenv("FINISH_FRESH_TREE")
    env = Fake()
    env.tree[str(tmp / "dry")] = (OLD, "x")
    assert fr.main([str(tmp / "spec.json")], env=env) == 3


def test_ft12_helpers():
    assert fr.same_sha(MAIN, MAIN[:7]) and fr.same_sha(MAIN[:8], MAIN) and fr.same_sha(MAIN.upper(), MAIN)
    assert not fr.same_sha(MAIN, OLD) and not fr.same_sha(MAIN[:6], MAIN) and not fr.same_sha("", MAIN)
    assert not opx5.STAGE_RED.search("blocked at step 3 (environment)")
    assert not opx5.STAGE_RED.search("dry blocked at step 3 (environment)")
    assert opx5.STAGE_RED.search("red at step 3")
    assert issubclass(fr.Blocked, fr.Red)
    assert str(fr.Blocked("3 pin", "x")) == "⊘ step 3 pin: BLOCKED(environment) — x"
