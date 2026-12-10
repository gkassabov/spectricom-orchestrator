"""LANE-GREP-HOOK-1 (Kanban 1380; retro S7-CORE-77 P7; SESSION-BOOT rule -19 (d); L-753, L-728).

  G1  executor/hooks/long_wait.py (the executor's PreToolUse Bash hook) refuses a recursive grep / rg or a find over
      $HOME, ~/_eos or `/` — `cd` into one first, `bash -c`, pipes and lists included — with one `🛡 wide grep:` line
  G2  the executor's normal reads stay allowed: a repo root, a subdirectory or a file, git grep, a heredoc body or a
      commit message that only mentions a wide grep, a non-recursive grep
  G3  a wide-grep denial appends one NDJSON line, source wide-grep, to <state dir>/logs/opx/denials.ndjson; nothing
      else is logged
  G4  TONI_WIDE_GREP=off turns the half off; TONI_LONG_WAIT=off still turns the whole hook off; the other halves hold
  G5  without heavy_leg's reader a grep fails closed; every other command is judged as before
  G6  the grep reading is heavy_leg's _grep_paths (one owner, 1311); no settings file changes
  G7  scripts/opx5.py cell 4 counts the window's wide-grep denials and still says prefire A12–A14 is not measured
"""

import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
HOOK = ROOT / "executor" / "hooks" / "long_wait.py"
NPM_FROZEN = ROOT / "executor" / "hooks" / "npm_frozen.py"
sys.path.insert(0, str(ROOT / "scripts"))
import opx5  # noqa: E402


@pytest.fixture
def box(tmp_path):
    """A home with ~/_eos/s1/briefs/a.md, a repo root (holds .git) and a state dir."""
    home = tmp_path / "home"
    (home / "_eos" / "s1" / "briefs").mkdir(parents=True)
    (home / "_eos" / "s1" / "briefs" / "a.md").write_text("x\n")
    repo = home / "repo"
    (repo / ".git").mkdir(parents=True)
    (repo / "src").mkdir()
    state = tmp_path / "orch"
    state.mkdir()
    return {"home": home, "repo": repo, "state": state}


