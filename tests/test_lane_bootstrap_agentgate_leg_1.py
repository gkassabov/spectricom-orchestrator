# filename: tests/test_lane_bootstrap_agentgate_leg_1.py
"""[BOOTSTRAP-AGENTGATE-LEG-1] S7-CORE-91 Lane OE3b (Q-91-3; RA-3: only adds a leg and a line). route.json had four
legs on every repo; on clinical-mp prefire's DRYWHEN (`dry_required_runs_when`: agent-gate tests) asked for a run no
leg made — KB 12-20 21:46, SIM6 14:40 (rows minted, step 7 refused {LEG:agentgate}). A scratch git repo and
repos.yaml under tmp_path; no leg, finisher or setup.sh runs (copies=False).
  BA-1  a repo with a DRYWHEN run: route.json gets a leg named from it (`agentgate`) before pinset, `leg.sh pins` on
        the tracked test files its pattern matches (not a non-test file, not agent-write-gate-10); said covered
  BA-2  no tracked test file matches: four legs, a ⚠ line names the run and the leg to add
  BA-3  a kept route.json without the leg: a ⚠ "legs vs prefire" line (nothing overwritten)
  BA-4  a repo with no dry_required_runs_when: the four legs, no "legs vs prefire" line
  BA-5  helpers: drywhen_leg_name; DRYWHEN_KEY == prefire's; _TEST_FILE == finish_route's; the live repos.yaml
        clinical-mp entry reads as one `agentgate` run
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT))
import lane_bootstrap as lb  # noqa: E402

ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
RUN = {"name": "agent-gate tests (agent-write-gate-1)", "pattern": r"agent-write-gate-1\b",
       "paths": ["src/lib/**", "src/daemon/**", "server/**"]}
GATE = "src/daemon/__tests__/agent-write-gate-1.test.ts"


def _git(d, *a):
    return subprocess.run(["git", "-C", str(d), *a], check=True, capture_output=True, text=True,
                          env={**os.environ, **ENV}).stdout.strip()


def _world(tmp_path, files, runs=(RUN,)):
    r = tmp_path / "repo"
    for f in files:
        (r / f).parent.mkdir(parents=True, exist_ok=True)
        (r / f).write_text("x\n")
    _git(r, "init", "-q", "-b", "main")
    _git(r, "add", "-A")
    _git(r, "commit", "-q", "-m", "c1")
    entry = {"project_dir": str(r), "merge_target": "main"}
    if runs:
        entry["dry_required_runs_when"] = list(runs)
    cfg = tmp_path / "repos.yaml"
    cfg.write_text(yaml.safe_dump({"repos": {"demo": entry}}))
    out = []
    kw = dict(root=tmp_path / "eos", config=cfg, heavy_lock=str(tmp_path / "heavy.lock"), orch_dir=tmp_path / "orch",
              say=out.append, copies=False)
    return kw, out, tmp_path / "eos" / "s7core91" / "lane-QX"


def test_ba1_drywhen_run_becomes_a_leg(tmp_path):
    kw, out, lane = _world(tmp_path, ["src/lib/a.ts", GATE, "src/daemon/agent-write-gate-1.ts",
                                      "src/daemon/__tests__/agent-write-gate-10.test.ts"])
    assert lb.bootstrap("s7core91", "QX", "demo", **kw) == 0
    spec = json.loads((lane / "route.json").read_text())
    assert [l["name"] for l in spec["legs"]] == ["compile", "red", "green", "agentgate", "pinset"]
    gate = spec["legs"][3]
    assert gate["cmd"] == f"bash {lane}/leg.sh pins {GATE}" and gate["timeout_s"] == 7200
    assert "expect" not in gate
    said = "\n".join(out)
    assert "· legs vs prefire: DRYWHEN `agent-gate tests (agent-write-gate-1)`" in said
    assert "→ leg `agentgate`" in said and "{LEG:agentgate}" in said
    assert "⚠ prefire's DRYWHEN" not in said and "⚠ legs vs prefire" not in said


def test_ba2_no_matching_test_file(tmp_path):
    kw, out, lane = _world(tmp_path, ["src/lib/a.ts", "src/daemon/agent-write-gate-1.ts"])
    assert lb.bootstrap("s7core91", "QX", "demo", **kw) == 0
    spec = json.loads((lane / "route.json").read_text())
    assert [l["name"] for l in spec["legs"]] == ["compile", "red", "green", "pinset"]
    said = "\n".join(out)
    assert "⚠ prefire's DRYWHEN `agent-gate tests (agent-write-gate-1)`" in said
    assert "matches no tracked test file" in said and "add a `agentgate` leg to route.json by hand" in said
    assert "⚠ legs vs prefire: route.json has no leg `agentgate`" in said


def test_ba3_kept_route_json_is_checked(tmp_path):
    kw, out, lane = _world(tmp_path, [GATE])
    lane.mkdir(parents=True)
    old = {"brief": "x.md", "legs": [{"name": "compile", "cmd": "true"}, {"name": "pinset", "cmd": "true"}]}
    (lane / "route.json").write_text(json.dumps(old))
    assert lb.bootstrap("s7core91", "QX", "demo", **kw) == 0
    assert json.loads((lane / "route.json").read_text()) == old
    said = "\n".join(out)
    assert "kept (exists)" in said and "route.json" in said
    assert "⚠ legs vs prefire: route.json has no leg `agentgate` for DRYWHEN `agent-gate tests (agent-write-gate-1)`" \
        in said and "the finisher refuses {LEG:agentgate}" in said


def test_ba4_repo_without_drywhen(tmp_path):
    kw, out, lane = _world(tmp_path, ["scripts/a.py", "tests/test_agent-write-gate-1.py"], runs=())
    assert lb.bootstrap("s7core91", "QX", "demo", **kw) == 0
    spec = json.loads((lane / "route.json").read_text())
    assert [l["name"] for l in spec["legs"]] == ["compile", "red", "green", "pinset"]
    assert "legs vs prefire" not in "\n".join(out)


def test_ba5_helpers_and_live_config():
    import finish_route
    import prefire
    assert lb.drywhen_leg_name("agent-gate tests (agent-write-gate-1)") == "agentgate"
    assert lb.drywhen_leg_name("tsc -p server") == "tscpserver"
    assert lb.drywhen_leg_name("Member Policy test") == "memberpolicy"
    assert lb.DRYWHEN_KEY == prefire.DRYWHEN_KEY
    assert lb._TEST_FILE.pattern == finish_route._TEST_FILE.pattern
    entry = lb.repo_entry(ROOT / "config" / "repos.yaml", "clinical-mp")
    assert entry is not None
    assert [lb.drywhen_leg_name(r["name"]) for r in lb.drywhen_runs(entry)] == ["agentgate"]
    legs, lines = lb.drywhen_legs(entry, "/L", [GATE, "src/lib/x.ts"])
    assert legs == [{"name": "agentgate", "cmd": f"bash /L/leg.sh pins {GATE}", "timeout_s": 7200}] and lines == []
    orch = lb.repo_entry(ROOT / "config" / "repos.yaml", "orchestrator")
    assert lb.drywhen_runs(orch) == []
