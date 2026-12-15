"""[GATE-OVERLOAD-RERUN-1] S7-CORE-85 Lane ORCH3 — an OVERLOADED route red (GATE-OVERLOAD-CLASSIFY-1) gets ONE re-run of
only the files it could not clear, alone, through the daemon's existing automatic gates-only re-check — and that run is
the verdict. Only where the repo sets `overload_rerun: true` (absent ⇒ off); ORCH_OVERLOAD_RERUN=off wins.
  OR-1  switch on, OVERLOADED, 1 file still failing in the confirmation leg → BLOCKED(environment) `overloaded` (never
        PASS), a request {branch, sha = HEAD, tree = HEAD^{tree}, files = that file, used false} in the run's record;
        run_pre_merge_gates says BLOCKED(environment)
  OR-2  switch on, the confirmation leg could not measure → `overloaded`, the request holds every newly-failing file
  OR-3  the re-gate (REGATE = the route branch @ its tip): ONE npm run, of exactly the requested file(s), at
        --maxWorkers=1; passing → PASS, the files named flaky; the request used (result passed); a rerun record
  OR-4  the re-run fails again → FAIL(product) `regression` (env false) — the file that fails alone is a real FAIL
  OR-5  the re-run cannot measure → BLOCKED(environment) `overload-rerun-unmeasurable`, never PASS
  OR-6  the re-gate's tree is not the requested tree → the normal gate runs, said; the request stays unused
  OR-7  a re-gate that is OVERLOADED itself never asks for another re-run: the gate's own verdict
  OR-8  switch off (default) / ORCH_OVERLOAD_RERUN=off over `overload_rerun: true` → today's FAIL(product); not
        OVERLOADED with the switch on → today's FAIL(product)
  OR-9  one re-run, ever: the same re-gate again runs the normal gate
All on tmp_path; the live archive is never read or written.
"""
import json
import logging
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

import orchestrator  # noqa: E402
from tests.test_gate_cost import _git, vitest  # noqa: E402
from tests.test_unit_load_check import RouteRepo  # noqa: E402
from tests.test_unit_confirm_errors import GREEN  # noqa: E402
from tests.test_gate_overload_classify_1 import F, SLOW, out  # noqa: E402

PASS_ALONE = vitest(total_tests=3, total_files=1)


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    for v in (orchestrator.OVERLOAD_VAR, orchestrator.OVERLOAD_RERUN_VAR):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setenv(orchestrator.HEAVY_LOCK_VAR, str(tmp_path / "no-heavy.lock"))
    monkeypatch.setattr(orchestrator, "REGATE", None)
    monkeypatch.setattr(orchestrator, "_leg_load_said",
                        lambda kind, clocks, archive, files=None: SLOW if kind == "unit-branch" else None)
    monkeypatch.setattr(orchestrator, "_unit_list_cmd", lambda repo_path, test_cmd: ("npx vitest list", None))


class Repo(RouteRepo):
    """RouteRepo that also keeps every npm command it answered."""

    def __init__(self, *a, rerun_on=True, **kw):
        super().__init__(*a, **kw)
        self.cmds = []
        if rerun_on:
            self.cfg_set(orchestrator.OVERLOAD_RERUN_KEY, True)

    def cfg_set(self, k, v):
        orchestrator.ACTIVE_REPO_CONFIG[k] = v

    def __call__(self, cmd, *a, **kw):
        if isinstance(cmd, str) and cmd.startswith("npm "):
            self.cmds.append(cmd)
        return super().__call__(cmd, *a, **kw)


def _runs(archive: Path) -> list:
    p = archive / orchestrator.OVERLOAD_RUNS_FILE
    return json.loads(p.read_text()) if p.exists() else []


def first_red(tmp_path, monkeypatch, confirm=None, **kw):
    r = Repo(tmp_path, monkeypatch, branch_out=out(F), base_out=GREEN,
             confirm_out=out(F[:1], total_files=7) if confirm is None else confirm, **kw)
    return r, orchestrator.run_unit_gate(r.repo, "route")


def regate(monkeypatch, r, sha=None):
    tip = sha or _git(r.repo, "rev-parse", "HEAD")
    monkeypatch.setattr(orchestrator, "REGATE", orchestrator.RegateSpec(
        branch="route", sha=tip, prior="PRE-MERGE GATE: BLOCKED(environment) — overloaded"))
    r.calls, r.cmds = [], []


def test_or1_overloaded_regression_becomes_a_rerun_request(tmp_path, monkeypatch):
    r, o = first_red(tmp_path, monkeypatch)
    assert not o.passed and o.env and o.signal == orchestrator.OVERLOAD_SIGNAL
    assert o.flaky_files == F[1:] and "get ONE re-run alone at 1 worker(s)" in o.detail
    assert "the gate alone would say: unit suite REGRESSED" in o.detail
    q = _runs(r.archive)[-1]["request"]
    assert q == {"branch": "route", "sha": _git(r.repo, "rev-parse", "HEAD"),
                 "tree": _git(r.repo, "rev-parse", "HEAD^{tree}"), "base": _git(r.repo, "merge-base", "main", "route"),
                 "files": [F[0]], "used": False}
    e = json.loads((r.archive / "orchestrator-unit-log.json").read_text())[-1]
    assert e["environment"] is True and e["overload"]["request"]["files"] == [F[0]]
    monkeypatch.setattr(orchestrator, "_unit_list_cmd", lambda repo_path, test_cmd: (None, "no listing here"))
    r2 = Repo(tmp_path / "two", monkeypatch, branch_out=out(F), base_out=GREEN, confirm_out=out(F[:1], total_files=7))
    v = orchestrator.run_pre_merge_gates(r2.repo, "route")
    assert v.outcome is orchestrator.GateOutcome.BLOCKED_ENV and v.signal == orchestrator.OVERLOAD_SIGNAL


