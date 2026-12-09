"""[HEAVY-LEG-NO-WIDE-GREP-1] Kanban 1311 — SESSION-BOOT rule -19 (d) (D-S7CORE76-19: no repo-wide / _eos-wide greps)
enforced by scripts/heavy_leg.py: a leg that is a recursive grep (grep / egrep / fgrep -r / -R, rg) over a repo root,
~/_eos or $HOME is refused (exit 8, the rule printed, nothing run, before any lock wait); a path-scoped grep runs.
  W1 refused: grep -rn over the repo root (by path, by `.`, by no path), ~/_eos, $HOME, `~`; rg with no path; a
     `bash -c` leg (a pipeline, a `cd <root> &&`); `--recursive` and `-R`.
  W2 passes: a narrower folder or file under the repo, a non-recursive grep, rg on a file, any non-grep leg.
  W3 end to end: the refusal runs nothing and names the rule; the path-scoped leg runs.
Tmp dirs, a tmp HOME, a tmp lock and a tmp queue-state only; never the live heavy.lock, queue or daemon state."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
HL = ROOT / "scripts" / "heavy_leg.py"
sys.path.insert(0, str(ROOT / "scripts"))
import heavy_leg  # noqa: E402

RULE = "SESSION-BOOT rule -19 (d) no repo-wide greps"


@pytest.fixture
def home(tmp_path):
    h = tmp_path / "home"
    (h / "_eos" / "s77").mkdir(parents=True)
    repo = h / "repo"
    (repo / ".git").mkdir(parents=True)
    (repo / "scripts").mkdir()
    (repo / "scripts" / "x.py").write_text("needle\n")
    return h


@pytest.mark.parametrize("cmd, cwd", [
    (["grep", "-rn", "needle", "{repo}"], "{home}"),
    (["grep", "-rn", "needle", "."], "{repo}"),
    (["grep", "-rn", "needle"], "{repo}"),
    (["grep", "-R", "-e", "needle", "{home}/_eos"], "{repo}"),
    (["grep", "--recursive", "needle", "{home}"], "{repo}"),
    (["egrep", "-rl", "needle", "scripts", "."], "{repo}"),
    (["rg", "-n", "needle"], "{repo}"),
    (["rg", "-g", "*.py", "needle", "{repo}"], "{home}"),
    (["bash", "-c", "grep -rn needle ~/_eos | head -5"], "{repo}"),
    (["bash", "-c", "cd {repo} && grep -rIn --include=*.py needle ."], "{home}"),
    (["sh", "-c", "grep -rn needle $HOME 2>/dev/null; true"], "{repo}"),
])
def test_W1_a_recursive_grep_over_a_root_is_refused(home, cmd, cwd):
    fill = {"home": str(home), "repo": str(home / "repo")}
    cmd = [w.format(**fill) for w in cmd]
    why = heavy_leg.wide_grep_refusal(cmd, Path(cwd.format(**fill)), home)
    assert why and "searches" in why, (cmd, why)


@pytest.mark.parametrize("cmd", [
    ["grep", "-rn", "needle", "scripts"],
    ["grep", "-rn", "needle", "{repo}/scripts/x.py"],
    ["grep", "-rn", "-e", "needle", "{home}/_eos/s77"],
    ["grep", "-n", "needle", "."],
    ["rg", "needle", "scripts/x.py"],
    ["bash", "-c", "grep -rn needle scripts | head -5"],
    ["python3", "-m", "pytest", "-q", "tests/test_x.py"],
])
def test_W2_a_path_scoped_or_non_recursive_leg_passes(home, cmd):
    cmd = [w.format(home=home, repo=home / "repo") for w in cmd]
    assert heavy_leg.wide_grep_refusal(cmd, home / "repo", home) == "", cmd


def _run(tmp_path, home, *cmd):
    q = tmp_path / "queue-state.json"
    q.write_text(json.dumps({"current_batch": None, "full_gate_running": None}))
    env = dict(os.environ, HOME=str(home))
    env.pop("HEAVY_LOCK", None)
    args = ["run", "--state", str(tmp_path / "s.json"), "--lock", str(tmp_path / "heavy.lock"), "--lock-wait", "1",
            "--queue-state", str(q), "--queue-dir", str(tmp_path / "queue"), "--watch-every", "0.2",
            "--log", str(tmp_path / "leg.log"), "--", *cmd]
    return subprocess.run([sys.executable, str(HL), *args], capture_output=True, text=True, env=env, timeout=60,
                          cwd=str(home / "repo"))


def test_W3_end_to_end_refused_runs_nothing_and_scoped_runs(tmp_path, home):
    r = _run(tmp_path, home, "grep", "-rn", "needle", ".")
    assert r.returncode == heavy_leg.EXIT_WIDE_GREP == 8, r
    st = json.loads((tmp_path / "s.json").read_text())
    assert st["state"] == "refused" and st["pid"] is None and RULE in st["lines"][-1], st
    assert not (tmp_path / "heavy.lock").exists(), "a refused leg waited for the lock"
    r = _run(tmp_path, home, "grep", "-rn", "needle", "scripts")
    assert r.returncode == 0, r
    assert "needle" in (tmp_path / "leg.log").read_text()
