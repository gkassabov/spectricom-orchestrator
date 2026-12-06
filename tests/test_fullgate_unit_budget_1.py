# filename: tests/test_fullgate_unit_budget_1.py
"""FULLGATE-UNIT-BUDGET-1 — the full gate's / nightly's whole-suite unit leg and the SIT isolation re-run get their own
per-repo budgets, sized from the measured runs (clinical-mp: full-gate unit 1257.6 s on 11-28 → 1716.2 s PASS on 12-05,
then 1761.2 / 1802.1 / 1766.6 s cut at the 1800 s budget on 12-06; member-portal-via-bff alone > 600 s, its batch
647.6–1001.0 s). Budgets only: the command, the files, the tests and every verdict rule are unchanged.

  U-1 (RED)     `full_gate_unit_timeout_s` set → the full-gate unit leg runs with that timeout
  U-2 (control) absent → `baseline_timeout_s`, else UNIT_BASELINE_TIMEOUT (1800), as before
  U-3 (control) not a positive integer → the fallback, loudly
  U-4 (RED)     _full_gate_unit hands the resolved budget to _run_unit_suite
  I-1 (RED)     `sit_isolation_timeout_s` set → each file's isolation re-run gets that timeout
  I-2 (control) absent → SIT_TIMEOUT (600), as before; bad → SIT_TIMEOUT, loudly
  I-3 (RED)     a timed-out re-run names its real budget
  C-1 (RED)     config/repos.yaml: clinical-mp full_gate_unit_timeout_s 3600, sit_isolation_timeout_s 1200; test_cmd still
                `npm test`; baseline_timeout_s / test_timeout_s / sit_batch_timeout_s unchanged (route walls unchanged)
"""
import logging
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).parent.parent))

import orchestrator  # noqa: E402

FG_KEY = "full_gate_unit_timeout_s"
ISO_KEY = "sit_isolation_timeout_s"


def _cfg(monkeypatch, cfg: dict):
    monkeypatch.setattr(orchestrator, "ACTIVE_REPO_CONFIG", dict(cfg))


# ── U · the full-gate unit budget ─────────────────────────────────────────────────────────────────────────────────
def test_u1_key_sets_the_full_gate_unit_budget(monkeypatch):
    _cfg(monkeypatch, {FG_KEY: 3600, "baseline_timeout_s": 2000})
    assert orchestrator._full_gate_unit_timeout() == 3600


def test_u2_absent_key_keeps_the_baseline_budget(monkeypatch):
    _cfg(monkeypatch, {})
    assert orchestrator._full_gate_unit_timeout() == orchestrator.UNIT_BASELINE_TIMEOUT == 1800
    _cfg(monkeypatch, {"baseline_timeout_s": 2000})
    assert orchestrator._full_gate_unit_timeout() == 2000


@pytest.mark.parametrize("bad", ["lots", 0, -5])
def test_u3_bad_value_falls_back_loudly(monkeypatch, caplog, bad):
    _cfg(monkeypatch, {FG_KEY: bad})
    with caplog.at_level(logging.WARNING, logger="orch"):
        assert orchestrator._full_gate_unit_timeout() == 1800
    assert FG_KEY in caplog.text


class _Stop(Exception):
    pass


def test_u4_full_gate_unit_hands_the_budget_to_the_suite_run(monkeypatch, tmp_path):
    _cfg(monkeypatch, {"test_cmd": "npm test", FG_KEY: 3600})
    monkeypatch.setattr(orchestrator, "ACTIVE_REPO_NAME", "clinical-mp")
    monkeypatch.setattr(orchestrator, "_unit_gate_eligible_repos", lambda: {"clinical-mp"})
    monkeypatch.setattr(orchestrator, "_unit_load_check_said", lambda *a, **k: "")
    monkeypatch.setattr(orchestrator, "_full_gate_reusable", lambda *a, **k: (None, "no entry"))
    seen = {}

    def _suite(cmd, cwd, ref, timeout=None):
        seen.update(cmd=cmd, timeout=timeout)
        raise _Stop

    monkeypatch.setattr(orchestrator, "_run_unit_suite", _suite)
    with pytest.raises(_Stop):
        orchestrator._full_gate_unit(tmp_path, tmp_path, "a" * 40, None, "main", None)
    print(f"[U-4] full-gate unit: {seen}")
    assert seen == {"cmd": "npm test", "timeout": 3600}


# ── I · the SIT isolation re-run budget ───────────────────────────────────────────────────────────────────────────
def _isolate(monkeypatch, tmp_path, cfg: dict, raise_timeout=False):
    _cfg(monkeypatch, cfg)
    seen = []

    def _tree(cmd, **kw):
        seen.append(kw.get("timeout"))
        if raise_timeout:
            raise subprocess.TimeoutExpired(cmd, kw.get("timeout"))
        return subprocess.CompletedProcess(cmd, 0, stdout=" Test Files  1 passed (1)\n      Tests  2 passed (2)\n",
                                           stderr="")

    monkeypatch.setattr(orchestrator, "_run_tree", _tree)
    plan = orchestrator.SitPlan(files=["sit/a.test.ts", "sit/b.test.ts"], batch_files=2, pause_s=0)
    iso = orchestrator._sit_isolate("npx vitest run", tmp_path, plan, ["sit/a.test.ts"], tmp_path / "archive")
    return seen, iso


def test_i1_key_sets_each_isolation_rerun_budget(monkeypatch, tmp_path):
    seen, iso = _isolate(monkeypatch, tmp_path, {ISO_KEY: 1200})
    print(f"[I-1] isolation timeouts {seen}")
    assert seen == [1200]
    assert iso.error is None


def test_i2_absent_or_bad_keeps_sit_timeout(monkeypatch, tmp_path, caplog):
    assert _isolate(monkeypatch, tmp_path, {})[0] == [orchestrator.SIT_TIMEOUT] == [600]
    with caplog.at_level(logging.WARNING, logger="orch"):
        assert _isolate(monkeypatch, tmp_path, {ISO_KEY: "lots"})[0] == [orchestrator.SIT_TIMEOUT]
    assert ISO_KEY in caplog.text


def test_i3_a_timed_out_rerun_names_its_real_budget(monkeypatch, tmp_path):
    seen, iso = _isolate(monkeypatch, tmp_path, {ISO_KEY: 1200}, raise_timeout=True)
    assert seen == [1200]
    assert iso.error == "isolation-unmeasurable"
    assert "exceeded its 1200s budget" in str(iso.detail), iso.detail


# ── C · the shipped values ────────────────────────────────────────────────────────────────────────────────────────
def test_c1_clinical_mp_declares_the_measured_budgets():
    cfg = yaml.safe_load((Path(orchestrator.__file__).parent / "config" / "repos.yaml").read_text())
    cmp = cfg["repos"]["clinical-mp"]
    print(f"[C-1] clinical-mp {FG_KEY}={cmp.get(FG_KEY)!r} {ISO_KEY}={cmp.get(ISO_KEY)!r}")
    assert cmp.get(FG_KEY) == 3600
    assert cmp.get(ISO_KEY) == 1200
    assert cmp["test_cmd"] == "npm test"                      # the suite is not narrowed (AC-O5-07)
    assert "baseline_timeout_s" not in cmp                    # route gates' baseline budget and the route wall unchanged
    assert cmp["test_timeout_s"] == 1800 and cmp["sit_batch_timeout_s"] == 1200
