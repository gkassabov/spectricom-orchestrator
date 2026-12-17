"""[NIGHTLY-SIT-ISOLATE-MEMBER-BFF-1] (S7-CORE-86 E-2; George 2026-12-16 21:41 ET "agree with all recs") — repos.yaml
`sit_batch_alone` names SIT files that run in a batch of their own, first, never beside neighbours. clinical-mp names
sit/integration/member-portal-via-bff.integration.test.ts: it failed beside its batch-1 neighbours and passed alone in 5
gate runs (routes 309 10-20, 980 11-26, 1298r 12-08; full gates 12-06 and the 12-16 nightly). Scheduling only — every
file still runs, its assertions and the verdict rules are untouched.

  SI-1 (RED)   an `alone` file the suite lists is a batch of one, first; the rest batched as before
  SI-2 (ctl)   key absent → batches exactly as before
  SI-3 (ctl)   ORCH_SIT_BATCH_ALONE=off → as before
  SI-4 (ctl)   malformed key → as before, one warning naming the key
  SI-5 (ctl)   an `alone` file the suite does not list moves nothing
  SI-6 (RED)   _run_sit_batched hands it alone to the runner; every file runs once; no mismatch
  SI-7 (RED)   a related set (dataclasses.replace) keeps the rule: alone when related, nothing when not
  SI-8 (RED)   config/repos.yaml: clinical-mp names member-portal-via-bff; batch size and budget unchanged
"""
import dataclasses
import subprocess
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).parent.parent))

import orchestrator

KEY = getattr(orchestrator, "SIT_BATCH_ALONE_KEY", "sit_batch_alone")
ENV = getattr(orchestrator, "SIT_BATCH_ALONE_ENV", "ORCH_SIT_BATCH_ALONE")
FILES = ["sit/a.test.ts", "sit/bff.test.ts", "sit/c.test.ts", "sit/d.test.ts", "sit/e.test.ts"]
BFF = "sit/integration/member-portal-via-bff.integration.test.ts"


def _plan(monkeypatch, tmp_path, cfg: dict):
    """The real _sit_plan, its list command answered by a stub listing (five files, batches of two)."""
    monkeypatch.setattr(orchestrator, "ACTIVE_REPO_CONFIG",
                        {"sit_list_cmd": "npx vitest list", "sit_batch_files": 2, "sit_batch_pause_s": 0, **cfg})
    listing = "".join(f"{f} > t\n" for f in FILES)
    with monkeypatch.context() as m:
        m.setattr(orchestrator.subprocess, "run",
                  lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout=listing, stderr=""))
        plan = orchestrator._sit_plan(tmp_path)
    assert plan is not None and plan.error is None, plan
    return plan


BEFORE = [["sit/a.test.ts", "sit/bff.test.ts"], ["sit/c.test.ts", "sit/d.test.ts"], ["sit/e.test.ts"]]


def test_si1_alone_file_gets_a_batch_of_its_own(monkeypatch, tmp_path):
    plan = _plan(monkeypatch, tmp_path, {KEY: ["sit/bff.test.ts"]})
    print(f"[SI-1] {plan.batches}")
    assert plan.batches == [["sit/bff.test.ts"], ["sit/a.test.ts", "sit/c.test.ts"], ["sit/d.test.ts", "sit/e.test.ts"]]


def test_si2_absent_key_as_before(monkeypatch, tmp_path):
    assert _plan(monkeypatch, tmp_path, {}).batches == BEFORE


def test_si3_off_switch(monkeypatch, tmp_path):
    monkeypatch.setenv(ENV, "off")
    assert _plan(monkeypatch, tmp_path, {KEY: ["sit/bff.test.ts"]}).batches == BEFORE


def test_si4_malformed_key_warns(monkeypatch, tmp_path, caplog):
    monkeypatch.delenv(ENV, raising=False)
    with caplog.at_level("WARNING"):
        plan = _plan(monkeypatch, tmp_path, {KEY: "sit/bff.test.ts"})
    assert plan.batches == BEFORE
    assert KEY in caplog.text


def test_si5_unlisted_alone_file_moves_nothing(monkeypatch, tmp_path):
    monkeypatch.delenv(ENV, raising=False)
    assert _plan(monkeypatch, tmp_path, {KEY: ["sit/not-here.test.ts"]}).batches == BEFORE


def test_si6_runner_gets_it_alone_and_every_file_once(monkeypatch, tmp_path):
    monkeypatch.delenv(ENV, raising=False)
    seen = []

    def _leg(kind, archive, cmd, *, files=None, **kw):
        n = cmd.split(" -- ", 1)[1].count(".test.ts")
        seen.append(cmd.split(" -- ", 1)[1].split())
        out = f" Test Files  {n} passed ({n})\n      Tests  {n} passed ({n})\n"
        return subprocess.CompletedProcess(cmd, 0, stdout=out, stderr=""), None

    monkeypatch.setattr(orchestrator, "_run_leg", _leg)
    plan = _plan(monkeypatch, tmp_path, {KEY: ["sit/bff.test.ts"]})
    run = orchestrator._run_sit_batched("npx vitest run", tmp_path, plan, archive=tmp_path)
    print(f"[SI-6] {seen}")
    assert seen[0] == ["sit/bff.test.ts"]
    assert sorted(f for b in seen for f in b) == sorted(FILES)
    assert run.batches == 3 and run.mismatch is None and run.returncode == 0


def test_si7_related_set_keeps_the_rule(monkeypatch, tmp_path):
    monkeypatch.delenv(ENV, raising=False)
    plan = _plan(monkeypatch, tmp_path, {KEY: ["sit/bff.test.ts"]})
    rel = dataclasses.replace(plan, files=["sit/a.test.ts", "sit/bff.test.ts", "sit/c.test.ts"])
    assert rel.batches == [["sit/bff.test.ts"], ["sit/a.test.ts", "sit/c.test.ts"]]
    other = dataclasses.replace(plan, files=["sit/a.test.ts", "sit/c.test.ts", "sit/d.test.ts"])
    assert other.batches == [["sit/a.test.ts", "sit/c.test.ts"], ["sit/d.test.ts"]]


def test_si8_clinical_mp_names_member_portal_via_bff():
    repos = yaml.safe_load((Path(orchestrator.__file__).parent / "config" / "repos.yaml").read_text())["repos"]
    cmp = repos["clinical-mp"]
    print(f"[SI-8] {KEY} = {cmp.get(KEY)!r}")
    assert cmp.get(KEY) == [BFF]
    assert cmp.get("sit_batch_files") == 10 and cmp.get("sit_batch_timeout_s") == 1200
    assert KEY not in (repos.get("orchestrator") or {})