def run(box, command, cwd=None, hook=HOOK, **env_extra):
    env = {"PATH": os.environ["PATH"], "HOME": str(box["home"]), "TONI_GUARDS_HOME": str(box["state"])}
    env.update(env_extra)
    stdin = json.dumps({"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(cwd or box["repo"])})
    return subprocess.run([sys.executable, str(hook)], input=stdin, capture_output=True, text=True, env=env,
                          timeout=30)


def logged(box):
    p = box["state"] / "logs" / "opx" / "denials.ndjson"
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()] if p.exists() else []


WIDE = [
    ("grep -rn foo ~/_eos", "_eos"),
    ("grep -R foo $HOME", "home"),
    ("egrep -rl foo ${HOME}/_eos/", "_eos"),
    ("rg foo ~", "home"),
    ("rg -n --glob '*.md' foo ~/_eos", "_eos"),
    ("find ~/_eos -name '*.md'", "_eos"),
    ("find -L / -name x 2>/dev/null", "/"),
    ("cd ~/_eos && grep -rn foo .", "_eos"),
    ("cd ~ && find . -name x", "home"),
    ("bash -c 'grep -R foo ~/_eos | head'", "_eos"),
    ("ls; grep -rln x ~/_eos | wc -l", "_eos"),
]


@pytest.mark.parametrize("command, where", WIDE)
def test_G1_a_workspace_wide_search_is_refused(box, command, where):
    r = run(box, command)
    want = {"_eos": box["home"] / "_eos", "home": box["home"], "/": Path("/")}[where]
    assert r.returncode == 2, r.stderr
    assert r.stderr.startswith("🛡 wide grep: `") and f"` searches {want} — rule -19 (d)" in r.stderr


ALLOWED = [
    "grep -rn foo .",
    "grep -rn foo src/ tests/",
    "grep -n foo ~/_eos/s1/briefs/a.md",
    "grep -rn foo ~/_eos/s1/briefs/",
    "find ~/_eos/s1 -name a.md",
    "find . -name '*.py' | head",
    "git grep -n foo -- scripts",
    "grep -c '' logs/x.log",
    "grep foo ~/_eos/s1/briefs/a.md ~/_eos/s1/briefs/b.md",
    "cat <<'EOF'\ngrep -rn foo ~/_eos\nEOF",
    "git commit -m 'grep -rn foo ~/_eos is refused now'",
    "venv/bin/python -m pytest -q tests/test_opx_denials.py",
    "sleep 30",
]


@pytest.mark.parametrize("command", ALLOWED)
def test_G2_the_executors_normal_reads_stay_allowed(box, command):
    r = run(box, command)
    assert (r.returncode, r.stderr) == (0, "")


def test_G3_a_denial_is_logged_once_with_source_wide_grep(box):
    run(box, "grep -rn foo .")
    run(box, "sleep 400")
    assert logged(box) == []
    run(box, "grep -rn foo ~/_eos")
    lines = logged(box)
    assert len(lines) == 1
    assert lines[0]["source"] == "wide-grep" and lines[0]["tool"] == "Bash" and lines[0]["cwd"] == str(box["repo"])
    assert lines[0]["detail"].startswith("🛡 wide grep: `grep -rn foo ~/_eos` searches ")
    assert datetime.strptime(lines[0]["at"], "%Y-%m-%dT%H:%M:%SZ")


def test_G3_no_state_dir_still_denies(box):
    r = run(box, "grep -rn foo ~/_eos", TONI_GUARDS_HOME=str(box["state"] / "absent"))
    assert r.returncode == 2 and r.stderr.startswith("🛡 wide grep:")


@pytest.mark.parametrize("value", ["off", "OFF", " Off "])
def test_G4_the_switch_turns_the_half_off(box, value):
    assert run(box, "grep -rn foo ~/_eos", TONI_WIDE_GREP=value).returncode == 0
    r = run(box, "sleep 2520", TONI_WIDE_GREP=value)
    assert r.returncode == 2 and r.stderr.startswith("🛡 long wait:")
    r = run(box, "pkill -f x", TONI_WIDE_GREP=value)
    assert r.returncode == 2 and r.stderr.startswith("🛡 pattern kill:")


def test_G4_the_whole_hook_switch_still_allows_all(box):
    assert run(box, "grep -rn foo ~/_eos", TONI_LONG_WAIT="off").returncode == 0


def test_G5_without_heavy_legs_reader_a_grep_fails_closed(box, tmp_path):
    hooks = tmp_path / "lone" / "executor" / "hooks"
    hooks.mkdir(parents=True)
    shutil.copy(HOOK, hooks / "long_wait.py")           # copies: no scripts/heavy_leg.py beside them
    shutil.copy(NPM_FROZEN, hooks / "npm_frozen.py")
    lone = hooks / "long_wait.py"
    r = run(box, "grep -rn foo src", hook=lone)
    assert r.returncode == 2 and r.stderr.startswith("🛡 wide grep: heavy_leg's grep reader could not be loaded (")
    assert run(box, "ls -la", hook=lone).returncode == 0
    assert run(box, "find ~/_eos/s1 -name a.md", hook=lone).returncode == 0
    assert run(box, "find ~/_eos -name a.md", hook=lone).returncode == 2


def test_G6_one_reader_and_no_new_settings_entry():
    src = HOOK.read_text()
    assert "import heavy_leg" in src and "heavy_leg._grep_paths" in src
    for f in (ROOT / "executor" / "settings").glob("*.json"):
        pre = json.loads(f.read_text())["hooks"]["PreToolUse"]
        assert sum("long_wait.py" in h["command"] for e in pre for h in e["hooks"]) == 1, f.name


def test_G7_opx5_cell_4_counts_the_windows_wide_grep_denials(tmp_path):
    log = tmp_path / "logs" / "opx" / "denials.ndjson"
    log.parent.mkdir(parents=True)
    rows = [("2026-12-09T10:00:00Z", "wide-grep"), ("2026-12-09T11:00:00Z", "wide-grep"),
            ("2026-12-08T11:00:00Z", "wide-grep"), ("2026-12-09T12:00:00Z", "permissions.deny")]
    log.write_text("\n".join(json.dumps({"at": a, "source": s}) for a, s in rows) + "\nnot json\n")
    since = datetime(2026, 12, 9, tzinfo=timezone.utc)
    until = datetime(2026, 12, 10, tzinfo=timezone.utc)
    cell = opx5.policy_cell(tmp_path, since, until)
    assert cell.startswith("policy violations wide-grep denials 2 (rule -19; logs/opx/denials.ndjson source wide-grep)")
    assert "prefire A12–A14 refusals not measured — " in cell
    assert opx5.row("S", tmp_path, since, until).split(" | ")[5] == cell
    assert "hook denials 1 (kill-hook 0, permissions.deny 1;" in opx5.denial_cell(tmp_path, since, until)  # cell 5 as before


def test_G7_no_denial_log_keeps_cell_4_not_measured(tmp_path):
    since = datetime(2026, 12, 9, tzinfo=timezone.utc)
    assert opx5.policy_cell(tmp_path, since, since) == ("policy violations not measured — prefire A12–A14 refusals "
                                                        "are not logged to a file this script reads")
