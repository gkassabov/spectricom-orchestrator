# filename: tests/test_unit_confirm_workers_1.py
"""Tests for UNIT-CONFIRM-WORKERS-1 + EOS-1 (S7-CORE-85 Lane ORCH4; George 2026-12-16 09:42 ET "agree with the rest of
the recs" — rec "switch on the one-at-a-time re-run for gate runs flagged as overloaded … yes, capped at 8 workers").

The confirmation leg re-ran every suspect at vitest's default workers while the branch leg is capped at 8. With
`unit_confirm_max_workers: n` a plain vitest confirmation run gets `--maxWorkers=n` after its files; clinical-mp sets 8
and `overload_rerun: true`.

  UC-1  a vitest repo with the key ⇒ the confirmation command ends `--maxWorkers=8`, after the files
  UC-2  no key ⇒ exactly _unit_confirm_cmd's command (today's)
  UC-3  ORCH_UNIT_CONFIRM_MAX_WORKERS=off ⇒ no cap; =4 ⇒ 4 (overrides the key); bad value / pytest ⇒ no cap, said
  UC-4  _unit_confirm_new_files runs the capped command (route gate and full gate share it)
  UC-5  the overload re-run's workers never exceed the confirm cap (12 asked, 8 cap ⇒ 8; default 1 stays 1)
  UC-6  clinical-mp's config block sets overload_rerun: true and unit_confirm_max_workers: 8; the full gate's own
        suite run is unchanged
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import orchestrator  # noqa: E402


def _repo(tmp_path: Path, script: str = "vitest run") -> Path:
    (tmp_path / "package.json").write_text(json.dumps({"scripts": {"test": script}}))
    return tmp_path


def test_uc1_vitest_repo_with_key_caps_after_the_files(tmp_path, monkeypatch):
    monkeypatch.delenv(orchestrator.UNIT_CONFIRM_WORKERS_VAR, raising=False)
    monkeypatch.setattr(orchestrator, "ACTIVE_REPO_CONFIG", {"test_cmd": "npm test", "unit_confirm_max_workers": 8})
    cmd = orchestrator._unit_confirm_capped_cmd(_repo(tmp_path), "npm test", ("a.test.ts", "b.test.tsx"))
    assert cmd == "npm test -- a.test.ts b.test.tsx --maxWorkers=8"


def test_uc2_no_key_is_todays_command(tmp_path, monkeypatch):
    monkeypatch.delenv(orchestrator.UNIT_CONFIRM_WORKERS_VAR, raising=False)
    monkeypatch.setattr(orchestrator, "ACTIVE_REPO_CONFIG", {"test_cmd": "npm test", "unit_gate_max_workers": 8})
    files = ("a.test.ts",)
    assert orchestrator._unit_confirm_capped_cmd(_repo(tmp_path), "npm test", files) == \
        orchestrator._unit_confirm_cmd("npm test", files)


def test_uc3_env_override_and_refusals(tmp_path, monkeypatch):
    monkeypatch.setattr(orchestrator, "ACTIVE_REPO_CONFIG", {"test_cmd": "npm test", "unit_confirm_max_workers": 8})
    repo = _repo(tmp_path)
    monkeypatch.setenv(orchestrator.UNIT_CONFIRM_WORKERS_VAR, "off")
    assert orchestrator._unit_confirm_workers(repo, "npm test")[0] is None
    monkeypatch.setenv(orchestrator.UNIT_CONFIRM_WORKERS_VAR, "4")
    assert orchestrator._unit_confirm_capped_cmd(repo, "npm test", ("a.test.ts",)).endswith(" --maxWorkers=4")
    monkeypatch.delenv(orchestrator.UNIT_CONFIRM_WORKERS_VAR)
    monkeypatch.setattr(orchestrator, "ACTIVE_REPO_CONFIG", {"unit_confirm_max_workers": "eight"})
    n, why = orchestrator._unit_confirm_workers(repo, "npm test")
    assert n is None and "not a whole number" in why
    monkeypatch.setattr(orchestrator, "ACTIVE_REPO_CONFIG", {"unit_confirm_max_workers": 8})
    n, why = orchestrator._unit_confirm_workers(tmp_path / "nopkg", "pytest -q tests/")
    assert n is None and "not a plain vitest run" in why


def test_uc4_confirm_leg_runs_the_capped_command(tmp_path, monkeypatch):
    monkeypatch.delenv(orchestrator.UNIT_CONFIRM_WORKERS_VAR, raising=False)
    monkeypatch.setattr(orchestrator, "ACTIVE_REPO_CONFIG", {"test_cmd": "npm test", "unit_confirm_max_workers": 8})
    seen = []

    def fake_run(cmd, repo_path, ref, **kw):
        seen.append(cmd)
        return orchestrator.UnitSuiteRun(ref=ref, exit_code=0, runner="vitest", test_files_total=1, tests_total=3,
                                         tests_passed=3, failures=0)

    monkeypatch.setattr(orchestrator, "_run_unit_suite", fake_run)
    flakes, regressions, _run = orchestrator._unit_confirm_new_files(_repo(tmp_path), "npm test", "route",
                                                                     ("a.test.ts",))
    assert seen == ["npm test -- a.test.ts --maxWorkers=8"]
    assert flakes == ("a.test.ts",) and regressions == ()


def test_uc5_overload_rerun_workers_never_above_the_cap(monkeypatch):
    monkeypatch.setattr(orchestrator, "ACTIVE_REPO_CONFIG", {"overload_rerun_workers": 12,
                                                             "unit_confirm_max_workers": 8})
    assert orchestrator._overload_rerun_workers() == 8
    monkeypatch.setattr(orchestrator, "ACTIVE_REPO_CONFIG", {"unit_confirm_max_workers": 8})
    assert orchestrator._overload_rerun_workers() == orchestrator.OVERLOAD_RERUN_WORKERS == 1
    monkeypatch.setattr(orchestrator, "ACTIVE_REPO_CONFIG", {"overload_rerun_workers": 3})
    assert orchestrator._overload_rerun_workers() == 3


def test_uc6_clinical_mp_block_and_full_gate_suite_unchanged():
    cfg = (ROOT / "config" / "repos.yaml").read_text()
    block = cfg[cfg.index("project_dir: /home/gkassa/spectricom-clinical-mp"):]
    block = block[:block.index("sit_list_cmd:")]
    assert "\n    overload_rerun: true\n" in block
    assert "\n    unit_confirm_max_workers: 8\n" in block
    assert "agree with the rest of the recs" in block
    src = (ROOT / "orchestrator.py").read_text()
    assert "_run_unit_suite(test_cmd, wt, label, timeout=_full_gate_unit_timeout())" in src
    assert "cmd = _unit_confirm_capped_cmd(repo_path, test_cmd, new_files)" in src