def test_or2_confirmation_unmeasurable_requests_every_file(tmp_path, monkeypatch):
    r, o = first_red(tmp_path, monkeypatch, confirm="")
    assert o.env and o.signal == orchestrator.OVERLOAD_SIGNAL and "confirmation leg could not measure" in o.detail
    assert _runs(r.archive)[-1]["request"]["files"] == list(F)


def test_or3_the_regate_runs_only_the_files_alone_and_passes(tmp_path, monkeypatch, caplog):
    r, _ = first_red(tmp_path, monkeypatch)
    regate(monkeypatch, r)
    r.outs["branch"] = PASS_ALONE
    with caplog.at_level(logging.INFO):
        o = orchestrator.run_unit_gate(r.repo, "orch-x-recheck")
    assert o.passed and o.flaky_files == (F[0],) and o.baseline_source == "overload-rerun"
    assert r.calls == ["branch"] and len(r.cmds) == 1                              # no branch leg, no baseline
    assert r.cmds[0].endswith(f"{F[0]} --maxWorkers=1") and F[1] not in r.cmds[0]
    runs = _runs(r.archive)
    assert runs[0]["request"]["used"] is True and runs[0]["request"]["result"] == "passed"
    assert runs[-1]["kind"] == "rerun" and runs[-1]["result"] == "passed" and runs[-1]["files"] == [F[0]]
    e = json.loads((r.archive / "orchestrator-unit-log.json").read_text())[-1]
    assert e["overload"]["rerun"]["result"] == "passed" and e["overload"]["overloaded"] is False
    assert "this run is the verdict" in caplog.text


def test_or4_failing_again_alone_is_a_real_fail(tmp_path, monkeypatch):
    r, _ = first_red(tmp_path, monkeypatch)
    regate(monkeypatch, r)
    r.outs["branch"] = out(F[:1], total_files=1)
    o = orchestrator.run_unit_gate(r.repo, "orch-x-recheck")
    assert not o.passed and o.signal == "regression" and o.env is False
    assert f"{F[0]} failed again alone on the serial re-run" in o.detail
    assert _runs(r.archive)[-1]["result"] == "failed"


def test_or5_rerun_unmeasurable_is_blocked(tmp_path, monkeypatch):
    r, _ = first_red(tmp_path, monkeypatch)
    regate(monkeypatch, r)
    r.outs["branch"] = ""
    o = orchestrator.run_unit_gate(r.repo, "orch-x-recheck")
    assert not o.passed and o.env and o.signal == "overload-rerun-unmeasurable"
    assert _runs(r.archive)[-1]["result"] == "unmeasurable"


def test_or6_another_tree_runs_the_normal_gate(tmp_path, monkeypatch, caplog):
    r, _ = first_red(tmp_path, monkeypatch)
    tip = _git(r.repo, "rev-parse", "HEAD")
    (r.repo / "src" / "c.ts").write_text("export const c = 3;\n")
    _git(r.repo, "add", "-A")
    _git(r.repo, "commit", "-qm", "more")
    regate(monkeypatch, r, sha=tip)
    with caplog.at_level(logging.INFO):
        orchestrator.run_unit_gate(r.repo, "orch-x-recheck")
    assert "re-run not used" in caplog.text and len(r.calls) >= 2 and "--maxWorkers" not in r.cmds[0]
    assert _runs(r.archive)[0]["request"]["used"] is False


def test_or7_a_regate_never_asks_again(tmp_path, monkeypatch, caplog):
    r = Repo(tmp_path, monkeypatch, branch_out=out(F), base_out=GREEN, confirm_out=out(F[:1], total_files=7))
    regate(monkeypatch, r, sha="0" * 40)
    with caplog.at_level(logging.INFO):
        o = orchestrator.run_unit_gate(r.repo, "orch-x-recheck")
    assert not o.passed and o.signal == "regression" and not o.env
    assert "no re-run — this run is itself a re-gate" in caplog.text
    assert all("request" not in x for x in _runs(r.archive))


def test_or8_switches(tmp_path, monkeypatch, caplog):
    r, o = first_red(tmp_path / "off", monkeypatch, rerun_on=False)
    assert o.signal == "regression" and not o.env                                   # the default: today's verdict
    monkeypatch.setenv(orchestrator.OVERLOAD_RERUN_VAR, "off")
    with caplog.at_level(logging.INFO):
        r2, o2 = first_red(tmp_path / "env", monkeypatch)
    assert o2.signal == "regression" and not o2.env and f"{orchestrator.OVERLOAD_RERUN_VAR}=off" in caplog.text
    monkeypatch.delenv(orchestrator.OVERLOAD_RERUN_VAR)
    monkeypatch.setattr(orchestrator, "_leg_load_said", lambda *a, **k: None)      # not OVERLOADED, switch on
    r3, o3 = first_red(tmp_path / "calm", monkeypatch)
    assert o3.signal == "regression" and not o3.env and _runs(r3.archive) == []


def test_or9_one_rerun_ever(tmp_path, monkeypatch):
    r, _ = first_red(tmp_path, monkeypatch)
    regate(monkeypatch, r)
    r.outs["branch"] = PASS_ALONE
    assert orchestrator.run_unit_gate(r.repo, "orch-x-recheck").passed
    regate(monkeypatch, r)
    r.outs["branch"] = out(F)
    o = orchestrator.run_unit_gate(r.repo, "orch-x-recheck")
    assert len(r.calls) >= 2 and "--maxWorkers" not in r.cmds[0] and o.signal == "regression"   # the normal gate
