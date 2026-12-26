# filename: tests/test_look_once_and_own_1.py
"""LOOK-ONCE-LIST-MERGED-OWN-TESTS-BUNDLE-1 (S7-CORE-100 Lane AU100; Kanban 2702, 2703, 2704; George 2026-12-26 10:05 ET, question 21).

  TM (PREVIEW-TEN-MINUTES-1)   after a red step 0, ten minutes long, a moved queue or board alone starts no second look; a changed brief or
                               tree does, at once, and so does a red that is about the queue or the board
  MS (MERGED-SINCE-CUT-1)      what was merged since the patch was cut is listed before the mint and in a dry run; it holds nothing
  LP (LIGHT-PROBE-OWN-TESTS-1) the light probe's door: only test files the patch adds or edits; else nothing runs
The finisher's cases use the fake world of tests/test_finish_route_1.py; the others small git repos. All in tmp_path."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(1, str(ROOT / "tests"))
sys.path.append(str(ROOT / "scripts"))
from test_finish_route_preview_drywhen_1 import CLEAN, go, w  # noqa: E402,F401
from test_slot_and_tries_1 import commit, g, git, previews  # noqa: E402,F401

DOOR = ROOT / "scripts" / "light_probe.py"


# ── TM ───────────────────────────────────────────────────────────────────────────────────────────────────────────────
def move(tmp, what):
    if what == "queue":
        q = tmp / "orch" / "queue"
        (q / ("00a%d.md" % len(list(q.glob("*.md"))))).write_text("x")
    else:
        (tmp / "k").mkdir(exist_ok=True)
        (tmp / "k" / "SCP_Kanban_v0-9.md").write_text("moved\n")


@pytest.mark.parametrize("what", ["queue", "board"])
def test_tm1_only_the_queue_or_the_board_moved_the_red_is_said_once_more(g, what):  # noqa: F811
    tmp, env = g
    go(tmp, env, "--preview")
    move(tmp, what)
    env.t += 599
    rc, out = go(tmp, env, "--preview")
    assert rc == 1 and previews(env) == 1, out
    assert "(PREVIEW-TEN-MINUTES-1)" in out and "    • SITSTR ❌" in out and "    • OPX-1 ❌" in out and "2 problem(s) in the brief's own words" in out
    assert out.rstrip().endswith("FINISH_PREVIEW_SPIN=off")


@pytest.mark.parametrize("what", ["queue", "board"])
def test_tm2_after_ten_minutes_it_is_looked_at(g, what):  # noqa: F811
    tmp, env = g
    go(tmp, env, "--preview")
    move(tmp, what)
    env.t += 600
    env.h["preview"] = (0, CLEAN)
    assert go(tmp, env, "--preview")[0] == 0 and previews(env) == 2


def test_tm2_the_ten_minutes_run_from_the_last_look_not_from_the_last_refusal(g):  # noqa: F811
    tmp, env = g
    go(tmp, env, "--preview")
    for _ in range(2):
        move(tmp, "queue")
        env.t += 300
        go(tmp, env, "--preview")
    assert previews(env) == 2


@pytest.mark.parametrize("what", ["draft", "row", "main"])
def test_tm3_a_changed_brief_or_tree_is_looked_at_at_once(g, what):  # noqa: F811
    tmp, env = g
    go(tmp, env, "--preview")
    move(tmp, "queue")
    if what == "main":
        commit(tmp / "repo")
    else:
        p = tmp / ("draft.md" if what == "draft" else "row-1.txt")
        p.write_text(p.read_text().replace("what", "what else") if what == "row" else p.read_text() + "\none word\n")
    env.h["preview"] = (0, CLEAN)
    assert go(tmp, env, "--preview")[0] == 0 and previews(env) == 2


@pytest.mark.parametrize("line", ["A11 DEPENDS-ON — 00000a-b is not merged, nowhere in queue/", "BUGROWS ❌ SCA-X-1 is not open", "HDR ❌ '## Kanban:' names 1700, which is no READY row"])
def test_tm4_a_red_about_the_queue_or_the_board_is_looked_at_again(g, line):  # noqa: F811
    tmp, env = g
    env.h["preview"] = (1, "=== b: DRAFT ⛔ 1 problem(s)\n  • %s\n" % line)
    go(tmp, env, "--preview")
    move(tmp, "queue")
    go(tmp, env, "--preview")
    assert previews(env) == 2


def test_tm4_a_name_that_only_sounds_like_the_board_is_no_reason_to_look_again(g):  # noqa: F811
    tmp, env = g
    env.h["preview"] = (1, "=== b: DRAFT ⛔ 1 problem(s)\n  • SITSTR ❌ sit/patient-linked-row.spec.ts holds words of this patch\n  • OPX-1 ❌ row 393 (D-S7CORE33-20)\n")
    go(tmp, env, "--preview")
    move(tmp, "queue")
    go(tmp, env, "--preview")
    assert previews(env) == 1


def test_tm5_the_switch_and_a_record_of_before(g, monkeypatch):  # noqa: F811
    tmp, env = g
    go(tmp, env, "--preview")
    kept = tmp / "work" / "preview.red.json"
    old = json.loads(kept.read_text())
    kept.write_text(json.dumps({k: old[k] for k in ("key", "at", "words", "lines")}))          # as main writes it today
    move(tmp, "queue")
    go(tmp, env, "--preview")
    assert previews(env) == 2
    move(tmp, "board")
    monkeypatch.setenv("FINISH_PREVIEW_SPIN", "off")
    go(tmp, env, "--preview")
    assert previews(env) == 3


# ── MS ───────────────────────────────────────────────────────────────────────────────────────────────────────────────
def merged(repo, *names):
    for n in names:
        git(repo, "commit", "-q", "--allow-empty", "-m", n)


def head(repo):
    return subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()


def listed(out):
    lines = out.splitlines()
    at = next(i for i, l in enumerate(lines) if "merged since the patch was cut" in l)
    return lines[at], [l.strip() for l in lines[at + 1:] if l.startswith("    · ")]


@pytest.mark.parametrize("args", [("--dry",), ()])
def test_ms1_every_merge_since_the_cut_is_listed_before_the_mint(g, args):  # noqa: F811
    tmp, env = g
    env.h["preview"] = (0, CLEAN)
    base = head(tmp / "repo")
    merged(tmp / "repo", "ONE-1 (Kanban 1) the first", "TWO-1 (Kanban 2) the second")
    rc, out = go(tmp, env, *args, base=base)
    assert rc == 0, out
    first, rows = listed(out)
    assert base[:8] in first and "2, read them" in first
    assert ["TWO-1" in rows[0], "ONE-1" in rows[1]] == [True, True]
    if not args:
        assert out.index("merged since the patch was cut") < out.index("step 5 mint: rows")


def test_ms2_nothing_merged_is_said(g):  # noqa: F811
    tmp, env = g
    rc, out = go(tmp, env, "--dry", base=head(tmp / "repo"))
    assert rc == 0 and "cut at %s: nothing" % head(tmp / "repo")[:8] in out


def test_ms3_the_base_of_the_tree_when_the_spec_names_none(g):  # noqa: F811
    tmp, env = g
    base = head(tmp / "repo")
    git(tmp / "copy", "init", "-q")
    merged(tmp / "copy", "main %s" % base)
    merged(tmp / "repo", "ONE-1 (Kanban 1) the first")
    rc, out = go(tmp, env, "--dry", pin_leg={"cmd": "true {FILES}", "cwd": str(tmp / "copy")})
    assert "ONE-1" in listed(out)[1][0], out


@pytest.mark.parametrize("over", [{}, {"base": "f" * 40}, {"repo_dir": "gone", "base": "f" * 40}])
def test_ms4_what_cannot_be_read_is_said_and_holds_nothing(g, over):  # noqa: F811
    tmp, env = g
    rc, out = go(tmp, env, **over)
    assert rc == 0 and "NOT READ" in listed(out)[0] and "enqueue" in env.kinds(), out


# ── LP ───────────────────────────────────────────────────────────────────────────────────────────────────────────────
@pytest.fixture
def copy(tmp_path):
    d = tmp_path / "copy"
    (d / "src").mkdir(parents=True)
    for n in ("older", "edited", "gone"):
        (d / "src" / ("%s.test.ts" % n)).write_text("test\n")
    git(d, "init", "-q")
    git(d, "add", "-A")
    commit(d)
    (d / "src" / "edited.test.ts").write_text("test two\n")
    (d / "src" / "added.test.ts").write_text("test\n")
    (d / "src" / "gone.test.ts").unlink()
    return d


def door(*argv, cwd=None):
    r = subprocess.run([sys.executable, str(DOOR), *map(str, argv)], capture_output=True, text=True, cwd=cwd)
    return r.returncode, r.stdout + r.stderr


def ran(tmp):
    return ["--", sys.executable, "-c", "open(%r, 'a').write('x'); raise SystemExit(7)" % str(tmp / "ran")]


def test_lp1_the_patchs_own_files_go_through_and_the_exit_is_the_commands(copy, tmp_path):
    rc, out = door(copy, "src/edited.test.ts", "src/added.test.ts", *ran(tmp_path))
    assert rc == 7 and (tmp_path / "ran").read_text() == "x", out
    git(copy, "add", "-A")                                      # staged is the same
    assert door(copy, "src/edited.test.ts", "src/added.test.ts")[0] == 0


@pytest.mark.parametrize("name", ["src/older.test.ts", "src/gone.test.ts", "src/none.test.ts", "../copy/src/older.test.ts", "src", "/etc/hosts"])
def test_lp2_any_other_file_is_refused_with_the_rules_words_and_nothing_runs(copy, tmp_path, name):
    rc, out = door(copy, "src/added.test.ts", name, *ran(tmp_path))
    assert rc == 3 and "D-S7CORE98-09" in out and "no older test runs before the queue" in out and name in out, out
    assert "added.test.ts is no test" not in out and not (tmp_path / "ran").exists()


def test_lp3_a_testers_copy_has_the_patch_committed_and_names_the_patch(copy, tmp_path):
    p = tmp_path / "own.patch"
    git(copy, "add", "-A")
    p.write_text(subprocess.run(["git", "-C", str(copy), "diff", "--cached", "HEAD"], capture_output=True, text=True).stdout)
    commit(copy)
    assert door(copy, "src/edited.test.ts")[0] == 3
    assert door("--patch", p, copy, "src/edited.test.ts", "src/added.test.ts")[0] == 0
    assert door("--patch", p, copy, "src/older.test.ts")[0] == 3
    assert door("--patch", tmp_path / "none.patch", copy, "src/edited.test.ts")[0] == 3
    (copy / "zz-tester.test.ts").write_text("test\n")
    assert door("--patch", p, copy, "zz-tester.test.ts")[0] == 0


def test_lp4_what_cannot_be_read_is_refused(tmp_path, copy):
    (tmp_path / "bare").mkdir()
    (tmp_path / "bare" / "a.test.ts").write_text("x")
    for d, f in ((tmp_path / "bare", "a.test.ts"), (tmp_path / "none", "a.test.ts"), (copy / "src", "added.test.ts")):
        rc, out = door(d, f, *ran(tmp_path))
        assert rc == 3 and not (tmp_path / "ran").exists(), out


@pytest.mark.parametrize("argv", [[], ["x"], ["--patch"], ["x", "a.test.ts", "--"], ["x", "--all"]])
def test_lp5_a_wrong_call(argv):
    assert door(*argv)[0] == 2


def test_lp6_the_lane_card_names_the_door():
    assert "scripts/light_probe.py" in (ROOT / "scripts" / "lane_card.md").read_text(encoding="utf-8")
