"""[LANE-WIDE-FIND-GUARD-1] S7-CORE-91 Lane OE4 (Lane SIM11 12-21 05:33 ET sent `bash -c 'ls …; find /home/gkassa
-maxdepth 6 -name …'` through desktop-commander — a home-wide find, rule #14 / -19 breach; RA-3: only adds refusals
and a count). scripts/heavy_leg.py wide_grep_refusal (the lane legs' and lane_proc spawn's refusal) now reads `find`
(start path $HOME, ~/_eos or `/`), `/` for grep / rg, and a nested `bash -c`; dc_slip_census counts such commands.
  WF-1  refused: find from $HOME / `~` / ~/_eos / `/` / no path in $HOME; grep -rn over `/`; SIM11's nested shape
  WF-2  passes: find from a lane dir, a repo dir, a session dir; a repo-root find; a non-find leg
  WF-3  end to end: a home-wide find leg is refused (exit 8), nothing run
  WF-4  dc_slip_census counts a wide search per lane, never prints the command; the summary line says it
Tmp dirs, a tmp HOME, a tmp lock and a tmp queue-state only."""
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
HL = ROOT / "scripts" / "heavy_leg.py"
sys.path.insert(0, str(ROOT / "scripts"))
import dc_slip_census as dc  # noqa: E402
import heavy_leg  # noqa: E402


@pytest.fixture
def home(tmp_path):
    h = tmp_path / "home"
    (h / "_eos" / "s91" / "lane-X").mkdir(parents=True)
    repo = h / "repo"
    (repo / ".git").mkdir(parents=True)
    (repo / "scripts").mkdir()
    (repo / "scripts" / "x.py").write_text("needle\n")
    return h


@pytest.mark.parametrize("cmd, cwd", [
    (["find", "{home}", "-name", "*x*"], "{repo}"),
    (["find", "~", "-maxdepth", "6", "-name", "*x*"], "{repo}"),
    (["find", "{home}/_eos", "-name", "*.md"], "{repo}"),
    (["find", "/", "-name", "x"], "{repo}"),
    (["find", "-L", "{home}", "-type", "f"], "{repo}"),
    (["find", "-name", "x"], "{home}"),
    (["find", "{home}/repo/scripts", "{home}", "-name", "x"], "{repo}"),
    (["grep", "-rn", "needle", "/"], "{repo}"),
    (["bash", "-c", "ls -d {home}/*/ ; find {home} -maxdepth 6 -name '*RM*' 2>/dev/null | head"], "{repo}"),
    (["bash", "-c", "bash -c 'ls {home} ; find {home} -maxdepth 6 -name x 2>/dev/null | head'"], "{repo}"),
    (["sh", "-c", "cd ~ && find . -name x"], "{repo}"),
])
def test_WF1_a_wide_find_is_refused(home, cmd, cwd):
    fill = {"home": str(home), "repo": str(home / "repo")}
    cmd = [w.format(**fill) for w in cmd]
    why = heavy_leg.wide_grep_refusal(cmd, Path(cwd.format(**fill)), home)
    assert why and "searches" in why, (cmd, why)


@pytest.mark.parametrize("cmd, cwd", [
    (["find", "{home}/_eos/s91/lane-X", "-name", "*.sh"], "{home}"),
    (["find", "{home}/_eos/s91", "-maxdepth", "2"], "{home}"),
    (["find", ".", "-name", "*.py"], "{repo}"),
    (["find", "{repo}", "-name", "*.py"], "{home}"),
    (["find", "scripts", "-newer", "{home}"], "{repo}"),
    (["bash", "-c", "find {repo}/scripts -name '*.py' | head"], "{home}"),
    (["python3", "-m", "pytest", "-q", "tests/test_x.py"], "{repo}"),
])
def test_WF2_a_scoped_find_passes(home, cmd, cwd):
    fill = {"home": str(home), "repo": str(home / "repo")}
    cmd = [w.format(**fill) for w in cmd]
    assert heavy_leg.wide_grep_refusal(cmd, Path(cwd.format(**fill)), home) == "", cmd


def test_WF3_end_to_end_a_home_wide_find_leg_runs_nothing(tmp_path, home):
    q = tmp_path / "queue-state.json"
    q.write_text(json.dumps({"current_batch": None, "full_gate_running": None}))
    env = dict(os.environ, HOME=str(home))
    env.pop("HEAVY_LOCK", None)
    args = ["run", "--state", str(tmp_path / "s.json"), "--lock", str(tmp_path / "heavy.lock"), "--lock-wait", "1",
            "--queue-state", str(q), "--queue-dir", str(tmp_path / "queue"), "--watch-every", "0.2",
            "--log", str(tmp_path / "leg.log"), "--", "find", str(home), "-name", "x.py"]
    r = subprocess.run([sys.executable, str(HL), *args], capture_output=True, text=True, env=env, timeout=60,
                       cwd=str(home / "repo"))
    assert r.returncode == heavy_leg.EXIT_WIDE_GREP == 8, r
    st = json.loads((tmp_path / "s.json").read_text())
    assert st["state"] == "refused" and st["pid"] is None, st
    assert not (tmp_path / "heavy.lock").exists()


def test_WF4_the_dc_census_counts_wide_searches(tmp_path, home):
    def ln(at, cmd):
        return f"{at} | start_process | Arguments: {json.dumps({'command': cmd})}\n"
    log = tmp_path / "claude_tool_call.log"
    log.write_text(ln("2026-12-21T10:33:12.000Z", f"bash -c 'ls -d {home}/*/ ; find {home} -maxdepth 6 -name x'")
                   + ln("2026-12-21T10:34:00.000Z", f"find {home}/_eos/s91/lane-X -name '*.sh'")
                   + ln("2026-12-21T10:35:00.000Z", f"grep -rln needle {home}/_eos")
                   + ln("2026-12-21T10:36:00.000Z", f"bash {home}/_eos/s91/lane-X/m.sh"))
    since, until = datetime(2026, 12, 21, 10, tzinfo=timezone.utc), datetime(2026, 12, 21, 11, tzinfo=timezone.utc)
    rec = dc.census([str(log)], since, until, home=str(home))
    assert rec["start_process"] == 4 and rec["wide"] == 2, rec
    assert rec["wide_by_lane"] == {"gemma/other": 2}
    assert [w["at"] for w in rec["wide_list"]] == ["2026-12-21T10:33:12Z", "2026-12-21T10:35:00Z"]
    s = dc.summary(rec)
    assert s.endswith(" · wide searches 2 (gemma/other 2)") and "maxdepth" not in s, s
    assert "wide searches" not in dc.summary(dict(rec, wide=0, wide_by_lane={}))
