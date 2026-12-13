# filename: tests/test_orch_unit_gate_budget_1.py
"""ORCH-UNIT-GATE-BUDGET-1 — the orchestrator's route unit leg (`pytest -q tests/`, 4394 tests) gets 1800 s, as
clinical-mp's does; it had the 900 s module default and 00000mc3's leg was killed at 900.3 s with no verdict (BLOCKED
(environment), 2026-12-13 15:47). Read from the real config/repos.yaml; the module defaults are unchanged.
  UB-1  repos.yaml orchestrator test_timeout_s is 1800; clinical-mp's stays 1800
  UB-2  orchestrator._unit_suite_timeout("route") under the orchestrator entry → 1800; the baseline and confirm legs
        keep their own budgets; UNIT_GATE_TIMEOUT stays 900 (other repos without the key keep it)
"""
import sys
from pathlib import Path
from unittest.mock import patch

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import orchestrator  # noqa: E402

CFG = yaml.safe_load((ROOT / "config" / "repos.yaml").read_text(encoding="utf-8"))


def test_ub1_config():
    assert CFG["repos"]["orchestrator"]["test_timeout_s"] == 1800
    assert CFG["repos"]["clinical-mp"]["test_timeout_s"] == 1800


def test_ub2_route_leg_budget():
    entry = dict(CFG["repos"]["orchestrator"])
    with patch.dict(orchestrator.ACTIVE_REPO_CONFIG, entry, clear=True):
        assert orchestrator._unit_suite_timeout("route") == 1800
        assert orchestrator._unit_suite_timeout(orchestrator.UNIT_BASELINE_REF_PREFIX + "x") == \
            orchestrator._unit_repo_timeout(orchestrator.UNIT_BASELINE_TIMEOUT_KEY, orchestrator.UNIT_BASELINE_TIMEOUT)
    with patch.dict(orchestrator.ACTIVE_REPO_CONFIG, {}, clear=True):
        assert orchestrator._unit_suite_timeout("route") == orchestrator.UNIT_GATE_TIMEOUT == 900
