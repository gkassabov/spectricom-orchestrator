# filename: tests/test_unit_gate_workers_1.py
"""Tests for ORCH-UNIT-GATE-WORKERS-1 (S7-CORE-82; George 2026-12-12 21:18 ET "ok, aligned" — cap the route gate's
unit workers at 8).

The route gate's related unit run used vitest's default workers (cores − 1). Gate evidence: 666 of 761 kept flake
errors were per-test timeouts on that run, each passing alone. The branch leg now passes `--maxWorkers=n` when the
repo sets `unit_gate_max_workers` and its test_cmd is a plain vitest run; the full gate is unchanged.

  W1  a vitest repo with the key ⇒ the branch command ends `--maxWorkers=8`, after the files
  W2  no key ⇒ the command is exactly _unit_confirm_cmd's (today's)
  W3  ORCH_UNIT_GATE_MAX_WORKERS=off ⇒ no cap; =4 ⇒ 4 (overrides the key)
  W4  a non-vitest test_cmd (pytest) or a bad value ⇒ no cap, with the reason
  W5  source scan: both branch-leg sites use _unit_gate_branch_cmd; the full gate's run does not; clinical-mp's
      config block sets 8
"""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import orchestrator  # noqa: E402


def _repo(tmp_path: Path, script: str = "vitest run") -> Path:
    (tmp_path / "package.json").write_text(json.dumps({"scripts": {"test": script}}))
    return tmp_path


def test_w1_vitest_repo_with_key_caps_after_the_files(tmp_path, monkeypatch):
    monkeypatch.delenv(orchestrator.UNIT_GATE_WORKERS_VAR, raising=False)
    monkeypatch.setattr(orchestrator, "ACTIVE_REPO_CONFIG", {"test_cmd": "npm test", "unit_gate_max_workers": 8})
    cmd = orchestrator._unit_gate_branch_cmd(_repo(tmp_path), "npm test", ("a.test.ts", "b.test.tsx"))
    assert cmd == "npm test -- a.test.ts b.test.tsx --maxWorkers=8"


def test_w2_no_key_is_todays_command(tmp_path, monkeypatch):
    monkeypatch.delenv(orchestrator.UNIT_GATE_WORKERS_VAR, raising=False)
    monkeypatch.setattr(orchestrator, "ACTIVE_REPO_CONFIG", {"test_cmd": "npm test"})
    files = ("a.test.ts",)
    assert orchestrator._unit_gate_branch_cmd(_repo(tmp_path), "npm test", files) == \
        orchestrator._unit_confirm_cmd("npm test", files)


def test_w3_env_off_and_override(tmp_path, monkeypatch):
    monkeypatch.setattr(orchestrator, "ACTIVE_REPO_CONFIG", {"test_cmd": "npm test", "unit_gate_max_workers": 8})
    repo = _repo(tmp_path)
    monkeypatch.setenv(orchestrator.UNIT_GATE_WORKERS_VAR, "off")
    assert orchestrator._unit_gate_workers(repo, "npm test")[0] is None
    monkeypatch.setenv(orchestrator.UNIT_GATE_WORKERS_VAR, "4")
    assert orchestrator._unit_gate_branch_cmd(repo, "npm test", ("a.test.ts",)).endswith(" --maxWorkers=4")


def test_w4_non_vitest_or_bad_value_is_not_capped(tmp_path, monkeypatch):
    monkeypatch.delenv(orchestrator.UNIT_GATE_WORKERS_VAR, raising=False)
    monkeypatch.setattr(orchestrator, "ACTIVE_REPO_CONFIG", {"test_cmd": "pytest -q tests/", "unit_gate_max_workers": 8})
    n, why = orchestrator._unit_gate_workers(tmp_path, "pytest -q tests/")
    assert n is None and "not a plain vitest run" in why
    monkeypatch.setattr(orchestrator, "ACTIVE_REPO_CONFIG", {"test_cmd": "npm test", "unit_gate_max_workers": "eight"})
    n, why = orchestrator._unit_gate_workers(_repo(tmp_path), "npm test")
    assert n is None and "not a whole number" in why


def test_w5_sites_and_config():
    src = (ROOT / "orchestrator.py").read_text()
    assert "branch_cmd = _unit_gate_branch_cmd(repo_path, test_cmd, scope.files)" in src
    assert "_run_unit_suite(_unit_gate_branch_cmd(repo_path, test_cmd, reach.unit), repo_path, label)" in src
    assert "_run_unit_suite(test_cmd, wt, label, timeout=_full_gate_unit_timeout())" in src
    assert len(re.findall(r"_unit_gate_branch_cmd\(", src)) == 3   # the definition + the two branch-leg sites
    cfg = (ROOT / "config" / "repos.yaml").read_text()
    block = cfg[cfg.index("project_dir: /home/gkassa/spectricom-clinical-mp"):]
    block = block[:block.index("sit_list_cmd:")]
    assert "unit_gate_max_workers: 8" in block
